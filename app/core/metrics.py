"""
Operation counting and timing.

Three counts are kept apart on purpose and never added together:
  nodes        - trie navigation steps (NOT word checks)
  words        - word records actually read or compared
  comparisons  - ranking comparisons between two words' popularity

Timing and counting are done in separate passes: counting code slows a search
down, so wall-clock times always come from uninstrumented runs.
"""

import statistics
import time
from dataclasses import asdict, dataclass


@dataclass
class OpCounter:
    nodes: int = 0
    words: int = 0
    comparisons: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def select_top_k(ids, k: int, keys, counter: OpCounter | None = None) -> list[int]:
    """
    Return the k best ids (smallest keys), best first.

    Keeps a sorted list of at most k winners. Each candidate is first compared
    against the current worst winner; only if it beats it do we find its slot.
    With a counter, every key comparison is counted exactly.
    """
    best: list[int] = []
    if k <= 0:
        return best
    if counter is None:
        for i in ids:
            ki = keys[i]
            if len(best) == k and ki >= keys[best[-1]]:
                continue
            pos = len(best)
            while pos > 0 and ki < keys[best[pos - 1]]:
                pos -= 1
            best.insert(pos, i)
            if len(best) > k:
                best.pop()
        return best

    for i in ids:
        ki = keys[i]
        if len(best) == k:
            counter.comparisons += 1
            if ki >= keys[best[-1]]:
                continue
        pos = len(best)
        while pos > 0:
            counter.comparisons += 1
            if ki < keys[best[pos - 1]]:
                pos -= 1
            else:
                break
        best.insert(pos, i)
        if len(best) > k:
            best.pop()
    return best


def time_call(fn, repeats: int = 5) -> float:
    """Median wall-clock time of fn() in microseconds."""
    samples = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - start) / 1000)
    return statistics.median(samples)


def summarize(samples_us: list[float]) -> dict:
    """avg / p50 / p95 / max of a list of timings (microseconds)."""
    if not samples_us:
        return {"avg_us": 0, "p50_us": 0, "p95_us": 0, "max_us": 0}
    ordered = sorted(samples_us)
    p95_index = min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))
    return {
        "avg_us": round(statistics.fmean(ordered), 2),
        "p50_us": round(statistics.median(ordered), 2),
        "p95_us": round(ordered[p95_index], 2),
        "max_us": round(ordered[-1], 2),
    }


def reduction_pct(baseline: float, optimized: float) -> float:
    """Work Reduction (%) = (baseline - optimized) / baseline * 100."""
    if baseline <= 0:
        return 0.0
    return round((baseline - optimized) / baseline * 100, 4)
