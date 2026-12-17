"use strict";
/* Punarnava UI: vanilla JS, no network beyond the local backend (api()). */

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
const clock = s => { s = Math.max(0, Math.round(s)); return s < 3600 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`; };
const dur = s => !s ? "–" : s < 60 ? Math.round(s) + "s" : s < 3600 ? Math.round(s / 60) + " min" : (s / 3600).toFixed(1) + " h";
function toast(msg, action) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h);
  if (action) {     // e.g. Undo: a button in the toast, shown a little longer
    const b = document.createElement("button"); b.className = "toast-act"; b.textContent = action.label;
    b.onclick = () => { t.classList.remove("show"); action.run(); }; t.appendChild(b);
  }
  t._h = setTimeout(() => t.classList.remove("show"), action ? 7000 : 2600);
}

/* ---------- icons (drawn for Punarnava, stroke style) ---------- */
const IC = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  book: '<path d="M4 5.5c2.6-1 5.4-1 8 .6 2.6-1.6 5.4-1.6 8-.6V19c-2.6-1-5.4-1-8 .6-2.6-1.6-5.4-1.6-8-.6z"/><path d="M12 6.1v13.5"/>',
  folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h3.8l2 2h7.2a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  edit: '<path d="M4.5 19.5h4l10-10-4-4-10 10z"/><path d="M12.5 7.5l4 4"/>',
  trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12M10.5 10.5v5.5M13.5 10.5v5.5"/>',
  prev: '<path d="M14.5 6l-6 6 6 6"/>', next: '<path d="M9.5 6l6 6-6 6"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  undo: '<path d="M9 13.5L4.5 9 9 4.5"/><path d="M4.5 9H14a5.5 5.5 0 0 1 0 11h-3"/>',
  skip: '<path d="M6 6.5l5.5 5.5L6 17.5M12.5 6.5l5.5 5.5-5.5 5.5"/>',
  ignore: '<circle cx="12" cy="12" r="8"/><path d="M6.5 6.5l11 11"/>',
  zoom: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5M8 10.5h5M10.5 8v5"/>',
  page: '<path d="M7 3.5h6.5l4 4v13H7z"/><path d="M13.5 3.5v4h4M9.5 12h5M9.5 15h5"/>',
  help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.4M12 16.8v.1"/>',
  play: '<path d="M8 5.5l10.5 6.5L8 18.5z"/>', stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/>',
  live: '<circle cx="12" cy="12" r="2.5"/><path d="M7.2 7.2a6.8 6.8 0 0 0 0 9.6M16.8 7.2a6.8 6.8 0 0 1 0 9.6M4.3 4.3a10.9 10.9 0 0 0 0 15.4M19.7 4.3a10.9 10.9 0 0 1 0 15.4"/>',
  close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  sparkle: '<path d="M12 4v4M12 16v4M4 12h4M16 12h4M7 7l2 2M15 15l2 2M17 7l-2 2M9 15l-2 2"/>',
};
const ic = (n, cls = "") => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${IC[n] || ""}</svg>`;
function hydrateIcons(root = document) { $$("i[data-ic]", root).forEach(i => { i.outerHTML = ic(i.dataset.ic); }); }

/* ---------- preferences: motion can be switched off (it never costs OCR time) ---------- */
let prefs = { motion: true };
const systemReduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const motion = () => prefs.motion !== false && !systemReduced;
function applyPrefs() {
  document.documentElement.dataset.theme = prefs.theme === "paper" ? "paper" : "dark";
  document.documentElement.style.setProperty("--text-size", (prefs.text_size || 17) + "px");
  if ($("#themeToggle")) $("#themeToggle").checked = prefs.theme !== "paper";
  document.body.classList.toggle("calm", !motion());
  $("#motionToggle").checked = motion();
  $("#motionToggle").disabled = systemReduced;
  $("#proofToggle").checked = !!prefs.proofread;
  $("#paraToggle").checked = !!prefs.live_paragraphs;
  $("#rwrToggle").checked = prefs.review_while_reading !== false;
  if (systemReduced) $("#motionToggle").parentElement.title = "Windows asks apps to reduce motion";
}
$("#rwrToggle").onchange = async e => { prefs.review_while_reading = e.target.checked; try { await api("set_pref", "review_while_reading", e.target.checked); } catch { /* kept for this session */ } toast(e.target.checked ? "Each page goes to Review as soon as it is read" : "Review waits until you clean and check the book"); };
$("#paraToggle").onchange = async e => { prefs.live_paragraphs = e.target.checked; try { await api("set_pref", "live_paragraphs", prefs.live_paragraphs); } catch { /* kept for this session */ } toast(e.target.checked ? "Paragraphs will show as they are read, from the next reading run" : "Pages will show when each is finished, from the next reading run"); };
$("#proofToggle").onchange = async e => { prefs.proofread = e.target.checked; try { await api("set_pref", "proofread", prefs.proofread); } catch { /* kept for this session */ } };
$("#themeToggle").onchange = async e => { prefs.theme = e.target.checked ? "dark" : "paper"; applyPrefs(); try { await api("set_pref", "theme", prefs.theme); } catch { /* kept for this session */ } };
$("#motionToggle").onchange = async e => { prefs.motion = e.target.checked; applyPrefs(); try { await api("set_pref", "motion", prefs.motion); } catch { /* kept for this session */ } };

function countUp(el, to, ms = 900) {
  const from = +(el.dataset.v || 0); el.dataset.v = to;
  if (from === to || !motion()) { el.textContent = fmt(to); return; }
  const t0 = performance.now();
  const step = t => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = fmt(Math.round(from + (to - from) * e)); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
function animateCounters(root = document) { $$("[data-count]", root).forEach(el => countUp(el, +el.dataset.count)); }
function confetti() {
  if (!motion()) return;
  const colors = ["#9b2c1f", "#2f6b3a", "#c0482f", "#8a5a00", "#5da24a", "#f4a9c0"];
  for (let i = 0; i < 60; i++) {
    const c = document.createElement("i"); c.className = "confetti";
    c.style.left = Math.random() * 100 + "vw"; c.style.background = colors[i % colors.length];
    c.style.animationDuration = 1.6 + Math.random() * 1.8 + "s"; c.style.animationDelay = Math.random() * .4 + "s";
    document.body.appendChild(c); setTimeout(() => c.remove(), 4200);
  }
}

const REASONS = {
  junk_char: ["Stray symbols / debris", "#9b2c1f"], bad_start: ["Starts with vowel sign", "#b5432c"],
  mixed_script: ["Latin or digits mixed in", "#c76a3a"], near_frequent: ["1 letter from a common word", "#8a5a00"], near_common: ["Common word, 1 letter from another", "#b08a4a"],
  known_error: ["Fixed before", "#6b4a8a"], weak_spelling: ["Possible misspelling", "#2d5a8a"],
  auto_fixed: ["Fixed automatically (book evidence)", "#2f6f5e"], unknown_rare: ["Not in dictionary", "#9a8f7d"], other_script: ["Read as another script", "#a03a5a"],
  unpaired_quote: ["Quotation mark without its pair", "#6a6f8a"],
  ocr_loop: ["Reading got stuck repeating: check the scan", "#7a1f1f"],
  made_up_line: ["Made-up line removed here: check the scan", "#8a2f4a"],
  extra_line: ["Line may not be on the scan", "#a0466a"],
};
const STATUS = { known: "In dictionary", inflected: "Known word + ending", book: "Frequent in this book", unknown: "Not found" };
const FROM = { pdf: "the PDF's details", filename: "the file name", "title page": "the title page" };

let state = { books: [], current: null, book: null, stats: null, tab: "overview", view: "book", job: null,
  live: null, cmpPage: 1, cmp: null, pollTimer: null };

/* ================= sidebar ================= */
async function loadBooks() {
  const [books, q] = await Promise.all([api("list_books"), api("queue_list").catch(() => null)]);
  state.books = books;
  if (q) {
    state.queue = q;
    state.queued = new Set(q.items.filter(it => it.state === "waiting" || it.state === "reading" || it.state === "cleaning").map(it => it.book));
    const n = state.queued.size, qc = $("#queueCount");
    if (qc) { qc.hidden = !n; qc.textContent = n; }
  }
  $("#books").innerHTML = state.books.map(b => {
    const pct = progressPct(b);
    return `<div class="book-item ${b.id === state.current && state.view === "book" ? "active" : ""}" data-id="${b.id}">
      <div class="t">${esc(b.title)}</div>
      ${b.author ? `<div class="a">${esc(b.author)}</div>` : ""}
      <div class="s">${b.busy ? '<span class="busy-dot"></span>' : ""}${b.pages} pages · ${stageLabel(b)}${state.queued?.has(b.id) ? ' · <span class="q-tag">queued</span>' : ""}</div>
      <div class="mini-bar"><i style="width:${pct}%"></i></div>
      <button class="bk-more ghost" data-more="${b.id}" title="More: details, delete" aria-label="More">⋯</button></div>`;
  }).join("") || `<p class="muted small" style="padding:0 12px">No books yet. Add a scanned PDF to begin.</p>`;
  $$(".book-item").forEach(el => {
    el.onclick = e => { if (!e.target.closest(".bk-more")) openBook(el.dataset.id); };
    el.oncontextmenu = e => { e.preventDefault(); bookMenu(el.dataset.id, e.clientX, e.clientY); };
  });
  $$(".bk-more").forEach(b => b.onclick = e => { e.stopPropagation(); const r = b.getBoundingClientRect(); bookMenu(b.dataset.more, r.right, r.bottom); });
}
function progressPct(b) {
  let p = b.pages ? 40 * Math.min(1, b.ocr_done / b.pages) : 0;
  if (b.ocr_done < b.pages) return Math.round(p);   // the bar matches the label: reading comes first
  if (b.cleaned) p += 10; if (b.flagged) p += 10;
  if (b.flagged && b.flags_total) p += 25 * (1 - b.flags_open / b.flags_total); else if (b.flagged) p += 25;
  if (b.approved) p += 5; if (b.epub || b.pdf) p += 10;
  return Math.round(p);
}
function stageLabel(b) {
  if (b.busy) return "working…";
  if (!b.ocr_done) return "not read yet";
  if (b.ocr_done < b.pages) return `read ${b.ocr_done}/${b.pages}`;
  if (b.flagged && b.flags_open) return `${fmt(b.flags_open)} to review`;
  if (b.pdf || b.epub) return "published";
  if (b.approved) return "ready to publish";
  if (b.flagged) return "reviewed";
  return b.cleaned ? "cleaned" : "read";
}

$("#addBtn").onclick = () => addBookDialog();
$("#queueBtn").onclick = () => openQueue();
$("#dictBtn").onclick = () => openDictionary();

/* ---------- title / author: guessed, always editable ---------- */
function metaForm(bg, { title = "", author = "" } = {}) {
  // Tracks which fields still hold our guess, so a guess never overwrites what the user typed.
  const auto = { title: !title, author: !author };
  $("#mTitle", bg).value = title; $("#mAuthor", bg).value = author;
  $("#mTitle", bg).oninput = () => auto.title = false;
  $("#mAuthor", bg).oninput = () => auto.author = false;
  return function show(g, { overwrite = false } = {}) {
    const hint = $("#mHint", bg);
    if (!g || (!g.title && !g.author && !g.options.length)) { hint.innerHTML = `<span class="muted">No title found in the PDF or its file name. Type it in.</span>`; return; }
    if ((auto.title || overwrite) && g.title) { $("#mTitle", bg).value = g.title; auto.title = true; }
    if ((auto.author || overwrite) && g.author) { $("#mAuthor", bg).value = g.author; auto.author = true; }
    const src = g.title_from && g.title_from === g.author_from ? `from ${FROM[g.title_from]}`
      : [g.title_from && `title from ${FROM[g.title_from]}`, g.author_from && `author from ${FROM[g.author_from]}`].filter(Boolean).join(", ");
    const cur = () => [$("#mTitle", bg).value, $("#mAuthor", bg).value].join("|");
    const others = g.options.filter(o => [o.title, o.author].join("|") !== cur());
    hint.innerHTML = `${src ? `<span>${ic("sparkle")} Filled in ${esc(src)}. Check and edit.</span>` : ""}
      ${others.length ? `<div class="opts">${others.map((o, i) => `<button class="chip" data-o="${i}" title="Use this">${esc(o.title || "–")}${o.author ? ` · ${esc(o.author)}` : ""} <span class="muted">from ${esc(FROM[o.from] || o.from)}</span></button>`).join("")}</div>` : ""}`;
    $$("[data-o]", hint).forEach(b => b.onclick = () => {
      const o = others[+b.dataset.o];
      if (o.title) $("#mTitle", bg).value = o.title;
      $("#mAuthor", bg).value = o.author || "";
      auto.title = auto.author = false; show(g);
    });
  };
}
function addBookDialog() {
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Add a scanned book</h3>
    <label>PDF file</label>
    <div class="pathrow"><input id="mPath" placeholder="C:\\Books\\కాళికాలయం - మధుబాబు.pdf"><button id="mPick">Browse…</button></div>
    <label>Title</label><input id="mTitle" class="te-in" placeholder="పుస్తకం పేరు">
    <label>Author</label><input id="mAuthor" class="te-in" placeholder="రచయిత">
    <div class="meta-hint" id="mHint"><span class="muted">Pick a PDF: the title and author are filled in from the PDF's details or its file name.</span></div>
    <div class="actions"><button id="mCancel">Cancel</button><button class="primary" id="mOk">Add book</button></div></div>`;
  document.body.appendChild(bg);
  const show = metaForm(bg);
  const guess = async () => {
    const p = $("#mPath", bg).value.trim(); if (!p) return;
    $("#mHint", bg).innerHTML = `<span class="muted">Reading the PDF's details…</span>`;
    try { show(await api("suggest_metadata", p)); } catch { $("#mHint", bg).innerHTML = `<span class="muted">That is not a PDF file this computer can open.</span>`; }
  };
  $("#mPath", bg).onchange = guess;
  $("#mCancel", bg).onclick = () => bg.remove();
  $("#mPick", bg).onclick = async () => { const p = await api("pick_pdf"); if (p) { $("#mPath", bg).value = p; guess(); } else toast("Type or paste the PDF path"); };
  $("#mOk", bg).onclick = async () => {
    try { const b = await api("add_book", $("#mPath", bg).value, $("#mTitle", bg).value, $("#mAuthor", bg).value);
      bg.remove(); await loadBooks(); openBook(b.id); toast("Book added"); } catch (e) { toast(e.message); }
  };
  bg.onkeydown = e => { if (e.key === "Escape") bg.remove(); };
  $("#mPath", bg).focus();
}
function editDialog() {
  const b = state.book, bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Book details</h3>
    <label>Title</label><input id="mTitle" class="te-in"><label>Author</label><input id="mAuthor" class="te-in">
    <div class="meta-hint" id="mHint"><span class="muted">Looking for other suggestions…</span></div>
    <label>Printed page numbers</label>
    <div class="row num-row">Book page <input id="nBook" type="number" min="1" class="num-in" value="${b.page_offset != null ? b.page_offset + 1 : ""}" placeholder="9">
      is printed page <input id="nPrinted" type="number" class="num-in" value="${b.page_offset != null ? 1 : ""}" placeholder="1">
      <button class="ghost small" id="nDetect">Detect</button><button class="ghost small" id="nClear">Clear</button></div>
    <div class="tiny muted" id="nHint">${b.page_offset != null ? `Now: book page ${b.page_offset + 1} is printed page 1.` : "Not set: pages are counted from the first scan."}</div>
    <div class="actions"><button id="eDel" class="danger" style="margin-right:auto">${ic("trash")} Delete book…</button><button id="eC">Cancel</button><button class="primary" id="eS">Save</button></div></div>`;
  document.body.appendChild(bg);
  const show = metaForm(bg, { title: b.title, author: b.author });
  api("metadata_options", b.id).then(g => {
    g.title_from = g.author_from = "";                 // current values stay; offer the rest
    show(g);
    if (!g.options.some(o => o.from === "title page")) $("#mHint", bg).insertAdjacentHTML("beforeend", `<div class="tiny muted" style="margin-top:6px">Once OCR has read the first pages, the title page is offered here too.</div>`);
  }).catch(() => { $("#mHint", bg).innerHTML = ""; });
  $("#eC", bg).onclick = () => bg.remove();
  $("#eDel", bg).onclick = () => { bg.remove(); deleteBook(b); };
  $("#nClear", bg).onclick = () => { $("#nBook", bg).value = ""; $("#nPrinted", bg).value = ""; $("#nHint", bg).textContent = "Pages will be counted from the first scan."; };
  $("#nDetect", bg).onclick = async () => {
    const g = await api("detect_numbering", b.id);
    if (g.offset == null) { $("#nHint", bg).textContent = g.seen ? `Page numbers found on ${g.seen} pages, but they disagree. Set it by hand.` : "No printed page numbers found yet. Read a few pages first, or set it by hand."; return; }
    const first = Math.max(1, g.offset + 1);
    $("#nBook", bg).value = first; $("#nPrinted", bg).value = first - g.offset;
    $("#nHint", bg).textContent = `From the page numbers OCR read on ${g.votes} of ${g.seen} pages.`;
  };
  bg.onkeydown = e => { if (e.key === "Escape") bg.remove(); };
  $("#eS", bg).onclick = async () => {
    await api("update_book", b.id, $("#mTitle", bg).value, $("#mAuthor", bg).value);
    const nb = $("#nBook", bg).value, np = $("#nPrinted", bg).value;
    await api("set_numbering", b.id, nb !== "" && np !== "" ? +nb - +np : null);
    bg.remove(); openBook(b.id);
  };
  $("#mTitle", bg).focus();
}

/* ================= book ================= */
async function openBook(id, tab) {
  state.view = "book";
  if (state.current !== id) { state.live = null; state.cmpPage = 1; if (!tab) state.tab = "overview"; }
  state.current = id;
  if (tab) state.tab = tab;
  [state.book, state.stats] = await Promise.all([api("book", id), api("stats", id)]);
  if (state.job?.running && state.job.book === id && state.job.kind === "ocr" && !tab) state.tab = "live";
  await loadBooks();
  renderBook(true);
}

function renderBook(enter) {
  const b = state.book;
  $("#main").classList.add("studio-wrap");
  if (!b) { $("#main").classList.remove("fit"); $("#mainScroll").classList.remove("fit"); renderHome(); return; }
  const tabs = [["overview", "Overview"], ["live", "Live reading"], ["compare", "Read & compare"]];
  $("#main").innerHTML = `<div class="${enter ? "view-enter" : ""}">
    <div class="strip" id="strip">${state.stripHtml = stripHtml()}</div>
    <section class="stage-panel">
    <div class="head"><div class="grow"><h2>${esc(b.title)}</h2><div class="by">${b.author ? esc(b.author) : `<a href="#" id="addAuthor" class="small">+ add author</a>`}</div></div>
      <div class="seg" role="tablist">${tabs.map(([k, l]) => `<button class="${state.tab === k ? "on" : ""}" data-tab="${k}">${l}${k === "live" && isRunning("ocr") ? ' <span class="busy-dot"></span>' : ""}</button>`).join("")}</div>
      <div class="row"><button class="ghost" id="editBtn">${ic("edit")} Details</button><button class="ghost" data-open="">${ic("folder")} Folder</button>
      <button class="primary" id="reviewTop" ${!b.flagged ? "disabled" : ""}>Review${b.flags_open ? ` · ${b.flags_open}` : ""}</button></div></div>
    <div id="tabBody"></div></section>
    <div class="tele" id="tele"></div><div id="below"></div></div>`;
  bindStrip();
  if (enter) sweepIn($("#strip"));
  $$("[data-tab]").forEach(el => el.onclick = () => { state.tab = el.dataset.tab; renderBook(); });
  $$("[data-open]").forEach(el => el.onclick = () => api("open_path", b.id, el.dataset.open).catch(e => toast(e.message)));
  $("#editBtn").onclick = editDialog;
  $("#addAuthor") && ($("#addAuthor").onclick = e => { e.preventDefault(); editDialog(); });
  $("#reviewTop").onclick = () => openReview();
  $("#main").classList.toggle("fit", state.tab !== "overview");      // work screens fit the window; the overview scrolls as a page
  $("#mainScroll").classList.toggle("fit", state.tab !== "overview");
  ({ overview: renderOverview, live: renderLive, compare: renderCompare })[state.tab]();
  if (state.tab === "overview") renderTele();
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
      btn: allRead ? [["Read again", "reread-all", true]]
        : b.ocr_done ? [["Continue", "ocr", true], ["Choose pages…", "ocr-pick", true]]
        : [["Start", "ocr", true], ["Test 5", "ocr-test", true]] },
    { k: "autofix", t: "Auto-clean", s: st(b.cleaned, "autofix"), d: b.cleaned ? `${b.autofix_log.length} fixes logged` : "stamps, headers, lines",
      btn: [[b.cleaned ? "Redo" : "Clean", "autofix", b.ocr_done > 0]] },
    { k: "flag", t: "Find errors", s: st(b.flagged, "flag"), d: b.flagged ? `${b.flags_total} flagged` : "dictionary check",
      btn: [[b.flagged ? "Recheck" : "Check", "flag", b.cleaned]] },
    { k: "review", t: "Review", s: st(b.flagged && !b.flags_open, "-"), d: b.flagged ? `${reviewed}/${b.flags_total} done` : "side by side",
      btn: b.flagged && b.flags_open ? [["Open", "review", true], ["Skip…", "review-skip", true]] : [] },
    { k: "finish", t: "Finish & learn", s: st(b.approved, "finish"), d: b.approved ? "lexicon updated" : "teach the lexicon",
      btn: [["Finish", "finish", b.flagged]] },
    { k: "publish", t: "Publish", s: st(b.epub || b.pdf, "publish"), d: b.pdf || b.epub ? "files ready below" : "6×9 PDF · EPUB · DOCX · MD · TXT",
      btn: b.final ? [["Make files", "publish", true], ["Reopen for editing", "reopen", true]]
        : [[b.pdf || b.epub ? "Remake" : "Make", "publish", b.cleaned], ["Parts…", "structure", b.cleaned],
           ...(b.pdf || b.epub ? [["Publish final copy…", "final", true]] : [])] },
  ];
}
const FORMATS = [["pdf", "PDF", "6×9 print"], ["epub", "EPUB", "e-reader"], ["docx", "Word", "editable"], ["md", "Markdown", "plain text with headings"], ["txt", "Text", "plain text"]];
function filesRow(b) {
  const have = FORMATS.filter(([f]) => b[f]);
  if (!have.length && !b.flagged) return "";
  const early = b.ocr_done < b.pages ? `<span class="small warn">Made before every page was read (${b.ocr_done}/${b.pages}). Remake it when reading is done.</span>`
    : b.flags_open ? `<span class="small muted">${fmt(b.flags_open)} words not reviewed yet. Remake after review for the cleanest text.</span>` : "";
  return `<div class="files"><span class="files-l">${ic("check")} Your files</span>
    ${have.map(([f, l, d]) => `<button class="file-chip" data-act="open:book.${f}" title="Open the ${l} file (${d})"><b>${l}</b><span>${d}</span></button>`).join("")}
    ${b.flagged ? `<button class="file-chip" data-act="report" title="Which pages to proofread first, and everything auto-clean changed"><b>Quality report</b><span>pages to check first</span></button>` : ""}
    <button class="ghost" data-act="open:" title="Show the book's folder">Show in folder</button>${have.length ? early : ""}</div>`;
}
function nextStep(b) {
  if (isRunning()) return [ic("live"), `Working: ${state.job.kind}`, state.job.message || "…"];
  if (!b.ocr_done) return ["1", "Start by reading the scans", "Try “Test 5” first to measure speed on this laptop, then run the whole book overnight."];
  if (b.ocr_done < b.pages) return ["1", `Continue reading (${b.pages - b.ocr_done} pages left)`, "Runs can stop and resume any time."];
  if (!b.cleaned) return ["2", "Auto-clean the text", "Removes page numbers, running headers and stamps; joins broken lines."];
  if (!b.flagged) return ["3", "Check against the dictionary", "Finds likely OCR errors. It never changes text on its own."];
  if (b.flags_open) return ["4", `Review ${b.flags_open} words`, b.high_open ? `${b.high_open} high-priority first: these are almost certainly errors.` : "Only low-priority words left."];
  if (!b.approved) return ["5", "Finish the book", "Teaches your lexicon every word you've checked."];
  if (!(b.epub || b.pdf)) return ["6", "Publish", "Make the print-ready 6×9 PDF, EPUB, Word, Markdown and text, with an old-words glossary."];
  return [ic("check"), "This book is done", "Open the PDF or EPUB, or add the next book."];
}

function loopNote(b) {
  // pages whose OCR got stuck repeating itself ("... ... ..."): read only those again
  const l = b.loops || {}, bad = l.pages || [], tried = l.retried || [], edge = l.unchecked || [];
  if (!bad.length && !tried.length && !edge.length) return "";
  const list = a => a.slice(0, 12).join(", ") + (a.length > 12 ? "…" : "");
  return `<div class="next loopnote"><div class="ic-round">${ic("undo")}</div><div class="grow">
    ${bad.length ? `<b>${bad.length} page${bad.length > 1 ? "s" : ""} got stuck repeating the same thing (page ${list(bad)})</b>
    <span class="small muted">Repair reads only these pages again, with a guard against repeating. Every other page and your review work stay as they are.</span>` : ""}
    ${tried.length ? `<span class="small muted">Still repeating after a second reading: page ${list(tried)}. The repeats are left out of the book and Review shows each place to check against the scan.</span>` : ""}
    ${edge.length ? `<b>${edge.length} page${edge.length > 1 ? "s were" : " was"} read before the check for made-up lines</b>
    <span class="small muted">Repair counts the lines on each scan and removes lines the reading made up from half a neighbouring line. No page is read again, your review work stays, and Review shows each place.</span>` : ""}
    </div>${bad.length || edge.length ? `<button class="primary" data-act="repair" ${isRunning() ? "disabled" : ""}>Repair ${bad.length ? `${bad.length} page${bad.length > 1 ? "s" : ""}` : "book"}</button>` : ""}</div>`;
}

function renderOverview() {
  const b = state.book, s = state.stats || {};
  const ss = steps(b);
  const nextIdx = ss.findIndex(x => x.s !== "done");
  ss.forEach((x, i) => { if (x.s === "todo") x.s = i === nextIdx ? "ready" : "locked"; });
  const lastDone = ss.reduce((a, x, i) => x.s === "done" ? i : a, -1);
  const act = ss.findIndex(x => x.s === "active");
  const fill = Math.max(0, (Math.max(lastDone, act) + (act >= 0 ? 0.5 : 0)) / 5 * 100);
  const [icn, title, sub] = nextStep(b);
  const finished = b.pdf || b.epub || b.docx;
  $("#tabBody").innerHTML = `${finished ? doneHeroHtml(b, s) : ""}
    <div class="stats" ${finished ? "hidden" : ""}>
      ${[["Pages", b.pages], ["Aksharas", s.aksharas], ["Words", s.words], ["Unique words", s.unique],
         ["To review", b.flags_open, "accent"], ["Lexicon", s.dictionary?.words]].map(([l, v, c]) =>
        `<div class="stat ${c || ""}"><div class="v" data-count="${v || 0}">0</div><div class="l">${l}</div></div>`).join("")}
    </div>
    <div class="pipe">
      <div class="nodes"><div class="track"><i id="trackFill"></i></div>
        ${ss.map((x, i) => `<div class="node ${x.s}">
          <div class="dot">${x.s === "done" ? ic("check") : x.s === "active" ? '<div class="spin"></div>' : i + 1}</div>
          <h4>${x.t}</h4><div class="ns">${x.d}</div>
          <div class="nb">${x.btn.map(([l, k, ok], j) => `<button ${x.s === "ready" && j === 0 && ok ? 'class="primary"' : ""} data-act="${k}" ${!ok || (isRunning() && !k.startsWith("open")) ? "disabled" : ""}>${l}</button>`).join("")}</div>
        </div>`).join("")}
      </div>
      ${loopNote(b)}
      ${finished ? "" : `<div class="next"><div class="ic-round">${icn}</div><div class="grow"><b>${esc(title)}</b><span class="small muted">${esc(sub)}</span></div></div>
      ${filesRow(b)}`}
      <div id="jobbar" class="jobbar"></div>
    </div>
    <div class="grid2">
      <div class="panel"><h3>What the checker found <span class="pill">${s.flag_rate ? (s.flag_rate * 100).toFixed(1) + "% of words" : "not run yet"}</span></h3>
        <div class="bars" id="bars">${renderBars(s.by_reason || {})}</div>
        <label class="radio small trust-common" title="Words seen often in large Telugu text collections (Leipzig corpora and CC-100) are not listed as 'Not in dictionary'. Every stronger check still runs. Measured on a test book: a third fewer words to review, and about 1 more real misread in 100 is missed (a misread that is itself a common word)."><input type="checkbox" id="trustCommon" ${prefs.trust_common_words !== false ? "checked" : ""}> Don't list common Telugu words as "Not in dictionary" <span class="muted">(about a third fewer words to review)</span></label></div>
      <div class="panel"><h3>Review progress</h3>${renderDonut(b)}</div>
    </div>
    <div class="grid2">
      <div class="panel"><h3>Dictionary</h3>${dictSources(s.dictionary)}</div>
      <div class="panel"><h3>Auto-clean</h3><p class="small muted" style="margin:0">${b.autofix_log.length ? `${b.autofix_log.length} changes logged (page numbers, running headers, stamps, broken lines). Every one is listed below; nothing is removed silently.` : "Not run yet. It removes page numbers, running headers and stamps, and joins broken lines."}</p></div>
    </div>
    ${b.autofix_log.length ? `<details><summary>Auto-clean log: ${b.autofix_log.length} changes, nothing removed silently</summary><table>${b.autofix_log.map(e =>
      `<tr><td>p.${e.page}</td><td>${e.action.replaceAll("_", " ")}</td><td class="te">${esc(e.text)}</td></tr>`).join("")}</table></details>` : ""}`;
  requestAnimationFrame(() => {
    if (!$("#trackFill")) return;          // the view changed before this frame
    $("#trackFill").style.width = fill + "%";
    $$("#bars i").forEach(i => i.style.width = i.dataset.w);
    const tc = $("#trustCommon");
    if (tc) tc.onchange = async () => {
      prefs.trust_common_words = tc.checked;
      await api("set_pref", "trust_common_words", tc.checked).catch(() => {});
      if (state.book.flagged) act2("flag"); else toast("Applies when the book is checked");
    };
    const dc = $("#donutArc"); if (dc) dc.style.strokeDashoffset = dc.dataset.off;
    animateCounters($("#tabBody"));
  });
  $$("#tabBody [data-act]").forEach(el => el.onclick = () => act2(el.dataset.act));
  $$("#tabBody [data-go]").forEach(el => el.onclick = () => { state.tab = el.dataset.go; renderBook(); });
  if ($(".done-hero")) sweepIn($(".done-hero"));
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
    <defs><linearGradient id="sg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#9b2c1f" stop-opacity=".22"/><stop offset="1" stop-color="#9b2c1f" stop-opacity="0"/></linearGradient></defs>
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
  if (k === "add") return addBookDialog();
  if (k === "report") return api("quality_report", state.book.id, true).catch(e => toast(e.message));
  if (k === "review") return openReview();
  if (k === "reread-all") return rereadPages("all");
  if (k === "repair") {
    try {
      const r = await api("repair", state.book.id), e = r.edge_lines || {};
      if (e.removed || e.doubtful) toast(`Made-up lines: ${e.removed} removed, ${e.doubtful} to check in Review`);
      if ((r.pages || []).length) { state.tab = "live"; state.job = await api("job_status"); }
      else await openBook(state.book.id);
      renderBook(); poll();
    }
    catch (e) { toast(e.message); }
    return;
  }
  if (k === "review-skip") return skipReviewDialog();
  if (k === "structure") return structureDialog();
  if (k === "final") return finalDialog();
  if (k === "reopen") {
    if (!confirm("Unpack the work data and make the page scans again from the PDF, so Review and Read & compare work again?")) return;
    try { await api("start_job", state.book.id, "reopen", {}); state.job = await api("job_status"); renderBook(); poll(); } catch (e) { toast(e.message); }
    return;
  }
  if (k === "ocr-pick") return pagesDialog("read");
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
  // A hidden window does not need updates: check rarely, so the OCR gets the CPU.
  if (document.hidden && state.job?.running) { state.pollTimer = setTimeout(poll, 5000); return; }
  state.job = await api("job_status");
  if (state.view === "queue") renderQueue(await api("queue_list"));
  if (state.view === "book" && state.book) {
    if (state.tab === "live") await refreshLive();
    else if (state.tab === "overview") { renderJobBar(); renderStrip(); renderTele(); }
  }
  if (state.job.running) state.pollTimer = setTimeout(poll, state.job.kind === "ocr" ? 2000 : 900);
  else state.pollTimer = null;
  if (!state.job.running && state.current) {
    const kind = state.job.kind;
    [state.book, state.stats] = await Promise.all([api("book", state.current), api("stats", state.current)]);
    loadBooks();
    if (state.view === "book") renderBook();
    if (state.queue?.running) return watchJobs();      // the queue starts the next step itself
    if (!state.job.error && kind) toast(`${kind === "ocr" ? "Reading" : kind[0].toUpperCase() + kind.slice(1)} finished`);
    if (kind === "publish" && !state.job.error) confetti();
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && state.job?.running) poll(); });
function renderJobBar() {
  const el = $("#jobbar"), j = state.job;
  if (!el) return;
  if (!j || j.book !== state.current || (!j.running && !j.error)) { el.innerHTML = ""; return; }
  const pct = j.total ? Math.round(100 * j.done / j.total) : null;
  el.innerHTML = `<div class="row small"><b>${j.running ? "Working" : "Failed"}: ${esc(j.kind)}</b><span class="muted grow">${esc(j.message)}</span>
    ${j.running ? `<button class="ghost" id="stopBtn">${ic("stop")} Stop</button>` : ""}</div>
    ${j.running ? (pct == null || pct === 0 ? `<div class="indet"><i></i></div>` : `<div class="mini-bar" style="height:5px"><i style="width:${pct}%"></i></div>`) : ""}
    ${j.error ? `<div class="err">${esc(j.error)}</div><pre class="ticker">${esc(j.log.join("\n"))}</pre>` : ""}`;
  const sb = $("#stopBtn"); if (sb) sb.onclick = () => api("stop_job").then(() => toast("Stopping after this page…"));
}

/* ---------- a scan beside its text, kept in sync (live view + read & compare) ---------- */
const boxStyle = (r, size) => `left:${100 * r[0] / size[0]}%;top:${100 * r[1] / size[1]}%;width:${100 * (r[2] - r[0]) / size[0]}%;height:${100 * (r[3] - r[1]) / size[1]}%`;

function renderPair(scanEl, textEl, C, { reveal = false, onWord = null, marks = null } = {}) {
  const size = C.size && C.size[0] ? C.size : null;
  const owner = {};                                   // block index -> paragraph index
  (C.para_blocks || []).forEach((bl, i) => bl.forEach(k => owner[k] = i));
  const animate = reveal && motion();
  scanEl.innerHTML = C.image ? `<div class="sv">
      <img src="${C.image}" alt="Scan of page ${C.number || C.page}">
      ${size ? (C.blocks || []).map((b, k) => owner[k] == null ? "" :
        `<div class="blk" data-p="${owner[k]}" style="${boxStyle(b.rect, size)}"></div>`).join("") : ""}
      <div class="sv-box" hidden></div></div>` : `<div class="none">No scan image for this page</div>`;
  textEl.innerHTML = C.paragraphs.map((p, i) => {
    if (p.figure !== undefined) return `<p data-p="${i}" class="fig">${p.figure ? `<img src="${p.figure}" alt="Picture from the page">` : ""}<span class="tiny muted">Picture: kept as an image in every export, not read as text</span></p>`;
    const head = /^#+ /.test(p.text);                // Markdown heading: show it as a heading
    const html = wordsHtml(p.text, p.tokens, (marks || {})[i] || {}).replace(/^#+ /, m => `<span class="md">${m}</span>`);
    return `<p data-p="${i}" class="${head ? "h" : ""}">${html}</p>`;
  }).join("")
    || `<p class="muted">This page has no text (a picture, or blank).</p>`;
  if (animate) penWrite(scanEl, textEl);
  const link = (i, on) => { $$(`[data-p="${i}"]`, scanEl).forEach(x => x.classList.toggle("on", on)); $(`p[data-p="${i}"]`, textEl)?.classList.toggle("on", on); };
  $$("p[data-p]", textEl).forEach(p => { p.onmouseenter = () => link(p.dataset.p, true); p.onmouseleave = () => link(p.dataset.p, false); });
  $$(".blk", scanEl).forEach(b => {
    b.onmouseenter = () => link(b.dataset.p, true); b.onmouseleave = () => link(b.dataset.p, false);
    b.onclick = () => $(`p[data-p="${b.dataset.p}"]`, textEl)?.scrollIntoView({ block: "nearest", behavior: motion() ? "smooth" : "auto" });
  });
  $$(".w", textEl).forEach(w => w.onclick = async () => {
    $$(".w.sel", textEl).forEach(x => x.classList.remove("sel")); w.classList.add("sel");
    const para = +w.closest("p").dataset.p;
    onWord && onWord(w.dataset.w, { para, start: +w.dataset.s });
    if (!size) return;
    try {
      const r = await api("word_box", state.current, C.number || C.page, para, +w.dataset.s, w.dataset.w, true);
      const box = $(".sv-box", scanEl);
      if (r && r.box && r.page === (C.number || C.page) && box) {
        box.hidden = false; box.className = "sv-box" + (r.exact ? "" : " approx");
        box.style.cssText = boxStyle(pad(r.box, 5), size);
        box.scrollIntoView({ block: "nearest", behavior: motion() ? "smooth" : "auto" });
      }
    } catch { /* no box: fine */ }
  });
}
const pad = (b, p) => [b[0] - p, b[1] - p, b[2] + p, b[3] + p];

/* Old-style writing: a pen inks the new page word by word, as a scribe copying a palm-leaf
   manuscript into a book, while the block being copied glows on the scan. Pure display: the
   OCR has already finished this page, so it costs nothing, and Motion off skips it. */
function penWrite(scanEl, textEl) {
  cancelAnimationFrame(textEl._pen);
  const words = $$(".w", textEl), paras = $$("p[data-p]", textEl);
  if (!words.length) return;
  textEl.classList.add("writing");
  const nib = document.createElement("div"); nib.className = "nib";
  nib.innerHTML = `<svg viewBox="0 0 24 24"><path d="M3 21l3.5-1 11-11-2.5-2.5-11 11z"/><path d="M14 6.5l3.5-3.5 3 3-3.5 3.5"/></svg>`;
  textEl.appendChild(nib);
  const total = Math.min(6000, Math.max(2500, words.length * 24)), t0 = performance.now();
  let shown = 0, curP = -1;
  const step = t => {
    if (!textEl.isConnected) return;
    const n = Math.min(words.length, Math.ceil((t - t0) / total * words.length));
    for (; shown < n; shown++) words[shown].classList.add("inked");
    const last = words[Math.max(0, shown - 1)], p = last.closest("p");
    paras.forEach(x => { if (x.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING) x.classList.add("inked-all"); });
    if (+p.dataset.p !== curP) {
      $$(".blk.writing", scanEl).forEach(b => b.classList.remove("writing"));
      curP = +p.dataset.p; $$(`.blk[data-p="${curP}"]`, scanEl).forEach(b => b.classList.add("writing"));
    }
    const r = last.getBoundingClientRect(), base = textEl.getBoundingClientRect();
    nib.style.transform = `translate(${r.right - base.left + textEl.scrollLeft}px, ${r.top - base.top + textEl.scrollTop - 14}px)`;
    if (shown < words.length) textEl._pen = requestAnimationFrame(step);
    else {
      textEl.classList.remove("writing"); paras.forEach(x => x.classList.add("inked-all"));
      $$(".blk.writing", scanEl).forEach(b => b.classList.remove("writing"));
      nib.classList.add("lift"); setTimeout(() => nib.remove(), 600);
    }
  };
  textEl._pen = requestAnimationFrame(step);
}

/* ---------- live reading ---------- */
function renderLive() {
  state.live = state.live || { follow: true, shown: 0, latest: 0, reading: 0, readingImg: null, since: null, offset: 0, avg: 0 };
  $("#tabBody").innerHTML = `
    <div class="studio-bar">
      <div class="pg-nav"><button id="lvPrev" title="Previous read page">${ic("prev")}</button><b id="lvTitle">Page –</b><button id="lvNext" title="Next read page">${ic("next")}</button></div>
      <span class="sub grow" id="lvSub"></span>
      <label class="switch" title="Jump to each page as soon as it is read"><input type="checkbox" id="lvFollow"><span></span> Follow live</label>
      ${textTools()}
      <div class="row" id="liveBtns">${liveButtons()}</div>
    </div>
    <div class="studio">
      <div class="scan-col"><div class="col-h"><span class="cap">Original scan</span><span class="tiny muted grow" id="lvScanNote"></span>${zoomTools()}</div>
        <div class="scan zoomable" id="lvScan"><div class="none">The scan of each page appears here as soon as it is read.</div></div></div>
      <div class="text-col ${prefs.text_paper ? "paper" : ""}" id="lvCol"><div class="col-h"><span class="cap">Emerging Unicode text · <span class="te">పునర్నవ</span></span><span class="tiny muted" id="lvChars"></span></div>
        <div class="text plain" id="lvText"><p class="muted">Its text appears here, beside it. Hover a paragraph to see where it is on the scan.</p></div>
        <div class="gloss" id="lvGloss"></div></div>
    </div>`;
  $("#below").innerHTML = `
    <details class="pages-panel" ${state.live.gridOpen ? "open" : ""}><summary>All pages · colour shows speed: teal fast, saffron slow. Click a read page to open it.</summary>
      <div class="pages-grid" id="pgrid"></div></details>
    <details class="logbox"><summary>Log</summary><pre class="ticker" id="ticker"></pre></details>`;
  $(".pages-panel").ontoggle = e => { state.live.gridOpen = e.target.open; };
  initZoomable($("#lvScan"));
  $("#tele").innerHTML = liveTeleHtml();
  sweepIn($("#tele"));
  bindTextTools();
  $$("[data-act]").forEach(el => el.onclick = () => act2(el.dataset.act));
  const sb = $("#stopLive"); if (sb) sb.onclick = () => api("stop_job").then(() => toast("Stopping after this page…"));
  const sn = $("#stopNow"); if (sn) sn.onclick = stopNow;
  $("#lvFollow").checked = state.live.follow;
  $("#lvFollow").onchange = e => { state.live.follow = e.target.checked; if (state.live.follow && state.live.latest) showLivePage(state.live.latest, false); };
  const step = dir => {
    const done = state.live.done || [], i = done.indexOf(state.live.shown);
    const p = done[Math.max(0, Math.min(done.length - 1, (i < 0 ? done.length : i) + dir))];
    if (p) { state.live.follow = false; $("#lvFollow").checked = false; showLivePage(p, false); }
  };
  $("#lvPrev").onclick = () => step(-1); $("#lvNext").onclick = () => step(1);
  state.live.shown = 0;
  refreshLive();
}
function liveButtons() {
  const b = state.book;
  if (isRunning("ocr")) return `<button id="stopLive" title="Finish the page being read, then stop. Nothing is lost.">${ic("stop")} Stop after this page</button><button id="stopNow" class="danger" title="Stop at once. The page being read is dropped and read again when you continue.">${ic("stop")} Stop now</button>`;
  if (b.ocr_done >= b.pages && b.pages) {
    const next = !b.cleaned ? `<button data-act="autofix" class="primary">Next: auto-clean</button>`
      : !b.flagged ? `<button data-act="flag" class="primary">Next: find errors</button>`
      : b.flags_open ? `<button data-act="review" class="primary">Next: review ${fmt(b.flags_open)} words</button>` : "";
    return `<span class="pill ok">${ic("check")} All ${b.pages} pages read</span>${next}`;
  }
  return `<button class="primary" data-act="ocr">${ic("play")} ${b.ocr_done ? "Continue reading" : "Start reading"}</button><button data-act="ocr-pick" title="Read only some pages, e.g. 1-5, 12, 20-30">Choose pages…</button>${b.ocr_done ? "" : `<button data-act="ocr-test">Test 5 pages</button>`}`;
}
async function refreshLive() {
  if (!$("#pgrid")) return;
  const S = state.live;
  const L = await api("live", state.current, S.latest, S.reading);
  if (!$("#pgrid") || state.live !== S) return;
  const running = L.job.running && L.job.book === state.current && L.job.kind === "ocr";
  const pct = L.pages ? Math.round(100 * L.done.length / L.pages) : 0;
  $("#ringArc").style.strokeDashoffset = 351.9 * (1 - pct / 100);
  $("#ringPct").textContent = pct + "%";
  countUp($("#lsPages"), L.done.length, 500);
  const secs = L.timing.map(t => t.seconds);
  const recent = secs.slice(-10).sort((a, b) => a - b);
  S.avg = recent.length ? recent[Math.floor(recent.length / 2)] : 0;           // median: one odd page doesn't skew it
  $("#lsSpeed").textContent = S.avg ? dur(S.avg) : "–";
  $("#lsEta").textContent = S.avg ? dur((L.pages - L.done.length) * S.avg) : "–";
  countUp($("#lsAks"), L.aksharas, 700);
  // page grid
  const sp = Object.fromEntries(L.timing.map(t => [t.page, t.seconds]));
  const med = secs.length ? [...secs].sort((a, b) => a - b)[Math.floor(secs.length / 2)] : 1;
  const done = new Set(L.done), grid = $("#pgrid");
  S.done = L.done;
  if (grid.children.length !== L.pages) grid.innerHTML = Array.from({ length: L.pages }, (_, i) => `<div class="pg" data-p="${i + 1}"></div>`).join("");
  $$(".pg", grid).forEach(el => {
    const p = +el.dataset.p, s = sp[p];
    const cls = ["pg", done.has(p) ? "done" : "", running && p === L.reading ? "now" : "", p === S.shown ? "shown" : ""].join(" ").trim();
    if (el.className !== cls) el.className = cls;
    if (done.has(p)) { const r = Math.min(2, (s || med) / med); el.style.setProperty("--c", `hsl(${Math.round(130 - 95 * (r - .5) / 1.5)} 40% 42%)`); }
    el.title = `${pageName(p)}${s ? ` · ${dur(s)}` : done.has(p) ? "" : running && p === L.reading ? " · being read" : " · not read yet"}`;
    el.onclick = () => {
      if (done.has(p)) { S.follow = false; $("#lvFollow").checked = false; showLivePage(p, false); }
      else if (running && p === L.reading) { S.hold = 0; S.follow = true; $("#lvFollow").checked = true; showReadingPage(p); }
    };
  });
  // the page being read right now
  if (running && L.reading) {
    if (L.reading !== S.reading) { S.reading = L.reading; S.readingImg = L.reading_image || null; S.seen = L.now; }
    // the scan's file time marks the start, unless the scan was made in an earlier run
    const stale = !L.reading_since || L.now - L.reading_since > Math.max(900, 4 * S.avg);
    S.since = stale ? S.seen : L.reading_since; S.offset = L.now ? L.now - Date.now() / 1000 : 0;
    S.preview = L.reading_blocks || null;
  } else { S.reading = 0; S.since = null; }
  renderNow(running);
  if (S.shownReading && S.shown === S.reading) renderPreview();
  // the scan and text below always belong to the same page.
  // While reading: show the page in progress; when it finishes, the pen writes its text beside
  // that same scan, holds a moment, then moves on to the next page being read.
  const justDone = S.prevLatest !== undefined && L.latest && L.latest !== S.prevLatest;
  S.prevLatest = L.latest || 0;
  if (L.latest) S.latest = L.latest;
  if (S.follow) {
    if (justDone) { S.hold = Date.now() + Math.min(30000, Math.max(6000, 400 * S.avg)); showLivePage(L.latest, true); }
    else if (Date.now() > (S.hold || 0) || !S.shown) {
      if (running && S.reading) { if (S.shown !== S.reading || !S.shownReading) showReadingPage(S.reading); }
      else if (S.latest && (S.shown !== S.latest || S.shownReading)) showLivePage(S.latest, false);
    }
  } else if (!S.shown && L.done.length) showLivePage(S.latest || L.done[L.done.length - 1], false);
  if (state.stats && L.page_aksharas) state.stats.page_aksharas = L.page_aksharas;
  renderStrip({ done: L.done.length, aksharas: L.aksharas, avg: S.avg, reading: running ? L.reading : 0 });
  if ($("#lvSpeed")) $("#lvSpeed").innerHTML = speedChart(L.timing, L.pages);
  if ($("#lvLanes")) $("#lvLanes").innerHTML = lanesHtml(state.book, { done: L.done.length, running });
  $("#ticker").textContent = (L.job.book === state.current ? L.job.log : []).slice(-14).join("\n");
  $("#ticker").scrollTop = 1e6;
  $("#liveBtns").innerHTML = liveButtons();
  $$("#liveBtns [data-act]").forEach(el => el.onclick = () => act2(el.dataset.act));
  const sb = $("#stopLive"); if (sb) sb.onclick = () => api("stop_job").then(() => toast("Stopping after this page…"));
  const sn = $("#stopNow"); if (sn) sn.onclick = stopNow;
}
function renderNow(running) {
  const S = state.live, el = $("#now");
  if (!el) return;
  clearInterval(S.tick);
  const b = state.book;
  if (!running || !S.reading) {
    $("#nowClock").textContent = clock((b.timing || []).reduce((a, t) => a + (t.seconds || 0), 0));
    $("#nowCap").textContent = b.ocr_done >= b.pages && b.pages ? "All pages read" : "Not reading";
    $("#nowCap").className = "cap" + (b.ocr_done >= b.pages && b.pages ? " ok" : "");
    el.innerHTML = `<div class="now-idle tiny">${b.ocr_done >= b.pages && b.pages ? "Total reading time for the book." : `Reading time so far.${b.ocr_done ? " Continue any time: finished pages are kept." : ""}`}</div>`;
    return;
  }
  $("#nowCap").textContent = `Reading · page ${S.reading}`;
  $("#nowCap").className = "cap";
  el.innerHTML = `<div class="now-mini">
      <div class="now-thumb">${S.readingImg ? `<img src="${S.readingImg}" alt="">` : ""}<div class="sweep"></div></div>
      <div class="grow"><div class="now-bar"><i id="nowBar"></i></div><div class="tiny muted" id="nowTxt"></div></div></div>`;
  const tick = () => {
    if (!$("#nowBar")) return clearInterval(S.tick);
    const el2 = S.since ? Date.now() / 1000 + S.offset - S.since : 0;
    const k = S.avg ? Math.min(0.97, el2 / S.avg) : 0;
    $("#nowBar").style.width = (S.avg ? 100 * k : 8) + "%";
    $("#nowClock").textContent = clock(el2);
    moveReadLine();
    $("#nowTxt").textContent = !S.avg ? `${clock(el2)} on this page so far` : el2 < S.avg
      ? `about ${dur(S.avg - el2)} left on this page (estimate)` : `longer than usual: a dense page`;
  };
  tick(); S.tick = setInterval(tick, 1000);
}
async function showReadingPage(p) {
  // the page OCR is working on right now: its full scan on the left, a "being read" card on the right
  const S = state.live; S.shown = p; S.shownReading = true;
  $$("#pgrid .pg.shown").forEach(x => x.classList.remove("shown")); $(`#pgrid .pg[data-p="${p}"]`)?.classList.add("shown");
  $("#lvTitle").textContent = `Page ${p} / ${state.book.pages}`;
  $("#lvSub").textContent = "being read now · paragraphs appear as they are read";
  if ($("#lvGloss")) $("#lvGloss").innerHTML = "";
  $("#lvText").classList.remove("writing");
  $("#lvText").innerHTML = `<div class="reading-card">
      <svg class="leaf big" viewBox="0 0 240 26" aria-hidden="true"><rect x="1" y="2" width="238" height="22" rx="11"/>
        <circle cx="40" cy="13" r="2.2"/><circle cx="200" cy="13" r="2.2"/>
        <path class="etch" d="M14 9 H232"/><path class="etch e2" d="M14 13 H34 M46 13 H194 M206 13 H230"/><path class="etch e3" d="M14 17 H226"/></svg>
      <div class="rc-title">Reading page ${p}…</div>
      <div class="rc-time" id="rcTime">starting…</div>
      <div class="now-bar rc-bar"><i id="rcBar"></i></div>
      <div class="small muted" id="rcNote">Finding the paragraphs on the page…</div>
      ${S.latest ? `<button class="rc-last" id="rcLast">${ic("prev")} Meanwhile, see page ${S.latest}, the last one read</button>` : ""}
      <div class="draft" id="rcDraft"></div>
      <div class="skel" id="rcSkel"><i style="width:92%"></i><i style="width:86%"></i><i style="width:95%"></i><i style="width:70%"></i><i style="width:90%"></i><i style="width:82%"></i></div>
    </div>`;
  S.drafted = 0;
  const last = $("#rcLast");
  if (last) last.onclick = () => { S.follow = false; $("#lvFollow").checked = false; showLivePage(S.latest, false); };
  $("#lvScan").innerHTML = S.readingImg ? `<div class="sv reading"><img src="${S.readingImg}" alt=""></div>` : `<div class="none">Loading the scan of page ${p}…</div>`;
  const img = await api("page_image", state.current, p);
  if (!$("#lvScan") || S.shown !== p || !S.shownReading) return;
  if (img) $("#lvScan").innerHTML = `<div class="sv reading"><img src="${img}" alt="Page ${p}"><div class="read-line" id="readLine"></div></div>`;
  S.drafted = 0; if ($("#rcDraft")) $("#rcDraft").innerHTML = "";
  renderPreview();
  moveReadLine();
}
function renderPreview() {
  if (!state.live) return;                 // another book was opened meanwhile
  // paragraphs appear as the reader finishes them; their boxes on the scan show what is done
  const S = state.live, P = S.preview, sv = $("#lvScan .sv.reading"), draft = $("#rcDraft");
  if (!P || !draft) return;
  const W = P.width || 1, H = P.height || 1, next = (P.reading || [])[0];
  const read = P.blocks.filter(b => b.text);
  const todo = P.blocks.filter(b => b.text == null && (P.reading || []).includes(b.order)).length;
  if (sv) {
    sv.classList.add("mapped");
    $$(".pv", sv).forEach(x => x.remove());
    sv.insertAdjacentHTML("beforeend", P.blocks.map(b => {
      const [x0, y0, x1, y1] = b.rect, cls = b.text ? "done" : b.order === next ? "now" : (P.reading || []).includes(b.order) ? "todo" : "skip";
      return `<div class="pv ${cls}" style="left:${100 * x0 / W}%;top:${100 * y0 / H}%;width:${100 * (x1 - x0) / W}%;height:${100 * (y1 - y0) / H}%"></div>`;
    }).join(""));
  }
  const total = read.length + todo;
  $("#rcNote").textContent = !total ? "Finding the paragraphs on the page…"
    : todo ? `${read.length} of ${total} paragraphs read · a first draft, tidied up when the page is done`
      : "Every paragraph read · tidying up the page…";
  if (read.length < S.drafted) { draft.innerHTML = ""; S.drafted = 0; }
  draft.insertAdjacentHTML("beforeend", read.slice(S.drafted).map(b =>
    `<p class="${motion() ? "fresh" : ""}${/title|header/i.test(b.label) ? " h" : ""}">${esc(b.text.replace(/^#+\s*/, ""))}</p>`).join(""));
  S.drafted = read.length;
  const sk = $("#rcSkel"); if (sk) sk.style.display = total && !todo ? "none" : "";
  if (sv && S.drafted) $("#readLine")?.classList.add("hide");
}
function moveReadLine() {
  if (!state.live) return;                 // another book was opened meanwhile
  // an estimate only: OCR reports no position, so the line follows elapsed time / typical page time
  const S = state.live, el = $("#readLine");
  if (!S.since) return;
  const t = Date.now() / 1000 + S.offset - S.since;
  const k = S.avg ? Math.min(0.97, t / S.avg) : 0.5;
  if ($("#rcTime")) {
    $("#rcTime").textContent = !S.avg ? `${clock(t)} so far` : t < S.avg
      ? `${clock(t)} so far · about ${dur(S.avg - t)} to go` : `${clock(t)} so far · a dense page, taking longer than usual`;
    const P = S.preview, n = P ? P.blocks.filter(b => b.text).length : 0, all = P ? n + (P.reading || []).filter(o => !P.blocks.find(b => b.order === o && b.text)).length : 0;
    $("#rcBar").style.width = (all ? 100 * n / all : S.avg ? 100 * k : 8) + "%";
  }
  if (!el) return;
  el.style.top = (100 * k) + "%";
  el.parentElement.style.setProperty("--k", (100 * k) + "%");
}
async function showLivePage(p, reveal) {
  const S = state.live; S.shown = p; S.shownReading = false;
  $$("#pgrid .pg.shown").forEach(x => x.classList.remove("shown")); $(`#pgrid .pg[data-p="${p}"]`)?.classList.add("shown");
  const C = await api("compare", state.current, p, true);
  if (!$("#lvScan") || S.shown !== p) return;
  $("#lvTitle").textContent = `${pageName(C.number || p)} / ${state.book.pages}`;
  $("#lvSub").textContent = [C.raw ? "raw OCR text, before auto-clean" : "cleaned text", S.follow && p === S.latest ? "just read" : ""].filter(Boolean).join(" · ");
  const chars = (C.paragraphs || []).reduce((a, x) => a + (x.text || "").length, 0);
  if ($("#lvChars")) $("#lvChars").textContent = chars ? `${fmt(chars)} characters` : "";
  if ($("#lvScanNote")) $("#lvScanNote").textContent = `${(C.blocks || []).length} blocks found`;
  renderPair($("#lvScan"), $("#lvText"), C, { reveal });
  if (reveal && motion()) flyLetters((C.paragraphs || []).map(x => x.text || "").join(" "));
  showGlossary(p);
}

/* ---------- words + dictionary card ---------- */
function wordsHtml(text, tokens, marks = {}, range = null) {
  // marks: start -> class (flag-high/flag-low/fixed/sel); range: {start,end,cls} wraps a whole flagged span
  if (range) {
    const inR = t => t.start >= range.start && t.end <= range.end;
    return wordsHtml(text.slice(0, range.start), tokens.filter(t => t.end <= range.start), marks)
      + `<span class="w ${range.cls}" data-w="${esc(text.slice(range.start, range.end))}" data-s="${range.start}">${esc(text.slice(range.start, range.end))}</span>`
      + wordsHtml(text.slice(range.end), tokens.filter(t => t.start >= range.end && !inR(t)).map(t => ({ ...t, start: t.start - range.end, end: t.end - range.end })), {})
        .replace(/data-s="(\d+)"/g, (_, n) => `data-s="${+n + range.end}"`);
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
function dictCard(L, { compareTo, onUse, typed } = {}) {
  const ref = compareTo ? new Set(compareTo) : null;
  return `<div class="dict rv-card">
    <div class="row"><div class="word grow">${esc(L.word)}</div><button class="ghost small copy-w" title="Copy this word (Ctrl+C)">Copy</button><span class="status-badge ${L.status}">${STATUS[L.status]}</span></div>
    ${typed ? `<div class="sec typed"><h5>Change this word</h5><div class="fix-row"><input class="te" id="dFix" value="${esc(L.word)}" spellcheck="false" aria-label="Correct word"><button class="primary" id="dFixGo">Replace</button></div>
      <label class="tiny muted fix-all"><input type="checkbox" id="dFixAll" ${state.book?.cleaned ? "" : "disabled"}> every “${esc(L.word)}” in the book${state.book?.cleaned ? (L.in_book > 1 ? ` (${L.in_book}×)` : "") : " (after auto-clean)"}</label></div>` : ""}
    <div class="aks">${L.aksharas.map((a, i) => `<span class="ak ${ref && !ref.has(a) ? "diff" : ""}" style="animation-delay:${i * 40}ms">${esc(a)}</span>`).join("")}</div>
    ${L.stem ? `<div class="sec"><h5>Breakdown</h5><span class="te" style="font-size:17px">${esc(L.stem.stem)}</span> <span class="muted">+</span> <span class="pill blue te" style="font-size:14px">${esc(L.stem.ending)}</span></div>` : ""}
    <div class="sec"><h5>Found in</h5>${L.sources.length ? `<div class="row">${L.sources.map(s => `<span class="pill ok">${esc(s)}</span>`).join("")}</div>` : `<span class="small muted">no word list${L.in_book ? `, but appears ${L.in_book}× in this book` : ""}</span>`}</div>
    ${L.correction ? `<div class="sec"><h5>You fixed this before</h5><span class="pill high te">${esc(L.word)} → ${esc(L.correction)}</span></div>` : ""}
    <div class="sec"><h5>Nearest dictionary words${onUse ? ` <span class="tiny muted">· choose one, then confirm to replace</span>` : ""}</h5>${L.nearest.length ? `<div class="near">${L.nearest.map(n => `<button data-use="${esc(n)}" title="${onUse ? "Choose this, then confirm" : "Look up"}">${esc(n)}</button>`).join("")}</div><div class="use-ask" hidden></div>` : `<span class="small muted">none within one akshara</span>`}</div>
    <div class="sec"><h5>Meaning</h5>${L.meanings.length ? L.meanings.map(m => `<div class="mean"><b>${esc(m.dict)}</b>${esc(m.text)}</div>`).join("") : `<span class="small muted">No meanings dictionary loaded.</span>`}</div>
    <div class="sec row"><button id="dApprove" ${L.status === "known" ? "disabled" : ""}>${ic("plus")} Add to my lexicon</button></div>
  </div>`;
}
function bindDict(root, L, { onUse, confirm } = {}) {
  $$("[data-use]", root).forEach(b => b.onclick = () => {
    if (!onUse) return showLookup(root, b.dataset.use);
    if (!confirm) return onUse(b.dataset.use);
    $$("[data-use]", root).forEach(x => x.classList.toggle("picked", x === b));
    const ask = $(".use-ask", root);
    ask.hidden = false;
    ask.innerHTML = `<span>Replace <b class="te">${esc(L.word)}</b> with <b class="te">${esc(b.dataset.use)}</b>?</span>
      <button class="primary small" id="useYes">Replace</button><button class="ghost small" id="useNo">Cancel</button>`;
    $("#useYes", ask).onclick = () => onUse(b.dataset.use);
    $("#useNo", ask).onclick = () => { ask.hidden = true; b.classList.remove("picked"); };
    $("#useYes", ask).focus();
  });
  const fx = $("#dFix", root);
  if (fx && onUse) {
    const go = () => {
      const v = fx.value.trim();
      if (!v || v === L.word) { fx.focus(); fx.select(); return; }
      onUse(v, $("#dFixAll", root)?.checked);
    };
    $("#dFixGo", root).onclick = go;
    fx.onkeydown = e => { if (e.key === "Enter") go(); e.stopPropagation(); };
  }
  const a = $("#dApprove", root);
  if (a) a.onclick = async () => { await api("approve_word", L.word); toast(`“${L.word}” added to your lexicon`); a.disabled = true; };
}
async function showLookup(root, word, opts = {}) {
  root.innerHTML = `<div class="dict"><div class="skeleton" style="height:28px;width:60%"></div><div class="skeleton" style="height:120px;margin-top:12px"></div></div>`;
  const L = await api("lookup", word, state.current || "");
  root.innerHTML = dictCard(L, opts); bindDict(root, L, opts);
  const cp = $(".copy-w", root); if (cp) cp.onclick = () => copyText(L.word);
}

async function replaceInCompare(C, word, at, value, everywhere = false) {
  // only on the user's click: swaps this one word in the page text, with Undo
  try {
    if (everywhere) {
      if (!await confirmBox("Replace in the whole book?", `Every “${esc(word)}” in the book becomes “${esc(value)}”. To undo, replace it back the same way.`, "Replace all", false)) return;
      const r = await api("replace_everywhere", state.current, word, value);
      await loadCompare(); toast(`Replaced ${r.count} × “${word}” with “${value}”`); return;
    }
    const r = await api("replace_word", state.current, C.page, at.para, at.start, word, value);
    await loadCompare();
    toast(`Replaced “${word}” with “${value}”`, { label: "Undo", run: async () => {
      await api("replace_word", state.current, C.page, r.para, r.start, r.new, r.old); await loadCompare(); toast("Undone"); } });
  } catch (e) { toast(e.message); }
}

/* ---------- read & compare ---------- */
async function renderCompare() {
  const b = state.book;
  $("#tabBody").innerHTML = `<div class="cmp-nav"><button id="cPrev">${ic("prev")}</button>
    <span class="small">Page <b id="cNum">${state.cmpPage}</b> / <span id="cTot">…</span></span>
    <input type="range" id="cRange" min="1" max="${Math.max(1, b.ocr_done)}" value="${state.cmpPage}"><button id="cNext">${ic("next")}</button>
    <span class="small muted" id="cPrinted"></span>
    <button id="cPic" class="ghost" title="Keep this page as a picture only (covers, artwork), or read it as text">${ic("page")} Keep as picture</button>
    <button id="cReread" class="ghost" title="Read this page again with the latest OCR fixes">${ic("undo")} Read this page again</button></div>
    <div class="lg"><span><span class="w unknown">ఉదా</span> not in dictionary</span><span><span class="w inflected">ఉదా</span> known + ending</span>
      <span><span class="w flag-high">ఉదా</span> flagged high</span><span><span class="w flag-low">ఉదా</span> flagged low</span><span><span class="w fixed">ఉదా</span> fixed</span><span>· click a word: it is outlined on the scan and looked up</span></div>
    <div class="cmp"><div class="pane"><div class="col-h"><span class="cap grow">Original scan</span>${zoomTools()}</div>
        <div class="scan zoomable" id="cScan"><div class="skeleton" style="height:520px"></div></div></div>
      <div class="pane"><div class="col-h"><span class="cap grow">Text · click a word to check or change it</span>${textTools(false)}</div>
        <div class="text" id="cText"><div class="skeleton" style="height:300px"></div></div></div>
      <div class="pane dict-pane" id="cDict"><div class="dict"><p class="small muted">Click a word in the text to see its dictionary check, or to type a correction.</p></div></div></div>`;
  initZoomable($("#cScan")); bindTextTools($(".cmp"));
  $("#cScan").addEventListener("click", () => $("#cDict").classList.remove("open"));
  const go = p => { state.cmpPage = Math.max(1, Math.min(p, +$("#cRange").max)); loadCompare(); };
  $("#cPrev").onclick = () => go(state.cmpPage - 1); $("#cNext").onclick = () => go(state.cmpPage + 1);
  $("#cReread").onclick = () => state.cmp && rereadPages([state.cmp.number || state.cmp.page]);
  $("#cPic").onclick = () => state.cmp && togglePicture(state.cmp.number || state.cmp.page);
  $("#cRange").oninput = e => { $("#cNum").textContent = e.target.value; };
  $("#cRange").onchange = e => go(+e.target.value);
  loadCompare();
}
async function loadCompare() {
  if (!state.book.ocr_done) { $("#cText").innerHTML = `<p class="muted">Nothing read yet. Start reading first.</p>`; $("#cScan").innerHTML = ""; return; }
  const C = await api("compare", state.current, state.cmpPage);
  state.cmp = C;
  $("#cNum").textContent = C.number || C.page; $("#cTot").textContent = C.pages;
  $("#cPrinted").textContent = printedNote(C.number || C.page);
  const isPic = (state.book.picture_pages || []).includes(C.number || C.page);
  $("#cPic").innerHTML = `${ic("page")} ${isPic ? "Read as text instead" : "Keep as picture"}`; $("#cRange").max = C.pages; $("#cRange").value = C.page;
  const byPara = {};
  C.flags.forEach(f => { (byPara[f.para] ||= {})[f.start] = f.decision ? "fixed" : f.priority === "high" ? "flag-high" : "flag-low"; });
  renderPair($("#cScan"), $("#cText"), C, { marks: byPara, onWord: (w, at) => ($("#cDict").classList.add("open"), showLookup($("#cDict"), w, { onUse: (v, all) => replaceInCompare(C, w, at, v, all), confirm: true, typed: true })) });
  const P = C.proofread;
  if (P && P.changes) {
    const acc = P.changes.filter(c => c.status === "accepted"), rej = P.changes.filter(c => c.status !== "accepted");
    $("#cText").insertAdjacentHTML("beforeend", `<div class="panel proof"><h3>Proofreader on this page <span class="pill">${acc.length} applied</span> <span class="pill">${rej.length} refused</span> <span class="tiny muted">${P.seconds}s</span></h3>
      ${P.changes.length ? `<table>${P.changes.map(c => `<tr class="${c.status}"><td class="te">${esc(c.old)}</td><td>→</td><td class="te">${esc(c.new)}</td><td class="small">${c.status === "accepted" ? "applied" : "refused: " + esc(c.reason)}</td></tr>`).join("")}</table>` : '<p class="small muted">No changes proposed.</p>'}
      <p class="tiny muted">Applied changes are already in the text; the OCR's own reading is kept in the page JSON.</p></div>`);
  }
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

/* ================= review ================= */
let rv = null;
const rvView = { page: false, lens: true };          // whole page vs block crop; magnifier on/off
async function openReview(highOnly = false) {
  let list = await api("review_list", state.book.id, "open");
  if (highOnly) list = list.filter(f => f.priority === "high");
  rv = { list, i: 0, editing: false, item: null, total: list.length, decided: 0, undo: [], pageImg: {} };
  const el = document.createElement("div"); el.className = "review"; el.id = "review";
  document.body.appendChild(el);
  document.addEventListener("keydown", rvKeys);
  await rvShow();
}
function closeReview() { document.removeEventListener("keydown", rvKeys); $("#review")?.remove(); $("#rvHelp")?.remove(); rv = null; openBook(state.current, "overview"); }
function rvCandidates(it) {
  const seen = new Set([it.word]), out = [];
  for (const w of [...(it.suggestions || []), ...(it.lookup?.nearest || [])]) if (w && !seen.has(w)) { seen.add(w); out.push(w); }
  return out.slice(0, 5);
}
async function rvShow() {
  const el = $("#review");
  const open = rv.list.filter(f => !f.decision);
  const top = `<div class="rv-top"><button id="rvBack">${ic("prev")} Back</button><span class="title">${esc(state.book.title)}</span><span class="grow"></span>
    <span class="small muted">${rv.list.length ? `${Math.min(rv.i + 1, rv.list.length)} / ${rv.list.length}` : ""}</span>
    <span class="pill high">${open.filter(f => f.priority === "high").length} high</span><span class="pill">${open.length} open</span>
    <button class="ghost" id="rvHigh" title="Show only high-priority">High only</button>
    <button class="ghost" id="rvSkip" title="Close words without reviewing them">Skip…</button>
    <button class="ghost" id="rvHelpBtn" title="Keyboard shortcuts (?)">${ic("help")}</button></div>
    <div class="rv-prog"><i style="width:${rv.total ? 100 * rv.decided / rv.total : 0}%"></i></div>`;
  const wire = () => { $("#rvBack").onclick = closeReview; $("#rvHelpBtn").onclick = rvHelp;
    $("#rvSkip").onclick = () => skipReviewDialog(rv?.item?.page); };
  if (rv.i >= rv.list.length) {
    rv.loading = false; rv.item = null;
    el.innerHTML = top + `<div class="rv-body"><div class="done-msg"><div class="big">అయిపోయింది!</div>
      <p>No more words to review here.</p><p class="muted small">Next: “Finish” teaches your lexicon, then publish.</p>
      <p><button class="primary" id="rvDone">Back to book</button> ${rv.undo.length ? `<button id="rvUndoEnd">${ic("undo")} Undo last</button>` : ""}</p></div></div><div></div>`;
    $("#rvUndoEnd") && ($("#rvUndoEnd").onclick = rvUndo);
    wire(); $("#rvDone").onclick = closeReview; $("#rvHigh").onclick = closeReview;
    if (rv.decided) confetti();
    return;
  }
  const f = rv.list[rv.i];
  if (!el.innerHTML) el.innerHTML = top + `<div class="rv-body"><div class="skeleton" style="height:300px"></div></div><div></div>`;
  rv.loading = true; rv.item = null;           // keys are ignored until this word is on screen
  const item = await api("review_item", state.book.id, f.id);
  if (!rv || rv.list[rv.i]?.id !== f.id) return;   // user moved on meanwhile
  rv.item = item; rv.scan = item.scan; rv.box = item.scan?.box || null; rv.exact = !!item.scan?.exact;
  const it = item;
  const at = it.paragraph.slice(it.start, it.end) === it.word ? it.start : it.paragraph.indexOf(it.word);
  const paraHtml = at >= 0
    ? wordsHtml(it.paragraph, it.tokens, {}, { start: at, end: at + it.word.length, cls: it.priority === "high" ? "flag-high" : "flag-low" })
    : esc(it.paragraph);
  const cands = rvCandidates(it);
  const many = it.count > 1;
  el.innerHTML = top + `
    <div class="rv-body">
      <div class="rv-scan rv-card">
        <div class="scan" id="rvScan"></div>
        <div class="lens" id="rvLens" ${rvView.lens ? "" : "hidden"}><div class="lens-box"></div></div>
        <div class="scan-tools"><button class="ghost small" id="rvPage">${ic("page")} ${rvView.page ? "Show the paragraph" : "Show whole page"} <kbd>P</kbd></button>
          <button class="ghost small" id="rvLensBtn">${ic("zoom")} ${rvView.lens ? "Hide" : "Show"} magnifier <kbd>Z</kbd></button>
          <span class="tiny muted grow" id="rvBoxNote"></span></div>
      </div>
      <div class="rv-card"><div class="para" id="para">${paraHtml}</div>
        <div class="meta"><span class="pill ${it.priority === "high" ? "high" : ""}">${it.priority}</span>
          <span>${(REASONS[it.reason] || [it.reason])[0]}</span><span>· page ${it.page}${printedNote(it.page) ? ` (${printedNote(it.page)})` : ""}</span>${many ? `<span>· ${it.count} times in this book</span>` : ""}<span class="grow"></span>
          <button id="editPara" class="ghost small">${ic("edit")} Edit paragraph <kbd>E</kbd></button></div>
        ${(it.proofread || []).length ? `<p class="small" style="margin-top:10px">Proofreader in this paragraph: ${it.proofread.map(c => `<span class="te">${esc(c.old)} → ${esc(c.new)}</span> <span class="tiny muted">(${c.status === "accepted" ? "applied" : "refused: " + esc(c.reason)})</span>`).join(" · ")}</p>` : ""}
        <p class="tiny muted" style="margin-top:10px">Click any word: it is outlined on the scan and looked up. Wavy underline: not in the dictionary. Dotted: known word + ending.</p></div>
      <div id="rvDict">${dictCard(it.lookup, { onUse: 1 })}</div>
    </div>
    <div class="rv-bar">
      <div class="rv-word"><div class="bigword">${esc(it.word)}</div><div class="tiny muted">${many ? `${it.count}× in this book` : "once in this book"}</div></div>
      <div class="rv-main">
        <div class="choices">${cands.map((sg, k) => `<button class="sg" data-sg="${esc(sg)}" title="Replace with this"><kbd>${k + 1}</kbd>${esc(sg)}</button>`).join("") || `<span class="small muted">No close dictionary word. Type the fix:</span>`}
          <input class="fix" id="fix" placeholder="type the fix… (Enter)">
          <label class="small muted" title="Replace this word everywhere in the book"><input type="checkbox" id="allOcc" ${many ? "" : "disabled"}> whole book</label>
          <button id="rvGo" class="primary" hidden></button></div>
        <div class="choices">
          <button id="aBtn" class="ok-btn">${ic("check")} Correct as is${many ? " (all)" : ""} <kbd>A</kbd></button>
          ${many ? `<button id="iBtn">${ic("ignore")} Ignore all ${it.count} <kbd>I</kbd></button>` : ""}
          <button id="sBtn">${ic("skip")} Skip <kbd>S</kbd></button>
          <span class="grow"></span>
          <button class="ghost" id="pBtn" title="Previous word (←)" ${rv.i ? "" : "disabled"}>${ic("prev")}</button>
          <button class="ghost" id="nBtn" title="Next word (→)">${ic("next")}</button>
          <button class="ghost" id="uBtn" ${rv.undo.length ? "" : "disabled"}>${ic("undo")} Undo <kbd>U</kbd></button>
        </div>
      </div>
    </div>`;
  wire();
  $("#rvHigh").onclick = () => { rv.list = rv.list.filter((x, k) => k < rv.i || x.priority === "high"); rvShow(); };
  rv.pick = null;
  $$("[data-sg]").forEach(b => b.onclick = () => rvPick(b.dataset.sg));
  $("#rvGo").onclick = () => rv.pick && rvDecide("fix", rv.pick);
  bindDict($("#rvDict"), it.lookup, { onUse: rvPick });
  $$("#para .w").forEach(w => w.onclick = () => {
    if (rv.editing) return;
    $$("#para .w.sel").forEach(x => x.classList.remove("sel")); w.classList.add("sel");
    showLookup($("#rvDict"), w.dataset.w, w.classList.contains("flag-high") || w.classList.contains("flag-low") ? { onUse: rvPick } : {});
    rvLocate(w.dataset.w, +w.dataset.s);
  });
  $("#aBtn").onclick = () => rvDecide("approve"); $("#sBtn").onclick = () => rvDecide("skip");
  $("#iBtn") && ($("#iBtn").onclick = () => rvDecide("skip", "", true));
  $("#uBtn").onclick = rvUndo; $("#pBtn").onclick = () => rvMove(-1); $("#nBtn").onclick = () => rvMove(1);
  $("#editPara").onclick = rvEditPara;
  $("#rvPage").onclick = () => { rvView.page = !rvView.page; rvShow(); };
  $("#rvLensBtn").onclick = () => { rvView.lens = !rvView.lens; rvShow(); };
  await rvDrawScan();
  rv.loading = false;
}
async function rvDrawScan() {
  const sc = rv.scan, el = $("#rvScan");
  if (!el) return;
  if (!sc) { el.innerHTML = `<div class="none">No scan image for this page</div>`; $("#rvLens").hidden = true; return; }
  let src = sc.crop, rect = sc.rect;
  if (rvView.page) {
    src = rv.pageImg[sc.page] ||= await api("page_image", state.book.id, sc.page);
    rect = [0, 0, sc.size[0], sc.size[1]];
  }
  if (!$("#rvScan")) return;
  const size = [rect[2] - rect[0], rect[3] - rect[1]];
  const rel = b => [b[0] - rect[0], b[1] - rect[1], b[2] - rect[0], b[3] - rect[1]];
  el.innerHTML = `<div class="sv ${rvView.page ? "whole" : ""}"><img src="${src}" alt="Scan">
    ${sc.line && rv.box ? `<div class="sv-line" style="${boxStyle(rel(sc.line), size)}"></div>` : ""}
    ${rv.box ? `<div class="sv-box spot ${rv.exact ? "" : "approx"}" style="${boxStyle(rel(pad(rv.box, 6)), size)}"></div>` : ""}</div>`;
  $("#rvBoxNote").textContent = !rv.box ? "Could not place this word on the scan." : rv.exact ? "" : "Dashed outline: approximate position.";
  const img = $("img", el);
  const toBox = () => { const b = $(".sv-box", el); if (b) b.scrollIntoView({ block: "center" }); };
  img.complete ? toBox() : img.addEventListener("load", toBox, { once: true });
  const lens = $("#rvLens");
  if (lens && rvView.lens && rv.box) {
    const draw = () => drawLens(lens, src, size, rel(rv.box), img.naturalWidth / size[0]);
    img.complete ? draw() : img.addEventListener("load", draw, { once: true });
  } else if (lens) lens.hidden = true;
}
function drawLens(lens, src, size, box, natScale) {
  lens.hidden = false;
  const W = lens.clientWidth, H = lens.clientHeight, bw = box[2] - box[0], bh = box[3] - box[1];
  const Z = Math.max(1, Math.min((W * 0.7) / Math.max(bw, 1), (H * 0.62) / Math.max(bh, 1), 7));
  const cx = (box[0] + box[2]) / 2, cy = (box[1] + box[3]) / 2;
  lens.style.backgroundImage = `url("${src}")`;
  lens.style.backgroundSize = `${size[0] * Z}px ${size[1] * Z}px`;
  lens.style.backgroundPosition = `${W / 2 - cx * Z}px ${H / 2 - cy * Z}px`;
  const lb = $(".lens-box", lens);
  lb.className = "lens-box" + (rv.exact ? "" : " approx");
  Object.assign(lb.style, { left: W / 2 - bw * Z / 2 - 4 + "px", top: H / 2 - bh * Z / 2 - 4 + "px", width: bw * Z + 8 + "px", height: bh * Z + 8 + "px" });
  void natScale;
}
async function rvLocate(word, start) {
  const it = rv.item; if (!it) return;
  try {
    const r = await api("word_box", state.book.id, it.page, it.para, start, word, rv.scan?.rect || null);
    if (!r || !rv || rv.item !== it) return;
    if (!r.crop) r.crop = rv.scan.crop;                // same block: keep the image we have
    rv.scan = r; rv.box = r.box; rv.exact = r.exact;
    rvDrawScan();
  } catch { /* leave the scan as it is */ }
}
function rvMove(d) {
  if (!rv || rv.loading || rv.busy) return;
  const i = Math.max(0, Math.min(rv.i + d, rv.list.length));
  if (i !== rv.i) { rv.i = i; rvShow(); }
}
async function rvDecide(action, value = "", allOcc = null) {
  // Always act on the word that is actually displayed, never on a stale index.
  if (!rv || rv.loading || rv.busy || !rv.item) return;
  const f = rv.list[rv.i];
  if (!f || f.id !== rv.item.id) return;
  rv.busy = true;
  try {
    const all = allOcc ?? ($("#allOcc")?.checked || false);
    const r = await api("review_decide", state.book.id, f.id, action, value, all);
    const ids = new Set(r.ids || [f.id]);
    // A whole-book replacement changes text on many pages: not undoable from here.
    if (!(action === "fix" && all)) rv.undo.push({ i: rv.i, ids: [...ids], id: f.id, word: f.word, page: rv.item.page, para: rv.item.para, text: rv.item.paragraph, action });
    rv.list.forEach(x => { if (ids.has(x.id)) x.decision = { action, value }; });
    rv.decided += r.decided;
    rv.list = rv.list.filter((x, k) => k <= rv.i || !x.decision);
    rv.i++;
    toast(action === "fix" ? `Fixed → ${value}${all ? " (whole book)" : ""}` : action === "approve" ? `“${f.word}” is correct${ids.size > 1 ? ` (${ids.size} places)` : ""}, learned`
      : all ? `Ignored “${f.word}” in ${ids.size} places` : "Skipped");
    rv.busy = false;
    rvShow();
  } catch (e) { rv.busy = false; toast(e.message); }
}
async function rvUndo() {
  if (!rv || rv.loading || rv.busy) return;
  const u = rv.undo.pop();
  if (!u) return toast("Nothing to undo (whole-book replacements can't be undone here)");
  rv.busy = true;
  try {
    if (u.action === "fix") await api("save_paragraph", state.book.id, u.page, u.para, u.text);
    await api("review_undo", state.book.id, u.ids);
    const f = rv.list.find(x => x.id === u.id) || { id: u.id, word: u.word };
    f.decision = null;
    rv.list.forEach(x => { if (u.ids.includes(x.id)) x.decision = null; });
    rv.list = rv.list.filter(x => x.id !== u.id);
    rv.i = Math.min(u.i, rv.list.length);
    rv.list.splice(rv.i, 0, f);
    rv.decided = Math.max(0, rv.decided - u.ids.length);
    toast(`Undone: “${u.word}”${u.action === "approve" ? " (it stays in your lexicon)" : ""}`);
  } catch (e) { toast(e.message); }
  rv.busy = false; rvShow();
}
function rvEditPara() {
  const p = $("#para"); if (rv.editing) return;
  rv.editing = true; p.textContent = rv.item.paragraph; p.contentEditable = "true"; p.focus();
  $("#editPara").innerHTML = `Save paragraph <kbd>Ctrl+Enter</kbd>`; $("#editPara").onclick = rvSavePara;
}
async function rvSavePara() {
  const it = rv.item;
  await api("save_paragraph", state.book.id, it.page, it.para, $("#para").innerText);
  await api("review_decide", state.book.id, it.id, "skip", "", false);
  rv.undo.push({ i: rv.i, ids: [it.id], id: it.id, word: it.word, page: it.page, para: it.para, text: it.paragraph, action: "fix" });
  rv.editing = false; rv.list[rv.i].decision = { action: "edited" }; rv.decided++; rv.i++;
  toast("Paragraph saved"); rvShow();
}
const RV_KEYS = [["1 – 5", "choose that suggestion"], ["Enter", "replace with the chosen suggestion or the typed fix"], ["A", "correct as is (every place it appears)"],
  ["I", "ignore every place it appears"], ["S", "skip this one"], ["← →", "previous / next word"], ["U  or  Ctrl+Z", "undo"],
  ["E", "edit the whole paragraph"], ["P", "whole page / paragraph view"], ["Z", "magnifier on / off"], ["?", "this help"], ["Esc", "close"]];
function rvHelp() {
  if ($("#rvHelp")) return $("#rvHelp").remove();
  const bg = document.createElement("div"); bg.className = "modal-bg"; bg.id = "rvHelp";
  bg.innerHTML = `<div class="modal"><h3>Review shortcuts</h3><table class="keys-t">${RV_KEYS.map(([k, d]) => `<tr><td><kbd>${k}</kbd></td><td>${d}</td></tr>`).join("")}</table>
    <p class="small muted">Any other key starts typing a fix. With a Telugu keyboard on, click the box first.</p><div class="actions"><button class="primary" id="hOk">Got it</button></div></div>`;
  document.body.appendChild(bg);
  bg.onclick = e => { if (e.target === bg || e.target.id === "hOk") bg.remove(); };
}
function rvPick(v) {
  // choosing a suggestion only selects it; the Replace button (or Enter) changes the text
  if (!rv || !rv.item) return;
  rv.pick = v;
  $$("[data-sg]").forEach(b => b.classList.toggle("picked", b.dataset.sg === v));
  $$("#rvDict [data-use]").forEach(b => b.classList.toggle("picked", b.dataset.use === v));
  const go = $("#rvGo");
  go.hidden = false;
  go.innerHTML = `Replace <span class="te">${esc(rv.item.word)}</span> → <span class="te">${esc(v)}</span>${$("#allOcc")?.checked ? " everywhere" : ""} <kbd>Enter</kbd>`;
}
function rvKeys(e) {
  if (!rv) return;
  if ($("#rvHelp")) { if (e.key === "Escape" || e.key === "?") { e.preventDefault(); $("#rvHelp").remove(); } return; }
  const typing = document.activeElement && (document.activeElement.id === "fix" || document.activeElement.isContentEditable);
  if ((e.key === "z" && (e.ctrlKey || e.metaKey)) && !rv.editing && !typing) { e.preventDefault(); return rvUndo(); }
  if (e.key === "Escape") { if (rv.editing) { rv.editing = false; rvShow(); } else if (typing) document.activeElement.blur(); else closeReview(); return; }
  if (rv.editing) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); rvSavePara(); } return; }
  if (typing) { if (e.key === "Enter") { e.preventDefault(); const v = $("#fix").value.trim(); if (v) rvDecide("fix", v); } return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "?") { e.preventDefault(); return rvHelp(); }
  if (e.key === "ArrowRight") { e.preventDefault(); return rvMove(1); }
  if (e.key === "ArrowLeft") { e.preventDefault(); return rvMove(-1); }
  if (rv.i >= rv.list.length || rv.loading || rv.busy || !rv.item) return;
  const sg = rvCandidates(rv.item), k = e.key.toLowerCase();
  if (/^[1-5]$/.test(e.key) && sg[+e.key - 1]) { e.preventDefault(); rvPick(sg[+e.key - 1]); }
  else if (e.key === "Enter" && rv.pick) { e.preventDefault(); rvDecide("fix", rv.pick); }
  else if (k === "a") { e.preventDefault(); rvDecide("approve"); }
  else if (k === "i" && rv.item.count > 1) { e.preventDefault(); rvDecide("skip", "", true); }
  else if (k === "s") { e.preventDefault(); rvDecide("skip"); }
  else if (k === "e") { e.preventDefault(); rvEditPara(); }
  else if (k === "u") { e.preventDefault(); rvUndo(); }
  else if (k === "p") { e.preventDefault(); rvView.page = !rvView.page; rvShow(); }
  else if (k === "z") { e.preventDefault(); rvView.lens = !rvView.lens; rvShow(); }
  else if (e.key.length === 1) { e.preventDefault(); const fx = $("#fix"); fx.focus(); fx.value += e.key; }
}

/* ================= reading queue ================= */
const Q_STATE = { waiting: "Waiting", reading: "Reading…", cleaning: "Cleaning & finding words…", done: "Done",
  stopped: "Stopped (continues where it was)", error: "Failed" };
async function openQueue() {
  state.view = "queue";
  await loadBooks();
  renderQueue(state.queue, true);
  watchJobs();
}
function renderQueue(q, enter) {
  if (state.view !== "queue" || !q) return;
  state.queue = q;
  const j = state.job || {};
  const rows = q.items.map((it, k) => {
    const b = it.summary || {}, busy = j.running && j.book === it.book;
    const pct = busy && j.total ? Math.round(100 * j.done / j.total) : null;
    return `<div class="q-row ${it.state}" data-b="${it.book}">
      <div class="q-n">${k + 1}</div>
      <div class="grow"><div class="te q-t">${esc(b.title || it.book)}</div>
        <div class="small muted">${b.ocr_done ?? 0}/${b.pages ?? "?"} pages read${it.pages ? ` · pages ${esc(it.pages)}` : ""} · <b class="q-s">${esc(Q_STATE[it.state] || it.state)}</b>${it.error ? ` <span class="err-inline">${esc(it.error)}</span>` : ""}</div>
        ${busy ? `<div class="small muted">${esc(j.message || "")}</div>${pct != null ? `<div class="mini-bar" style="height:5px"><i style="width:${pct}%"></i></div>` : `<div class="indet"><i></i></div>`}` : ""}</div>
      <div class="row">
        <button class="ghost icon" data-up="${it.book}" title="Move up" ${k === 0 ? "disabled" : ""}>↑</button>
        <button class="ghost icon" data-down="${it.book}" title="Move down" ${k === q.items.length - 1 ? "disabled" : ""}>↓</button>
        <button class="ghost" data-pages="${it.book}" title="Read only some pages">Pages…</button>
        <button class="ghost icon" data-rm="${it.book}" title="Remove from the queue" ${busy ? "disabled" : ""}>${ic("close")}</button></div></div>`;
  }).join("");
  const rep = q.report || {}, rb = rep.books || [];
  const report = rb.length ? `<div class="panel q-report"><h3>Last run${rep.started ? ` · started ${esc(rep.started)}` : ""}${rep.updated ? `, last update ${esc(rep.updated)}` : ""}</h3>
    <table class="q-table"><tr><th>Book</th><th>Result</th><th>Pages read</th><th>Hours</th><th>To review</th></tr>
    ${rb.map(r => `<tr><td class="te">${esc(r.title || r.book)}</td><td>${esc(Q_STATE[r.state] || r.state || "")}${r.error ? `: ${esc(r.error)}` : ""}</td>
      <td>${r.pages_read ?? ""}</td><td>${r.hours ?? ""}</td><td>${r.flags_open != null ? `${r.flags_open} (${r.high_open} likely errors)` : ""}</td></tr>`).join("")}</table></div>` : "";
  const notQueued = state.books.filter(b => !q.items.some(it => it.book === b.id) && b.ocr_done < b.pages);
  $("#main").innerHTML = `<div class="${enter ? "view-enter" : ""}">
    <div class="head"><div class="grow"><h2>Reading queue</h2>
      <div class="small muted q-sub">Books are read one after another, then cleaned and their words to review found. Leave the computer on overnight; stopping loses nothing.</div></div>
      <div class="row">${q.running
        ? `<button id="qStop">${ic("stop")} Stop after this page</button>`
        : `<button class="primary" id="qStart" ${q.items.some(it => it.state !== "done") ? "" : "disabled"}>${ic("play")} Start the queue</button>`}</div></div>
    ${q.items.length ? `<div class="panel q-list">${rows}</div>` : `<div class="panel"><p class="muted">The queue is empty. Add books below, or with ⋯ → Add to reading queue in the library.</p></div>`}
    ${notQueued.length ? `<div class="panel"><h3>Add a book</h3><div class="q-add">${notQueued.map(b => `<button class="ghost" data-add="${b.id}">${ic("plus")} <span class="te">${esc(b.title)}</span> <span class="muted small">${b.ocr_done}/${b.pages}</span></button>`).join("")}</div></div>` : ""}
    ${report}</div>`;
  const act = (sel, fn) => $$(sel).forEach(el => el.onclick = async () => { try { renderQueue(await fn(el)); loadBooks(); } catch (e) { toast(e.message); } });
  act("[data-up]", el => api("queue_move", el.dataset.up, -1));
  act("[data-down]", el => api("queue_move", el.dataset.down, 1));
  act("[data-rm]", el => api("queue_remove", el.dataset.rm));
  act("[data-add]", el => api("queue_add", el.dataset.add, ""));
  $$("[data-pages]").forEach(el => el.onclick = () => {
    const it = q.items.find(x => x.book === el.dataset.pages);
    const v = prompt("Pages to read (like 1-20, 25). Leave empty for all pages not read yet:", it?.pages || "");
    if (v !== null) api("queue_add", it.book, v.trim()).then(r => { renderQueue(r); });
  });
  $("#qStart") && ($("#qStart").onclick = async () => { renderQueue(await api("queue_start")); loadBooks(); watchJobs(); });
  $("#qStop") && ($("#qStop").onclick = async () => { renderQueue(await api("queue_stop", false)); toast("The queue stops after the page being read"); });
}
// The queue starts jobs on its own, so keep an eye on the job state while it runs.
function watchJobs() {
  clearTimeout(state.watchTimer);
  state.watchTimer = setTimeout(async () => {
    const [j, q] = await Promise.all([api("job_status"), api("queue_list")]);
    state.job = j;
    if (state.view === "queue") renderQueue(q);
    if (j.running && !state.pollTimer) poll();
    if (q.running || j.running) watchJobs(); else { state.queue = q; loadBooks(); }
  }, 3000);
}

/* ================= start ================= */
(async () => {
  hydrateIcons();
  try { prefs = Object.assign(prefs, await api("prefs")); } catch { /* defaults */ }
  applyPrefs();
  await loadBooks();
  state.job = await api("job_status");
  if (state.books.length) await openBook(state.job.running ? state.job.book : state.books[0].id); else renderBook();
  if (state.job.running) poll();
})();

/* ---------- stop now, delete a book ---------- */
function confirmBox(title, body, okLabel, danger = true) {
  return new Promise(res => {
    const bg = document.createElement("div"); bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal"><h3>${title}</h3><div class="small" style="line-height:1.6">${body}</div>
      <div class="actions"><button id="cNo">Cancel</button><button id="cYes" class="${danger ? "danger" : "primary"}">${okLabel}</button></div></div>`;
    document.body.appendChild(bg);
    const done = v => { bg.remove(); res(v); };
    $("#cNo", bg).onclick = () => done(false); $("#cYes", bg).onclick = () => done(true);
    bg.onkeydown = e => { if (e.key === "Escape") done(false); };
    $("#cNo", bg).focus();
  });
}
async function stopNow() {
  const p = state.live?.reading;
  if (!await confirmBox("Stop reading now?", `Reading stops at once.${p ? ` Page ${p} is not finished, so it is dropped and read again` : " The page being read is dropped and read again"} when you continue. Every finished page is kept.`, "Stop now")) return;
  const ok = await api("stop_now");
  toast(ok ? "Stopped" : "Nothing was being read");
  poll();
}
async function deleteBook(b) {
  const busy = state.job?.running && state.job.book === b.id;
  if (busy) return toast("This book is being worked on. Stop it first.");
  const ok = await confirmBox(`Delete “${esc(b.title)}”?`,
    `${esc(b.title)}${b.author ? ` · ${esc(b.author)}` : ""} · ${b.pages} pages, ${b.ocr_done || 0} read.<br>
     It leaves the library and goes to the <b>trash</b> folder beside it, so it can still be moved back by hand.`, "Delete book");
  if (!ok) return;
  try {
    await api("delete_book", b.id);
    state.current = null; state.book = null; state.live = null;
    await loadBooks();
    if (state.books.length) await openBook(state.books[0].id); else { state.view = "book"; renderBook(); }
    toast(`Deleted “${b.title}”`);
  } catch (e) { toast(e.message); }
}

/* ---------- library item menu ---------- */
function bookMenu(id, x, y) {
  $("#bkMenu")?.remove();
  const b = state.books.find(k => k.id === id);
  if (!b) return;
  const m = document.createElement("div"); m.id = "bkMenu"; m.className = "bk-menu";
  m.innerHTML = `<button data-m="open">${ic("book")} Open</button><button data-m="details">${ic("edit")} Details…</button><button data-m="reread">${ic("undo")} Read all pages again…</button>
    <button data-m="queue">${ic("play")} ${state.queued?.has(id) ? "Remove from reading queue" : "Add to reading queue"}</button>
    <button data-m="delete" class="danger">${ic("trash")} Delete book…</button>`;
  document.body.appendChild(m);
  m.style.left = Math.min(x, innerWidth - m.offsetWidth - 8) + "px";
  m.style.top = Math.min(y, innerHeight - m.offsetHeight - 8) + "px";
  const close = () => { m.remove(); document.removeEventListener("mousedown", away, true); };
  const away = e => { if (!m.contains(e.target)) close(); };
  setTimeout(() => document.addEventListener("mousedown", away, true));
  m.onkeydown = e => { if (e.key === "Escape") close(); };
  $$("[data-m]", m).forEach(btn => btn.onclick = async () => {
    close();
    if (btn.dataset.m === "open") return openBook(id);
    if (btn.dataset.m === "details") { await openBook(id); return editDialog(); }
    if (btn.dataset.m === "reread") { await openBook(id); return rereadPages("all"); }
    if (btn.dataset.m === "queue") {
      if (state.queued?.has(id)) { await api("queue_remove", id); toast("Removed from the reading queue"); }
      else { await api("queue_add", id, ""); toast("Added to the reading queue", { label: "Open queue", run: openQueue }); }
      return loadBooks();
    }
    deleteBook(b);
  });
  $("button", m).focus();
}

/* ---------- read pages again (to pick up later OCR fixes) ---------- */
async function rereadPages(pages) {
  return pagesDialog("reread", pages === "all" ? "" : pages.join(", "));
}
async function rereadPagesNow(pages) {
  const b = state.book;
  if (!b) return;
  if (state.job?.running) return toast(`Busy: ${state.job.kind} is still running`);
  const n = pages === "all" ? b.ocr_done : pages.length;
  if (!n) return toast("Nothing has been read yet");
  const per = state.stats?.avg_seconds, est = per ? ` It takes about ${dur(n * per)}.` : "";
  const what = pages === "all" ? `all ${n} pages read so far` : `page ${pages[0]}`;
  const ok = await confirmBox(`Read ${pages === "all" ? "every page" : "this page"} again?`,
    `Reads ${what} again with the latest OCR, so ${n > 1 ? "they get" : "it gets"} the newest fixes.${est}<br>
     ${b.cleaned ? `Any edits or review fixes on ${n > 1 ? "these pages" : "this page"} are replaced by the new text; other pages are not touched.<br>` : ""}
     The current text is kept in the book's <b>previous</b> folder first, so nothing is lost.`, "Read again", false);
  if (!ok) return;
  try {
    await api("reread", b.id, pages);
    state.tab = "live"; state.job = await api("job_status"); renderBook(); poll();
    toast(pages === "all" ? `Reading all ${n} pages again` : `Reading page ${pages[0]} again`);
  } catch (e) { toast(e.message); }
}

/* ---------- printed page numbers ---------- */
function printedOf(n) {
  const off = state.book?.page_offset;
  return off == null ? null : n - off;
}
function printedNote(n) {
  const p = printedOf(n);
  return p == null ? "" : p >= 1 ? `printed page ${p}` : "before printed page 1";
}
function pageName(n) {
  const note = printedNote(n);
  return `Page ${n}${note ? ` · ${note}` : ""}`;
}

/* ---------- choose pages to read (or read again) ---------- */
function pagesDialog(mode, preset = "") {
  const b = state.book;
  if (!b) return;
  if (state.job?.running) return toast(`Busy: ${state.job.kind} is still running`);
  const again = mode === "reread", hasNum = b.page_offset != null;
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>${again ? "Read pages again" : "Choose pages to read"}</h3>
    <label class="radio"><input type="radio" name="pw" value="all" ${preset ? "" : "checked"}> ${again ? `Every page read so far (${b.ocr_done})` : `Every page not read yet (${b.pages - b.ocr_done})`}</label>
    <label class="radio"><input type="radio" name="pw" value="some" ${preset ? "checked" : ""}> Only these pages</label>
    <input id="pgSpec" placeholder="e.g. 1-5, 12, 20-30" value="${esc(preset)}">
    <div class="row small" style="margin-top:6px">Numbers are
      <select id="pgKind"><option value="book">book pages (as in the page grid)</option>
        <option value="printed" ${hasNum ? "" : "disabled"}>printed page numbers${hasNum ? "" : " (set them in Details)"}</option></select></div>
    <div class="small" id="pgPlan" style="margin-top:10px;min-height:2.6em"></div>
    ${again ? `<p class="tiny muted">The current text of these pages is kept in the book's <b>previous</b> folder first.${b.cleaned ? " Edits or review fixes on them are replaced by the new text; other pages are not touched." : ""}</p>` : ""}
    <div class="actions"><button id="pgNo">Cancel</button><button class="primary" id="pgGo">${again ? "Read again" : "Read"}</button></div></div>`;
  document.body.appendChild(bg);
  const spec = $("#pgSpec", bg), planEl = $("#pgPlan", bg);
  let plan = null, seq = 0;
  const some = () => $("input[name=pw]:checked", bg).value === "some";
  const runs = ns => { const out = []; for (const n of ns) { const l = out[out.length - 1]; if (l && n === l[1] + 1) l[1] = n; else out.push([n, n]); } return out.map(([a, z]) => a === z ? a : `${a}–${z}`).join(", "); };
  const update = async () => {
    if (!some()) { plan = null; planEl.innerHTML = again ? `Reads all ${b.ocr_done} pages read so far again.` : `Reads the ${b.pages - b.ocr_done} pages not read yet.`; return; }
    const my = ++seq;
    if (!spec.value.trim()) { plan = null; planEl.innerHTML = `<span class="muted">Type pages or ranges.</span>`; return; }
    const P = await api("plan_pages", b.id, spec.value, $("#pgKind", bg).value === "printed");
    if (my !== seq) return;
    plan = P;
    const todo = again ? P.already : P.pages.filter(n => !P.already.includes(n));
    const per = state.stats?.avg_seconds;
    planEl.innerHTML = !P.pages.length ? `<span class="muted">No pages in range (this book has ${P.total}).</span>` : [
      `<b>${todo.length} page${todo.length === 1 ? "" : "s"}</b>${todo.length ? `: ${runs(todo)}` : ""}${per && todo.length ? ` · about ${dur(todo.length * per)}` : ""}`,
      again && P.pages.length > P.already.length ? `<span class="muted">Not read yet, so skipped here: ${runs(P.pages.filter(n => !P.already.includes(n)))}</span>` : "",
      !again && P.already.length ? `<span class="muted">Already read, skipped: ${runs(P.already)}</span>` : "",
      !again && P.along.length ? `<span class="muted">Also read, as the other half of a two-page scan: ${runs(P.along)}</span>` : "",
      P.bad.length ? `<span style="color:#9b2c1f">Ignored: ${esc(P.bad.join(", "))}</span>` : "",
    ].filter(Boolean).join("<br>");
  };
  $$("input[name=pw]", bg).forEach(r => r.onchange = () => { if (some()) spec.focus(); update(); });
  spec.oninput = () => { $("input[value=some]", bg).checked = true; update(); };
  $("#pgKind", bg).onchange = update;
  $("#pgNo", bg).onclick = () => bg.remove();
  bg.onkeydown = e => { if (e.key === "Escape") bg.remove(); if (e.key === "Enter") $("#pgGo", bg).click(); };
  $("#pgGo", bg).onclick = async () => {
    try {
      if (!some()) {
        if (again) await api("reread", b.id, "all"); else await api("start_job", b.id, "ocr", {});
      } else {
        if (!plan || !plan.pages.length) return toast("Choose at least one page");
        if (again) {
          if (!plan.already.length) return toast("None of those pages has been read yet");
          await api("reread", b.id, plan.already);
        } else {
          if (!plan.pages.some(n => !plan.already.includes(n))) return toast("Those pages are already read. Use Read again.");
          await api("start_job", b.id, "ocr", { pages: plan.scans });
        }
      }
      bg.remove();
      state.tab = "live"; state.job = await api("job_status"); renderBook(); poll();
    } catch (e) { toast(e.message); }
  };
  update();
  (preset ? spec : $("#pgGo", bg)).focus();
}

/* ---------- copy ---------- */
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); }
  catch { const a = document.createElement("textarea"); a.value = t; document.body.appendChild(a); a.select(); document.execCommand("copy"); a.remove(); }
  toast(`Copied “${t}”`);
}
// Ctrl+C with nothing selected copies the word last clicked (outlined in blue)
document.addEventListener("copy", e => {
  if (String(window.getSelection() || "").trim()) return;
  const w = document.querySelector(".w.sel");
  if (w) { e.clipboardData.setData("text/plain", w.dataset.w || w.textContent); e.preventDefault(); toast(`Copied “${w.dataset.w || w.textContent}”`); }
});

/* ---------- picture pages ---------- */
async function togglePicture(n) {
  const b = state.book, isPic = (b.picture_pages || []).includes(n);
  if (state.job?.running) return toast(`Busy: ${state.job.kind} is still running`);
  const ok = await confirmBox(isPic ? `Read page ${n} as text?` : `Keep page ${n} as a picture?`,
    isPic ? "The page is read again as text, and its words go to Review."
          : "The whole page is kept as an image in every export (PDF, EPUB, Word), and its text is dropped from the book and from Review. Good for covers and artwork. The current text is kept in the book's <b>previous</b> folder.",
    isPic ? "Read as text" : "Keep as picture", false);
  if (!ok) return;
  try {
    await api("set_picture_page", b.id, n, !isPic);
    state.book = await api("book", b.id);
    if (isPic) { state.tab = "live"; state.job = await api("job_status"); renderBook(); poll(); }
    else { await loadCompare(); toast(`Page ${n} is kept as a picture`); }
  } catch (e) { toast(e.message); }
}

/* ---------- skip review ---------- */
const ROLE_NAMES = { cover: "Cover", front: "Front matter", body: "Story", back: "End matter" };
async function structureDialog() {
  // Where the cover, front matter (ముందుమాట, అంకితం...), the story and its chapters begin.
  // Shown as a guess; each click is saved at once and used the next time the book is made.
  const b = state.book;
  const bg = document.createElement("div"); bg.className = "modal-bg";
  document.body.appendChild(bg);
  const close = () => bg.remove();
  bg.onkeydown = e => { if (e.key === "Escape") close(); };
  const draw = r => {
    const st = r.structure, guess = !st.confirmed && !st.sure.body_start;
    bg.innerHTML = `<div class="modal wide"><h3>Parts of the book</h3>
      <p class="small">${st.confirmed ? "Your choices." : guess ? "A guess: no heading shows where the story starts. Check the first pages." :
        "Found from the headings. Check it once."} Front matter gets roman page numbers, the story starts at page 1 after the contents, and each chapter starts a new page.</p>
      <div class="structlist">${r.rows.map(x => `<div class="srow ${x.role}${x.start ? " start" : ""}">
        <b class="pg">${x.page}</b><span class="role">${x.start ? "Story starts" : ROLE_NAMES[x.role]}${x.chapter && !x.start ? " · chapter" : ""}</span>
        <span class="grow small">${x.headings.length ? `<b>${esc(x.headings[0])}</b> · ` : ""}${esc(x.first)}</span>
        ${x.role !== "cover" ? `<button class="ghost small" data-start="${x.page}" ${x.start ? "disabled" : ""}>Story starts here</button>
        <button class="ghost small" data-ch="${x.page}" data-on="${x.chapter ? 0 : 1}">${x.chapter ? "Not a chapter" : "Chapter here"}</button>` : ""}
      </div>`).join("")}</div>
      <p class="tiny muted">${st.chapters.length} chapter${st.chapters.length === 1 ? "" : "s"}: ${st.chapters.slice(0, 8).map(c => esc(c.title || "page " + c.page)).join(" · ")}${st.chapters.length > 8 ? " …" : ""}</p>
      <div class="actions"><span class="grow"></span><button class="primary" id="stOk">Done</button></div></div>`;
    $("#stOk", bg).onclick = async () => { if (!st.confirmed) await api("set_structure", b.id, { confirmed: true }); close(); };
    $$("[data-start]", bg).forEach(el => el.onclick = async () => draw(await api("set_structure", b.id, { body_start: +el.dataset.start })));
    $$("[data-ch]", bg).forEach(el => el.onclick = async () => draw(await api("set_structure", b.id, { chapter: +el.dataset.ch, on: el.dataset.on === "1" })));
  };
  try { draw(await api("structure", b.id)); } catch (e) { close(); toast(e.message); }
}

async function finalDialog() {
  // Publish final copy: keep the original PDF, the DocBook master (book.xml), pictures and the
  // zipped work data; remove what can be made again. Shows exactly what goes, with sizes.
  const b = state.book;
  let P;
  try { P = await api("final_plan", b.id); } catch (e) { return toast(e.message); }
  const mb = x => (x / 1048576 >= 1 ? (x / 1048576).toFixed(0) + " MB" : Math.max(1, Math.round(x / 1024)) + " KB");
  const gone = Object.values(P.remove).reduce((a, x) => a + x, 0);
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Publish final copy</h3>
    <p class="small">Keeps the original PDF, <b>book.xml</b> (the master copy every format is made from), the pictures, and the OCR and review data zipped (about 5 MB), so a mistake found later can still be fixed without reading the book again.</p>
    <p class="small"><b>Removes</b> (${mb(gone)}): ${Object.entries(P.remove).map(([k, v]) => `${esc(k)} ${mb(v)}`).join(", ")}.</p>
    <p class="tiny muted">Page scans come back from the PDF if you reopen the book. PDF, EPUB and Word are made again from book.xml with "Make files". Files you added yourself are not touched.</p>
    <div class="actions"><span class="grow"></span><button id="fnNo">Cancel</button><button class="primary" id="fnGo">Publish final copy</button></div></div>`;
  document.body.appendChild(bg);
  const close = () => bg.remove();
  bg.onkeydown = e => { if (e.key === "Escape") close(); };
  $("#fnNo", bg).onclick = close;
  $("#fnGo", bg).onclick = async () => {
    close();
    try { await api("start_job", b.id, "final", {}); state.job = await api("job_status"); renderBook(); poll(); } catch (e) { toast(e.message); }
  };
}

async function skipReviewDialog(page) {
  const b = state.book;
  const low = b.flags_open - b.high_open;
  const K = await api("skip_counts", b.id).catch(() => ({ wiki: 0 }));
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal"><h3>Skip review</h3>
    <p class="small">Skipped words keep their text as read and are not taught to your lexicon. You can reopen them any time.</p>
    ${K.common ? `<label class="radio"><input type="radio" name="sk" value="common"> Skip the ${K.common} words that are common in Telugu text <span class="muted small">(measured: about 1 in 100 real misreads is such a word)</span></label>` : ""}
    ${K.wiki ? `<label class="radio"><input type="radio" name="sk" value="wiki"> Skip the ${K.wiki} words Telugu Wikipedia uses <span class="muted small">(about 3 in 10 real one-letter misreads are also Wikipedia words)</span></label>` : ""}
    <label class="radio"><input type="radio" name="sk" value="low" ${low ? "checked" : "disabled"}> Skip the ${low} low-priority words, keep the ${b.high_open} likely errors</label>
    ${page ? `<label class="radio"><input type="radio" name="sk" value="${page}"> Skip the rest of page ${page}</label>` : ""}
    <label class="radio"><input type="radio" name="sk" value="all" ${low ? "" : "checked"}> Skip all ${b.flags_open} open words</label>
    <div class="actions"><button id="skReopen" class="ghost">Reopen skipped</button><span class="grow"></span><button id="skNo">Cancel</button><button class="primary" id="skGo">Skip</button></div></div>`;
  document.body.appendChild(bg);
  bg.onkeydown = e => { if (e.key === "Escape") bg.remove(); };
  $("#skNo", bg).onclick = () => bg.remove();
  const after = async msg => {
    bg.remove(); toast(msg);
    if (rv) { closeReview(); } else { state.book = await api("book", b.id); renderBook(); }
  };
  $("#skReopen", bg).onclick = async () => { const r = await api("unskip_review", b.id); after(`Reopened ${r.reopened} skipped words`); };
  $("#skGo", bg).onclick = async () => {
    const v = $("input[name=sk]:checked", bg).value;
    const r = await api("skip_review", b.id, ["low", "all", "wiki", "common"].includes(v) ? v : +v);
    after(`Skipped ${r.skipped} words`);
  };
  $("#skGo", bg).focus();
}

/* ================= studio: status strip, telemetry, finished book, home ================= */
function bookStages(b, live = {}) {
  const run = k => isRunning(k);
  const done = live.done ?? b.ocr_done, pages = b.pages || 0;
  const decided = b.flags_total - b.flags_open;
  const st = (frac, kind, wait = false) => run(kind) ? "active" : frac >= 1 ? "done" : wait ? "wait" : frac > 0 ? "wait" : "todo";
  return [
    { k: "ocr", l: "Read", frac: pages ? done / pages : 0, s: st(pages ? done / pages : 0, "ocr"), v: pages ? `${done}/${pages}` : "–" },
    { k: "autofix", l: "Clean", frac: b.cleaned ? 1 : 0, s: st(b.cleaned ? 1 : 0, "autofix"), v: b.cleaned ? `${(b.autofix_log || []).length} fixes` : "–" },
    { k: "flag", l: "Check", frac: b.flagged ? 1 : 0, s: st(b.flagged ? 1 : 0, "flag"), v: b.flagged ? `${fmt(b.flags_total)} found` : "–" },
    { k: "review", l: "Review", frac: b.flagged ? (b.flags_total ? decided / b.flags_total : 1) : 0,
      s: !b.flagged ? "todo" : b.flags_open ? "wait" : "done", v: b.flagged ? (b.flags_open ? `${fmt(b.flags_open)} left` : "done") : "–" },
    { k: "publish", l: "Publish", frac: b.pdf || b.epub || b.docx ? 1 : 0, s: st(b.pdf || b.epub || b.docx ? 1 : 0, "publish") || (run("finish") ? "active" : ""), v: b.pdf || b.epub ? "made" : "–" },
  ];
}

function stripHtml(over = {}) {
  const b = state.book, s = state.stats || {};
  const done = over.done ?? b.ocr_done, avg = over.avg || s.avg_seconds || 0;
  const busy = isRunning(), reading = isRunning("ocr");
  const left = b.pages - done;
  const eta = avg && left > 0 ? clock(left * avg) : null;
  const kindName = { ocr: "Reading", autofix: "Cleaning", flag: "Checking", finish: "Finishing", publish: "Publishing" };
  const pill = reading
    ? `${ic("live")} ${done}/${b.pages} pages <small>${avg ? `${Math.round(avg)} s/page` : "measuring…"}</small>`
    : busy ? `${ic("live")} ${kindName[state.job.kind] || "Working"}… <small>${esc((state.job.message || "").slice(0, 34))}</small>`
    : `${ic("check")} ${done}/${b.pages} pages <small>${esc(stageLabel(b))}</small>`;
  return `<div class="card st-card"><div class="hd"><span class="cap">Book status</span><i class="st-dot ${busy ? "busy" : ""}"></i></div>
      <div class="st-pill ${busy ? "busy" : ""}">${pill}</div>
      <div class="st-foot"><span class="chipx">Offline · on this computer</span><span class="chipx">${eta ? `ETA ${eta}` : `${fmt(s.words || 0)} words`}</span></div></div>
    <div class="card flow-card">${flowSvg(b, over)}</div>
    <div class="card ak-card"><div class="hd"><span class="big" id="akBig" data-v="${over.aksharas ?? s.aksharas ?? 0}" data-to="${over.aksharas ?? s.aksharas ?? 0}">${fmt(over.aksharas ?? s.aksharas ?? 0)}</span><span class="cap">Aksharas read</span></div>
      ${pageBars(s.page_aksharas || [], b.pages, over.reading || state.live?.shown)}</div>`;
}
function bindStrip() {
  $$("#strip [data-act]").forEach(el => el.onclick = () => act2(el.getAttribute("data-act")));
  $$("#strip [data-go]").forEach(el => el.onclick = () => { state.tab = el.getAttribute("data-go"); renderBook(); });
}
function renderStrip(over = {}) {
  const el = $("#strip");
  if (!el || !state.book) return;
  const html = stripHtml(over);
  if (html === state.stripHtml) return;          // unchanged: keep the running pulses smooth
  const big = $("#akBig"), prev = big ? +(big.dataset.v || 0) : 0;
  el.innerHTML = state.stripHtml = html;
  bindStrip();
  const nb = $("#akBig");
  if (nb && prev) { nb.dataset.v = prev; nb.textContent = fmt(prev); countUp(nb, +nb.dataset.to, 1400); }
}
function flowSvg(b, over) {
  const S = bookStages(b, over);
  const xs = [52, 150, 248, 346], W = 86, y0 = 39, H = 42, cy = y0 + H / 2;
  const go = { ocr: "live", autofix: "overview", flag: "overview", review: "" };
  const node = (st, i) => `<g class="nd ${st.s} ${st.k === "review" && b.flags_open ? "click" : ["ocr"].includes(st.k) ? "click" : ""}"
      ${st.k === "review" && b.flags_open ? 'data-act="review"' : st.k === "ocr" ? 'data-go="live"' : ""}>
      <title>${st.l}: ${st.v}</title>
      <rect x="${xs[i]}" y="${y0}" width="${W}" height="${H}" rx="12"/>
      <text x="${xs[i] + W / 2}" y="${y0 + 17}" text-anchor="middle">${st.l}</text>
      <text class="v" x="${xs[i] + W / 2}" y="${y0 + 32}" text-anchor="middle">${st.v}</text></g>`;
  const outs = [["pdf", "PDF · 6×9 print"], ["epub", "EPUB"], ["docx", "Word .docx"]];
  const oy = [12, 47, 82], ox = 478, OW = 140, OH = 26;
  const pub = S[4];
  const busy = isRunning();
  const target = S.findIndex(x => x.s === "active") >= 0 ? S.findIndex(x => x.s === "active") : (b.flagged && b.flags_open ? 3 : -1);
  // a wire carries pulses when work flows through it now: up to the running step, or into Review when it waits for you
  const pulse = (d, into, dur = 1.6) => {
    if (!motion() || target < 0 || into > target) return "";
    const cls = into === target ? (busy ? "hot" : "wait") : "flowing";
    return [0, dur / 2].map(t => `<circle class="pulse ${cls}" r="2.6"><animateMotion dur="${dur}s" begin="-${t}s" repeatCount="indefinite" path="${d}"/></circle>`).join("");
  };
  const wire = (i, a, z) => { const d = `M${a} ${cy} L${z} ${cy}`;
    return `<path class="wire ${S[i].s === "done" ? "on" : S[i].s === "active" ? "hot" : ""}" d="${d}"/>${pulse(d, i + 1)}`; };
  return `<svg class="flow" viewBox="0 0 640 120" preserveAspectRatio="xMidYMid meet" aria-label="Steps of this book">
    <path class="wire ${b.ocr_done ? "on" : isRunning("ocr") ? "hot" : ""}" d="M18 ${cy} C 34 ${cy}, 36 ${cy}, ${xs[0]} ${cy}"/>${pulse(`M18 ${cy} L${xs[0]} ${cy}`, 0, 1)}
    ${wire(0, xs[0] + W, xs[1])}${wire(1, xs[1] + W, xs[2])}${wire(2, xs[2] + W, xs[3])}
    ${outs.map(([f], j) => { const d = `M${xs[3] + W} ${cy} C ${xs[3] + W + 34} ${cy}, ${ox - 34} ${oy[j] + OH / 2}, ${ox} ${oy[j] + OH / 2}`;
      return `<path class="wire ${b[f] ? "on" : pub.s === "active" ? "hot" : ""}" d="${d}"/>${pub.s === "active" ? pulse(d, 4) : ""}`; }).join("")}
    <circle class="src" cx="16" cy="${cy}" r="5"/><text x="16" y="${cy + 22}" text-anchor="middle" style="fill:var(--ink-3);font:10.5px var(--ui)">Scan</text>
    ${S.slice(0, 4).map(node).join("")}
    ${outs.map(([f, l], j) => `<g class="nd ${b[f] ? "done click" : pub.s === "active" ? "active" : ""}" ${b[f] ? `data-act="open:book.${f}"` : ""}>
      <title>${b[f] ? `Open the ${l} file` : `${l}: not made yet`}</title>
      <rect x="${ox}" y="${oy[j]}" width="${OW}" height="${OH}" rx="9"/>
      <text x="${ox + OW / 2}" y="${oy[j] + 17}" text-anchor="middle">${l}</text></g>`).join("")}
  </svg>`;
}
function pageBars(vals, pages, cur) {
  const N = Math.max(vals.length, pages || 0);
  if (!N) return `<div class="pbars"></div>`;
  const B = Math.min(N, 44), per = N / B;
  const sorted = vals.filter(v => v > 0).sort((a, b) => a - b), med = sorted[Math.floor(sorted.length / 2)] || 1;
  const max = Math.max(1, ...vals);
  const bars = [];
  for (let i = 0; i < B; i++) {
    const a = Math.floor(i * per), z = Math.max(a + 1, Math.floor((i + 1) * per));
    const chunk = vals.slice(a, z);
    const p1 = a + 1, p2 = z;
    if (!chunk.length) { bars.push(`<i class="empty" style="height:6px" title="${per > 1 ? `pages ${p1}–${p2}` : `page ${p1}`}: not read yet"></i>`); continue; }
    const v = chunk.reduce((x, y) => x + y, 0) / chunk.length;
    const cls = !v ? "none" : v < .35 * med ? "low" : "";
    const isCur = cur && cur >= p1 && cur <= p2;
    bars.push(`<i class="${cls} ${isCur ? "cur" : ""}" style="height:${Math.max(6, 100 * v / max)}%" title="${per > 1 ? `pages ${p1}–${p2}` : `page ${p1}`}: ${Math.round(v)} aksharas${cls === "low" ? " (little text: a picture, title or blank page?)" : ""}"></i>`);
  }
  return `<div class="pbars">${bars.join("")}</div>`;
}

function lanesHtml(b, live = {}) {
  const S = bookStages(b, live);
  const cur = S.findIndex(x => x.s === "active" || x.s === "wait");
  return S.map((x, i) => `<div class="lane ${i === cur ? "on" : ""} ${x.s === "wait" && x.k === "review" ? "wait" : ""}">
      <span>${x.l}</span><div class="tr"><i style="width:${Math.round(100 * Math.min(1, x.frac))}%"></i></div><span class="n">${x.v}</span></div>`).join("");
}
function ringSvg(pct, label, id = "") {
  const C = 351.9;
  return `<div class="dring"><svg viewBox="0 0 132 132"><circle class="bgc" cx="66" cy="66" r="62"/>
      <circle class="full" cx="66" cy="66" r="56" stroke="var(--paper-3)"/>
      <circle class="full" ${id ? `id="${id}"` : ""} cx="66" cy="66" r="56" stroke="var(--accent)" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - pct / 100)}"/></svg>
    <div class="c"><div><b ${id ? 'id="ringPct"' : ""}>${Math.round(pct)}%</b><span>${label}</span></div></div></div>`;
}
function speedChart(timing, pages) {
  const t = (timing || []).slice(-70);
  const ocr = t.filter(x => !x.source).map(x => x.seconds).sort((a, b) => a - b);
  const med = ocr.length ? ocr[Math.floor(ocr.length / 2)] : 0;
  const hd = `<div class="hd"><b>${med ? (med < 10 ? med.toFixed(1) : Math.round(med)) + "s" : "–"}</b><span class="cap">Seconds per page</span></div>`;
  if (t.length < 2) return hd + `<div class="none">Each page's reading time shows here once reading starts.</div>`;
  const W = 300, H = 80, max = Math.max(...t.map(x => x.seconds)) * 1.08 || 1, bw = W / t.length;
  const bars = t.map((x, i) => {
    const h = Math.max(2, (H - 12) * x.seconds / max);
    const cls = x.source ? "typed" : med && x.seconds > 1.5 * med ? "slow" : "";
    return `<rect class="bar ${cls}" x="${(i * bw + bw * .15).toFixed(1)}" y="${(H - 12 - h).toFixed(1)}" width="${Math.max(1, bw * .7).toFixed(1)}" height="${h.toFixed(1)}" rx="1"><title>page ${x.page}: ${dur(x.seconds)}${x.source ? " (typed text, no OCR)" : ""}</title></rect>`;
  }).join("");
  const my = H - 12 - (H - 12) * med / max;
  const left = pages ? Math.max(0, pages - (timing || []).length) : 0;
  return hd + `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${bars}
      ${med ? `<line class="med" x1="0" x2="${W}" y1="${my}" y2="${my}"/>` : ""}
      <text class="axis" x="0" y="${H - 1}">p.${t[0].page}</text><text class="axis" x="${W}" y="${H - 1}" text-anchor="end">p.${t[t.length - 1].page}</text></svg>
    <div class="tiny muted">${med ? `median ${dur(med)} · ≈ ${(med * 250 / 3600).toFixed(1)} h for a 250-page book${left ? ` · ${left} pages left` : ""}` : ""}</div>`;
}
function teleCap(b) {
  if (isRunning()) return [`${({ ocr: "Reading", autofix: "Cleaning", flag: "Checking", finish: "Finishing", publish: "Publishing" })[state.job.kind] || "Working"}`, ""];
  if (b.ocr_done < b.pages) return [b.ocr_done ? `Paused · ${b.pages - b.ocr_done} pages left` : "Not read yet", ""];
  if (b.flagged && b.flags_open) return [`Review · ${fmt(b.flags_open)} words left`, ""];
  if (b.pdf || b.epub) return ["Complete · ready to open", "ok"];
  return ["Next: " + nextStep(b)[1].toLowerCase(), ""];
}
function renderTele() {
  const el = $("#tele"), b = state.book, s = state.stats || {};
  if (!el || !b) return;
  const total = (b.timing || []).reduce((a, t) => a + (t.seconds || 0), 0);
  const [cap, cls] = teleCap(b);
  const decided = b.flags_total - b.flags_open;
  const html = `<div class="card tl-card"><div class="tl-clock"><b title="Total reading time">${clock(total)}</b><span class="cap ${cls}">${esc(cap)}</span></div>
      <div class="lanes">${lanesHtml(b)}</div></div>
    <div class="card tl-card ring-card">${ringSvg(progressPct(b), "done")}
      <div class="kv"><div><b>${b.ocr_done}/${b.pages}</b><span>pages read</span></div><div><b>${s.avg_seconds ? dur(s.avg_seconds) : "–"}</b><span>per page</span></div>
        <div class="acc"><b>${b.flagged ? `${decided}/${b.flags_total}` : "–"}</b><span>words reviewed</span></div><div><b>${fmt((b.autofix_log || []).length)}</b><span>auto-clean fixes</span></div></div></div>
    <div class="card tl-card spd">${speedChart(b.timing, b.pages)}</div>`;
  if (el.dataset.html === html) return;
  const first = !el.dataset.html;
  el.innerHTML = el.dataset.html = html;
  if (first) sweepIn(el);
}
function sweepIn(root) {
  // ring and lane bars grow from zero, numbers count up: once, when the view opens
  if (!motion()) return;
  $$(".dring .full[stroke-dasharray]", root).forEach(c => { const to = c.getAttribute("stroke-dashoffset"); c.style.transition = "none";
    c.style.strokeDashoffset = 351.9; requestAnimationFrame(() => requestAnimationFrame(() => { c.style.transition = ""; c.style.strokeDashoffset = to; })); });
  $$(".lane .tr i, .pbars i", root).forEach(i => { const w = i.style.width, h = i.style.height;
    if (w) { i.style.width = "0"; requestAnimationFrame(() => requestAnimationFrame(() => { i.style.width = w; })); }
    if (h) { i.style.height = "0"; requestAnimationFrame(() => requestAnimationFrame(() => { i.style.height = h; })); } });
  $$(".dring .c b, .kv b, .dh-stats b, .ak-card .big", root).forEach(n => {
    const m = n.textContent.trim().match(/^(\d+)(\/\d+|%)?$/);
    if (!m || +m[1] < 2) return;
    const to = +m[1], rest = m[2] || "", t0 = performance.now();
    const step = t => { const k = Math.min(1, (t - t0) / 1000), e = 1 - Math.pow(1 - k, 3);
      n.textContent = Math.round(to * e) + rest; if (k < 1) requestAnimationFrame(step); };
    n.textContent = "0" + rest; requestAnimationFrame(step);
  });
}
function liveTeleHtml() {
  return `<div class="card tl-card"><div class="tl-clock"><b id="nowClock">0:00</b><span class="cap" id="nowCap"></span></div>
      <div class="lanes" id="lvLanes">${lanesHtml(state.book)}</div><div id="now"></div></div>
    <div class="card tl-card ring-card">${ringSvg(0, "of the book", "ringArc")}
      <div class="kv"><div><b id="lsPages">0</b><span>pages read</span></div><div><b id="lsSpeed">–</b><span>per page (recent)</span></div>
        <div><b id="lsEta">–</b><span>left for the book</span></div><div class="acc"><b id="lsAks">0</b><span>aksharas read</span></div></div></div>
    <div class="card tl-card spd" id="lvSpeed">${speedChart(state.book.timing, state.book.pages)}</div>`;
}

function doneHeroHtml(b, s) {
  const decided = b.flags_total - b.flags_open;
  const fixes = (b.autofix_log || []).length;
  const avg = s.avg_seconds;
  const rows = [
    ["Read the scans", `${b.ocr_done} of ${b.pages} pages${avg ? ` · ${dur(avg)} a page` : ""}`, `${b.pages}p`, "var(--teal)"],
    ["Auto-clean", `${fixes} changes logged: page numbers, headers, stamps, broken lines`, `${fixes} fixed`, "var(--saffron)"],
    ["Dictionary check", `${fmt(b.flags_total)} words flagged of ${fmt(s.words)}`, s.flag_rate ? `${(s.flag_rate * 100).toFixed(1)}%` : "–", "var(--blue)"],
    ["Review", b.flags_open ? `${decided} decided · ${b.flags_open} still open` : `all ${b.flags_total} flagged words decided`, b.flags_open ? `${b.flags_open} open` : "done", b.flags_open ? "var(--accent)" : "var(--teal)"],
    ["Typeset & publish", "6×9 PDF in Mandali, EPUB, Word, Markdown, text, with the old-words glossary", `${FORMATS.filter(([f]) => b[f]).length} files`, "var(--warn)"],
  ];
  const big = [["pdf", "PDF", "Open the print PDF", "6×9 book, Mandali, with glossary", ""], ["docx", "DOCX", "Open Word .docx", "editable Telugu document", "word"]].filter(([f]) => b[f]);
  const small = FORMATS.filter(([f]) => b[f] && !["pdf", "docx"].includes(f));
  return `<div class="done-hero">
    <div class="dh-top"><div class="dh-check">${ic("check")}</div>
      <div class="grow"><h3 class="ui">${b.flags_open ? "Files made" : "Book finished"} <span class="tagok">Unicode text ready</span></h3>
        <p>${b.flags_open ? `Files made · ${b.flags_open} words still unreviewed: remake after review for the cleanest text` : "Digitised, reviewed and typeset. The book is ready to read, print or share."}</p></div>
      <div class="row"><button data-go="compare">Read &amp; compare</button>${b.flags_open ? `<button data-act="review">Review · ${b.flags_open}</button>` : ""}<button data-act="report">Quality report</button><button class="primary" data-act="add">${ic("plus")} Add another book</button></div></div>
    <div class="dh-stats">
      <div class="card"><span class="cap">Pages digitised</span><b>${b.ocr_done}</b><span>${avg ? `${dur(avg)} a page` : "&nbsp;"}</span></div>
      <div class="card"><span class="cap">Words</span><b>${fmt(s.words)}</b><span>${fmt(s.aksharas)} aksharas · ${fmt(s.unique)} different</span></div>
      <div class="card warm"><span class="cap">Auto-clean fixes</span><b>${fixes}</b><span>every one logged</span></div>
      <div class="card cool"><span class="cap">Words reviewed</span><b>${decided}/${b.flags_total}</b><span>flagged words you decided</span></div></div>
    <div class="dh-grid">
      <div class="card"><span class="cap">Stage by stage</span><div class="stage-list">${rows.map(([t, d, e, c]) =>
        `<div class="stage-row" style="--c:${c}"><i></i><div><b>${t}</b><span>${esc(d)}</span></div><em>${esc(e)}</em></div>`).join("")}</div></div>
      <div class="card"><span class="cap">Your book files</span>
        <div class="big-files">${big.map(([f, badge, t, d, cls]) => `<button class="bigfile ${cls}" data-act="open:book.${f}"><span class="badge">${badge}</span><div><b>${t}</b><span>${d}</span></div>${ic("next")}</button>`).join("")}</div>
        <div class="smallfiles">${small.map(([f, l, d]) => `<button class="file-chip" data-act="open:book.${f}" title="Open the ${l} file"><b>${l}</b><span>${d}</span></button>`).join("")}</div>
        <div class="folder-row" data-act="open:" title="Show the book's folder"><div class="grow" style="min-width:0"><span class="cap">Book folder</span><br><code>${esc(b.folder || "")}</code></div><span class="go">Open folder ↗</span></div>
        <div class="dh-actions"><button class="warmbtn" data-act="add">← Add another book</button><button data-go="compare">Read &amp; compare scans →</button></div></div>
    </div></div>`;
}

function renderHome() {
  const letters = ["అ", "క", "ఞ", "ఱ", "శ్రీ", "తె", "గ్ర", "ళ", "ఙ", "ఔ"];
  $("#main").innerHTML = `<div class="home view-enter">
    ${letters.map((l, i) => `<span class="floaty" style="left:${8 + (i * 37) % 62}%;top:${12 + (i * 53) % 70}%;animation-delay:${-i * 1.3}s">${l}</span>`).join("")}
    <div><h2>పాత పుస్తకం, కొత్త ఊపిరి</h2><div class="sub">Scanned Telugu books, read and typeset again. On this computer, offline.</div>
      <div class="target" id="homeAdd" role="button" tabindex="0"><div><div class="te">PDF ఎంచుకోండి</div><b>Add a scanned book</b><span>a PDF of page scans</span></div></div></div>
    <div class="stack card"><h5 class="cap">What runs here</h5>
      <div class="stack-row" style="--c:var(--teal)"><i></i><div><b>IndicOCR</b><span>reads the Telugu on each page</span></div></div>
      <div class="stack-row" style="--c:var(--saffron)"><i></i><div><b>Auto-clean</b><span>headers, page numbers, broken lines</span></div></div>
      <div class="stack-row" style="--c:var(--blue)"><i></i><div><b>Telugu dictionaries</b><span>C.P. Brown, Janapada, Wiktionary</span></div></div>
      <div class="stack-row" style="--c:var(--accent)"><i></i><div><b>Typesetting</b><span>6×9 PDF, EPUB, Word, text</span></div></div>
      <p class="tiny muted" style="margin:8px 2px 0">Nothing is uploaded. No account, no internet needed.</p></div>
  </div>`;
  $("#homeAdd").onclick = () => addBookDialog();
  $("#homeAdd").onkeydown = e => { if (e.key === "Enter" || e.key === " ") addBookDialog(); };
}

function textTools(paperSwitch = true) {
  const dark = paperSwitch && document.documentElement.dataset.theme !== "paper";
  return `<div class="seg" title="Text size"><button data-ts="-1">A−</button><button data-ts="1">A+</button></div>
    ${dark ? `<div class="seg" title="Text panel colours"><button data-tp="0" class="${prefs.text_paper ? "" : "on"}">Dark</button><button data-tp="1" class="${prefs.text_paper ? "on" : ""}">Paper</button></div>` : ""}`;
}
function bindTextTools(root = document) {
  $$("[data-ts]", root).forEach(el => el.onclick = () => {
    prefs.text_size = Math.max(13, Math.min(28, (prefs.text_size || 17) + 2 * +el.dataset.ts));
    applyPrefs(); api("set_pref", "text_size", prefs.text_size).catch(() => {});
  });
  $$("[data-tp]", root).forEach(el => el.onclick = () => {
    prefs.text_paper = el.dataset.tp === "1";
    $$("[data-tp]", root).forEach(x => x.classList.toggle("on", x === el));
    $("#lvCol")?.classList.toggle("paper", prefs.text_paper);
    api("set_pref", "text_paper", prefs.text_paper).catch(() => {});
  });
}

async function showGlossary(p) {
  const el = $("#lvGloss");
  if (!el) return;
  const S = state.live;
  clearInterval(S.glossTimer);
  let G = [];
  try { G = await api("page_glossary", state.current, p); } catch { /* older backend */ }
  if (!$("#lvGloss") || S.shown !== p) return;
  if (!G.length) { el.innerHTML = `<span class="tag">పాత పదకోశం</span><span class="gm tiny">No old words with a dictionary meaning on this page.</span>`; return; }
  let i = 0;
  const show = () => {
    const g = G[i];
    el.innerHTML = `<span class="tag" title="Old words on this page, with their meaning (C.P. Brown, Janapada). They also go into the book's glossary.">పాత పదకోశం</span>
      <span class="gfade"><span class="gw">${esc(g.word)}${g.headword !== g.word ? ` <span class="tiny muted">(${esc(g.headword)})</span>` : ""}</span>
      <span class="gm" title="${esc(g.meaning)}">— ${esc(g.meaning)}</span><span class="gs">${esc(g.source)}</span></span>
      <button class="ghost" data-g="-1" aria-label="Previous word">${ic("prev")}</button><span class="gn">${i + 1}/${G.length}</span><button class="ghost" data-g="1" aria-label="Next word">${ic("next")}</button>`;
    $$("[data-g]", el).forEach(x => x.onclick = () => { clearInterval(S.glossTimer); i = (i + +x.dataset.g + G.length) % G.length; show(); });
  };
  show();
  if (motion() && G.length > 1) S.glossTimer = setInterval(() => { if (!$("#lvGloss") || S.shown !== p) return clearInterval(S.glossTimer); i = (i + 1) % G.length; show(); }, 7000);
}

function flyLetters(text) {
  // a page was just read: some of its aksharas lift off the scan and land in the text
  const img = $("#lvScan img"), dst = $("#lvText");
  if (!img || !dst || !text) return;
  const a = img.getBoundingClientRect(), z = dst.getBoundingClientRect();
  const seg = typeof Intl.Segmenter === "function" ? [...new Intl.Segmenter("te", { granularity: "grapheme" }).segment(text)].map(x => x.segment) : [...text];
  const te = seg.filter(c => /[\u0C05-\u0C39]/.test(c));
  if (!te.length) return;
  const n = Math.min(22, te.length);
  for (let i = 0; i < n; i++) {
    const ch = te[Math.floor(Math.random() * te.length)];
    const el = document.createElement("span");
    el.className = "flyer"; el.textContent = ch;
    const x0 = a.left + a.width * (.1 + .8 * Math.random()), y0 = a.top + a.height * (.1 + .8 * Math.random());
    const x1 = z.left + 40 + (z.width - 80) * Math.random(), y1 = z.top + 30 + Math.min(260, z.height - 60) * Math.random();
    const mx = (x0 + x1) / 2, my = Math.min(y0, y1) - 60 - 60 * Math.random();
    el.style.left = x0 + "px"; el.style.top = y0 + "px";
    document.body.appendChild(el);
    el.animate([
      { transform: "translate(-50%,-50%) scale(.5)", opacity: 0 },
      { transform: `translate(calc(-50% + ${mx - x0}px), calc(-50% + ${my - y0}px)) scale(1.5)`, opacity: 1, offset: .45 },
      { transform: `translate(calc(-50% + ${x1 - x0}px), calc(-50% + ${y1 - y0}px)) scale(.8)`, opacity: 0 },
    ], { duration: 1300 + 400 * Math.random(), delay: i * 70, easing: "cubic-bezier(.3,.6,.3,1)", fill: "both" }).onfinish = () => el.remove();
  }
}

/* ---------- scan zoom: fit width (default), whole page, or zoomed in; drag or scroll to move ---------- */
function zoomTools() {
  return `<div class="seg zoom" title="Scan size. Ctrl + mouse wheel zooms, drag to move."><button data-z="page" title="Show the whole page">Page</button><button data-z="width" title="Fit the page width">Width</button>
    <button data-z="-" title="Smaller" aria-label="Smaller">−</button><b class="zl"></b><button data-z="+" title="Larger" aria-label="Larger">+</button></div>`;
}
function zoomState() { return state.zoom || (state.zoom = { mode: prefs.scan_fit === "page" ? "page" : "width", z: 1 }); }
function setZoom(mode, z) {
  const Z = zoomState();
  if (mode) { Z.mode = mode; Z.z = 1; api("set_pref", "scan_fit", mode).catch(() => {}); }
  if (z) Z.z = Math.max(.5, Math.min(4, z));
  $$(".zoomable").forEach(fitScan);
}
function fitScan(el) {
  const sv = $(".sv", el), img = sv && $("img", sv), Z = zoomState();
  $$(".seg.zoom", el.parentElement).forEach(t => {
    $$("[data-z]", t).forEach(b => b.classList.toggle("on", b.dataset.z === Z.mode && Z.z === 1));
    $(".zl", t).textContent = Math.round(Z.z * 100) + "%";
  });
  if (!img) return;
  const go = () => {
    const cw = el.clientWidth - 24, ch = el.clientHeight - 24;
    const r = img.naturalWidth && img.naturalHeight ? img.naturalWidth / img.naturalHeight : .7;
    const w = (Z.mode === "page" ? Math.min(cw, ch * r) : cw) * Z.z;
    sv.style.width = Math.max(120, Math.round(w)) + "px";
    el.classList.toggle("pannable", el.scrollWidth > el.clientWidth + 2 || el.scrollHeight > el.clientHeight + 2);
  };
  if (img.complete && img.naturalWidth) go(); else img.addEventListener("load", go, { once: true });
}
function initZoomable(el) {
  if (!el) return;
  new ResizeObserver(() => fitScan(el)).observe(el);
  new MutationObserver(() => fitScan(el)).observe(el, { childList: true });
  $$(".seg.zoom [data-z]", el.parentElement).forEach(b => b.onclick = () => {
    const z = b.dataset.z, Z = zoomState();
    if (z === "+" || z === "-") {
      const cx = (el.scrollLeft + el.clientWidth / 2) / el.scrollWidth, cy = (el.scrollTop + el.clientHeight / 2) / el.scrollHeight;
      setZoom(null, Z.z * (z === "+" ? 1.25 : .8));
      el.scrollLeft = cx * el.scrollWidth - el.clientWidth / 2; el.scrollTop = cy * el.scrollHeight - el.clientHeight / 2;
    } else setZoom(z);
  });
  el.addEventListener("wheel", e => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    const r = el.getBoundingClientRect(), Z = zoomState();
    const px = (el.scrollLeft + e.clientX - r.left) / el.scrollWidth, py = (el.scrollTop + e.clientY - r.top) / el.scrollHeight;
    setZoom(null, Z.z * (e.deltaY < 0 ? 1.12 : 1 / 1.12));
    el.scrollLeft = px * el.scrollWidth - (e.clientX - r.left); el.scrollTop = py * el.scrollHeight - (e.clientY - r.top);
  }, { passive: false });
  // drag to move a zoomed scan; a click without movement still reaches the paragraph boxes
  let drag = null;
  el.addEventListener("pointerdown", e => {
    if (e.button !== 0 || !el.classList.contains("pannable")) return;
    drag = { x: e.clientX, y: e.clientY, l: el.scrollLeft, t: el.scrollTop, moved: false };
  });
  el.addEventListener("pointermove", e => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    if (!drag.moved) { drag.moved = true; el.setPointerCapture(e.pointerId); el.classList.add("dragging"); }
    el.scrollLeft = drag.l - dx; el.scrollTop = drag.t - dy;
  });
  const end = e => { if (drag?.moved) { el.classList.remove("dragging"); el.addEventListener("click", ev => ev.stopPropagation(), { capture: true, once: true }); } drag = null; };
  el.addEventListener("pointerup", end); el.addEventListener("pointercancel", () => { drag = null; el.classList.remove("dragging"); });
  fitScan(el);
}
