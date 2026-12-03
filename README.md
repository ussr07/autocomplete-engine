# Autocomplete Engine

**Live demo:** https://autocomplete-engine-lzjg.onrender.com (free tier, 100k words; the first load after idle takes ~1 minute)

Type a prefix and get the most popular words that start with it, ranked by frequency,
in microseconds. The project also **proves**, with counted operations, how much work it
avoids compared with checking every word.

## How it works

Every query runs through three methods so the savings can be measured side by side:

| Method | What it does | Cost per query |
|---|---|---|
| **Linear scan** (baseline) | Checks all N words with `startswith`, then ranks the matches | O(N·L) + ranking |
| **Plain trie** | Walks L nodes to the prefix, then visits the **whole subtree** and ranks it | O(L + subtree size) |
| **Top-K trie** (ours) | Walks L nodes to the prefix, then reads **K precomputed winners** | O(L + K) |

**Top-K precomputation.** After all words are inserted, one bottom-up (post-order) pass
gives every node the K most popular words in its subtree. A node's list is the best K
among its own word and its children's lists. Ranking work therefore happens once at build
time, not on every keystroke.

**Hybrid memory rule.** A node stores a list only if its subtree has **more than K
words**. A smaller subtree can be collected directly while touching at most K words, so
storing a list there would cost memory and save nothing. Only a small fraction of nodes
end up storing a list; `/api/stats` shows the exact count for the loaded dataset.

**Ranking rule.** Results are ordered by higher frequency first, then alphabetically.
Words are unique, so every method's output is fully deterministic and can be compared
exactly.

**Live updates.** Inserting a word or changing its popularity only recomputes the
top-K lists on that word's path. That costs O(L·K), not a rebuild.

## What the metrics mean (and what they don't)

Three counts are kept **separate and never added together**:

- **Words examined**: word records actually read or checked. This is the headline metric,
  because it is literally what the problem asks about.
- **Trie nodes**: navigation steps. A node step is *not* a word check, and we never claim
  it is.
- **Ranking comparisons**: popularity comparisons made while selecting the top K.

```
Work Reduction (%) = (W_baseline − W_optimized) / W_baseline × 100
W_baseline  = N              (linear search checks every word)
W_optimized = words examined by the top-K trie (≤ K)
```

Fairness rules:

- **Timings and counts come from separate passes.** Counting code slows a search down, so
  every time shown is from an uninstrumented run.
- **The baseline is not a strawman.** Its timed version uses a list comprehension, the
  fastest pure-Python form.
- **Correctness is checked on every comparison and benchmark.** All three methods must
  return identical lists. The tests also check them against an independent sorted-array
  + binary-search oracle.

An honest finding worth telling judges: on 1–2 letter prefixes the **plain trie can be
slower than linear search**, even though it examines fewer words. Walking a huge subtree
node by node in Python costs more than a fast linear loop. Fixing the *ranking* step, not
just the *finding* step, is why we precompute top-K.

## Run it (Windows PowerShell)

Fastest way: `powershell -ExecutionPolicy Bypass -File run_all.ps1` does every step below, then starts the server.

```powershell
cd D:\claude\autocomplete
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 1. Get the dataset (OpenSubtitles word frequencies)
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/en/en_full.txt" -OutFile data\raw\en_full.txt
# 2. Clean it and create the 10k / 100k / 500k / 1m / full files
python scripts\prepare_data.py --input data\raw\en_full.txt
# 3. Tests
python -m pytest -q
# 4. Server
uvicorn app.main:app
```

Open **http://127.0.0.1:8000** for the demo UI and **http://127.0.0.1:8000/docs** for the
interactive API docs.

- To pick a dataset size at startup: `$env:VOCAB_PATH="data\processed\vocab_1m.tsv"; uvicorn app.main:app`
- You can also switch sizes live from the dropdown in the UI.
- Scaling benchmark across all sizes: `python scripts\benchmark.py`. It writes
  `benchmarks/results/results.md` and `.csv`.

If the download URL returns 404, open github.com/hermitdave/FrequencyWords, go to
`content/2018/en/`, and copy the raw link of `en_full.txt`.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/suggest?q=pro&k=10` | Top-K trie only: the fast path a real UI calls |
| GET | `/api/compare?q=pro&k=10` | All 3 methods, counts, median times, `results_match` |
| GET | `/api/benchmark?n=200&k=10&seed=42` | Random real prefixes; avg / p50 / p95 / max |
| GET | `/api/stats` | Vocabulary size, trie nodes, stored lists, build time, memory |
| POST | `/api/words` `{"word": "...", "freq": 123}` | Insert or update a word live |
| GET | `/api/datasets` · POST `/api/datasets/load` | List / switch dataset sizes |
| GET | `/api/health` | Liveness |

Input rules:

- `q` is at most 50 characters. `k` must be 1–10. Invalid input returns **422**.
- A prefix with no matches returns an empty list with status 200.
- An empty prefix returns the global top-K.
- Input is lowercased, trimmed and Unicode-normalized (NFC), the same way the dataset was.

## Project layout

```
app/core/vocabulary.py   word ids, frequencies, ranking keys, loading
app/core/trie.py         hybrid top-K trie (build, search, live updates)
app/core/baseline.py     linear search + sorted-array oracle
app/core/metrics.py      op counter, top-k selection, timing, reduction formula
app/core/engine.py       ties it together: suggest / compare / benchmark / upsert
app/api/routes.py        FastAPI endpoints
app/main.py              app startup, serves the frontend
frontend/                plain HTML/CSS/JS demo (no build step, works offline)
scripts/prepare_data.py  raw list -> clean, deduplicated TSVs at several sizes
scripts/benchmark.py     scaling experiment, one fresh process per size
tests/                   engine + API tests
```

## Data cleaning

- Words are lowercased and Unicode-normalized (NFC).
- Only letters and inner apostrophes are kept (`don't`). Numbers and symbols are dropped.
- Duplicates created by normalization (`Apple` + `apple`) are merged by **summing** their
  counts. The script prints a cleaning report.

## Dataset & licenses

- Word frequencies: [hermitdave/FrequencyWords](https://github.com/hermitdave/FrequencyWords)
  (OpenSubtitles 2018). Content is licensed **CC BY-SA 4.0** and the code is MIT.
- Our code uses FastAPI (MIT), Uvicorn (BSD) and pytest (MIT).
