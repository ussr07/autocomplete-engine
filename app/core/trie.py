"""
Hybrid Top-K Trie.

A trie stores words letter by letter, so every word starting with "pro" lives
under one node: root -> p -> r -> o. Reaching that node takes len(prefix) steps
no matter how big the vocabulary is.

Finding the node solves *finding* matches, not *ranking* them. The "pro" node
might have thousands of words below it. So during the build we precompute, at
each node, the K most popular words in its subtree. A query then reads at most
K stored ids instead of visiting the whole subtree.

Hybrid rule (saves memory): a node only stores its top-K list when its subtree
holds MORE than K words. If it holds K or fewer, collecting them directly
touches at most K words anyway, so storing a list there would buy nothing.
"""

from app.core.metrics import OpCounter, select_top_k
from app.core.vocabulary import Vocabulary


class TrieNode:
    # __slots__ removes the per-object __dict__, cutting memory per node a lot.
    __slots__ = ("children", "word_id", "count", "topk")

    def __init__(self) -> None:
        self.children: dict[str, "TrieNode"] | None = None  # None for leaves
        self.word_id: int = -1   # id of the word ending here, or -1
        self.count: int = 0      # number of words in this subtree
        self.topk: tuple[int, ...] | None = None  # best ids, best first


class TopKTrie:
    def __init__(self, vocab: Vocabulary, k: int = 10) -> None:
        self.vocab = vocab
        self.k = k
        self.root = TrieNode()
        self.node_count = 1
        for word_id, word in enumerate(vocab.words):
            self._insert_path(word, word_id)
        self._build_topk(self.root)
        self.stored_lists = self.stored_list_count()

    # ---------- construction ----------

    def _insert_path(self, word: str, word_id: int) -> list[TrieNode]:
        """Create the nodes for a NEW word; return the root-to-word path."""
        node = self.root
        node.count += 1
        path = [node]
        for ch in word:
            if node.children is None:
                node.children = {}
            nxt = node.children.get(ch)
            if nxt is None:
                nxt = TrieNode()
                node.children[ch] = nxt
                self.node_count += 1
            node = nxt
            node.count += 1
            path.append(node)
        node.word_id = word_id
        return path

    def _build_topk(self, node: TrieNode) -> list[int]:
        """
        Post-order pass: a node's top-K is the best K among its own word and its
        children's top-K lists. Returns the node's best list (<= K ids) so the
        parent can merge it.
        """
        candidates = [node.word_id] if node.word_id >= 0 else []
        if node.children:
            for child in node.children.values():
                candidates.extend(self._build_topk(child))
        best = sorted(candidates, key=self.vocab.keys.__getitem__)[: self.k]
        node.topk = tuple(best) if node.count > self.k else None
        return best

    # ---------- updates (dynamic insertion / popularity changes) ----------

    def _best_of(self, node: TrieNode) -> list[int]:
        if node.topk is not None:
            return list(node.topk)
        ids = self._collect(node)
        return sorted(ids, key=self.vocab.keys.__getitem__)[: self.k]

    def _refresh_path(self, path: list[TrieNode]) -> None:
        """Recompute top-K lists along one path, deepest node first."""
        keys = self.vocab.keys.__getitem__
        for node in reversed(path):
            candidates = [node.word_id] if node.word_id >= 0 else []
            if node.children:
                for child in node.children.values():
                    candidates.extend(self._best_of(child))
            best = sorted(candidates, key=keys)[: self.k]
            had_list = node.topk is not None
            node.topk = tuple(best) if node.count > self.k else None
            self.stored_lists += (node.topk is not None) - had_list

    def path_to(self, word: str) -> list[TrieNode] | None:
        node, path = self.root, [self.root]
        for ch in word:
            if node.children is None or ch not in node.children:
                return None
            node = node.children[ch]
            path.append(node)
        return path

    def add_word(self, word: str, word_id: int) -> None:
        """Insert a new word (already added to the vocabulary)."""
        self._refresh_path(self._insert_path(word, word_id))

    def update_word(self, word: str) -> None:
        """Popularity of an existing word changed: fix the lists on its path."""
        path = self.path_to(word)
        if path is not None:
            self._refresh_path(path)

    # ---------- search ----------

    def find_node(self, prefix: str, counter: OpCounter | None = None) -> TrieNode | None:
        """Walk one node per character. Cost: len(prefix) steps."""
        node = self.root
        for ch in prefix:
            if counter is not None:
                counter.nodes += 1
            if node.children is None:
                return None
            node = node.children.get(ch)
            if node is None:
                return None
        return node

    def _collect(self, node: TrieNode, counter: OpCounter | None = None) -> list[int]:
        """Every word id in a subtree (iterative DFS, no recursion limit issues)."""
        ids: list[int] = []
        stack = [node]
        while stack:
            current = stack.pop()
            if counter is not None:
                counter.nodes += 1
            if current.word_id >= 0:
                ids.append(current.word_id)
                if counter is not None:
                    counter.words += 1
            if current.children:
                stack.extend(current.children.values())
        return ids

    def search_topk(self, prefix: str, k: int, counter: OpCounter | None = None) -> list[int]:
        """Optimized tier: walk to the prefix node, read the precomputed list."""
        node = self.find_node(prefix, counter)
        if node is None:
            return []
        if node.topk is not None and k <= self.k:
            ids = list(node.topk[:k])
            if counter is not None:
                counter.words += len(ids)  # already ranked: zero comparisons
            return ids
        # Small subtree (<= K words): collecting it is already cheap.
        return select_top_k(self._collect(node, counter), k, self.vocab.keys, counter)

    def search_collect(self, prefix: str, k: int, counter: OpCounter | None = None) -> list[int]:
        """Middle tier (plain trie): walk to node, gather whole subtree, rank it."""
        node = self.find_node(prefix, counter)
        if node is None:
            return []
        return select_top_k(self._collect(node, counter), k, self.vocab.keys, counter)

    def stored_list_count(self) -> int:
        """How many nodes actually store a top-K list (hybrid rule)."""
        total, stack = 0, [self.root]
        while stack:
            node = stack.pop()
            if node.topk is not None:
                total += 1
            if node.children:
                stack.extend(node.children.values())
        return total
