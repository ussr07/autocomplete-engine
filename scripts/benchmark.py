"""
Scaling benchmark: runs the same experiment on every dataset size and writes
benchmarks/results/results.csv and results.md. Every number comes from a real run.

Each scale runs in its own fresh Python process so memory numbers are not
polluted by the previous dataset.

Usage:
    python scripts/benchmark.py              # all vocab_*.tsv files, 300 queries each
    python scripts/benchmark.py --queries 500
"""

import argparse
import csv
import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA_DIR = ROOT / "data" / "processed"
OUT_DIR = ROOT / "benchmarks" / "results"
ORDER = ["vocab_10k.tsv", "vocab_100k.tsv", "vocab_500k.tsv", "vocab_1m.tsv", "vocab_full.tsv"]


def run_single(path: str, queries: int, k: int, seed: int) -> dict:
    from app.core.engine import AutocompleteEngine

    engine = AutocompleteEngine.from_tsv(path, k=k)
    return {"stats": engine.stats(), "bench": engine.benchmark(queries, k, seed)}


def fmt_us(us: float) -> str:
    return f"{us:.1f} µs" if us < 1000 else f"{us / 1000:.2f} ms"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=int, default=300)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--single", help=argparse.SUPPRESS)  # internal: one scale per process
    args = parser.parse_args()

    if args.single:
        print(json.dumps(run_single(args.single, args.queries, args.k, args.seed)))
        return

    files = [DATA_DIR / name for name in ORDER if (DATA_DIR / name).exists()]
    if not files:
        sys.exit("No datasets found. Run scripts/prepare_data.py first.")

    rows = []
    for path in files:
        print(f"Benchmarking {path.name} ...", flush=True)
        proc = subprocess.run(
            [sys.executable, __file__, "--single", str(path),
             "--queries", str(args.queries), "--k", str(args.k), "--seed", str(args.seed)],
            capture_output=True, text=True, check=True,
        )
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        s, b = result["stats"], result["bench"]
        for tier, t in b["tiers"].items():
            rows.append({
                "dataset": path.name, "vocab_size": s["vocab_size"], "trie_nodes": s["trie_nodes"],
                "nodes_with_topk": s["nodes_with_stored_topk"], "build_s": s["build_seconds"],
                "trie_memory_mb": s["trie_memory_mb"], "tier": tier,
                "avg_us": t["avg_us"], "p50_us": t["p50_us"], "p95_us": t["p95_us"], "max_us": t["max_us"],
                "avg_words": t["avg_words_examined"], "avg_nodes": t["avg_nodes"],
                "avg_comparisons": t["avg_comparisons"], "mismatches": b["mismatches"],
                "reduction_pct": b["summary"]["words_examined_reduction_pct"],
                "speedup": b["summary"]["avg_speedup_vs_linear"],
            })
        print(f"  {s['vocab_size']:,} words | build {s['build_seconds']}s | "
              f"top-K avg {fmt_us(b['tiers']['topk_trie']['avg_us'])} vs linear "
              f"{fmt_us(b['tiers']['linear']['avg_us'])} | mismatches {b['mismatches']}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUT_DIR / "results.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# Benchmark results",
        "",
        f"- Run: {datetime.now():%Y-%m-%d %H:%M} on {platform.platform()}, Python {platform.python_version()}",
        f"- {args.queries} random prefixes per dataset (1-6 letters of real words), k={args.k}, seed={args.seed}",
        "- Times are single uninstrumented runs per query; counts come from a separate instrumented pass.",
        "",
        "## Scaling",
        "",
        "| Dataset | Words | Trie nodes | Nodes storing top-K | Build | Trie memory | Linear avg | Plain trie avg | Top-K avg | Top-K p95 | Speedup | Word checks avoided | Mismatches |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    by_dataset: dict[str, dict] = {}
    for r in rows:
        by_dataset.setdefault(r["dataset"], {})[r["tier"]] = r
    for name, tiers in by_dataset.items():
        lin, col, opt = tiers["linear"], tiers["trie_collect"], tiers["topk_trie"]
        mem = f"{opt['trie_memory_mb']} MB" if opt["trie_memory_mb"] is not None else "n/a"
        lines.append(
            f"| {name} | {opt['vocab_size']:,} | {opt['trie_nodes']:,} | {opt['nodes_with_topk']:,} | "
            f"{opt['build_s']}s | {mem} | {fmt_us(lin['avg_us'])} | {fmt_us(col['avg_us'])} | "
            f"{fmt_us(opt['avg_us'])} | {fmt_us(opt['p95_us'])} | {opt['speedup']}× | "
            f"{opt['reduction_pct']}% | {opt['mismatches']} |"
        )
    lines += ["", "## Average work per query", "",
              "| Dataset | Method | Words examined | Trie nodes | Ranking comparisons |", "|---|---|---|---|---|"]
    for name, tiers in by_dataset.items():
        for tier in ("linear", "trie_collect", "topk_trie"):
            t = tiers[tier]
            lines.append(f"| {name} | {tier} | {t['avg_words']:,} | {t['avg_nodes']:,} | {t['avg_comparisons']:,} |")
    (OUT_DIR / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT_DIR / 'results.csv'} and {OUT_DIR / 'results.md'}")


if __name__ == "__main__":
    main()
