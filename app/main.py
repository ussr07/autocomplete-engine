"""
FastAPI application.

Run:  uvicorn app.main:app --reload
Then open http://127.0.0.1:8000 (demo UI) or http://127.0.0.1:8000/docs (API).
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.core.engine import AutocompleteEngine

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"
FRONTEND_DIR = ROOT / "frontend"
K_STORED = int(os.getenv("K_STORED", "10"))


def default_dataset() -> Path:
    """VOCAB_PATH env var wins; otherwise the largest standard scale up to 500k."""
    if os.getenv("VOCAB_PATH"):
        return Path(os.environ["VOCAB_PATH"])
    for name in ("vocab_500k.tsv", "vocab_full.tsv", "vocab_100k.tsv", "vocab_10k.tsv"):
        if (DATA_DIR / name).exists():
            return DATA_DIR / name
    return DATA_DIR / "vocab_500k.tsv"  # will raise a clear "run prepare_data" error


@asynccontextmanager
async def lifespan(app: FastAPI):
    path = default_dataset()
    print(f"Loading vocabulary from {path} ...")
    app.state.engine = AutocompleteEngine.from_tsv(path, k=K_STORED)
    app.state.data_dir = DATA_DIR
    stats = app.state.engine.stats()
    print(f"Ready: {stats['vocab_size']:,} words, {stats['trie_nodes']:,} trie nodes, "
          f"built in {stats['build_seconds']}s")
    yield


app = FastAPI(
    title="Autocomplete Engine",
    description="Top-K trie autocomplete with a measured comparison against linear search.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(router, prefix="/api")

# Mounted last so /api and /docs take priority over static files.
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
