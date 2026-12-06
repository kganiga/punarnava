"use strict";
/* Punarnava UI: vanilla JS, talks to the local backend through api(). */

const TOKEN = new URLSearchParams(location.search).get("t") || "";
async function api(method, ...args) {
  const r = await fetch("/api/" + method, { method: "POST", headers: { "Content-Type": "application/json", "X-Token": TOKEN }, body: JSON.stringify(args) });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data.result;
}
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = n => n == null ? "–" : n >= 10000 ? (n / 1000).toFixed(1) + "k" : String(n);
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2600); }

function countUp(el, to, ms = 900) {
  const from = +(el.dataset.v || 0); el.dataset.v = to;
  if (from === to) { el.textContent = fmt(to); return; }
  const t0 = performance.now();
  const step = t => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = fmt(Math.round(from + (to - from) * e)); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
function animateCounters(root = document) { $$("[data-count]", root).forEach(el => countUp(el, +el.dataset.count)); }
function confetti() {
  const colors = ["#9b2c1f", "#2f6b3a", "#c0482f", "#8a5a00", "#2d5a8a"];
  for (let i = 0; i < 70; i++) {
    const c = document.createElement("i"); c.className = "confetti";
    c.style.left = Math.random() * 100 + "vw"; c.style.background = colors[i % colors.length];
    c.style.animationDuration = 1.6 + Math.random() * 1.8 + "s"; c.style.animationDelay = Math.random() * .4 + "s";
    document.body.appendChild(c); setTimeout(() => c.remove(), 4200);
  }
}

const REASONS = {
  junk_char: ["Stray symbols / debris", "#9b2c1f"], bad_start: ["Starts with vowel sign", "#b5432c"],
  mixed_script: ["Latin or digits mixed in", "#c76a3a"], near_frequent: ["1 letter from a common word", "#8a5a00"],
  known_error: ["Fixed before", "#6b4a8a"], weak_spelling: ["Possible misspelling", "#2d5a8a"],
  unknown_rare: ["Not in dictionary", "#9a8f7d"],
};
const STATUS = { known: "In dictionary", inflected: "Known word + ending", book: "Frequent in this book", unknown: "Not found" };

let state = { books: [], current: null, book: null, stats: null, tab: "overview", view: "book", job: null,
  live: { page: 0, reading: 0, shown: 0 }, cmpPage: 1, cmp: null, pollTimer: null };

/* ================= sidebar ================= */
async function loadBooks() {
  state.books = await api("list_books");
  $("#books").innerHTML = state.books.map(b => {
    const pct = progressPct(b);
    return `<div class="book-item ${b.id === state.current && state.view === "book" ? "active" : ""}" data-id="${b.id}">
      <div class="t">${esc(b.title)}</div>
      <div class="s">${b.busy ? '<span class="busy-dot"></span>' : ""}${b.pages} pages · ${stageLabel(b)}</div>
      <div class="mini-bar"><i style="width:${pct}%"></i></div></div>`;
  }).join("") || `<p class="muted small" style="padding:0 12px">No books yet. Add a scanned PDF to begin.</p>`;
  $$(".book-item").forEach(el => el.onclick = () => openBook(el.dataset.id));
}
function progressPct(b) {
  let p = b.pages ? 40 * Math.min(1, b.ocr_done / b.pages) : 0;
  if (b.cleaned) p += 10; if (b.flagged) p += 10;
  if (b.flagged && b.flags_total) p += 25 * (1 - b.flags_open / b.flags_total); else if (b.flagged) p += 25;
  if (b.approved) p += 5; if (b.epub || b.pdf) p += 10;
  return Math.round(p);
}
function stageLabel(b) {
  if (b.busy) return "working…";
  if (b.pdf || b.epub) return "published";
  if (b.flagged) return b.flags_open ? `${b.flags_open} to review` : "reviewed";
  if (b.cleaned) return "cleaned";
  if (b.ocr_done) return `read ${b.ocr_done}/${b.pages}`;
  return "new";
}

$("#addBtn").onclick = () => addBookDialog();
$("#dictBtn").onclick = () => openDictionary();
function addBookDialog() {
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Add a scanned book</h3>
    <label>PDF file</label>
    <div class="pathrow"><input id="mPath" placeholder="/path/to/book.pdf"><button id="mPick">Browse…</button></div>
    <label>Title</label><input id="mTitle" class="te-in" placeholder="పుస్తకం పేరు">
    <label>Author</label><input id="mAuthor" class="te-in" placeholder="రచయిత">
    <div class="actions"><button id="mCancel">Cancel</button><button class="primary" id="mOk">Add book</button></div></div>`;
  document.body.appendChild(bg);
  $("#mCancel", bg).onclick = () => bg.remove();
  $("#mPick", bg).onclick = async () => { const p = await api("pick_pdf"); if (p) $("#mPath", bg).value = p; else toast("Type or paste the PDF path"); };
  $("#mOk", bg).onclick = async () => {
    try { const b = await api("add_book", $("#mPath", bg).value, $("#mTitle", bg).value, $("#mAuthor", bg).value);
      bg.remove(); await loadBooks(); openBook(b.id); toast("Book added"); } catch (e) { toast(e.message); }
  };
  $("#mPath", bg).focus();
}

/* ================= book ================= */
async function openBook(id, tab) {
  state.view = "book";
  if (state.current !== id) { state.live = { page: 0, reading: 0, shown: 0 }; state.cmpPage = 1; if (!tab) state.tab = "overview"; }
  state.current = id;
  if (tab) state.tab = tab;
  [state.book, state.stats] = await Promise.all([api("book", id), api("stats", id)]);
  if (state.job?.running && state.job.book === id && state.job.kind === "ocr" && !tab) state.tab = "live";
  await loadBooks();
  renderBook(true);
}

function renderBook(enter) {
  const b = state.book;
  if (!b) { $("#main").innerHTML = `<div class="empty view-enter"><div class="big">పునర్నవ</div><p>Add a scanned PDF to begin.</p></div>`; return; }
  const tabs = [["overview", "Overview"], ["live", "Live OCR"], ["compare", "Read & compare"]];
  $("#main").innerHTML = `<div class="${enter ? "view-enter" : ""}">
    <div class="head"><div class="grow"><h2>${esc(b.title)}</h2><div class="by">${esc(b.author)}</div></div>
      <div class="row"><button class="ghost" id="editBtn">✎ Details</button><button class="ghost" data-open="">📂 Folder</button>
      <button class="primary" id="reviewTop" ${!b.flagged ? "disabled" : ""}>Review${b.flags_open ? ` · ${b.flags_open}` : ""}</button></div></div>
    <div class="tabs">${tabs.map(([k, l]) => `<button class="tab ${state.tab === k ? "on" : ""}" data-tab="${k}">${l}${k === "live" && isRunning("ocr") ? ' <span class="busy-dot"></span>' : ""}</button>`).join("")}</div>
    <div id="tabBody"></div></div>`;
  $$("[data-tab]").forEach(el => el.onclick = () => { state.tab = el.dataset.tab; renderBook(); });
  $$("[data-open]").forEach(el => el.onclick = () => api("open_path", b.id, el.dataset.open).catch(e => toast(e.message)));
  $("#editBtn").onclick = editDialog;
  $("#reviewTop").onclick = () => openReview();
  ({ overview: renderOverview, live: renderLive, compare: renderCompare })[state.tab]();
}
const isRunning = kind => state.job?.running && state.job.book === state.current && (!kind || state.job.kind === kind);

/* ---------- overview ---------- */
function steps(b) {
  // each button: [label, action, enabled]; the next step's first enabled button is highlighted
  const run = k => isRunning(k);
  const st = (done, kind) => run(kind) ? "active" : done ? "done" : "todo";
  const reviewed = b.flags_total - b.flags_open;
  const allRead = b.ocr_done >= b.pages && b.pages > 0;
  return [
    { k: "ocr", t: "Read scans", s: st(allRead, "ocr"), d: b.ocr_done ? `${b.ocr_done}/${b.pages} pages` : `${b.pages} pages`,
      btn: allRead ? [] : [[b.ocr_done ? "Continue" : "Start", "ocr", true], ["Test 5", "ocr-test", !b.ocr_done]] },
    { k: "autofix", t: "Auto-clean", s: st(b.cleaned, "autofix"), d: b.cleaned ? `${b.autofix_log.length} fixes logged` : "stamps, headers, lines",
      btn: [[b.cleaned ? "Redo" : "Clean", "autofix", b.ocr_done > 0]] },
    { k: "flag", t: "Find errors", s: st(b.flagged, "flag"), d: b.flagged ? `${b.flags_total} flagged` : "dictionary check",
      btn: [[b.flagged ? "Recheck" : "Check", "flag", b.cleaned]] },
    { k: "review", t: "Review", s: st(b.flagged && !b.flags_open, "-"), d: b.flagged ? `${reviewed}/${b.flags_total} done` : "side by side",
      btn: b.flagged && b.flags_open ? [["Open", "review", true]] : [] },
    { k: "finish", t: "Finish & learn", s: st(b.approved, "finish"), d: b.approved ? "lexicon updated" : "teach the lexicon",
      btn: [["Finish", "finish", b.flagged]] },
    { k: "publish", t: "Publish", s: st(b.epub || b.pdf, "publish"), d: b.pdf || b.epub ? "EPUB + PDF ready" : "EPUB · A5 PDF",
      btn: [[b.pdf || b.epub ? "Remake" : "Make", "publish", b.cleaned], ...(b.pdf ? [["PDF", "open:book.pdf", true]] : []), ...(b.epub ? [["EPUB", "open:book.epub", true]] : [])] },
  ];
}
function nextStep(b) {
  if (isRunning()) return ["⏳", `Working: ${state.job.kind}`, state.job.message || "…"];
  if (!b.ocr_done) return ["1", "Start by reading the scans", "Try “Test 5” first to measure speed on your laptop, then run the whole book overnight."];
  if (b.ocr_done < b.pages) return ["1", `Continue OCR (${b.pages - b.ocr_done} pages left)`, "Runs can stop and resume anytime."];
  if (!b.cleaned) return ["2", "Auto-clean the text", "Removes page numbers, running headers and stamps; joins broken lines."];
  if (!b.flagged) return ["3", "Check against the dictionary", "Finds likely OCR errors. It never changes text on its own."];
  if (b.flags_open) return ["4", `Review ${b.flags_open} words`, b.high_open ? `${b.high_open} high-priority first: these are almost certainly errors.` : "Only low-priority words left."];
  if (!b.approved) return ["5", "Finish the book", "Teaches your lexicon every word you've checked."];
  if (!(b.epub || b.pdf)) return ["6", "Publish", "Make the EPUB and print-ready PDF."];
  return ["✓", "This book is done", "Open the PDF or EPUB, or add the next book."];
}

function renderOverview() {
  const b = state.book, s = state.stats || {};
  const ss = steps(b);
  const nextIdx = ss.findIndex(x => x.s !== "done");
  ss.forEach((x, i) => { if (x.s === "todo") x.s = i === nextIdx ? "ready" : "locked"; });
  const lastDone = ss.reduce((a, x, i) => x.s === "done" ? i : a, -1);
  const act = ss.findIndex(x => x.s === "active");
  const fill = Math.max(0, (Math.max(lastDone, act) + (act >= 0 ? 0.5 : 0)) / 5 * 100);
  const [ic, title, sub] = nextStep(b);
  $("#tabBody").innerHTML = `
    <div class="stats">
      ${[["Pages", b.pages], ["Aksharas", s.aksharas], ["Words", s.words], ["Unique words", s.unique],
         ["To review", b.flags_open, "accent"], ["Lexicon", s.dictionary?.words]].map(([l, v, c]) =>
        `<div class="stat ${c || ""}"><div class="v" data-count="${v || 0}">0</div><div class="l">${l}</div></div>`).join("")}
    </div>
    <div class="pipe">
      <div class="nodes"><div class="track"><i id="trackFill"></i></div>
        ${ss.map((x, i) => `<div class="node ${x.s}">
          <div class="dot">${x.s === "done" ? "✓" : x.s === "active" ? '<div class="spin"></div>' : i + 1}</div>
          <h4>${x.t}</h4><div class="ns">${x.d}</div>
          <div class="nb">${x.btn.map(([l, k, ok], j) => `<button ${x.s === "ready" && j === 0 && ok ? 'class="primary"' : ""} data-act="${k}" ${!ok || (isRunning() && !k.startsWith("open")) ? "disabled" : ""}>${l}</button>`).join("")}</div>
        </div>`).join("")}
      </div>
      <div class="next"><div class="ic">${ic}</div><div class="grow"><b>${esc(title)}</b><span class="small muted">${esc(sub)}</span></div></div>
      <div id="jobbar" class="jobbar"></div>
    </div>
    <div class="grid2">
      <div class="panel"><h3>What the checker found <span class="pill">${s.flag_rate ? (s.flag_rate * 100).toFixed(1) + "% of words" : "not run yet"}</span></h3>
        <div class="bars" id="bars">${renderBars(s.by_reason || {})}</div></div>
      <div class="panel"><h3>Review progress</h3>${renderDonut(b)}</div>
    </div>
    <div class="grid2">
      <div class="panel"><h3>OCR speed <span class="pill">${s.avg_seconds ? s.avg_seconds + " s/page" : "–"}</span>
        ${s.avg_seconds ? `<span class="small muted">≈ ${(s.avg_seconds * 250 / 3600).toFixed(1)} h for 250 pages</span>` : ""}</h3>
        ${sparkline((b.timing || []).map(t => t.seconds), 520, 90)}</div>
      <div class="panel"><h3>Dictionary</h3>${dictSources(s.dictionary)}</div>
    </div>
    ${b.autofix_log.length ? `<details><summary>Auto-clean log: ${b.autofix_log.length} changes, nothing removed silently</summary><table>${b.autofix_log.map(e =>
      `<tr><td>p.${e.page}</td><td>${e.action.replaceAll("_", " ")}</td><td class="te">${esc(e.text)}</td></tr>`).join("")}</table></details>` : ""}`;
  requestAnimationFrame(() => {
    $("#trackFill").style.width = fill + "%";
    $$("#bars i").forEach(i => i.style.width = i.dataset.w);
    const dc = $("#donutArc"); if (dc) dc.style.strokeDashoffset = dc.dataset.off;
    animateCounters($("#tabBody"));
  });
  $$("[data-act]").forEach(el => el.onclick = () => act2(el.dataset.act));
  renderJobBar();
}
function renderBars(by) {
  const entries = Object.entries(by).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return `<p class="small muted">Run “Find errors” to see what kinds of mistakes the OCR made.</p>`;
  const max = Math.max(...entries.map(e => e[1]));
  return entries.map(([k, v]) => `<div class="b"><span>${(REASONS[k] || [k])[0]}</span>
    <div class="track2"><i data-w="${Math.max(3, 100 * v / max)}%" style="background:${(REASONS[k] || [0, "#9a8f7d"])[1]}"></i></div><b>${v}</b></div>`).join("");
}
function renderDonut(b) {
  const total = b.flags_total || 0, done = total - b.flags_open, R = 46, C = 2 * Math.PI * R;
  const pct = total ? done / total : 0;
  return `<div class="donut-wrap"><svg class="donut" width="120" height="120" viewBox="0 0 120 120">
    <circle cx="60" cy="60" r="${R}" fill="none" stroke="var(--paper-2)" stroke-width="13"/>
    <circle id="donutArc" cx="60" cy="60" r="${R}" fill="none" stroke="var(--ok)" stroke-width="13" stroke-linecap="round"
      stroke-dasharray="${C}" stroke-dashoffset="${C}" data-off="${C * (1 - pct)}" transform="rotate(-90 60 60)"/>
    <text x="60" y="58" text-anchor="middle" font-size="22" font-weight="650" fill="var(--ink)">${Math.round(pct * 100)}%</text>
    <text x="60" y="76" text-anchor="middle" font-size="10.5" fill="var(--ink-2)">reviewed</text></svg>
    <div class="legend"><span style="--c:var(--ok)">${done} decided</span>
    <span style="--c:var(--accent)">${b.high_open} high-priority open</span>
    <span style="--c:var(--paper-3)">${b.flags_open - b.high_open} low-priority open</span></div></div>`;
}
function sparkline(vals, w, h) {
  if (vals.length < 2) return `<p class="small muted">Speed per page appears here once OCR runs.</p>`;
  const max = Math.max(...vals) * 1.1, step = w / (vals.length - 1);
  const pts = vals.map((v, i) => [i * step, h - (v / max) * (h - 6) - 3]);
  const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  return `<svg class="spark" width="100%" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" height="${h}">
    <defs><linearGradient id="sg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#9b2c1f" stop-opacity=".25"/><stop offset="1" stop-color="#9b2c1f" stop-opacity="0"/></linearGradient></defs>
    <path class="area" d="${d} L ${w} ${h} L 0 ${h} Z"/><path class="line draw" d="${d}"/></svg>`;
}
function dictSources(d) {
  if (!d) return "";
  const entries = Object.entries(d.sources || {});
  const max = Math.max(1, ...entries.map(e => e[1]));
  return `<div class="bars">${entries.map(([k, v]) => `<div class="b"><span>${esc(k)}</span><div class="track2"><i data-w="${Math.max(2, 100 * v / max)}%" style="background:var(--blue);width:${Math.max(2, 100 * v / max)}%"></i></div><b>${fmt(v)}</b></div>`).join("")}</div>
    <p class="tiny muted">${d.meanings ? `${fmt(d.meanings)} meanings loaded` : "No meanings dictionary yet: add word⇥meaning files in the Dictionary view."} · ${d.corrections} learned corrections</p>`;
}

/* ---------- jobs ---------- */
async function act2(k) {
  if (k.startsWith("open:")) return api("open_path", state.book.id, k.slice(5)).catch(e => toast(e.message));
  if (k === "review") return openReview();
  const opts = {}; let kind = k;
  if (k === "ocr-test") { kind = "ocr"; opts.pages = "1-5"; }
  if (k === "autofix" && state.book.cleaned) { if (!confirm("Re-cleaning restarts from the raw OCR and discards review fixes. Continue?")) return; opts.overwrite = true; }
  if (k === "flag" && state.book.flagged && state.book.flags_total - state.book.flags_open > 0 && !confirm("Re-checking resets review progress (text fixes stay). Continue?")) return;
  try {
    await api("start_job", state.book.id, kind, opts);
    if (kind === "ocr") { state.tab = "live"; }
    state.job = await api("job_status"); renderBook(); poll();
  } catch (e) { toast(e.message); }
}
async function poll() {
  clearTimeout(state.pollTimer);
  state.job = await api("job_status");
  if (state.view === "book" && state.book) {
    if (state.tab === "live") await refreshLive();
    else if (state.tab === "overview") renderJobBar();
  }
  if (state.job.running) state.pollTimer = setTimeout(poll, state.tab === "live" ? 1200 : 900);
  else if (state.current) {
    const kind = state.job.kind;
    [state.book, state.stats] = await Promise.all([api("book", state.current), api("stats", state.current)]);
    loadBooks();
    if (state.view === "book") renderBook();
    if (!state.job.error && kind) toast(`${kind === "ocr" ? "OCR" : kind[0].toUpperCase() + kind.slice(1)} finished`);
    if (kind === "publish" && !state.job.error) confetti();
  }
}
function renderJobBar() {
  const el = $("#jobbar"), j = state.job;
  if (!el) return;
  if (!j || j.book !== state.current || (!j.running && !j.error)) { el.innerHTML = ""; return; }
  const pct = j.total ? Math.round(100 * j.done / j.total) : null;
  el.innerHTML = `<div class="row small"><b>${j.running ? "Working" : "Failed"}: ${esc(j.kind)}</b><span class="muted grow">${esc(j.message)}</span>
    ${j.running ? `<button class="ghost" id="stopBtn">Stop</button>` : ""}</div>
    ${j.running ? (pct == null || pct === 0 ? `<div class="indet"><i></i></div>` : `<div class="mini-bar" style="height:5px"><i style="width:${pct}%"></i></div>`) : ""}
    ${j.error ? `<div class="err">${esc(j.error)}</div><pre class="ticker">${esc(j.log.join("\n"))}</pre>` : ""}`;
  const sb = $("#stopBtn"); if (sb) sb.onclick = () => api("stop_job").then(() => toast("Stopping after this page…"));
}

/* ---------- live OCR ---------- */
function renderLive() {
  $("#tabBody").innerHTML = `
    <div class="panel" style="margin-top:16px"><div class="live-top">
      <div class="ring"><svg width="132" height="132"><circle cx="66" cy="66" r="56" fill="none" stroke="var(--paper-2)" stroke-width="11"/>
        <circle id="ringArc" cx="66" cy="66" r="56" fill="none" stroke="var(--accent)" stroke-width="11" stroke-linecap="round" stroke-dasharray="351.9" stroke-dashoffset="351.9"/></svg>
        <div class="c"><div><b id="ringPct">0%</b><br><span id="ringSub">pages read</span></div></div></div>
      <div><div class="live-stats">
        <div class="stat"><div class="v" id="lsPages">0</div><div class="l">pages done</div></div>
        <div class="stat"><div class="v" id="lsSpeed">–</div><div class="l">seconds / page</div></div>
        <div class="stat"><div class="v" id="lsEta">–</div><div class="l">time left</div></div>
        <div class="stat accent"><div class="v" id="lsAks">0</div><div class="l">aksharas read</div></div></div>
        <div class="row" style="margin-top:12px">${liveButtons()}</div></div></div>
      <div class="small muted" style="margin-top:14px">Pages: green is fast, amber is slow. Click a page to open it.</div>
      <div class="pages-grid" id="pgrid"></div>
      <div id="spark" style="margin-top:10px"></div>
    </div>
    <div class="live-grid">
      <div class="panel"><h3>Current scan <span class="pill" id="scanTag">–</span></h3><div class="scanbox" id="scanbox"><div class="skeleton" style="width:100%;height:380px"></div></div></div>
      <div class="panel"><h3>Text appearing <span class="pill blue" id="txtTag">–</span></h3><div class="emerge" id="emerge"><span class="muted small">Start OCR to watch the text appear here, page by page.</span></div></div>
    </div>
    <div class="panel" style="margin-top:14px"><h3>Log</h3><pre class="ticker" id="ticker"></pre></div>`;
  $$("[data-act]").forEach(el => el.onclick = () => act2(el.dataset.act));
  const sb = $("#stopLive"); if (sb) sb.onclick = () => api("stop_job").then(() => toast("Stopping after this page…"));
  state.live = { page: 0, reading: 0, shown: 0 }; refreshLive();
}
function liveButtons() {
  const b = state.book;
  if (isRunning("ocr")) return `<span class="pill high"><span class="busy-dot"></span> reading…</span><button id="stopLive">Stop after this page</button>`;
  if (b.ocr_done >= b.pages && b.pages) return `<span class="pill ok">✓ All ${b.pages} pages read</span><button data-act="autofix" class="primary" ${b.cleaned ? "disabled" : ""}>Next: auto-clean</button>`;
  return `<button class="primary" data-act="ocr">${b.ocr_done ? "Continue OCR" : "Start OCR"}</button><button data-act="ocr-test">Test 5 pages</button>`;
}
async function refreshLive() {
  if (!$("#pgrid")) return;
  const L = await api("live", state.current, state.live.page, state.live.reading);
  const running = L.job.running && L.job.book === state.current && L.job.kind === "ocr";
  const pct = L.pages ? Math.round(100 * L.done.length / L.pages) : 0;
  $("#ringArc").style.strokeDashoffset = 351.9 * (1 - pct / 100);
  $("#ringPct").textContent = pct + "%";
  countUp($("#lsPages"), L.done.length, 500);
  const secs = L.timing.map(t => t.seconds);
  const avg = secs.length ? secs.slice(-20).reduce((a, x) => a + x, 0) / Math.min(20, secs.length) : 0;
  $("#lsSpeed").textContent = avg ? avg.toFixed(1) : "–";
  const left = (L.pages - L.done.length) * avg;
  $("#lsEta").textContent = !avg ? "–" : left < 60 ? Math.round(left) + "s" : left < 3600 ? Math.round(left / 60) + " min" : (left / 3600).toFixed(1) + " h";
  countUp($("#lsAks"), L.aksharas, 700);
  // page grid
  const sp = Object.fromEntries(L.timing.map(t => [t.page, t.seconds]));
  const med = secs.length ? [...secs].sort((a, b) => a - b)[Math.floor(secs.length / 2)] : 1;
  const done = new Set(L.done), grid = $("#pgrid");
  const nextPage = running ? [...Array(L.pages).keys()].map(i => i + 1).find(p => !done.has(p)) : null;
  if (grid.children.length !== L.pages) grid.innerHTML = Array.from({ length: L.pages }, (_, i) => `<div class="pg" data-p="${i + 1}"></div>`).join("");
  $$(".pg", grid).forEach(el => {
    const p = +el.dataset.p, s = sp[p];
    const cls = done.has(p) ? "pg done" : p === nextPage ? "pg now" : "pg";
    if (el.className !== cls) el.className = cls;
    if (done.has(p)) { const r = Math.min(2, (s || med) / med); el.style.setProperty("--c", `hsl(${Math.round(130 - 95 * (r - .5) / 1.5)} 42% 42%)`); }
    el.title = `Page ${p}${s ? ` · ${s}s` : ""}`;
    el.onclick = () => { if (done.has(p)) { state.tab = "compare"; state.cmpPage = p; renderBook(); } };
  });
  if (secs.length > 1) $("#spark").innerHTML = sparkline(secs, 900, 60);
  // text panel: the last finished page, typed out when it is new
  if (L.latest_text !== undefined && L.latest && L.latest !== state.live.page) {
    state.live.page = L.latest;
    $("#txtTag").textContent = `page ${L.latest}`;
    typewrite($("#emerge"), L.latest_text.replace(/^#+\s*/gm, ""));
  }
  // scan panel: the page being read (with the laser), else the last finished page
  const readingNow = running && L.reading;
  if (readingNow && L.reading_image) {
    state.live.reading = L.reading;
    $("#scanTag").textContent = `reading page ${L.reading}`;
    $("#scanbox").innerHTML = `<img src="${L.reading_image}" alt="scan"><span class="tag">reading page ${L.reading}…</span><div class="laser"></div>`;
    if (!state.live.page) $("#emerge").innerHTML = `<div class="skeleton" style="height:14px;width:92%;margin:6px 0"></div><div class="skeleton" style="height:14px;width:85%;margin:12px 0"></div><div class="skeleton" style="height:14px;width:88%;margin:12px 0"></div><p class="small muted">The first page is being read…</p>`;
  } else if (!readingNow && L.latest_image && state.live.shown !== L.latest) {
    state.live.shown = L.latest;
    $("#scanTag").textContent = `page ${L.latest}`;
    $("#scanbox").innerHTML = `<img src="${L.latest_image}" alt="scan"><span class="tag">page ${L.latest}</span>`;
  } else if (!readingNow) { $("#scanbox .laser")?.remove(); }
  $("#ticker").textContent = (L.job.book === state.current ? L.job.log : []).slice(-12).join("\n");
  $("#ticker").scrollTop = 1e6;
  if (!running && state.job?.running === false && $("#stopLive")) renderLive();
}
function typewrite(el, text) {
  cancelAnimationFrame(el._raf);
  let i = 0; const per = Math.max(3, Math.round(text.length / 90));
  const step = () => { i = Math.min(text.length, i + per);
    el.innerHTML = esc(text.slice(0, i)) + (i < text.length ? '<span class="cursor"></span>' : "");
    el.scrollTop = el.scrollHeight; if (i < text.length) el._raf = requestAnimationFrame(step); };
  step();
}

/* ---------- words + dictionary card ---------- */
function wordsHtml(text, tokens, marks = {}, range = null) {
  // marks: start -> class (flag-high/flag-low/fixed/sel); range: {start,end,cls} wraps a whole flagged span
  if (range) {
    const inR = t => t.start >= range.start && t.end <= range.end;
    return wordsHtml(text.slice(0, range.start), tokens.filter(t => t.end <= range.start), marks)
      + `<span class="w ${range.cls}" data-w="${esc(text.slice(range.start, range.end))}">${esc(text.slice(range.start, range.end))}</span>`
      + wordsHtml(text.slice(range.end), tokens.filter(t => t.start >= range.end && !inR(t)).map(t => ({ ...t, start: t.start - range.end, end: t.end - range.end })), {});
  }
  let out = "", pos = 0;
  for (const t of tokens) {
    out += esc(text.slice(pos, t.start));
    const cls = ["w", t.status === "unknown" ? "unknown" : t.status === "inflected" ? "inflected" : "", marks[t.start] || ""].join(" ");
    out += `<span class="${cls}" data-w="${esc(t.word)}" data-s="${t.start}">${esc(t.word)}</span>`;
    pos = t.end;
  }
  return out + esc(text.slice(pos));
}
function dictCard(L, { compareTo, onUse } = {}) {
  const ref = compareTo ? new Set(compareTo) : null;
  return `<div class="dict rv-card">
    <div class="row"><div class="word grow">${esc(L.word)}</div><span class="status-badge ${L.status}">${STATUS[L.status]}</span></div>
    <div class="aks">${L.aksharas.map((a, i) => `<span class="ak ${ref && !ref.has(a) ? "diff" : ""}" style="animation-delay:${i * 40}ms">${esc(a)}</span>`).join("")}</div>
    ${L.stem ? `<div class="sec"><h5>Breakdown</h5><span class="te" style="font-size:17px">${esc(L.stem.stem)}</span> <span class="muted">+</span> <span class="pill blue te" style="font-size:14px">${esc(L.stem.ending)}</span></div>` : ""}
    <div class="sec"><h5>Found in</h5>${L.sources.length ? `<div class="row">${L.sources.map(s => `<span class="pill ok">${esc(s)}</span>`).join("")}</div>` : `<span class="small muted">no word list${L.in_book ? `, but appears ${L.in_book}× in this book` : ""}</span>`}</div>
    ${L.correction ? `<div class="sec"><h5>You fixed this before</h5><span class="pill high te">${esc(L.word)} → ${esc(L.correction)}</span></div>` : ""}
    <div class="sec"><h5>Nearest dictionary words</h5>${L.nearest.length ? `<div class="near">${L.nearest.map(n => `<button data-use="${esc(n)}" title="${onUse ? "Use this" : "Look up"}">${esc(n)}</button>`).join("")}</div>` : `<span class="small muted">none within one akshara</span>`}</div>
    <div class="sec"><h5>Meaning</h5>${L.meanings.length ? L.meanings.map(m => `<div class="mean"><b>${esc(m.dict)}</b>${esc(m.text)}</div>`).join("") : `<span class="small muted">No meanings dictionary loaded.</span>`}</div>
    <div class="sec row"><button id="dApprove" ${L.status === "known" ? "disabled" : ""}>＋ Add to my lexicon</button></div>
  </div>`;
}
function bindDict(root, L, { onUse } = {}) {
  $$("[data-use]", root).forEach(b => b.onclick = () => onUse ? onUse(b.dataset.use) : showLookup(root, b.dataset.use));
  const a = $("#dApprove", root);
  if (a) a.onclick = async () => { await api("approve_word", L.word); toast(`“${L.word}” added to your lexicon`); a.disabled = true; };
}
async function showLookup(root, word, opts = {}) {
  root.innerHTML = `<div class="dict"><div class="skeleton" style="height:28px;width:60%"></div><div class="skeleton" style="height:120px;margin-top:12px"></div></div>`;
  const L = await api("lookup", word, state.current || "");
  root.innerHTML = dictCard(L, opts); bindDict(root, L, opts);
}

/* ---------- read & compare ---------- */
async function renderCompare() {
  const b = state.book;
  $("#tabBody").innerHTML = `<div class="cmp-nav"><button id="cPrev">←</button>
    <span class="small">Page <b id="cNum">${state.cmpPage}</b> / <span id="cTot">…</span></span>
    <input type="range" id="cRange" min="1" max="${Math.max(1, b.ocr_done)}" value="${state.cmpPage}"><button id="cNext">→</button></div>
    <div class="lg"><span><span class="w unknown">ఉదా</span> not in dictionary</span><span><span class="w inflected">ఉదా</span> known + ending</span>
      <span><span class="w flag-high">ఉదా</span> flagged high</span><span><span class="w flag-low">ఉదా</span> flagged low</span><span><span class="w fixed">ఉదా</span> fixed</span><span>· click any word to look it up</span></div>
    <div class="cmp" style="margin-top:12px"><div class="scan" id="cScan"><div class="skeleton" style="height:520px"></div></div>
      <div class="text" id="cText"><div class="skeleton" style="height:300px"></div></div>
      <div id="cDict"><div class="dict"><p class="small muted">Click a word in the text to see its dictionary check.</p></div></div></div>`;
  const go = p => { state.cmpPage = Math.max(1, Math.min(p, +$("#cRange").max)); loadCompare(); };
  $("#cPrev").onclick = () => go(state.cmpPage - 1); $("#cNext").onclick = () => go(state.cmpPage + 1);
  $("#cRange").oninput = e => { $("#cNum").textContent = e.target.value; };
  $("#cRange").onchange = e => go(+e.target.value);
  loadCompare();
}
async function loadCompare() {
  if (!state.book.ocr_done) { $("#cText").innerHTML = `<p class="muted">Nothing read yet. Run OCR first.</p>`; $("#cScan").innerHTML = ""; return; }
  const C = await api("compare", state.current, state.cmpPage);
  state.cmp = C;
  $("#cNum").textContent = C.page; $("#cTot").textContent = C.pages; $("#cRange").max = C.pages; $("#cRange").value = C.page;
  $("#cScan").innerHTML = C.image ? `<img src="${C.image}" alt="scan">` : `<div class="none">No scan image</div>`;
  $("#cScan img")?.addEventListener("click", () => $("#cScan").classList.toggle("zoom"));
  const byPara = {};
  C.flags.forEach(f => { (byPara[f.para] ||= {})[f.start] = f.decision ? "fixed" : f.priority === "high" ? "flag-high" : "flag-low"; });
  $("#cText").innerHTML = C.paragraphs.map((p, i) => `<p class="view-enter" style="animation-delay:${i * 50}ms">${wordsHtml(p.text, p.tokens, byPara[i] || {})}</p>`).join("") || `<p class="muted">Empty page</p>`;
  $$("#cText .w").forEach(w => w.onclick = () => { $$("#cText .w.sel").forEach(x => x.classList.remove("sel")); w.classList.add("sel"); showLookup($("#cDict"), w.dataset.w); });
}

/* ---------- dictionary view ---------- */
async function openDictionary() {
  state.view = "dictionary"; loadBooks();
  const X = await api("lexicon");
  $("#main").innerHTML = `<div class="view-enter">
    <div class="head"><div class="grow"><h2>Dictionary <span class="te muted" style="font-size:22px">నిఘంటువు</span></h2>
      <div class="small muted">Check any word: which lists know it, how it breaks down, the nearest real words.</div></div></div>
    <div class="dsearch" style="margin-top:18px"><input id="dq" class="te" placeholder="పదం టైప్ చేయండి…" autocomplete="off"><button class="primary" id="dgo">Look up</button></div>
    <div class="grid2"><div id="dres"><div class="dict"><p class="small muted">Type or paste a Telugu word. Try <a href="#" data-try="డగ్గస్">డగ్గస్</a> or <a href="#" data-try="హంత్తకుడికి">హంత్తకుడికి</a>.</p></div></div>
      <div><div class="panel"><h3>Word lists</h3>${dictSources(X.stats)}</div>
        <div class="panel" style="margin-top:14px"><h3>Add meanings</h3><p class="small">Put files with one <code>word⇥meaning</code> per line into:<br><code class="small">${esc(X.meanings_folder)}</code><br><span class="muted">C.P. Brown, Janapada and Wiktionary are installed by <code>python scripts/fetch_dictionaries.py</code>. Restart the app to load new files.</span></p></div></div></div>
    <div class="grid2"><div class="panel"><h3>Recently learned <span class="pill">${X.recent.length}</span></h3>
      <div class="chips">${X.recent.slice(0, 80).map(w => `<span>${esc(w)}</span>`).join("") || '<span class="muted small" style="background:none">Words you approve appear here.</span>'}</div></div>
      <div class="panel"><h3>Your corrections <span class="pill">${X.corrections.length}</span></h3>
      ${X.corrections.length ? `<table>${X.corrections.slice(0, 60).map(c => `<tr><td class="te">${esc(c.wrong)}</td><td>→</td><td class="te">${esc(c.right)}</td></tr>`).join("")}</table>` : '<p class="small muted">Fixes you make in review are remembered and suggested next time.</p>'}</div></div></div>`;
  const go = () => { const q = $("#dq").value.trim(); if (q) showLookup($("#dres"), q); };
  $("#dgo").onclick = go; $("#dq").onkeydown = e => { if (e.key === "Enter") go(); };
  $$("[data-try]").forEach(a => a.onclick = e => { e.preventDefault(); $("#dq").value = a.dataset.try; go(); });
  $("#dq").focus();
}

function editDialog() {
  const b = state.book, bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Book details</h3>
    <label>Title</label><input id="eT" class="te-in" value="${esc(b.title)}"><label>Author</label><input id="eA" class="te-in" value="${esc(b.author)}">
    <div class="actions"><button id="eC">Cancel</button><button class="primary" id="eS">Save</button></div></div>`;
  document.body.appendChild(bg);
  $("#eC", bg).onclick = () => bg.remove();
  $("#eS", bg).onclick = async () => { await api("update_book", b.id, $("#eT", bg).value, $("#eA", bg).value); bg.remove(); openBook(b.id); };
}

/* ================= review ================= */
let rv = null;
async function openReview(highOnly = false) {
  let list = await api("review_list", state.book.id, "open");
  if (highOnly) list = list.filter(f => f.priority === "high");
  rv = { list, i: 0, editing: false, item: null, total: list.length, decided: 0, undo: [] };
  const el = document.createElement("div"); el.className = "review"; el.id = "review";
  document.body.appendChild(el);
  document.addEventListener("keydown", rvKeys);
  await rvShow();
}
function closeReview() { document.removeEventListener("keydown", rvKeys); $("#review")?.remove(); rv = null; openBook(state.current, "overview"); }
async function rvShow() {
  const el = $("#review");
  const open = rv.list.filter(f => !f.decision);
  const top = `<div class="rv-top"><button id="rvBack">← Back</button><span class="title">${esc(state.book.title)}</span><span class="grow"></span>
    <span class="small muted">${rv.list.length ? `${Math.min(rv.i + 1, rv.list.length)} / ${rv.list.length}` : ""}</span>
    <span class="pill high">${open.filter(f => f.priority === "high").length} high</span><span class="pill">${open.length} open</span>
    <button class="ghost" id="rvHigh" title="Show only high-priority">High only</button></div>
    <div class="rv-prog"><i style="width:${rv.total ? 100 * rv.decided / rv.total : 0}%"></i></div>`;
  if (rv.i >= rv.list.length) {
    rv.loading = false; rv.item = null;
    el.innerHTML = top + `<div class="rv-body"><div class="done-msg"><div class="big">అయిపోయింది!</div>
      <p>No more words to review here.</p><p class="muted small">Next: “Finish” teaches your lexicon, then publish.</p>
      <p><button class="primary" id="rvDone">Back to book</button> ${rv.undo.length ? '<button id="rvUndoEnd">↶ Undo last</button>' : ""}</p></div></div><div></div>`;
    $("#rvUndoEnd") && ($("#rvUndoEnd").onclick = rvUndo);
    $("#rvBack").onclick = closeReview; $("#rvDone").onclick = closeReview; $("#rvHigh").onclick = () => { closeReview(); };
    if (rv.decided) confetti();
    return;
  }
  const f = rv.list[rv.i];
  if (!el.innerHTML) el.innerHTML = top + `<div class="rv-body"><div class="skeleton" style="height:300px"></div></div><div></div>`;
  rv.loading = true; rv.item = null;           // keys are ignored until this word is on screen
  const item = await api("review_item", state.book.id, f.id);
  if (!rv || rv.list[rv.i]?.id !== f.id) return;   // user moved on meanwhile
  rv.item = item;
  const it = rv.item;
  const at = it.paragraph.slice(it.start, it.end) === it.word ? it.start : it.paragraph.indexOf(it.word);
  const paraHtml = at >= 0
    ? wordsHtml(it.paragraph, it.tokens, {}, { start: at, end: at + it.word.length, cls: it.priority === "high" ? "flag-high" : "flag-low" })
    : esc(it.paragraph);
  el.innerHTML = top + `
    <div class="rv-body">
      <div class="scan rv-card">${it.crop ? `<img src="${it.crop}" alt="scan">` : `<div class="none">No scan image for this page</div>`}</div>
      <div class="rv-card"><div class="para" id="para">${paraHtml}</div>
        <div class="meta"><span class="pill ${it.priority === "high" ? "high" : ""}">${it.priority}</span>
          <span>${(REASONS[it.reason] || [it.reason])[0]}</span><span>· page ${it.page}</span><span class="grow"></span>
          <button id="editPara" class="ghost small">✎ Edit paragraph (E)</button></div>
        <p class="tiny muted" style="margin-top:10px">Wavy underline: not in dictionary · dotted: known word + ending · click any word to check it.</p></div>
      <div id="rvDict">${dictCard(it.lookup, { onUse: 1 })}</div>
    </div>
    <div class="rv-bar">
      <div class="bigword">${esc(it.word)}</div>
      <div class="choices">
        ${it.suggestions.slice(0, 3).map((sg, k) => `<button class="sg" data-sg="${esc(sg)}"><kbd>${k + 1}</kbd>${esc(sg)}</button>`).join("")}
        <input class="fix" id="fix" placeholder="type the fix…">
        <label class="small muted"><input type="checkbox" id="allOcc"> whole book</label>
        <button id="aBtn"><kbd>A</kbd> Correct as is</button><button id="sBtn"><kbd>S</kbd> Skip</button>
        <button class="ghost" id="uBtn" ${rv.undo.length ? "" : "disabled"}><kbd>U</kbd> Undo</button>
      </div>
      <div class="keys"><kbd>1-3</kbd> suggestion · <kbd>Enter</kbd> typed fix<br><kbd>A</kbd> correct · <kbd>S</kbd> skip · <kbd>U</kbd> undo · <kbd>Esc</kbd></div>
    </div>`;
  $("#rvBack").onclick = closeReview;
  $("#rvHigh").onclick = () => { rv.list = rv.list.filter((x, k) => k < rv.i || x.priority === "high"); rvShow(); };
  $$("[data-sg]").forEach(b => b.onclick = () => rvDecide("fix", b.dataset.sg));
  bindDict($("#rvDict"), it.lookup, { onUse: w => rvDecide("fix", w) });
  $$("#para .w").forEach(w => w.onclick = () => {
    if (rv.editing) return;
    $$("#para .w.sel").forEach(x => x.classList.remove("sel")); w.classList.add("sel");
    showLookup($("#rvDict"), w.dataset.w);
  });
  $("#aBtn").onclick = () => rvDecide("approve"); $("#sBtn").onclick = () => rvDecide("skip");
  $("#uBtn").onclick = rvUndo;
  $("#editPara").onclick = rvEditPara;
  rv.loading = false;
}
async function rvDecide(action, value = "") {
  // Always act on the word that is actually displayed, never on a stale index.
  if (!rv || rv.loading || rv.busy || !rv.item) return;
  const f = rv.list[rv.i];
  if (!f || f.id !== rv.item.id) return;
  rv.busy = true;
  try {
    const all = $("#allOcc")?.checked || false;
    if (!all) rv.undo.push({ i: rv.i, id: f.id, word: f.word, page: rv.item.page, para: rv.item.para, text: rv.item.paragraph, action });
    const r = await api("review_decide", state.book.id, f.id, action, value, all);
    rv.list.forEach(x => { if (x.id === f.id || ((action === "approve" || (action === "fix" && all)) && x.word === f.word && !x.decision)) x.decision = { action, value }; });
    rv.decided += r.decided;
    rv.list = rv.list.filter((x, k) => k <= rv.i || !x.decision);
    rv.i++;
    toast(action === "fix" ? `Fixed → ${value}` : action === "approve" ? `“${f.word}” is correct (learned)` : "Skipped");
    rv.busy = false;
    rvShow();
  } catch (e) { rv.busy = false; toast(e.message); }
}
async function rvUndo() {
  if (!rv || rv.loading || rv.busy) return;
  const u = rv.undo.pop();
  if (!u) return toast("Nothing to undo (whole-book fixes can't be undone here)");
  rv.busy = true;
  try {
    if (u.action === "fix") await api("save_paragraph", state.book.id, u.page, u.para, u.text);
    await api("review_undo", state.book.id, u.id);
    const f = rv.list.find(x => x.id === u.id) || { id: u.id, word: u.word };
    f.decision = null;
    rv.list = rv.list.filter(x => x.id !== u.id);
    rv.i = Math.min(u.i, rv.list.length);
    rv.list.splice(rv.i, 0, f);
    rv.decided = Math.max(0, rv.decided - 1);
    toast(`Undone: “${u.word}”`);
  } catch (e) { toast(e.message); }
  rv.busy = false; rvShow();
}
function rvEditPara() {
  const p = $("#para"); if (rv.editing) return;
  rv.editing = true; p.textContent = rv.item.paragraph; p.contentEditable = "true"; p.focus();
  $("#editPara").textContent = "Save paragraph (Ctrl+Enter)"; $("#editPara").onclick = rvSavePara;
}
async function rvSavePara() {
  const it = rv.item;
  await api("save_paragraph", state.book.id, it.page, it.para, $("#para").innerText);
  await api("review_decide", state.book.id, it.id, "skip", "", false);
  rv.editing = false; rv.list[rv.i].decision = { action: "edited" }; rv.decided++; rv.i++;
  toast("Paragraph saved"); rvShow();
}
function rvKeys(e) {
  if (!rv) return;
  const typing = document.activeElement && (document.activeElement.id === "fix" || document.activeElement.isContentEditable);
  if ((e.key === "z" && (e.ctrlKey || e.metaKey)) && !rv.editing) { e.preventDefault(); return rvUndo(); }
  if (e.key === "Escape") { if (rv.editing) { rv.editing = false; rvShow(); } else closeReview(); return; }
  if (rv.editing) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); rvSavePara(); } return; }
  if (typing) { if (e.key === "Enter") { e.preventDefault(); const v = $("#fix").value.trim(); if (v) rvDecide("fix", v); } return; }
  if (rv.i >= rv.list.length || rv.loading || rv.busy || !rv.item) return;
  const sg = rv.item.suggestions || [];
  if (["1", "2", "3"].includes(e.key) && sg[+e.key - 1]) { e.preventDefault(); rvDecide("fix", sg[+e.key - 1]); }
  else if (e.key === "a" || e.key === "A") { e.preventDefault(); rvDecide("approve"); }
  else if (e.key === "s" || e.key === "S") { e.preventDefault(); rvDecide("skip"); }
  else if (e.key === "e" || e.key === "E") { e.preventDefault(); rvEditPara(); }
  else if (e.key === "u" || e.key === "U") { e.preventDefault(); rvUndo(); }
  else if (e.key === "ArrowRight") { rv.i = Math.min(rv.i + 1, rv.list.length); rvShow(); }
  else if (e.key === "ArrowLeft") { rv.i = Math.max(rv.i - 1, 0); rvShow(); }
  else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey) { e.preventDefault(); const fx = $("#fix"); fx.focus(); fx.value += e.key; }
}

/* ================= start ================= */
(async () => {
  await loadBooks();
  state.job = await api("job_status");
  if (state.books.length) await openBook(state.job.running ? state.job.book : state.books[0].id); else renderBook();
  if (state.job.running) poll();
})();
