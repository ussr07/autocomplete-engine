"""
Vocabulary: the single source of truth that every search method shares.

Each word gets an integer id. All search tiers work with ids and look up the
word text and frequency here, so they are guaranteed to rank with the same data.
"""

import unicodedata
from pathlib import Path


def normalize_query(text: str) -> str:
    """Normalize user input the same way the dataset was normalized."""
    return unicodedata.normalize("NFC", text.strip()).lower()


class Vocabulary:
    def __init__(self) -> None:
        self.words: list[str] = []          # id -> word
        self.freqs: list[int] = []          # id -> frequency
        self.keys: list[tuple[int, str]] = []  # id -> ranking key
        self.index: dict[str, int] = {}     # word -> id

    # Ranking rule used everywhere: higher frequency first, then alphabetical.
    # A smaller key means a better rank. Words are unique, so no two keys tie,
    # which makes every method's output fully deterministic.
    @staticmethod
    def make_key(word: str, freq: int) -> tuple[int, str]:
        return (-freq, word)

    def __len__(self) -> int:
        return len(self.words)

    def add(self, word: str, freq: int) -> tuple[int, bool]:
        """Add a word or merge it into an existing one. Returns (id, is_new)."""
        existing = self.index.get(word)
        if existing is not None:
            self.set_freq(existing, self.freqs[existing] + freq)
            return existing, False
        word_id = len(self.words)
        self.words.append(word)
        self.freqs.append(freq)
        self.keys.append(self.make_key(word, freq))
        self.index[word] = word_id
        return word_id, True

    def set_freq(self, word_id: int, freq: int) -> None:
        self.freqs[word_id] = freq
        self.keys[word_id] = self.make_key(self.words[word_id], freq)

    @classmethod
    def from_pairs(cls, pairs) -> "Vocabulary":
        vocab = cls()
        for word, freq in pairs:
            word = normalize_query(word)
            if word and freq >= 0:
                vocab.add(word, int(freq))
        return vocab

    @classmethod
    def from_tsv(cls, path: str | Path, limit: int | None = None) -> "Vocabulary":
        """Load a 'word<TAB>freq' file produced by scripts/prepare_data.py."""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(
                f"Vocabulary file not found: {path}. "
                "Run scripts/prepare_data.py first (see README)."
            )

        def rows():
            with path.open(encoding="utf-8") as f:
                for n, line in enumerate(f):
                    if limit is not None and n >= limit:
                        break
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) == 2 and parts[1].isdigit():
                        yield parts[0], int(parts[1])

        return cls.from_pairs(rows())
