"""
Correctness tests for the engine.

The key property: all three search tiers AND the independent sorted-array
oracle must return exactly the same ranked list for every prefix.
"""

import random

import pytest

from app.core.baseline import SortedArrayIndex, linear_search
from app.core.engine import AutocompleteEngine
from app.core.metrics import OpCounter, reduction_pct, select_top_k
from app.core.trie import TopKTrie
from app.core.vocabulary import Vocabulary

K = 10


def random_vocab(n: int, seed: int = 0, alphabet: str = "abcde") -> Vocabulary:
    """Small alphabet -> many shared prefixes. Small freq range -> many ties."""
    rng = random.Random(seed)
    pairs = []
    for _ in range(n):
        word = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 8)))
        pairs.append((word, rng.randint(0, 50)))
    return Vocabulary.from_pairs(pairs)


def all_prefixes(vocab: Vocabulary) -> set[str]:
    prefixes = {""}
    for w in vocab.words:
        for i in range(1, len(w) + 1):
            prefixes.add(w[:i])
    return prefixes | {"zzz", "abcdeabcdea", "q"}  # some no-match prefixes


def assert_all_tiers_agree(vocab: Vocabulary, trie: TopKTrie, prefixes, ks=(1, 3, K)):
    oracle = SortedArrayIndex(vocab)
    for p in prefixes:
        for k in ks:
            expected = oracle.search(p, k)
            assert linear_search(vocab, p, k) == expected, (p, k, "linear")
            assert trie.search_collect(p, k) == expected, (p, k, "collect")
            assert trie.search_topk(p, k) == expected, (p, k, "topk")
            # instrumented runs must not change results
            assert trie.search_topk(p, k, OpCounter()) == expected, (p, k, "topk counted")
            assert linear_search(vocab, p, k, OpCounter()) == expected, (p, k, "linear counted")


def assert_topk_invariant(trie: TopKTrie):
    """Every stored list equals the true best-K of its subtree; hybrid rule holds."""
    keys = trie.vocab.keys.__getitem__
    stack = [trie.root]
    stored = 0
    while stack:
        node = stack.pop()
        truth = sorted(trie._collect(node), key=keys)[: trie.k]
        assert node.count == len(trie._collect(node))
        if node.count > trie.k:
            assert node.topk == tuple(truth)
            stored += 1
        else:
            assert node.topk is None
        if node.children:
            stack.extend(node.children.values())
    assert stored == trie.stored_lists


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_all_tiers_match_oracle(seed):
    vocab = random_vocab(1500, seed)
    trie = TopKTrie(vocab, K)
    assert_all_tiers_agree(vocab, trie, all_prefixes(vocab))
    assert_topk_invariant(trie)


def test_ranking_order_and_tie_break():
    vocab = Vocabulary.from_pairs([("apple", 5), ("apply", 9), ("app", 5), ("ape", 1)])
    trie = TopKTrie(vocab, 2)
    words = [vocab.words[i] for i in trie.search_topk("ap", 4)]
    # 9 first, then the two 5s alphabetically, then 1
    assert words == ["apply", "app", "apple", "ape"]


def test_duplicates_and_case_are_merged():
    vocab = Vocabulary.from_pairs([("Apple", 30), ("apple", 20), ("APPLE", 1)])
    assert len(vocab) == 1
    assert vocab.freqs[vocab.index["apple"]] == 51


def test_unicode_and_apostrophes():
    vocab = Vocabulary.from_pairs([("café", 10), ("cafe", 5), ("don't", 7), ("done", 3)])
    trie = TopKTrie(vocab, K)
    assert [vocab.words[i] for i in trie.search_topk("caf", 5)] == ["café", "cafe"]
    assert [vocab.words[i] for i in trie.search_topk("CAFÉ", 5)] == []  # raw, not normalized
    assert [vocab.words[i] for i in trie.search_topk("don'", 5)] == ["don't"]


def test_empty_prefix_returns_global_top():
    vocab = random_vocab(500, 3)
    trie = TopKTrie(vocab, K)
    assert trie.search_topk("", K) == SortedArrayIndex(vocab).search("", K)


def test_no_match_returns_empty():
    trie = TopKTrie(random_vocab(200), K)
    assert trie.search_topk("xyz", K) == []
    assert trie.search_collect("xyz", K) == []


def test_operation_counts():
    vocab = random_vocab(2000, 4)
    trie = TopKTrie(vocab, K)
    n = len(vocab)
    for p in ["a", "ab", "abc", "e", "zz"]:
        lin, opt = OpCounter(), OpCounter()
        linear_search(vocab, p, K, lin)
        trie.search_topk(p, K, opt)
        assert lin.words == n  # baseline always checks every word
        assert opt.words <= K  # optimized never examines more than K words
        assert opt.nodes <= len(p) + K * 8 + 1  # walk + at most a tiny subtree


def test_select_top_k_counted_equals_uncounted():
    rng = random.Random(5)
    keys = [(-rng.randint(0, 20), str(i)) for i in range(300)]
    ids = list(range(300))
    rng.shuffle(ids)
    for k in (1, 5, 50, 400):
        c = OpCounter()
        assert select_top_k(ids, k, keys, c) == select_top_k(ids, k, keys) == sorted(ids, key=keys.__getitem__)[:k]
        assert c.comparisons > 0


def test_reduction_formula():
    assert reduction_pct(1000, 10) == 99.0
    assert reduction_pct(0, 0) == 0.0


def test_dynamic_insert_and_update():
    vocab = random_vocab(800, 6)
    engine = AutocompleteEngine(vocab, K)
    rng = random.Random(7)
    for step in range(150):
        if step % 3 == 0:  # brand-new word
            word = "".join(rng.choice("abcde") for _ in range(rng.randint(1, 9)))
            engine.upsert(word, rng.randint(0, 100))
        else:  # raise OR lower an existing word's popularity
            word = vocab.words[rng.randrange(len(vocab))]
            engine.upsert(word, rng.randint(0, 100))
    assert_topk_invariant(engine.trie)
    assert_all_tiers_agree(vocab, engine.trie, all_prefixes(vocab), ks=(K,))


def test_upsert_validation():
    engine = AutocompleteEngine(random_vocab(50), K)
    with pytest.raises(ValueError):
        engine.upsert("   ", 5)
    with pytest.raises(ValueError):
        engine.upsert("a" * 51, 5)
    with pytest.raises(ValueError):
        engine.upsert("ok", -1)


def test_compare_and_benchmark_reports():
    engine = AutocompleteEngine(random_vocab(3000, 8), K)
    report = engine.compare("ab", 5)
    assert report["results_match"] is True
    assert report["tiers"]["linear"]["words"] == len(engine.vocab)
    assert report["tiers"]["topk_trie"]["words"] <= 5
    bench = engine.benchmark(n=50, k=5)
    assert bench["mismatches"] == 0
    assert bench["tiers"]["linear"]["avg_words_examined"] == len(engine.vocab)
