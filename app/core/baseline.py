"""
Reference implementations the optimized trie is compared against.

linear_search      - the naive baseline: check every word in the vocabulary.
SortedArrayIndex   - an independent correctness oracle (binary search on a
                     sorted list + plain sort). Written differently on purpose,
                     so a bug shared with the trie code is unlikely.
"""

import bisect

from app.core.metrics import OpCounter, select_top_k
from app.core.vocabulary import Vocabulary

_MAX_CHAR = "\U0010ffff"  # sorts after every real character


def linear_search(vocab: Vocabulary, prefix: str, k: int, counter: OpCounter | None = None) -> list[int]:
    """Check all N words with startswith, then rank the matches."""
    words = vocab.words
    if counter is None:
        # Fastest pure-Python form (list comprehension) so timings are fair to
        # the baseline instead of strawmanning it.
        matches = [i for i, w in enumerate(words) if w.startswith(prefix)]
        return select_top_k(matches, k, vocab.keys)

    matches = []
    for i, w in enumerate(words):
        counter.words += 1
        if w.startswith(prefix):
            matches.append(i)
    return select_top_k(matches, k, vocab.keys, counter)


class SortedArrayIndex:
    def __init__(self, vocab: Vocabulary) -> None:
        self.vocab = vocab
        self.rebuild()

    def rebuild(self) -> None:
        self.sorted_ids = sorted(range(len(self.vocab)), key=self.vocab.words.__getitem__)
        self.sorted_words = [self.vocab.words[i] for i in self.sorted_ids]

    def search(self, prefix: str, k: int) -> list[int]:
        lo = bisect.bisect_left(self.sorted_words, prefix)
        hi = bisect.bisect_left(self.sorted_words, prefix + _MAX_CHAR)
        matches = self.sorted_ids[lo:hi]
        return sorted(matches, key=lambda i: (-self.vocab.freqs[i], self.vocab.words[i]))[:k]
