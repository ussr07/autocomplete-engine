"""HTTP endpoints. Thin layer: validate input, call the engine, return JSON."""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.core.engine import MAX_WORD_LEN, AutocompleteEngine

router = APIRouter()

MAX_PREFIX_LEN = 50
MAX_K = 10  # matches K_STORED; larger k would fall back to subtree collection


class WordUpdate(BaseModel):
    word: str = Field(min_length=1, max_length=MAX_WORD_LEN, examples=["claude"])
    freq: int = Field(ge=0, examples=[123456])


class DatasetLoad(BaseModel):
    name: str = Field(examples=["vocab_100k.tsv"])


def engine(request: Request) -> AutocompleteEngine:
    return request.app.state.engine


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/stats")
def stats(request: Request):
    return engine(request).stats()


@router.get("/suggest")
def suggest(
    request: Request,
    q: str = Query("", max_length=MAX_PREFIX_LEN, description="prefix typed by the user"),
    k: int = Query(10, ge=1, le=MAX_K),
):
    """Optimized top-K trie lookup only. This is the fast path a real UI calls."""
    return engine(request).suggest(q, k)


@router.get("/compare")
def compare(
    request: Request,
    q: str = Query("", max_length=MAX_PREFIX_LEN),
    k: int = Query(10, ge=1, le=MAX_K),
):
    """Runs linear scan, plain trie and top-K trie on the same prefix; verifies identical results."""
    return engine(request).compare(q, k)


@router.get("/benchmark")
def benchmark(
    request: Request,
    n: int = Query(200, ge=10, le=1000, description="number of random prefixes"),
    k: int = Query(10, ge=1, le=MAX_K),
    seed: int = Query(42),
):
    return engine(request).benchmark(n, k, seed)


@router.post("/words")
def upsert_word(request: Request, body: WordUpdate):
    """Insert a new word or change an existing word's popularity, live."""
    try:
        return engine(request).upsert(body.word, body.freq)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/datasets")
def list_datasets(request: Request):
    data_dir = request.app.state.data_dir
    files = sorted(data_dir.glob("vocab_*.tsv"), key=lambda p: p.stat().st_size)
    return {
        "current": engine(request).source,
        "available": [{"name": p.name, "size_mb": round(p.stat().st_size / 1e6, 2)} for p in files],
    }


@router.post("/datasets/load")
def load_dataset(request: Request, body: DatasetLoad):
    """Rebuild the engine on another dataset size (for live scaling demos)."""
    data_dir = request.app.state.data_dir
    path = (data_dir / body.name).resolve()
    if path.parent != data_dir.resolve() or not path.name.startswith("vocab_") or not path.exists():
        raise HTTPException(status_code=404, detail=f"Unknown dataset: {body.name}")
    k = engine(request).k
    new_engine = AutocompleteEngine.from_tsv(path, k=k)  # build first, then swap
    request.app.state.engine = new_engine
    return new_engine.stats()
