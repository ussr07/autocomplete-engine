"""
Stage 1 - Data preparation.

Turns a raw frequency list ("word count" per line) into clean, deduplicated
TSV files at several dataset sizes, so every later benchmark runs on the
same controlled data.

Usage:
    python scripts/prepare_data.py --input data/raw/en_full.txt
"""

import argparse
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

# Dataset sizes we benchmark at. Each one is the top-N most frequent words.
SCALES = {"10k": 10_000, "100k": 100_000, "500k": 500_000, "1m": 1_000_000}
MAX_WORD_LEN = 50  # longer "words" are almost always junk (URLs, glued text)


def normalize(raw_word: str) -> str | None:
    """Return a clean lowercase word, or None if the token should be dropped."""
    # NFC makes visually identical Unicode strings byte-identical ("é" vs "e"+accent).
    word = unicodedata.normalize("NFC", raw_word.strip()).lower()
    if not word or len(word) > MAX_WORD_LEN:
        return None
    # Allow letters and inner apostrophes ("don't"), reject numbers and symbols.
    if word.startswith("'") or word.endswith("'"):
        return None
    if not word.replace("'", "").isalpha():
        return None
    return word


def load_raw(path: Path) -> tuple[dict[str, int], dict[str, int]]:
    """Read the raw file, normalize words, and merge duplicates by summing counts."""
    counts: dict[str, int] = defaultdict(int)
    stats = {"lines": 0, "malformed": 0, "rejected": 0, "merged_duplicates": 0}

    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            stats["lines"] += 1
            parts = line.split()
            if len(parts) != 2 or not parts[1].isdigit():
                stats["malformed"] += 1
                continue

            word = normalize(parts[0])
            if word is None:
                stats["rejected"] += 1
                continue

            if word in counts:  # e.g. "Apple" and "apple" both became "apple"
                stats["merged_duplicates"] += 1
            counts[word] += int(parts[1])

    return counts, stats


def write_tsv(rows: list[tuple[str, int]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for word, count in rows:
            f.write(f"{word}\t{count}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean a word-frequency list.")
    parser.add_argument("--input", type=Path, required=True, help="raw 'word count' file")
    parser.add_argument("--outdir", type=Path, default=Path("data/processed"))
    args = parser.parse_args()

    if not args.input.exists():
        sys.exit(f"Input file not found: {args.input}")
    args.outdir.mkdir(parents=True, exist_ok=True)

    counts, stats = load_raw(args.input)

    # Frequency descending, then alphabetical. This fixed tie-break rule is what
    # lets every search method later return *identical* lists.
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    write_tsv(ranked, args.outdir / "vocab_full.tsv")
    print(f"vocab_full.tsv  -> {len(ranked):,} words")

    for label, size in SCALES.items():
        if size >= len(ranked):
            print(f"vocab_{label}.tsv -> skipped (only {len(ranked):,} words available)")
            continue
        write_tsv(ranked[:size], args.outdir / f"vocab_{label}.tsv")
        print(f"vocab_{label}.tsv -> {size:,} words")

    print("\nCleaning report:")
    for key, value in stats.items():
        print(f"  {key:<18} {value:,}")


if __name__ == "__main__":
    main()
