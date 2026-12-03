# Benchmark results

- Run: 2026-12-03 17:42 on Windows-11-10.0.26300-SP0, Python 3.14.7
- 300 random prefixes per dataset (1-6 letters of real words), k=10, seed=42
- Times are single uninstrumented runs per query; counts come from a separate instrumented pass.

## Scaling

| Dataset | Words | Trie nodes | Nodes storing top-K | Build | Trie memory | Linear avg | Plain trie avg | Top-K avg | Top-K p95 | Speedup | Word checks avoided | Mismatches |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vocab_10k.tsv | 10,000 | 23,678 | 499 | 0.026s | 4.8 MB | 408.6 µs | 68.7 µs | 1.3 µs | 3.9 µs | 316.8× | 99.9348% | 0 |
| vocab_100k.tsv | 100,000 | 225,580 | 5,408 | 0.374s | 46.2 MB | 4.20 ms | 1.05 ms | 2.0 µs | 7.5 µs | 2121.6× | 99.9921% | 0 |
| vocab_500k.tsv | 500,000 | 1,155,881 | 25,665 | 2.325s | 236.6 MB | 21.46 ms | 3.54 ms | 2.2 µs | 7.6 µs | 9753.5× | 99.9984% | 0 |
| vocab_1m.tsv | 1,000,000 | 2,533,166 | 49,872 | 4.961s | 524.6 MB | 42.00 ms | 9.28 ms | 2.2 µs | 7.5 µs | 18917.6× | 99.9992% | 0 |
| vocab_full.tsv | 1,081,905 | 2,772,840 | 53,712 | 5.689s | 575.1 MB | 45.21 ms | 7.94 ms | 2.4 µs | 8.5 µs | 19156.7× | 99.9992% | 0 |

## Average work per query

| Dataset | Method | Words examined | Trie nodes | Ranking comparisons |
|---|---|---|---|---|
| vocab_10k.tsv | linear | 10,000.0 | 0.0 | 133.45 |
| vocab_10k.tsv | trie_collect | 134.45 | 322.28 | 274.14 |
| vocab_10k.tsv | topk_trie | 6.52 | 6.25 | 1.9 |
| vocab_100k.tsv | linear | 100,000.0 | 0.0 | 1,438.45 |
| vocab_100k.tsv | trie_collect | 1,439.45 | 3,217.97 | 1,767.77 |
| vocab_100k.tsv | topk_trie | 7.86 | 5.2 | 1.82 |
| vocab_500k.tsv | linear | 500,000.0 | 0.0 | 5,957.52 |
| vocab_500k.tsv | trie_collect | 5,958.52 | 13,748.13 | 6,394.1 |
| vocab_500k.tsv | topk_trie | 7.91 | 5.45 | 1.67 |
| vocab_1m.tsv | linear | 1,000,000.0 | 0.0 | 14,622.59 |
| vocab_1m.tsv | trie_collect | 14,623.59 | 36,973.15 | 15,190.8 |
| vocab_1m.tsv | topk_trie | 8.4 | 5.03 | 1.19 |
| vocab_full.tsv | linear | 1,081,905.0 | 0.0 | 12,377.75 |
| vocab_full.tsv | trie_collect | 12,378.75 | 31,571.38 | 12,915.82 |
| vocab_full.tsv | topk_trie | 8.33 | 5.23 | 1.57 |
