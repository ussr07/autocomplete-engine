"""API tests. Uses a small temporary vocabulary so they run in seconds."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

WORDS = {"apple": 50, "apply": 90, "app": 50, "ape": 10, "banana": 70, "band": 30, "café": 5}


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    path = tmp_path_factory.mktemp("data") / "vocab_test.tsv"
    path.write_text("".join(f"{w}\t{f}\n" for w, f in WORDS.items()), encoding="utf-8")
    monkeypatch_module.setenv("VOCAB_PATH", str(path))
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def words(resp):
    return [s["word"] for s in resp.json()["suggestions"]]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_suggest_ranked(client):
    r = client.get("/api/suggest", params={"q": "ap", "k": 10})
    assert r.status_code == 200
    assert words(r) == ["apply", "app", "apple", "ape"]


def test_case_and_whitespace_normalized(client):
    assert words(client.get("/api/suggest", params={"q": "  AP "})) == ["apply", "app", "apple", "ape"]
    assert words(client.get("/api/suggest", params={"q": "CAF"})) == ["café"]


def test_empty_prefix_and_no_match(client):
    assert words(client.get("/api/suggest", params={"q": "", "k": 2})) == ["apply", "banana"]
    assert words(client.get("/api/suggest", params={"q": "zzz"})) == []


def test_special_characters_do_not_crash(client):
    for q in ["%", "'", "a-b", "😀", "<script>"]:
        r = client.get("/api/suggest", params={"q": q})
        assert r.status_code == 200
        assert words(r) == []


def test_invalid_inputs_rejected(client):
    assert client.get("/api/suggest", params={"q": "a", "k": 0}).status_code == 422
    assert client.get("/api/suggest", params={"q": "a", "k": 11}).status_code == 422
    assert client.get("/api/suggest", params={"q": "a" * 51}).status_code == 422
    assert client.get("/api/suggest", params={"q": "a", "k": "ten"}).status_code == 422


def test_compare_reports_all_tiers(client):
    body = client.get("/api/compare", params={"q": "ban", "k": 5}).json()
    assert body["results_match"] is True
    assert set(body["tiers"]) == {"linear", "trie_collect", "topk_trie"}
    assert body["tiers"]["linear"]["words"] == body["vocab_size"]


def test_benchmark(client):
    body = client.get("/api/benchmark", params={"n": 20}).json()
    assert body["mismatches"] == 0


def test_word_insert_and_update(client):
    assert client.post("/api/words", json={"word": "Apex", "freq": 999}).json()["action"] == "inserted"
    assert words(client.get("/api/suggest", params={"q": "ap", "k": 1})) == ["apex"]
    assert client.post("/api/words", json={"word": "apex", "freq": 1}).json()["action"] == "updated"
    assert words(client.get("/api/suggest", params={"q": "ap", "k": 1})) == ["apply"]
    assert client.post("/api/words", json={"word": "x", "freq": -5}).status_code == 422
    assert client.post("/api/words", json={"word": "   ", "freq": 5}).status_code == 422


def test_concurrent_requests_consistent(client):
    def call(_):
        return words(client.get("/api/suggest", params={"q": "ban"}))

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(call, range(100)))
    assert all(r == ["banana", "band"] for r in results)


def test_frontend_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "<html" in r.text.lower()
