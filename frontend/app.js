// Autocomplete Engine demo UI. Plain JavaScript, no framework.
// Flow: typing -> /api/suggest (fast, for the dropdown)
//                 /api/compare (slower, runs all 3 methods for the metrics panel)

const $ = (id) => document.getElementById(id);
const nf = new Intl.NumberFormat("en-US");

const queryInput = $("query");
const suggestionList = $("suggestions");
const kSelect = $("k");

let activeIndex = -1;      // keyboard-highlighted suggestion
let currentSuggestions = [];
let requestSeq = 0;        // ignore responses that arrive out of order

// ---------- helpers ----------

async function api(path, options) {
  const res = await fetch(`/api${path}`, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(body.detail) ? body.detail[0].msg : body.detail;
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return body;
}

function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

function formatTime(us) {
  if (us == null) return "–";
  if (us < 1) return `${us.toFixed(2)} µs`;
  if (us < 1000) return `${us.toFixed(1)} µs`;
  return `${(us / 1000).toFixed(2)} ms`;
}

// Log scale so "10 words" and "500,000 words" are both visible.
function logWidth(value, max) {
  if (!max || value <= 0) return 0;
  return Math.max(2, (Math.log10(value + 1) / Math.log10(max + 1)) * 100);
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  Object.entries(attrs).forEach(([key, value]) => {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  });
  children.forEach((child) => node.append(child));
  return node;
}

// ---------- stats + datasets ----------

async function loadStats() {
  const s = await api("/stats");
  $("s-words").textContent = nf.format(s.vocab_size);
  $("s-nodes").textContent = nf.format(s.trie_nodes);
  $("s-lists").textContent = nf.format(s.nodes_with_stored_topk);
  $("s-build").textContent = `${s.build_seconds}s`;
  $("s-mem").textContent = s.trie_memory_mb != null ? `${nf.format(s.trie_memory_mb)} MB` : "n/a";
}

async function loadDatasets() {
  const { current, available } = await api("/datasets");
  const select = $("dataset-select");
  select.innerHTML = "";
  available.forEach((d) => {
    const option = el("option", { value: d.name }, `${d.name} (${d.size_mb} MB)`);
    if (current.endsWith(d.name)) option.selected = true;
    select.append(option);
  });
}

$("dataset-load").addEventListener("click", async () => {
  const button = $("dataset-load");
  button.disabled = true;
  button.textContent = "Building…";
  try {
    await api("/datasets/load", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("dataset-select").value }),
    });
    await loadStats();
    runCompare();
  } catch (err) {
    alert(`Could not load dataset: ${err.message}`);
  } finally {
    button.disabled = false;
    button.textContent = "Load";
  }
});

// ---------- suggestions dropdown ----------

function renderSuggestions(items, prefix) {
  currentSuggestions = items;
  activeIndex = -1;
  suggestionList.innerHTML = "";
  if (document.activeElement !== queryInput) return;
  if (!items.length) {
    if (prefix) suggestionList.append(el("li", { class: "empty" }, "No matches"));
    return;
  }
  const top = items[0].freq || 1;
  items.forEach((item, i) => {
    const word = el("span", {},
      el("mark", {}, item.word.slice(0, prefix.length)),
      item.word.slice(prefix.length));
    const bar = el("div", { class: "freq-bar" });
    bar.append(el("span", { style: `width:${Math.max(2, (item.freq / top) * 100)}%` }));
    const li = el("li", { role: "option" }, word, bar, el("span", { class: "freq" }, nf.format(item.freq)));
    li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(i); });
    suggestionList.append(li);
  });
}

function highlight(index) {
  const items = suggestionList.querySelectorAll("li:not(.empty)");
  items.forEach((li, i) => li.classList.toggle("active", i === index));
  activeIndex = index;
}

function choose(index) {
  const item = currentSuggestions[index];
  if (!item) return;
  queryInput.value = item.word;
  suggestionList.innerHTML = "";
  runCompare();
}

async function runSuggest() {
  const seq = ++requestSeq;
  const prefix = queryInput.value;
  try {
    const body = await api(`/suggest?q=${encodeURIComponent(prefix)}&k=${kSelect.value}`);
    if (seq === requestSeq) renderSuggestions(body.suggestions, body.prefix);
  } catch (err) {
    console.error(err);
  }
}

// ---------- comparison panel ----------

const METRICS = [
  ["words", "Words examined"],
  ["nodes", "Trie nodes"],
  ["comparisons", "Ranking comparisons"],
  ["time_us", "Time (median)"],
];

let compareSeq = 0;

async function runCompare() {
  const seq = ++compareSeq;
  try {
    const body = await api(`/compare?q=${encodeURIComponent(queryInput.value)}&k=${kSelect.value}`);
    if (seq === compareSeq) renderCompare(body);
  } catch (err) {
    console.error(err);
  }
}

function renderCompare(body) {
  const { tiers, summary } = body;
  $("h-reduction").textContent = `${summary.words_examined_reduction_pct.toFixed(3)}%`;
  $("h-speedup").textContent = summary.speedup_vs_linear ? `${nf.format(summary.speedup_vs_linear)}×` : "–";
  const match = $("h-match");
  match.textContent = body.results_match ? "✓ yes" : "✗ NO";
  match.classList.toggle("bad", !body.results_match);

  METRICS.forEach(([key]) => {
    const max = Math.max(...Object.values(tiers).map((t) => t[key]));
    document.querySelectorAll(".tier").forEach((card) => {
      const t = tiers[card.dataset.tier];
      card.dataset[key] = logWidth(t[key], max);
    });
  });

  document.querySelectorAll(".tier").forEach((card) => {
    const t = tiers[card.dataset.tier];
    const dl = card.querySelector("dl");
    dl.innerHTML = "";
    METRICS.forEach(([key, label]) => {
      const value = key === "time_us" ? formatTime(t[key]) : nf.format(t[key]);
      const bar = el("dd");
      bar.append(el("span", { style: `width:${card.dataset[key]}%` }));
      dl.append(el("div", { class: "metric" }, el("dt", {}, label, el("b", {}, value)), bar));
    });
  });
}

// ---------- input events ----------

const debouncedSuggest = debounce(runSuggest, 60);
const debouncedCompare = debounce(runCompare, 250);

queryInput.addEventListener("input", () => {
  debouncedSuggest();
  debouncedCompare();
});
queryInput.addEventListener("focus", runSuggest);
queryInput.addEventListener("blur", () => { suggestionList.innerHTML = ""; });
kSelect.addEventListener("change", () => { runSuggest(); runCompare(); });

queryInput.addEventListener("keydown", (e) => {
  const count = currentSuggestions.length;
  if (e.key === "ArrowDown" && count) {
    e.preventDefault();
    highlight((activeIndex + 1) % count);
  } else if (e.key === "ArrowUp" && count) {
    e.preventDefault();
    highlight((activeIndex - 1 + count) % count);
  } else if (e.key === "Enter") {
    if (activeIndex >= 0) choose(activeIndex);
    else runCompare();
  } else if (e.key === "Escape") {
    suggestionList.innerHTML = "";
  }
});

// ---------- benchmark ----------

const TIER_NAMES = { linear: "Linear scan", trie_collect: "Plain trie", topk_trie: "Top-K trie" };

$("bench-run").addEventListener("click", async () => {
  const button = $("bench-run");
  const n = $("bench-n").value;
  button.disabled = true;
  $("bench-status").textContent = `Running ${n} queries through all 3 methods…`;
  try {
    const b = await api(`/benchmark?n=${n}&k=${kSelect.value}`);
    renderBenchmark(b);
    $("bench-status").textContent =
      `${nf.format(b.queries)} random prefixes on ${nf.format(b.vocab_size)} words, k=${b.k}, seed=${b.seed}.`;
  } catch (err) {
    $("bench-status").textContent = `Benchmark failed: ${err.message}`;
  } finally {
    button.disabled = false;
  }
});

function renderBenchmark(b) {
  const head = el("tr", {}, ...["Method", "Avg", "p50", "p95", "Max", "Avg words", "Avg nodes", "Avg comparisons"]
    .map((h) => el("th", {}, h)));
  const rows = Object.entries(b.tiers).map(([name, t]) =>
    el("tr", { class: name === "topk_trie" ? "best" : "" },
      el("td", {}, TIER_NAMES[name]),
      el("td", {}, formatTime(t.avg_us)),
      el("td", {}, formatTime(t.p50_us)),
      el("td", {}, formatTime(t.p95_us)),
      el("td", {}, formatTime(t.max_us)),
      el("td", {}, nf.format(t.avg_words_examined)),
      el("td", {}, nf.format(t.avg_nodes)),
      el("td", {}, nf.format(t.avg_comparisons))));

  const mismatchClass = b.mismatches ? "bad" : "";
  const summary = el("div", { class: "bench-summary" },
    el("div", {}, el("b", {}, `${b.summary.words_examined_reduction_pct.toFixed(3)}%`), " word checks avoided"),
    el("div", {}, el("b", {}, `${nf.format(b.summary.avg_speedup_vs_linear)}×`), " faster on average"),
    el("div", {}, el("b", { class: mismatchClass }, `${b.mismatches}`), " result mismatches"));

  const out = $("bench-result");
  out.innerHTML = "";
  out.append(el("table", {}, head, ...rows), summary);
}

// ---------- live word updates ----------

$("word-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const status = $("word-status");
  try {
    const r = await api("/words", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ word: $("word-input").value, freq: Number($("freq-input").value) }),
    });
    status.textContent = `${r.action} "${r.word}" with frequency ${nf.format(r.freq)}`;
    queryInput.value = r.word.slice(0, 2);
    loadStats();
    runCompare();
    queryInput.focus();
    runSuggest();
  } catch (err) {
    status.textContent = `Error: ${err.message}`;
  }
});

// ---------- start ----------

loadStats().catch((err) => console.error(err));
loadDatasets().catch((err) => console.error(err));
runCompare();
