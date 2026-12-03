"""
AutocompleteEngine: ties vocabulary, trie and baseline together and produces
the numbers the API and benchmarks report.
"""

import random
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from app.core.baseline import linear_search
from app.core.metrics import OpCounter, reduction_pct, summarize, time_call
from app.core.trie import TopKTrie
from app.core.vocabulary import Vocabulary, normalize_query

try:
    import psutil
except ImportError:  # memory stats become unavailable, nothing else breaks
    psutil = None

MAX_WORD_LEN = 50
TIERS = ("linear", "trie_collect", "topk_trie")


class RWLock:
    """Many readers at once, or one writer. Keeps searches safe during updates."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._writing = False

    @contextmanager
    def read(self):
        with self._cond:
            while self._writing:
                self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            with self._cond:
                self._readers -= 1
                self._cond.notify_all()

    @contextmanager
    def write(self):
        with self._cond:
            while self._writing or self._readers:
                self._cond.wait()
            self._writing = True
        try:
            yield
        finally:
            with self._cond:
                self._writing = False
                self._cond.notify_all()


def _rss_mb() -> float | None:
    if psutil is None:
        return None
    return psutil.Process().memory_info().rss / (1024 * 1024)


class AutocompleteEngine:
    def __init__(self, vocab: Vocabulary, k: int = 10, source: str = "in-memory") -> None:
        self.lock = RWLock()
        self.source = source
        self.k = k

        rss_before = _rss_mb()
        start = time.perf_counter()
        self.vocab = vocab
        self.trie = TopKTrie(vocab, k)
        self.build_seconds = round(time.perf_counter() - start, 3)
        rss_after = _rss_mb()
        self.trie_memory_mb = (
            round(rss_after - rss_before, 1) if rss_before is not None else None
        )

    @classmethod
    def from_tsv(cls, path: str | Path, k: int = 10, limit: int | None = None) -> "AutocompleteEngine":
        start = time.perf_counter()
        vocab = Vocabulary.from_tsv(path, limit)
        engine = cls(vocab, k, source=str(path))
        engine.load_seconds = round(time.perf_counter() - start - engine.build_seconds, 3)
        return engine

    # ---------- helpers ----------

    def _run(self, tier: str, prefix: str, k: int, counter: OpCounter | None = None) -> list[int]:
        if tier == "linear":
            return linear_search(self.vocab, prefix, k, counter)
        if tier == "trie_collect":
            return self.trie.search_collect(prefix, k, counter)
        return self.trie.search_topk(prefix, k, counter)

    def _format(self, ids: list[int]) -> list[dict]:
        return [{"word": self.vocab.words[i], "freq": self.vocab.freqs[i]} for i in ids]

    # ---------- public API ----------

    def stats(self) -> dict:
        with self.lock.read():
            return {
                "source": self.source,
                "vocab_size": len(self.vocab),
                "trie_nodes": self.trie.node_count,
                "nodes_with_stored_topk": self.trie.stored_lists,
                "k_stored": self.k,
                "load_seconds": getattr(self, "load_seconds", None),
                "build_seconds": self.build_seconds,
                "trie_memory_mb": self.trie_memory_mb,
                "process_memory_mb": round(_rss_mb(), 1) if psutil else None,
            }

    def suggest(self, prefix: str, k: int) -> dict:
        prefix = normalize_query(prefix)
        with self.lock.read():
            counter = OpCounter()
            ids = self.trie.search_topk(prefix, k, counter)
            time_us = time_call(lambda: self.trie.search_topk(prefix, k), repeats=3)
            return {
                "prefix": prefix,
                "k": k,
                "suggestions": self._format(ids),
                "metrics": {**counter.as_dict(), "time_us": round(time_us, 2)},
            }

    def compare(self, prefix: str, k: int, repeats: int = 3) -> dict:
        prefix = normalize_query(prefix)
        with self.lock.read():
            n = len(self.vocab)
            tiers, results = {}, {}
            for tier in TIERS:
                counter = OpCounter()  # instrumented pass: exact counts
                results[tier] = self._run(tier, prefix, k, counter)
                time_us = time_call(lambda t=tier: self._run(t, prefix, k), repeats)
                tiers[tier] = {
                    **counter.as_dict(),
                    "total_ops": counter.nodes + counter.words + counter.comparisons,
                    "time_us": round(time_us, 2),
                }

            lin, opt = tiers["linear"], tiers["topk_trie"]
            return {
                "prefix": prefix,
                "k": k,
                "vocab_size": n,
                "suggestions": self._format(results["topk_trie"]),
                "results_match": results["linear"] == results["trie_collect"] == results["topk_trie"],
                "tiers": tiers,
                "summary": {
                    "words_examined_reduction_pct": reduction_pct(lin["words"], opt["words"]),
                    "total_ops_reduction_pct": reduction_pct(lin["total_ops"], opt["total_ops"]),
                    "speedup_vs_linear": round(lin["time_us"] / opt["time_us"], 1) if opt["time_us"] else None,
                },
            }

    def sample_prefixes(self, n: int, seed: int = 42, max_len: int = 6) -> list[str]:
        """Realistic queries: the first 1..6 letters of random vocabulary words."""
        rng = random.Random(seed)
        words = self.vocab.words
        prefixes = []
        for _ in range(n):
            w = words[rng.randrange(len(words))]
            prefixes.append(w[: rng.randint(1, min(max_len, len(w)))])
        return prefixes

    def benchmark(self, n: int = 200, k: int = 10, seed: int = 42) -> dict:
        with self.lock.read():
            prefixes = self.sample_prefixes(n, seed)
            report, outputs = {}, {}
            for tier in TIERS:
                times, totals = [], OpCounter()
                outputs[tier] = []
                for p in prefixes:  # timing pass (no counting overhead)
                    start = time.perf_counter_ns()
                    outputs[tier].append(self._run(tier, p, k))
                    times.append((time.perf_counter_ns() - start) / 1000)
                for p in prefixes:  # counting pass
                    self._run(tier, p, k, totals)
                report[tier] = {
                    **summarize(times),
                    "avg_nodes": round(totals.nodes / n, 2),
                    "avg_words_examined": round(totals.words / n, 2),
                    "avg_comparisons": round(totals.comparisons / n, 2),
                }

            mismatches = sum(
                1 for a, b, c in zip(outputs["linear"], outputs["trie_collect"], outputs["topk_trie"])
                if not (a == b == c)
            )
            lin, opt = report["linear"], report["topk_trie"]
            return {
                "vocab_size": len(self.vocab),
                "queries": n,
                "k": k,
                "seed": seed,
                "mismatches": mismatches,
                "tiers": report,
                "summary": {
                    "words_examined_reduction_pct": reduction_pct(
                        lin["avg_words_examined"], opt["avg_words_examined"]
                    ),
                    "avg_speedup_vs_linear": round(lin["avg_us"] / opt["avg_us"], 1) if opt["avg_us"] else None,
                },
            }

    def upsert(self, word: str, freq: int) -> dict:
        """Insert a new word or set an existing word's frequency."""
        word = normalize_query(word)
        if not word or len(word) > MAX_WORD_LEN:
            raise ValueError(f"word must be 1-{MAX_WORD_LEN} characters")
        if freq < 0:
            raise ValueError("freq must be >= 0")
        with self.lock.write():
            existing = self.vocab.index.get(word)
            if existing is None:
                word_id, _ = self.vocab.add(word, freq)
                self.trie.add_word(word, word_id)
                action = "inserted"
            else:
                self.vocab.set_freq(existing, freq)
                self.trie.update_word(word)
                action = "updated"
            return {"word": word, "freq": freq, "action": action}
