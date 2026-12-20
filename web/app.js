/* ForensicQuery — in-browser edition (Challenge FOR06)
 * Runs the real rag_engine.py inside Pyodide (Python compiled to WebAssembly).
 * Case files are fetched as static assets and staged into the virtual FS.
 */
"use strict";

const PYODIDE_INDEX = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";

/* Presets & titles — mirrored from app.py CASE_META (presentation data only). */
const CASE_META = {
  fictional_case_01: {
    title: "Case 01 · Server Room Intrusion",
    tests: [
      { label: "Test 1 · Single-file fact",
        query: "How long was the unknown USB device connected to terminal VR-07?" },
      { label: "Test 2 · Cross-file synthesis",
        query: "Who entered Server Room SR-2 at 23:41, and what happened at terminal VR-07 during that window?" },
      { label: "Test 3 · Contradiction check",
        query: "Does Leo Mendes's claim that he left badge E-2041 in his drawer match the badge access logs for E-2041?" },
      { label: "Test 4 · Unanswerable → ABSTAIN",
        query: "What was the attacker's motive for the breach and the exact financial loss?" },
    ],
  },
  fictional_case_02: {
    title: "Case 02 · Invoice Discrepancy",
    tests: [
      { label: "Test A · Single-file fact",
        query: "What unit price and total amount does invoice INV-4471 request?" },
      { label: "Test B · Cross-file synthesis",
        query: "Does invoice INV-4471 comply with PO-8821 terms and the goods receipt?" },
      { label: "Test C · Unanswerable → ABSTAIN",
        query: "What is the CEO's home address and mobile phone number?" },
    ],
  },
};

const S = {
  py: null,
  case: "fictional_case_01",
  threshold: 0.28,
  uploads: [],
  ready: false,
  running: false,
  queries: 0,
  lastMs: null,
};

const $ = (id) => document.getElementById(id);

/* ---------------------------------------------------------------- helpers */
function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function escapeRegExp(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/* Query terms highlighted inside excerpt text (escape first, then mark). */
function highlight(text, query) {
  const safe = esc(text);
  const terms = [...new Set(
    query.toLowerCase().match(/[a-z0-9]{3,}/g) || []
  )].slice(0, 14);
  if (!terms.length) return safe;
  const re = new RegExp("(" + terms.map(escapeRegExp).join("|") + ")", "gi");
  return safe.replace(re, "<mark>$1</mark>");
}

/* -------------------------------------------------- excerpt presentation */
/* Parenthesis-aware split on " · " so metadata rows stay intact. */
function splitSegments(line) {
  const out = [];
  let cur = "", depth = 0;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === "(") depth++;
    else if (c === ")") depth = Math.max(0, depth - 1);
    else if (c === "·" && depth === 0 && line[i - 1] === " " && line[i + 1] === " ") {
      out.push(cur); cur = ""; i++; continue;
    }
    cur += c;
  }
  out.push(cur);
  return out.map((s) => s.trim()).filter(Boolean);
}

function isTitle(seg) {
  const letters = seg.match(/[a-zA-Z]/g) || [];
  return seg.length >= 8 && seg.length <= 120 && letters.length >= 8 &&
    letters.filter((c) => c === c.toUpperCase()).length / letters.length >= 0.72;
}

/* Render flattened evidence as scannable points: title, section heads,
 * bold `Label: value` rows, bullet lines. Presentation only. */
function emitSeg(seg, rows, query, depth) {
  if (!seg || depth > 3) return;
  // Numbered section head glued to its body (flattened newlines).
  let m = seg.match(/^(\d+\.\s+[A-Z][A-Z\s&/-]{2,})\s+([A-Za-z0-9].+)$/);
  if (m) {
    rows.push('<div class="ex-sec">' + highlight(m[1].trim(), query) + "</div>");
    emitSeg(m[2].trim(), rows, query, depth + 1);
    return;
  }
  // All-caps title glued to the first `Label: value` row.
  m = seg.match(/^(.{8,120}?)\s+([A-Za-z][A-Za-z0-9 /&'(-]{0,42}:\s+.+)$/);
  if (m && isTitle(m[1])) {
    rows.push('<div class="ex-title">' + highlight(m[1], query) + "</div>");
    emitSeg(m[2].trim(), rows, query, depth + 1);
    return;
  }
  if (/^\d+\.\s+[A-Z][A-Z\s&/-]{2,}$/.test(seg)) {
    rows.push('<div class="ex-sec">' + highlight(seg, query) + "</div>");
    return;
  }
  if (isTitle(seg)) {
    rows.push('<div class="ex-title">' + highlight(seg, query) + "</div>");
    return;
  }
  m = seg.match(/^([A-Za-z][A-Za-z0-9 /&'(-]{0,42}):\s+(.+)$/);
  if (m) {
    rows.push('<div class="ex-line"><b>' + highlight(m[1], query) +
      ":</b> " + highlight(m[2], query) + "</div>");
    return;
  }
  rows.push('<div class="ex-line">• ' + highlight(seg, query) + "</div>");
}

function formatExcerpt(text, query) {
  const rows = [];
  for (const raw of String(text).split(/\r?\n/)) {
    for (const seg of splitSegments(raw)) emitSeg(seg, rows, query, 0);
  }
  return rows.join("") || '<div class="ex-line">• ' + highlight(text, query) + "</div>";
}

/* Citations [ID-NN] -> styled chips (input already escaped). */
function citeChips(escaped) {
  return escaped.replace(
    /\[\s*([A-Za-z0-9][A-Za-z0-9_\-]*\s*-\s*\d{2,4})\s*\]/g,
    '<span class="cite">[$1]</span>'
  );
}

function bootStage(title, detail) {
  $("boot-title").textContent = title;
  if (detail !== undefined) $("boot-detail").textContent = detail;
}

function bootError(title, detail) {
  const b = $("boot");
  b.classList.add("err");
  b.querySelector(".spin").style.display = "none";
  $("boot-title").textContent = title;
  $("boot-detail").textContent = detail;
}

/* ------------------------------------------------- python-side bootstrap */
const PY_BOOTSTRAP = `
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("rag_engine", "/app/rag_engine.py")
E = importlib.util.module_from_spec(spec)
sys.modules["rag_engine"] = E
spec.loader.exec_module(E)

def web_query_json(payload_json):
    p = json.loads(payload_json)
    result = E.answer_with_evidence(
        p["q"],
        case_dir=E.DATA_ROOT / p["case"],
        threshold=float(p["threshold"]),
        extra_chunks=E.load_extra_files(p.get("uploads") or []),
    )
    return json.dumps(result)

def web_inventory_json(payload_json):
    p = json.loads(payload_json)
    chunks = E.load_case_dir(E.DATA_ROOT / p["case"])
    chunks += E.load_extra_files(p.get("uploads") or [])
    files = {}
    for c in chunks:
        f = files.setdefault(c.source_file,
              {"name": c.source_file, "type": c.doc_type, "count": 0})
        f["count"] += 1
    return json.dumps({
        "files": sorted(files.values(), key=lambda f: f["name"]),
        "docs": len(files),
        "chunks": len(chunks),
    })
`;

function pyCall(fn, payload) {
  const out = S.py.runPython(fn + "(" + JSON.stringify(JSON.stringify(payload)) + ")");
  return JSON.parse(out);
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  try {
    bootStage("Loading Python runtime…",
      "Downloading Pyodide (Python in WebAssembly) — first visit takes a moment.");
    S.py = await loadPyodide({ indexURL: PYODIDE_INDEX });

    bootStage("Fetching engine and case files…");
    S.py.FS.mkdirTree("/app");
    const engineSrc = await (await fetch("rag_engine.py")).text();
    S.py.FS.writeFile("/app/rag_engine.py", engineSrc);

    const manifest = (await (await fetch("MANIFEST.txt")).text())
      .split("\n").map((l) => l.trim()).filter(Boolean);
    await Promise.all(manifest.map(async (rel) => {
      const parts = rel.split("/");
      const dir = parts.slice(0, -1).join("/");
      if (dir) S.py.FS.mkdirTree("/app/" + dir);
      const buf = await (await fetch(rel)).arrayBuffer();
      S.py.FS.writeFile("/app/" + rel, new Uint8Array(buf));
    }));

    bootStage("Indexing evidence…");
    S.py.runPython(PY_BOOTSTRAP);

    // Populate case selector
    const sel = $("case");
    sel.innerHTML = "";
    for (const id of Object.keys(CASE_META)) {
      const opt = document.createElement("option");
      opt.value = id;
      opt.textContent = (CASE_META[id] || {}).title || id;
      sel.appendChild(opt);
    }
    sel.value = S.case;

    S.ready = true;
    $("boot").hidden = true;
    for (const el of ["case", "thr", "upload", "q", "ask-btn"]) $(el).disabled = false;

    renderPresets();
    refreshInventory();
  } catch (err) {
    console.error(err);
    bootError("Could not start the in-browser engine.",
      "The Python runtime or case files failed to load — check your connection and reload the page. (" +
      (err && err.message ? err.message : err) + ")");
  }
}

/* --------------------------------------------------------------- rendering */
function renderPresets() {
  const box = $("presets");
  box.innerHTML = "";
  const tests = (CASE_META[S.case] || {}).tests || [];
  for (const t of tests) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "preset";
    b.title = t.query;
    b.innerHTML = esc(t.label) + "<small>" +
      esc(t.query.length > 72 ? t.query.slice(0, 70) + "…" : t.query) + "</small>";
    b.addEventListener("click", () => {
      $("q").value = t.query;
      runQuery(t.query);
    });
    box.appendChild(b);
  }
}

async function refreshInventory() {
  try {
    const inv = pyCall("web_inventory_json", { case: S.case, uploads: S.uploads });
    $("st-files").textContent = inv.docs;
    $("st-chunks").textContent = inv.chunks;
  } catch (e) { console.error(e); }
}

function gateRow(name, g) {
  const st = g.status || "not_reached";
  const cls = st === "passed" ? "p" : st === "failed" ? "f" : "n";
  const word = st === "passed" ? "PASSED" : st === "failed" ? "FAILED" : "NOT REACHED";
  return '<div class="gate"><b>' + name + '</b><span class="g-s ' + cls + '">' +
    word + "</span><small>" + esc(g.detail || "") + "</small></div>";
}

function renderResult(r) {
  const grounded = r.status === "grounded";
  const answer = grounded
    ? '<div class="answer">' + citeChips(esc(r.answer || "")) + "</div>"
    : '<div class="answer" style="color:var(--warn)">ABSTAINED: INSUFFICIENT EVIDENCE</div>';
  const reason = r.reason
    ? '<div class="reason">' + esc(r.reason) + "</div>" : "";

  const conf = r.confidence || 0;
  const thr = (r.stats && r.stats.threshold) || S.threshold;
  const cov = r.coverage || 0;
  const confPct = Math.min(100, Math.round((conf / Math.max(thr, 0.01)) * 50));

  const excerpts = (r.excerpts || []).map((e) => {
    const top = '<div class="ex-top">' +
      '<span class="tag">' + esc(e.doc_type || "doc") + "</span>" +
      "<span>" + esc(e.source_file || "") + "</span>" +
      (e.timestamp ? "<span>" + esc(e.timestamp) + "</span>" : "") +
      (e.cited ? '<span class="cited-badge">CITED</span>' : "") +
      '<span class="score">' + Number(e.score).toFixed(3) + "</span></div>";
    return '<div class="ex">' + top +
      '<div class="ex-text">' + formatExcerpt(e.text || "", $("q").value) + "</div></div>";
  }).join("");

  const stats = r.stats || {};
  $("result-area").innerHTML =
    '<div class="result">' +
      '<div class="r-head">' +
        '<span class="status ' + (grounded ? "g" : "a") + '">' +
          (grounded ? "VERIFIED · GROUNDED" : "ABSTAINED") + "</span>" +
        '<span class="mode">' + esc(r.mode === "local" ? "Deterministic Local Mode" :
          (r.mode || "")) + "</span>" +
        '<span class="ms">' + (stats.elapsed_ms != null ? stats.elapsed_ms + " ms" : "") +
          " · " + (stats.docs || 0) + " docs · " + (stats.chunks || 0) + " chunks</span>" +
      "</div>" +
      '<div class="r-body">' + answer + reason + "</div>" +
      '<div class="gates">' +
        gateRow("Gate 1 · Evidence threshold", (r.gates && r.gates.gate1) || {}) +
        gateRow("Gate 2 · Grounding coverage", (r.gates && r.gates.gate2) || {}) +
      "</div>" +
      '<div class="meters">' +
        '<div class="meter"><div class="m-l"><span>Best evidence score</span><b>' +
          conf.toFixed(3) + " / " + Number(thr).toFixed(2) + "</b></div>" +
          '<div class="bar"><i style="width:' + confPct + '%"></i></div></div>' +
        '<div class="meter"><div class="m-l"><span>Statement coverage</span><b>' +
          (cov * 100).toFixed(0) + "%</b></div>" +
          '<div class="bar ok"><i style="width:' + Math.round(cov * 100) + '%"></i></div></div>' +
      "</div>" +
      '<div class="ex-head">Source excerpts</div>' + excerpts +
    "</div>";

  // Stats strip
  if (stats.docs != null) $("st-files").textContent = stats.docs;
  if (stats.chunks != null) $("st-chunks").textContent = stats.chunks;
  if (stats.elapsed_ms != null) {
    S.lastMs = stats.elapsed_ms;
    $("st-ms").textContent = stats.elapsed_ms + " ms";
  }
  S.queries += 1;
  $("st-saved").textContent = "≈" + (S.queries * 4.5).toFixed(1) + " min";
}

function renderRunning() {
  $("result-area").innerHTML =
    '<div class="empty"><b>Searching evidence…</b>Retrieving, gating, and grounding the answer.</div>';
}

/* ------------------------------------------------------------------ query */
async function runQuery(q) {
  if (!S.ready || S.running || !q.trim()) return;
  S.running = true;
  $("ask-btn").disabled = true;
  renderRunning();
  try {
    // Yield so the spinner/pending state paints before the sync WASM call.
    await new Promise((r) => setTimeout(r, 16));
    const json = pyCall("web_query_json", {
      q: q.trim(), case: S.case, threshold: S.threshold, uploads: S.uploads,
    });
    renderResult(json);
    refreshInventory();
  } catch (e) {
    console.error(e);
    $("result-area").innerHTML =
      '<div class="empty"><b>Query failed.</b>' + esc(e && e.message ? e.message : e) + "</div>";
  } finally {
    S.running = false;
    $("ask-btn").disabled = false;
  }
}

/* ------------------------------------------------------------------ wiring */
$("ask-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  runQuery($("q").value);
});

$("case").addEventListener("change", () => {
  S.case = $("case").value;
  $("result-area").innerHTML =
    '<div class="empty"><b>Ready when you are.</b>Case switched — run a demo test or ask a question.</div>';
  renderPresets();
  refreshInventory();
});

$("thr").addEventListener("input", () => {
  S.threshold = parseFloat($("thr").value);
  $("thr-val").textContent = S.threshold.toFixed(2);
});

$("upload").addEventListener("change", async () => {
  const files = [...$("upload").files];
  for (const f of files) {
    const buf = new Uint8Array(await f.arrayBuffer());
    S.py.FS.mkdirTree("/app/data/_uploads");
    S.py.FS.writeFile("/app/data/_uploads/" + f.name, buf);
    const p = "/app/data/_uploads/" + f.name;
    if (!S.uploads.includes(p)) S.uploads.push(p);
  }
  $("upload").value = "";
  refreshInventory();
  const hint = $("hint");
  hint.textContent = files.length
    ? files.length + " file(s) indexed instantly — ready to query."
    : "Runs entirely in your browser — indexed instantly, nothing is uploaded anywhere.";
});

boot();
