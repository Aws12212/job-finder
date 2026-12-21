"use strict";

const APP_VERSION = "11";  // keep in step with APP_VERSION in app/config.py

/* ================= helpers ================= */
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];

// Builds DOM nodes. Text is always inserted as text (never as HTML), so job data can't inject markup.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, v);
  }
  for (const c of children.flat(Infinity)) {  // children may be nested lists of nodes
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.body instanceof FormData) init.body = opts.body;
  else if (opts.body !== undefined) {
    init.body = JSON.stringify(opts.body);
    init.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, init);
  let data = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), isError ? 7000 : 3500);
}

const isHttp = (u) => typeof u === "string" && /^https?:\/\//i.test(u);

function fmtMoney(n, cur) {
  try {
    return new Intl.NumberFormat(undefined, cur ? { style: "currency", currency: cur, maximumFractionDigits: 0 } : { maximumFractionDigits: 0 }).format(n);
  } catch {
    return Math.round(n).toLocaleString();
  }
}
function fmtPay(j) {
  const lo = j.salary_min, hi = j.salary_max, cur = j.salary_currency;
  if (lo || hi) {
    const s = lo && hi && Math.round(lo) !== Math.round(hi) ? `${fmtMoney(lo, cur)} – ${fmtMoney(hi, cur)}` : fmtMoney(hi || lo, cur);
    return `${s} / year`;
  }
  return j.salary_text || null;
}
function currencySymbol(cur) {
  if (!cur) return "";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency: cur }).formatToParts(0)
      .filter((p) => p.type === "currency").map((p) => p.value).join("");
  } catch { return ""; }
}
function fmtPayShort(j) {
  const lo = j.salary_min, hi = j.salary_max;
  if (!lo && !hi) return null;
  const sym = currencySymbol(j.salary_currency);
  const k = (n) => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(Math.round(n)));
  return lo && hi && k(lo) !== k(hi) ? `${sym}${k(lo)}–${k(hi)}` : `${sym}${k(hi || lo)}`;
}
function postedLabel(iso) {
  if (!iso) return null;
  const d = new Date(iso.slice(0, 10) + "T00:00:00");
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((today - d) / 86400000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  return `${diff} days ago`;
}
function fmtDateTime(iso) {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function relTime(iso) {
  const mins = Math.round((Date.now() - new Date(iso)) / 60000);
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 48) return `${hrs} hours ago`;
  return `${Math.round(hrs / 24)} days ago`;
}
function joinWord(items, word) {
  // (["a","b","c"], "or") -> ["a", ", ", "b", " or ", "c"]  (items may be strings or nodes)
  const out = [];
  items.forEach((x, i) => {
    if (i > 0) out.push(i === items.length - 1 ? ` ${word} ` : ", ");
    out.push(x);
  });
  return out;
}
const joinAnd = (items) => joinWord(items, "and");
const joinOr = (items) => joinWord(items, "or");
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : /(?:s|x|ch|sh)$/.test(w) ? "es" : "s"}`;

function numOrNull(v) {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isNaN(n) ? null : n;
}
// Years plus months of experience, in years (null when neither is set).
function experienceYears(p) {
  const y = numOrNull(p.years_experience), m = numOrNull(p.experience_months);
  return y === null && m === null ? null : (y || 0) + (m || 0) / 12;
}
function fmtExperience(p) {
  const y = numOrNull(p.years_experience) || 0, m = numOrNull(p.experience_months) || 0;
  const parts = [];
  if (y) parts.push(plural(y, "year"));
  if (m) parts.push(plural(m, "month"));
  return parts.join(" ") || "under a month";
}
const COMPANY_SOURCES = { workday: "Workday", greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" };
function sourceLabel(key) {
  const site = (state.meta?.sites || []).find((s) => s.key === key);
  return site ? site.label : COMPANY_SOURCES[key] || key;
}
const sourcesText = (j) => (j.sources || "").split(",").filter(Boolean).map(sourceLabel).join(", ");
function scoreClass(n) { return n >= 70 ? "Strong" : n >= 45 ? "Good" : "Weak"; }

/* The application tracker's stages (app/tracker.py), in the order an application moves through them. */
const STAGES = { saved: "Saved", applied: "Applied", interview: "Interview", offer: "Offer", rejected: "Rejected" };
// On the My applications page, what needs attention comes first.
const STAGE_GROUPS = ["offer", "interview", "applied", "saved", "rejected"];
const isTracked = (j) => j.status in STAGES;
function fmtDay(iso) {
  const d = new Date(iso);
  const year = d.getFullYear() === new Date().getFullYear() ? undefined : "numeric";
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year });
}
const wide = () => !window.matchMedia("(max-width: 1000px)").matches;

/* ================= state ================= */
const state = {
  meta: null,
  profile: null,
  tab: "search",
  period: "week",
  view: "search",       // "search" (latest search) or "tracked" (My applications)
  tracker: null,        // counts and reply rate for My applications
  search: null,
  jobs: [],
  visible: [],
  activeId: null,       // job shown in the details pane
  details: {},          // job id -> full job (with description)
  selected: new Set(),  // ticked jobs
  tailoring: false,
  runningSearchId: null,
  resumed: new Set(),   // searches already picked up after a page load
};

/* ================= navigation ================= */
function showTab(name) {
  state.tab = name;
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "tailored") loadTailored();
  if (name === "search") {
    renderSearchSummary();
    if (state.profileChanged) { state.profileChanged = false; loadJobs(state.view === "search" && state.search ? state.search.id : undefined); }
  }
  updateNav();
  window.scrollTo(0, 0);
}
function updateNav() {
  const key = state.tab === "search" ? state.view : state.tab;
  $$(".links button").forEach((b) => b.classList.toggle("on", b.dataset.nav === key));
  $("#tab-search").classList.toggle("tracking", state.view === "tracked");
}
$$(".links button").forEach((b) => b.addEventListener("click", () => {
  const n = b.dataset.nav;
  if (n === "search" || n === "tracked") {
    showTab("search");
    if (state.view !== n) setView(n);
  } else showTab(n);
}));

function renderAiStatus() {
  const pill = $("#aiStatus");
  if (state.meta.ai_enabled) {
    pill.className = "pill on";
    pill.textContent = "AI ready";
    pill.title = `Automatic CV reading and tailoring with ${state.meta.model}`;
    pill.onclick = null;
    $("#keyStatus").textContent = "A key is saved. Paste a new one to replace it.";
  } else {
    pill.className = "pill clickable";
    pill.textContent = state.meta.demo ? "Demo · sample data" : "Using Copy for Claude";
    pill.title = "No API key set, so tailoring runs through Copy for Claude. Click to add a key (optional).";
    pill.onclick = () => { showTab("profile"); $("#apiKey").focus(); };
    $("#keyStatus").textContent = "No key yet. Job search and Copy for Claude work without it.";
  }
  if (state.jobs.length) renderJobs();
  updateSelectionBar();
}

/* ================= profile ================= */
const chipRenderers = {};
function makeChips(containerId, key) {
  const container = $("#" + containerId);
  const input = el("input", { type: "text", placeholder: container.dataset.placeholder || "" });
  function render() {
    const chips = (state.profile[key] || []).map((v, i) =>
      el("span", { class: "chip" }, v,
        el("button", { type: "button", "aria-label": `Remove ${v}`, onclick: () => { state.profile[key].splice(i, 1); render(); saveSoon(); } }, "×")));
    container.replaceChildren(...chips, input);
  }
  function add(raw, refocus) {
    const list = state.profile[key] || (state.profile[key] = []);
    raw.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean).forEach((v) => {
      if (!list.some((x) => x.toLowerCase() === v.toLowerCase())) list.push(v);
    });
    render();
    if (refocus) input.focus();
    saveSoon();
  }
  input.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === ",") && input.value.trim()) {
      e.preventDefault(); add(input.value, true); input.value = "";
    } else if (e.key === "Backspace" && !input.value && state.profile[key]?.length) {
      state.profile[key].pop(); render(); input.focus(); saveSoon();
    }
  });
  input.addEventListener("blur", () => { if (input.value.trim()) { add(input.value, false); input.value = ""; } });
  container.addEventListener("click", (e) => { if (e.target === container) input.focus(); });
  chipRenderers[key] = render;
  render();
}

const FIELD_MAP = {
  location: "location", country: "country", distance: "distance", workMode: "work_mode",
  minSalary: "min_salary", salaryInterval: "salary_interval", years: "years_experience", months: "experience_months",
  perSite: "results_per_site",
};

function buildProfileForm() {
  $("#country").replaceChildren(...state.meta.countries.map((c) => el("option", { value: c.value }, c.label)));
  $("#sitesList").replaceChildren(...state.meta.sites.map((s) =>
    el("label", { class: "check" },
      el("input", { type: "checkbox", value: s.key, onchange: onSitesChange }),
      el("span", {}, s.label, el("span", { class: "hint" }, s.hint)))));

  makeChips("titlesInput", "titles");
  makeChips("requiredInput", "required_terms");
  makeChips("skillsInput", "skills");
  makeChips("excludeInput", "exclude_keywords");

  for (const [id, key] of Object.entries(FIELD_MAP)) {
    const node = $("#" + id);
    const handler = () => { state.profile[key] = node.value; saveSoon(); };
    node.addEventListener(node.tagName === "SELECT" ? "change" : "input", handler);
  }
  $("#hideNoSalary").addEventListener("change", (e) => { state.profile.hide_no_salary = e.target.checked; saveSoon(); });
  $("#companyPages").addEventListener("input", (e) => {
    state.profile.company_pages = e.target.value.split("\n").map((s) => s.trim()).filter(Boolean);
    saveSoon();
  });
  $("#cvText").addEventListener("change", async (e) => {
    try {
      state.profile = await api("/api/profile", { method: "PUT", body: { cv_text: e.target.value } });
      renderCvInfo();
      toast("CV text saved");
    } catch (err) { toast(err.message, true); }
  });
}

function onSitesChange() {
  state.profile.sites = $$("#sitesList input:checked").map((i) => i.value);
  saveSoon();
}

function renderProfile() {
  const p = state.profile;
  for (const [id, key] of Object.entries(FIELD_MAP)) {
    const node = $("#" + id);
    const value = p[key] ?? "";
    if (node.tagName === "SELECT" && value !== "" && ![...node.options].some((o) => o.value === String(value))) {
      node.append(el("option", { value: String(value) }, String(value)));
    }
    node.value = value;
  }
  $("#hideNoSalary").checked = !!p.hide_no_salary;
  $$("#sitesList input").forEach((i) => { i.checked = p.sites.includes(i.value); });
  if (document.activeElement !== $("#companyPages")) $("#companyPages").value = p.company_pages.join("\n");
  $("#cvText").value = p.cv_text || "";
  Object.values(chipRenderers).forEach((r) => r());
  renderCvInfo();
  renderPagesInfo();
  renderQueryPreview();
}

// Explains, under the title fields, what will be searched and which titles are kept.
function renderQueryPreview() {
  const p = state.profile;
  const titles = p.titles || [], req = p.required_terms || [];
  const box = $("#queryPreview");
  if (!titles.length && !req.length) { box.replaceChildren(); return; }
  const b = (t) => el("b", {}, t);
  const rule = titles.length && req.length ? ["Keeps jobs whose title has ", ...joinAnd(req.map(b)), " and matches ", ...joinOr(titles.map(b)), "."]
    : req.length ? ["Keeps jobs whose title has ", ...joinAnd(req.map(b)), "."]
    : ["Keeps jobs whose title matches ", ...joinOr(titles.map(b)), "."];
  const queries = p.search_queries || [];
  // "Software" also accepts "Full-stack", and "Intern" also accepts "Student".
  const also = (p.also_accepted || []).flatMap((a) => [el("br"), b(a.word), ` also accepts similar titles, such as ${a.also.join(", ")}.`]);
  box.replaceChildren(...rule, ...also,
    queries.length ? el("br") : "",
    queries.length ? `Searches the sites for ${queries.map((q) => `“${q}”`).join(", ")}.` : "");
}

function renderCvInfo() {
  const p = state.profile;
  const info = $("#cvInfo");
  if (!p.cv_text) {
    info.replaceChildren(el("span", { class: "muted" }, "No CV yet."));
    return;
  }
  const words = p.cv_text.split(/\s+/).filter(Boolean).length;
  info.replaceChildren(
    el("span", { class: "ok" }, "✓ "),
    el("b", {}, p.cv_filename || "Pasted CV text"),
    ` · ${words.toLocaleString()} words`,
    p.cv_structured ? " · read by AI" : "");
}

function renderPagesInfo() {
  $("#companyPagesInfo").replaceChildren(...(state.profile.company_pages_info || []).map((pg) =>
    pg.type
      ? el("div", { class: "good" }, `✓ ${COMPANY_SOURCES[pg.type]}: ${pg.name}`)
      : el("div", { class: "bad" }, `✗ Not a Workday, Greenhouse, Lever or Ashby link: ${pg.url}`)));
}

function profilePayload() {
  const p = state.profile;
  return {
    titles: p.titles, required_terms: p.required_terms, skills: p.skills, exclude_keywords: p.exclude_keywords,
    years_experience: p.years_experience, experience_months: p.experience_months,
    location: p.location, country: p.country, distance: p.distance, work_mode: p.work_mode,
    min_salary: p.min_salary, salary_interval: p.salary_interval, hide_no_salary: p.hide_no_salary,
    sites: p.sites, company_pages: p.company_pages, results_per_site: p.results_per_site,
  };
}

let saveTimer;
function saveSoon() {
  clearTimeout(saveTimer);
  $("#saveStatus").textContent = "Saving…";
  renderQueryPreview();
  saveTimer = setTimeout(saveProfile, 600);
}
async function saveProfile() {
  try {
    const saved = await api("/api/profile", { method: "PUT", body: profilePayload() });
    state.profile.company_pages_info = saved.company_pages_info;
    state.profile.search_queries = saved.search_queries;
    state.profileChanged = true;  // results get re-scored next time Find jobs is shown
    renderPagesInfo();
    renderQueryPreview();
    renderSearchSummary();
    $("#saveStatus").textContent = "All changes saved ✓";
  } catch (err) {
    $("#saveStatus").textContent = "Couldn't save: " + err.message;
  }
}

/* ---------- CV upload & AI reading ---------- */
const dz = $("#dropzone");
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
dz.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) uploadCv(e.dataTransfer.files[0]); });
$("#cvFile").addEventListener("change", (e) => { if (e.target.files[0]) uploadCv(e.target.files[0]); e.target.value = ""; });

async function uploadCv(file) {
  const fd = new FormData();
  fd.append("file", file);
  $("#cvInfo").replaceChildren(el("span", { class: "spinner" }), " Reading file…");
  try {
    state.profile = await api("/api/cv", { method: "POST", body: fd });
    renderProfile();
    toast("CV loaded");
    if (state.meta.ai_enabled) analyzeCv();
  } catch (err) {
    renderCvInfo();
    toast(err.message, true);
  }
}

$("#analyzeBtn").addEventListener("click", analyzeCv);
async function analyzeCv() {
  if (!state.profile.cv_text) { toast("Upload your CV first.", true); return; }
  if (!state.meta.ai_enabled) { toast("Reading your CV needs an API key (see below). You can type your job titles and skills yourself instead.", true); return; }
  const btn = $("#analyzeBtn");
  btn.disabled = true;
  const box = $("#suggestions");
  box.replaceChildren(el("div", { class: "loading" }, el("span", { class: "spinner" }), "Reading your CV… this takes about half a minute."));
  try {
    const res = await api("/api/cv/analyze", { method: "POST" });
    state.profile = res.profile;
    renderProfile();
    const s = res.suggestion;
    const missing = s.suggested_titles.filter((t) => !state.profile.titles.some((x) => x.toLowerCase() === t.toLowerCase()));
    box.replaceChildren(el("div", { class: "suggest" },
      el("div", {}, el("b", {}, "Done. "), `Your skills and experience are filled in (${state.profile.skills.length} skills, ${s.years_experience} years).`),
      missing.length ? el("div", { style: "margin-top:8px" }, "More job titles that fit your CV (click to add):") : null,
      missing.length ? el("div", { class: "chips" }, missing.map((t) =>
        el("span", { class: "chip", role: "button", tabindex: "0", onclick: (e) => {
          state.profile.titles.push(t); chipRenderers.titles(); saveSoon(); e.currentTarget.remove();
        } }, "+ " + t))) : null));
    toast("CV read. Check the job titles and skills, then search.");
  } catch (err) {
    box.replaceChildren();
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

$("#saveKey").addEventListener("click", async () => {
  const key = $("#apiKey").value.trim();
  if (!key) return toast("Paste your API key first.", true);
  try {
    await api("/api/apikey", { method: "POST", body: { key } });
    $("#apiKey").value = "";
    state.meta.ai_enabled = true;
    renderAiStatus();
    toast("API key saved");
  } catch (err) { toast(err.message, true); }
});

/* ================= search ================= */
$$("#periods button").forEach((b) => b.addEventListener("click", () => {
  state.period = b.dataset.period;
  $$("#periods button").forEach((x) => x.classList.toggle("active", x === b));
  renderPeriodHint();
}));

function renderPeriodHint() {
  const last = state.meta.last_search;
  let text = "";
  if (state.period === "since_last") {
    text = last ? `Everything since ${fmtDateTime(last.started_at)} (${relTime(last.started_at)}).` : "No earlier search yet, so this covers the last week.";
  } else if (last) {
    text = `Last search ${relTime(last.started_at)}.`;
  }
  $("#periodHint").textContent = text;
}

// "4 applied · 3 replied (75%) · 2 reached an interview"
function trackerSummary(t) {
  if (!t.applied) return "Mark a job as applied when you send your application, and its progress is kept here.";
  return [
    `${t.applied} applied`,
    `${t.replied} replied (${t.reply_rate}%)`,
    t.interviewed ? `${t.interviewed} reached an interview` : null,
    t.by_stage.saved ? `${t.by_stage.saved} saved for later` : null,
  ].filter(Boolean).join(" · ");
}

function renderSearchSummary() {
  const p = state.profile;
  const box = $("#searchSummary");
  if (state.view === "tracked") { box.replaceChildren(state.tracker ? trackerSummary(state.tracker) : ""); return; }
  const goProfile = (label) => el("a", { href: "#", onclick: (e) => { e.preventDefault(); showTab("profile"); } }, label);
  const req = p.required_terms || [];
  if (!p.titles.length && !req.length) {
    box.replaceChildren("Start in ", goProfile("Profile & CV"), ": add your CV and the jobs you want, then come back here to search.");
    return;
  }
  const u = (t) => el("u", {}, t);
  const what = p.titles.length && req.length ? [...joinOr(p.titles.map(u)), " roles with ", ...joinAnd(req.map(u)), " in the title,"]
    : req.length ? ["roles with ", ...joinAnd(req.map(u)), " in the title,"]
    : [...joinOr(p.titles.map(u)), " roles"];
  const where = p.work_mode === "remote" ? [" that are ", u("remote")]
    : [" in ", u(p.location || "(no city set)"), p.work_mode === "both" ? " and remote" : ""];
  const per = { yearly: "a year", monthly: "a month", hourly: "an hour" }[p.salary_interval] || "a year";
  const pay = p.min_salary ? [", paying ", u(`${fmtMoney(p.min_salary)} ${per}`), " or more"] : [];
  const sites = p.sites.map(sourceLabel);
  const pages = (p.company_pages_info || []).filter((x) => x.type).length;
  box.replaceChildren(...[
    "Looking for ", ...what, ...where, ...pay,
    ...(sites.length ? [" on ", ...joinAnd(sites)] : []),
    pages ? `${sites.length ? " plus" : " on"} ${pages} company page${pages > 1 ? "s" : ""}` : "",
    ". ", goProfile("Edit"),
  ].filter((x) => x !== ""));
}

function renderHeadline() {
  const eyebrow = $("#heroEyebrow");
  const h1 = $("#heroTitle");
  const set = (main, em) => h1.replaceChildren(main, " ", el("em", {}, em));
  $("#searchBtn").textContent = state.search && state.search.started_at ? "Search again" : "Find jobs";
  renderSearchSummary();
  if (state.view === "tracked") {
    const t = state.tracker;
    eyebrow.textContent = "My applications";
    if (!t || !state.jobs.length) set("No applications", "yet.");
    else if (!t.applied) set(`${plural(t.by_stage.saved, "saved job")},`, "ready to apply to.");
    else set(`${plural(t.applied, "application")},`,
      t.by_stage.offer ? `${plural(t.by_stage.offer, "offer")} in hand.`
      : t.by_stage.interview ? `${plural(t.by_stage.interview, "interview")} under way.`
      : t.by_stage.applied ? "waiting to hear back." : "all answered.");
    return;
  }
  const s = state.search;
  if (!s) { eyebrow.textContent = "Ready when you are"; set("Let's find your", "next job."); return; }
  if (s.status === "running") { eyebrow.textContent = "Searching now"; set("Going through the job sites", "for you…"); return; }
  const day = s.started_at ? new Date(s.started_at).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) : "";
  eyebrow.textContent = [day, s.params?.label, s.status === "cancelled" ? "stopped early" : s.status === "interrupted" ? "interrupted" : null]
    .filter(Boolean).join(" · ");
  if (!state.jobs.length && (s.status === "cancelled" || s.status === "interrupted")) {
    set("That search was", s.status === "cancelled" ? "cancelled." : "interrupted.");
    return;
  }
  const visible = state.jobs.filter((j) => !isFiltered(j));
  const fresh = visible.filter((j) => j.is_new).length;
  if (!visible.length) set("No matching jobs", "this time.");
  else if (fresh === visible.length) set(plural(visible.length, "job"), "found for you.");
  else if (fresh) set(plural(fresh, "new job"), "since your last look.");
  else set("Nothing new", "since your last look.");
}

$("#searchBtn").addEventListener("click", async () => {
  clearTimeout(saveTimer);
  await saveProfile();
  try {
    const res = await api("/api/search", { method: "POST", body: { period: state.period } });
    $("#searchBtn").disabled = true;
    $("#sourceErrors").classList.add("hidden");
    setView("search", false);
    state.search = { status: "running", errors: {} };
    state.jobs = [];
    renderJobs();
    showProgress({ done: 0, total: 0, log: [`Searching ${res.label}…`] });
    pollSearch(res.search_id);
  } catch (err) {
    toast(err.message, true);
  }
});

function showProgress(pr) {
  $("#progress").classList.remove("hidden");
  const pct = pr.total ? Math.round((pr.done / pr.total) * 100) : 3;
  $("#progressFill").style.width = Math.max(pct, 3) + "%";
  $("#progressText").textContent = pr.total ? `Searching… ${pr.done} of ${pr.total} searches done` : "Starting search…";
  $("#progressLog").replaceChildren(...(pr.log || []).slice(-8).map((l) => el("li", {}, l)));
}

$("#cancelSearch").addEventListener("click", async () => {
  const btn = $("#cancelSearch");
  if (!state.runningSearchId) return;
  btn.disabled = true;
  btn.textContent = "Cancelling…";
  try {
    await api(`/api/search/${state.runningSearchId}/cancel`, { method: "POST", body: {} });
  } catch (err) {
    toast(err.message, true);
  }
});

async function pollSearch(id) {
  if (state.runningSearchId !== id) {
    state.runningSearchId = id;
    $("#cancelSearch").disabled = false;
    $("#cancelSearch").textContent = "Cancel search";
  }
  let data;
  try {
    data = await api(`/api/search/${id}`);
  } catch {
    setTimeout(() => pollSearch(id), 3000);
    return;
  }
  if (data.progress.status === "running") {
    showProgress(data.progress);
    setTimeout(() => pollSearch(id), 1500);
    return;
  }
  $("#progress").classList.add("hidden");
  $("#searchBtn").disabled = false;
  state.runningSearchId = null;
  state.meta = await api("/api/meta");
  renderPeriodHint();
  setView("search", false);
  await loadJobs(id);
  const newCount = state.jobs.filter((j) => j.is_new).length;
  if (data.search.status === "failed") toast("The search failed. See the details above the results.", true);
  else if (data.search.status === "cancelled") toast(`Search cancelled. Kept the ${plural(data.search.total, "job")} found before you stopped it.`);
  else if (data.progress.status === "interrupted") toast("That search was cut off because Job Finder was closed or restarted. Search again to run it.", true);
  else toast(`Found ${data.search.total} jobs (${newCount} new)`);
}

function friendlyError(site, msg) {
  const name = sourceLabel(site.split(":")[0]) + (site.includes(":") ? ` (${site.split(":")[1]})` : "");
  let why = msg;
  if (/no job data/i.test(msg) && site === "google") why = "Google returned nothing; it often blocks automated searches. Other sites are unaffected.";
  else if (/429|rate/i.test(msg)) why = "The site is limiting requests right now. Try again in a while.";
  else if (/403|blocked/i.test(msg)) why = "The site blocked the request. Try again later.";
  else if (why.length > 180) why = why.slice(0, 180) + "…";
  return `${name}: ${why}`;
}

function renderErrors() {
  const box = $("#sourceErrors");
  const errs = state.view === "search" && state.search ? Object.entries(state.search.errors || {}) : [];
  if (!errs.length) return box.classList.add("hidden");
  box.replaceChildren(el("b", {}, "Some sources had problems:"), el("ul", {}, errs.map(([s, m]) => el("li", {}, friendlyError(s, m)))));
  box.classList.remove("hidden");
}

/* ================= results: list + details ================= */
function setView(view, reload = true) {
  state.view = view;
  updateNav();
  if (reload) loadJobs();
}
["#filterText", "#sortBy", "#onlyNew", "#showFiltered"].forEach((s) => $(s).addEventListener("input", renderJobs));
$("#minScore").addEventListener("input", () => { $("#minScoreVal").textContent = $("#minScore").value; renderJobs(); });

async function loadJobs(searchId) {
  const q = state.view === "tracked" ? "?view=tracked" : searchId ? `?search_id=${searchId}` : "";
  try {
    const data = await api("/api/jobs" + q);
    state.search = data.search;
    state.jobs = data.jobs;
    if (data.tracker) state.tracker = data.tracker;
    state.selected.clear();
    updateSelectionBar();
    renderJobs();
    renderErrors();
    refreshTracker();
    // Pick up a search that's still running (e.g. after reloading the page). Only once per
    // search, so a search the server no longer runs can't bounce the page back and forth.
    const s = data.search;
    if (state.view === "search" && s && s.status === "running" && !state.runningSearchId && !state.resumed.has(s.id)) {
      state.resumed.add(s.id);
      $("#searchBtn").disabled = true;
      showProgress({ done: 0, total: 0, log: ["A search is still running…"] });
      pollSearch(s.id);
    }
  } catch (err) { toast(err.message, true); }
}

function isFiltered(j) { return !!j.filtered || j.status === "hidden"; }

function renderJobs() {
  const text = $("#filterText").value.trim().toLowerCase();
  const minScore = +$("#minScore").value;
  const onlyNew = $("#onlyNew").checked;
  const showFiltered = $("#showFiltered").checked;
  const sort = $("#sortBy").value;
  const tracking = state.view === "tracked";

  const filteredCount = state.jobs.filter(isFiltered).length;
  $("#filteredCount").textContent = filteredCount;

  const list = state.jobs.filter((j) =>
    (showFiltered || tracking || !isFiltered(j)) &&
    j.score >= minScore &&
    (!onlyNew || tracking || j.is_new) &&
    (!text || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(text)));

  const pay = (j) => j.salary_max || j.salary_min || 0;
  const byDate = (a, b) => (b.date_posted || "").localeCompare(a.date_posted || "");
  if (sort === "date") list.sort((a, b) => byDate(a, b) || b.score - a.score);
  else if (sort === "salary") list.sort((a, b) => pay(b) - pay(a) || b.score - a.score);
  else list.sort((a, b) => b.score - a.score || byDate(a, b));
  // Grouped by stage; the order picked above still applies inside each group.
  if (tracking) list.sort((a, b) => STAGE_GROUPS.indexOf(a.status) - STAGE_GROUPS.indexOf(b.status));
  state.visible = list;

  $("#resultsMeta").textContent = tracking
    ? `${list.length} of ${plural(state.jobs.length, "job")}`
    : state.search && state.search.started_at ? `${list.length} of ${state.jobs.length} jobs` : "";

  $("#jobList").replaceChildren(...list.flatMap((j, i) => (tracking && j.status !== list[i - 1]?.status
    ? [stageHead(j.status, list), jobRow(j)] : [jobRow(j)])));
  if (!list.some((j) => j.id === state.activeId)) state.activeId = list[0]?.id || null;
  markActive();
  renderDetail();

  let msg = null;
  if (tracking && !state.jobs.length) msg = ["Nothing here yet", "In Find jobs, save a job or mark it as applied, and it shows up here."];
  else if (tracking && !list.length) msg = ["Nothing matches these filters", "Loosen the filters above."];
  else if (state.view === "search" && !state.search) msg = ["No searches yet", "Pick a period above and click Find jobs."];
  else if (state.view === "search" && state.search.status === "running") msg = ["Searching…", "Results appear here when the search finishes, usually within a minute."];
  else if (!state.jobs.length && state.search?.status === "cancelled") msg = ["Search cancelled", "It was stopped before any jobs came back. Click Search again when you're ready."];
  else if (!state.jobs.length && state.search?.status === "interrupted") msg = ["Search interrupted", "Job Finder was closed or restarted while this search was running. Click Search again to run it."];
  else if (!state.jobs.length) msg = ["No jobs found", "Try a longer period, more job titles, a bigger radius or more sites."];
  else if (!list.length) msg = ["Nothing matches these filters", filteredCount ? `${filteredCount} jobs were filtered out by your profile settings. Tick “Show filtered out” to see them.` : "Loosen the filters above."];
  $("#split").classList.toggle("hidden", !list.length);
  $("#emptyState").classList.toggle("hidden", !msg);
  if (msg) $("#emptyState").replaceChildren(el("h3", {}, msg[0]), el("div", {}, msg[1]));
  renderHeadline();
}

function stageHead(stage, list) {
  return el("h2", { class: `stage-head ${stage}` }, STAGES[stage], el("span", {}, String(list.filter((j) => j.status === stage).length)));
}

function rowKicker(j) {
  if (j.status === "hidden") return ["Hidden", "muted"];
  if (state.view === "tracked") {
    const last = j.history?.at(-1);
    return last ? [`Since ${fmtDay(last.changed_at)}`, "muted"] : null;
  }
  if (isTracked(j)) return [STAGES[j.status], "ochre"];
  if (j.filtered) return ["Filtered out", "muted"];
  if (j.is_new && state.view === "search") return ["New", "new"];
  if (j.tailored_id) return ["CV tailored", "fern"];
  return null;
}

function jobRow(j) {
  const selected = state.selected.has(j.id);
  const row = el("article", {
    class: `jrow${isFiltered(j) && !isTracked(j) ? " filtered" : ""}${j.id === state.activeId ? " active" : ""}`,
    "data-id": j.id, tabindex: "0", "aria-label": `${j.title} at ${j.company || "unknown company"}`,
  });
  row.addEventListener("click", (e) => { if (!e.target.closest("input, a, button")) selectJob(j.id); });
  row.addEventListener("keydown", (e) => { if (e.key === "Enter") selectJob(j.id); });
  const kick = rowKicker(j);
  const pay = fmtPayShort(j);
  const meta = [j.company, j.location, postedLabel(j.date_posted)].filter(Boolean);
  row.append(
    el("input", { type: "checkbox", "aria-label": "Select for tailoring", checked: selected,
      onchange: (e) => toggleSelect(j.id, e.target.checked) }),
    el("div", { class: `score ${j.label}`, title: `Match ${j.score}/100` }, String(j.score), el("small", {}, "match")),
    el("div", {},
      kick ? el("div", { class: `kick ${kick[1]}` }, kick[0]) : null,
      el("div", { class: "ttl" }, j.title),
      el("div", { class: "meta" }, meta.flatMap((m, i) => (i ? [el("i", {}, "/"), m] : [m])))),
    el("div", { class: "side" },
      pay ? el("div", { class: "pay" }, pay) : el("div", { class: "pay np" }, "Pay not listed"),
      el("div", { class: "src" }, sourcesText(j))));
  return row;
}

function selectJob(id) {
  state.activeId = id;
  if (!wide()) {
    const j = state.jobs.find((x) => x.id === id);
    if (j) openJob(j);
    return;
  }
  markActive();
  renderDetail();
}
function markActive() {
  $$("#jobList .jrow").forEach((r) => r.classList.toggle("active", r.dataset.id === state.activeId));
}

// ↑ / ↓ move through the list.
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeDrawer(); return; }
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  if (state.tab !== "search" || !wide() || !$("#drawer").classList.contains("hidden")) return;
  if (e.target.closest && e.target.closest("input, textarea, select")) return;
  const list = state.visible;
  if (!list.length) return;
  const i = list.findIndex((x) => x.id === state.activeId);
  const next = list[Math.max(0, Math.min(list.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
  e.preventDefault();
  selectJob(next.id);
  $(`#jobList .jrow[data-id="${next.id}"]`)?.scrollIntoView({ block: "nearest" });
});

async function renderDetail() {
  const pane = $("#jobDetail");
  const j = state.jobs.find((x) => x.id === state.activeId);
  if (!j) { pane.replaceChildren(el("div", { class: "detail-empty" }, "Pick a job to see it here.")); return; }
  pane.replaceChildren(...detailContent(j, state.details[j.id]));
  pane.scrollTop = 0;
  if (!state.details[j.id]) {
    try { state.details[j.id] = await api(`/api/jobs/${j.id}`); } catch { return; }
    if (state.activeId === j.id && wide()) pane.replaceChildren(...detailContent(j, state.details[j.id]));
  }
}

/* Job descriptions arrive as Markdown. Render the common parts (headings, bullets, bold, links)
   by building DOM nodes, never HTML strings, so posting text can't inject markup. */
function inlineMd(s) {
  const out = [];
  const re = /\*\*([^*]+)\*\*|__([^_]+)__|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;
  let last = 0, m;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    if (m[1] || m[2]) out.push(el("b", {}, (m[1] || m[2]).trim()));
    else out.push(el("a", { href: m[4], target: "_blank", rel: "noopener noreferrer" }, m[3]));
    last = re.lastIndex;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}
function renderMarkdown(text) {
  const blocks = [];
  let list = null, para = [];
  const flushPara = () => {
    if (para.length) blocks.push(el("p", {}, para.flatMap((line, i) => (i ? [el("br"), ...inlineMd(line)] : inlineMd(line)))));
    para = [];
  };
  const flushList = () => { if (list) blocks.push(list); list = null; };
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim().replace(/\\([\\`*_{}[\]()#+\-.!&<>|~])/g, "$1");
    let m;
    if (!line || /^(-{3,}|\*{3,}|_{3,})$/.test(line)) { flushPara(); flushList(); continue; }
    if ((m = line.match(/^#{1,6}\s+(.*)$/)) || (m = line.match(/^\*\*([^*]{2,80})\*\*:?$/))) {
      flushPara(); flushList();
      blocks.push(el("h4", {}, m[1].replace(/\*\*/g, "").replace(/:$/, "")));
      continue;
    }
    if ((m = line.match(/^(?:[-*•·]|\d{1,2}[.)])\s+(.*)$/))) {
      flushPara();
      if (!list) list = el("ul");
      list.append(el("li", {}, inlineMd(m[1])));
      continue;
    }
    flushList();
    para.push(line);
  }
  flushPara(); flushList();
  return blocks;
}

function fact(label, value, cls) {
  return el("div", {}, el("small", {}, label), el("b", { class: cls || null }, value));
}

function alsoChecked(j) {
  const p = state.profile;
  const items = [];
  const missing = j.missing_terms || [];
  (p.required_terms || []).forEach((t) => items.push(missing.some((m) => m.toLowerCase() === t.toLowerCase())
    ? ["warn", `Title doesn't include “${t}”`]
    : ["ok", (j.similar_terms || []).includes(t) ? `Title has another word for “${t}”` : `Title includes “${t}”`]));
  const years = experienceYears(p);
  if (j.required_years) {
    if (years === null) items.push(["info", `Asks for ${j.required_years}+ years of experience`]);
    else items.push([j.required_years > years + 1 ? "warn" : "ok", `Asks for ${j.required_years}+ years, you have ${fmtExperience(p)}`]);
  }
  if (j.salary_ok === true) items.push(["ok", p.min_salary ? "Pays at least your minimum" : "Pay is listed"]);
  else if (j.salary_ok === false) items.push(["warn", "Pays below your minimum"]);
  else items.push(["info", "Pay isn't listed"]);
  if (p.titles.length) {
    if (j.title_match >= 100) items.push(["ok", "Title matches what you're looking for"]);
    else if (j.title_field) items.push(["ok", `Title belongs to your field, ${j.title_field}`]);
    else if (j.title_from_description) items.push(["info", `General title, but the description mentions your job titles ${j.title_from_description} times`]);
    else items.push(["info", `Title is a ${j.title_match}% match for your job titles`]);
  }
  if (j.is_remote) items.push(["ok", "Remote"]);
  if (j.has_description === false) items.push(["warn", "No description, so skills couldn't be checked"]);
  if (j.filtered) items.push(["warn", `Filtered out: ${j.filtered}`]);
  return items.map(([k, t]) => el("li", { class: k }, t));
}

// Where an application stands: one button per stage. (Not a drop-down: moving through one with the
// arrow keys would log every stage passed on the way.)
function stagePicker(j) {
  return el("div", { class: "stages" },
    el("div", { class: "pills", role: "group", "aria-label": "Stage" },
      Object.entries(STAGES).map(([stage, label]) => el("button", {
        class: stage === j.status ? "active" : null, "aria-pressed": String(stage === j.status),
        onclick: () => { if (stage !== j.status) setStatus(j, stage); },
      }, label))),
    el("button", { class: "ghost small", title: "Take it off My applications", onclick: () => {
      if (j.status !== "saved" && !confirm("Take this job off My applications? If you add it again, its timeline continues.")) return;
      setStatus(j, "");
    } }, "Remove"));
}

// The logged stage changes, e.g. "Applied Dec 3 → Interview Dec 11".
function timeline(history) {
  if (!history?.length) return null;
  const steps = history.map((s) => [STAGES[s.to_stage] || "Removed", fmtDay(s.changed_at), fmtDateTime(s.changed_at)]);
  // Saved before the app kept a log, so there's no date for that step.
  if (history[0].from_stage) steps.unshift([STAGES[history[0].from_stage], "date not recorded", null]);
  return el("ol", { class: "timeline", "aria-label": "Timeline" },
    steps.map(([label, day, exact]) => el("li", { title: exact }, el("b", {}, label), el("small", {}, day))));
}

function detailContent(j, full) {
  const link = j.url_direct || j.url;
  const ai = state.meta.ai_enabled;
  const tracked = isTracked(j);
  const flagged = !tracked && (j.status === "hidden" || j.filtered);
  const crumb = tracked ? [STAGES[j.status], `${j.label} match`, postedLabel(j.date_posted)].filter(Boolean).join(" · ")
    : j.status === "hidden" ? "Hidden by you"
    : j.filtered ? `Filtered out · ${j.filtered}`
    : [`${j.label} match`, j.is_new && state.view === "search" ? "new" : null, postedLabel(j.date_posted)].filter(Boolean).join(" · ");
  const desc = full ? (full.description || "").trim() : "";
  return [
    el("div", { class: "crumb" + (flagged ? " warn" : "") }, crumb),
    el("h2", {}, j.title),
    el("div", { class: "dsub" }, [j.company, j.location, j.is_remote ? "Remote" : null].filter(Boolean).join(" · ")),
    el("div", { class: "actions" },
      el("button", { class: "primary", title: COPY_HINT, onclick: () => copyForClaude([j]) }, "Copy for Claude"),
      j.tailored_id
        ? el("button", { onclick: () => openTailored(j.tailored_id) }, "View tailored CV")
        : ai ? el("button", { onclick: () => tailorOne(j) }, "Tailor automatically") : null,
      tracked ? null : [
        el("button", { onclick: () => setStatus(j, "saved") }, "☆ Save"),
        el("button", { title: "Keep track of it in My applications", onclick: () => setStatus(j, "applied") }, "✓ I applied"),
        el("button", { onclick: () => setStatus(j, j.status === "hidden" ? "" : "hidden") }, j.status === "hidden" ? "Unhide" : "Hide")],
      isHttp(link) ? el("a", { class: "btn", href: link, target: "_blank", rel: "noopener noreferrer" }, "Open posting ↗") : null),
    tracked ? stagePicker(j) : null,
    timeline(full?.history),
    el("div", { class: "facts" },
      fact("Pay", fmtPayShort(j) ? `${fmtPayShort(j)} a year` : j.salary_text || "Not listed", fmtPayShort(j) ? "mono" : null),
      fact("Posted", postedLabel(j.date_posted) || "Unknown"),
      fact("Type", j.job_type || "Not stated"),
      fact("Found on", sourcesText(j))),
    el("div", { class: "fit" },
      el("div", { class: "fit-head" },
        el("div", { class: `big ${j.label}` }, String(j.score)),
        el("div", { class: "fit-label" },
          el("b", {}, `${j.label} match`),
          el("div", { class: "meter" }, el("div", { class: j.label, style: `width:${j.score}%` })))),
      el("div", { class: "fit-cols" },
        el("div", {}, el("h4", {}, "Your skills it mentions"),
          j.matched_skills.length
            ? el("ul", { class: "checks" }, j.matched_skills.map((s) => el("li", { class: "ok" }, s)))
            : el("p", { class: "muted", style: "margin:0;font-size:13.5px" }, state.profile.skills.length
              ? "None of your listed skills appear in the posting." : "Add your skills in Profile & CV to see matches.")),
        el("div", {}, el("h4", {}, "Also checked"), el("ul", { class: "checks" }, alsoChecked(j))))),
    el("div", { class: "about-h" }, "About the role"),
    full
      ? el("div", { class: "description" }, desc ? renderMarkdown(desc) : "No description was available. Open the posting to read it.")
      : el("div", { class: "description muted" }, j.snippet ? j.snippet + "…" : "Loading…"),
  ].filter(Boolean);
}

async function setStatus(j, status) {
  try {
    const { history } = await api(`/api/jobs/${j.id}/status`, { method: "POST", body: { status } });
    Object.assign(j, { status, history });
    if (state.details[j.id]) Object.assign(state.details[j.id], { status, history });
    if (state.view === "tracked" && !isTracked(j)) state.jobs = state.jobs.filter((x) => x.id !== j.id);
    renderJobs();
    refreshTracker();
    if (!$("#drawer").classList.contains("hidden") && $("#drawerKicker").textContent === "Job posting") openJob(j);
  } catch (err) { toast(err.message, true); }
}

function toggleSelect(id, on) {
  if (on) state.selected.add(id); else state.selected.delete(id);
  updateSelectionBar();
}
function updateSelectionBar() {
  const n = state.selected.size;
  const ai = !!state.meta?.ai_enabled;
  $("#tailorSelected").classList.toggle("hidden", !ai);
  $("#copySelected").classList.toggle("primary", !ai);
  $("#selectionBar").classList.toggle("hidden", n === 0 && !state.tailoring);
  if (!state.tailoring) $("#selCount").textContent = `${n} job${n === 1 ? "" : "s"} selected`;
}
$("#clearSel").addEventListener("click", () => { state.selected.clear(); updateSelectionBar(); renderJobs(); });

// The count in the menu and the numbers on My applications.
async function refreshTracker() {
  try {
    const data = await api("/api/jobs?view=tracked");
    state.tracker = data.tracker;
    $("#trackedCount").textContent = data.jobs.length || "";
    if (state.view === "tracked") renderHeadline();
  } catch { /* ignore */ }
}

/* ================= side panel (drawer) ================= */
function openDrawer(kicker, title, sub) {
  $("#drawerKicker").textContent = kicker || "";
  $("#drawerTitle").textContent = title || "";
  $("#drawerSub").textContent = sub || "";
  $("#drawer").classList.remove("hidden");
  $("#drawerBackdrop").classList.remove("hidden");
  $("#drawer").setAttribute("aria-hidden", "false");
  const body = $("#drawerBody");
  body.replaceChildren();
  body.scrollTop = 0;
  return body;
}
function closeDrawer() {
  $("#drawer").classList.add("hidden");
  $("#drawerBackdrop").classList.add("hidden");
  $("#drawer").setAttribute("aria-hidden", "true");
}
$("#drawerClose").addEventListener("click", closeDrawer);
$("#drawerBackdrop").addEventListener("click", closeDrawer);

// Job details in the side panel, used on narrow windows where the split view doesn't fit.
async function openJob(j) {
  const body = openDrawer("Job posting", j.title, [j.company, j.location].filter(Boolean).join(" · "));
  body.append(el("div", { class: "loading" }, el("span", { class: "spinner" }), "Loading…"));
  try {
    const full = state.details[j.id] || (state.details[j.id] = await api(`/api/jobs/${j.id}`));
    body.replaceChildren(...detailContent(j, full).slice(3));
  } catch (err) {
    body.replaceChildren(el("p", {}, err.message));
  }
}

/* ================= Copy for Claude (uses the person's Claude subscription, no API key) ================= */
const COPY_HINT = "Copies your CV, this job and tailoring instructions, to paste into Claude";
const CLAUDE_URL = "https://claude.ai/new";
const MAX_COPY_JOBS = 5;

async function copyForClaude(jobs) {
  if (!state.profile.cv_text) { toast("Upload your CV in Profile & CV first.", true); return; }
  if (jobs.length > MAX_COPY_JOBS) { toast(`Pick up to ${MAX_COPY_JOBS} jobs at a time for one Claude message.`, true); return; }
  const promptPromise = api("/api/claude-prompt", { method: "POST", body: { job_ids: jobs.map((j) => j.id) } }).then((r) => r.prompt);
  let copied = false;
  try {
    // Passing a promise keeps the click's permission to write to the clipboard while the text loads.
    if (window.ClipboardItem && navigator.clipboard?.write) {
      await navigator.clipboard.write([new ClipboardItem({ "text/plain": promptPromise.then((t) => new Blob([t], { type: "text/plain" })) })]);
    } else {
      await navigator.clipboard.writeText(await promptPromise);
    }
    copied = true;
  } catch { /* shown as "Copy message" below */ }
  let prompt;
  try { prompt = await promptPromise; } catch (err) { toast(err.message, true); return; }
  showClaudePanel(jobs, prompt, copied);
}

function showClaudePanel(jobs, prompt, copied) {
  const one = jobs.length === 1;
  const body = openDrawer("Tailor with your Claude subscription",
    one ? jobs[0].title : `${jobs.length} jobs`,
    one ? [jobs[0].company, jobs[0].location].filter(Boolean).join(" · ") : jobs.map((j) => j.title).join(" · "));
  const text = el("textarea", { rows: "16", readonly: true, "aria-label": "Message for Claude" });
  text.value = prompt;
  const copyBtn = el("button", { class: copied ? null : "primary" }, copied ? "Copy again" : "Copy message");
  copyBtn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(prompt); }
    catch { text.select(); document.execCommand("copy"); }
    copyBtn.textContent = "✓ Copied";
  });
  body.append(
    el("ol", { class: "steps" },
      el("li", {}, copied ? el("b", {}, "Copied to your clipboard. ") : el("b", {}, "Click Copy message. "),
        `It contains your CV, the job posting${one ? "" : "s"} and instructions to keep everything truthful.`),
      el("li", {}, "Open ", el("a", { href: CLAUDE_URL, target: "_blank", rel: "noopener noreferrer" }, "claude.ai"),
        " or the Claude app, start a new chat and paste with Ctrl+V."),
      el("li", {}, `Claude replies with a fit score, what matches, gaps, what it changed and the tailored CV${one ? "" : " for each job"}. ` +
        "Paste the CV into Word, or ask Claude for a .docx file. Check it before you send it.")),
    el("div", { class: "drawer-actions" },
      el("a", { class: copied ? "btn primary" : "btn", href: CLAUDE_URL, target: "_blank", rel: "noopener noreferrer" }, "Open Claude ↗"),
      copyBtn),
    el("details", {}, el("summary", {}, "See the message"), text));
  if (copied) toast("Copied. Paste it into Claude.");
}

$("#copySelected").addEventListener("click", () => copyForClaude(state.jobs.filter((j) => state.selected.has(j.id))));

/* ================= automatic tailoring (API key) ================= */
function canTailor() {
  if (!state.meta.ai_enabled) { toast("Automatic tailoring needs an API key. Use Copy for Claude instead.", true); return false; }
  if (!state.profile.cv_text) { toast("Upload your CV in Profile & CV first.", true); return false; }
  return true;
}

async function tailorOne(j) {
  if (!canTailor()) return;
  const body = openDrawer("Tailoring your CV", j.title, [j.company, j.location].filter(Boolean).join(" · "));
  body.append(el("div", { class: "loading" }, el("span", { class: "spinner" }),
    "Rewriting your CV for this job… this usually takes 30–90 seconds. Only facts from your CV are used."));
  try {
    const t = await api(`/api/jobs/${j.id}/tailor`, { method: "POST" });
    j.tailored_id = t.id;
    renderJobs();
    refreshTailoredCount();
    if (!$("#drawer").classList.contains("hidden") && $("#drawerTitle").textContent === j.title) renderTailoredDrawer(t);
  } catch (err) {
    body.replaceChildren(el("p", {}, "Couldn't tailor the CV: " + err.message));
  }
}

$("#tailorSelected").addEventListener("click", async () => {
  if (!canTailor() || state.tailoring) return;
  const jobs = state.jobs.filter((j) => state.selected.has(j.id));
  if (!jobs.length) return;
  state.tailoring = true;
  $("#tailorSelected").disabled = true;
  let done = 0, failed = 0;
  const update = () => { $("#selCount").textContent = `Tailoring… ${done + failed} of ${jobs.length} done`; };
  update();
  const queue = [...jobs];
  async function worker() {
    while (queue.length) {
      const j = queue.shift();
      try {
        const t = await api(`/api/jobs/${j.id}/tailor`, { method: "POST" });
        j.tailored_id = t.id; done++;
      } catch (err) {
        failed++;
        toast(`${j.title}: ${err.message}`, true);
      }
      update();
    }
  }
  await Promise.all([worker(), worker()]);
  state.tailoring = false;
  state.selected.clear();
  $("#tailorSelected").disabled = false;
  updateSelectionBar();
  renderJobs();
  refreshTailoredCount();
  toast(`${done} tailored CV${done === 1 ? "" : "s"} ready${failed ? `, ${failed} failed` : ""}. See Tailored CVs.`);
});

async function openTailored(id) {
  const body = openDrawer("Tailored CV", "Loading…", "");
  body.append(el("div", { class: "loading" }, el("span", { class: "spinner" }), "Loading…"));
  try {
    renderTailoredDrawer(await api(`/api/tailored/${id}`));
  } catch (err) { body.replaceChildren(el("p", {}, err.message)); }
}

function list(items) { return el("ul", {}, (items || []).map((i) => el("li", {}, i))); }

function cvPreview(cv) {
  const entry = (bold, rest, right, sub, bullets) => [
    el("div", { class: "entry" }, el("span", {}, el("b", {}, bold), rest ? ` — ${rest}` : ""), el("span", { class: "muted" }, right)),
    sub ? el("div", { class: "muted" }, el("i", {}, sub)) : null,
    bullets && bullets.length ? list(bullets) : null,
  ];
  return el("div", { class: "cv-preview" },
    el("h1", {}, cv.name),
    cv.headline ? el("div", {}, el("b", {}, cv.headline)) : null,
    cv.contact?.length ? el("div", { class: "muted" }, cv.contact.join("  |  ")) : null,
    cv.summary ? [el("h3", {}, "Summary"), el("p", {}, cv.summary)] : null,
    cv.skills?.length ? [el("h3", {}, "Skills"), el("p", {}, cv.skills.join("  •  "))] : null,
    cv.experience?.length ? [el("h3", {}, "Experience"), cv.experience.map((x) => entry(x.title, x.company, x.dates, x.location, x.bullets))] : null,
    cv.education?.length ? [el("h3", {}, "Education"), cv.education.map((x) => entry(x.degree, x.institution, x.dates, x.location, x.details))] : null,
    cv.certifications?.length ? [el("h3", {}, "Certifications"), list(cv.certifications)] : null,
    (cv.extra_sections || []).filter((s) => s.items?.length).map((s) => [el("h3", {}, s.heading), list(s.items)]));
}

function renderTailoredDrawer(t) {
  const r = t.result;
  const body = openDrawer("Tailored CV", t.job_title || "Job", t.job_company || "");
  body.append(
    el("div", { class: "drawer-actions" },
      el("a", { class: "btn primary", href: `/api/tailored/${t.id}/docx` }, "Download Word (.docx)"),
      el("a", { class: "btn", href: `/api/tailored/${t.id}/view`, target: "_blank", rel: "noopener" }, "Printable view / PDF"),
      isHttp(t.job_url) ? el("a", { class: "btn", href: t.job_url, target: "_blank", rel: "noopener noreferrer" }, "Open job posting ↗") : null),
    el("div", { class: "fit-box" },
      el("div", { class: `big ${scoreClass(r.fit_score)}` }, String(r.fit_score)),
      el("div", {}, el("b", { style: "font-family:var(--serif);font-size:17px" }, "How well you fit this job"), el("div", {}, r.fit_summary))),
    el("div", { class: "cols" },
      el("div", { class: "box good" }, el("h4", {}, "What matches"), list(r.matched_requirements)),
      el("div", { class: "box gap" }, el("h4", {}, "Gaps to consider"),
        r.gaps?.length ? list(r.gaps) : el("div", { class: "muted" }, "None found."),
        r.gaps?.length ? el("div", { class: "hint", style: "margin-top:6px" }, "These weren't added to your CV. Only add them if they're true for you.") : null),
      el("div", { class: "box full" }, el("h4", {}, "What was changed"), list(r.changes))),
    cvPreview(r.cv));
}

/* ---------- Tailored CVs page ---------- */
async function refreshTailoredCount() {
  try {
    const items = await api("/api/tailored");
    $("#tailoredCount").textContent = items.length || "";
    return items;
  } catch { return []; }
}

async function loadTailored() {
  const box = $("#tailoredList");
  const items = await refreshTailoredCount();
  if (!items.length) {
    box.replaceChildren(el("div", { class: "empty" }, el("h3", {}, "No tailored CVs here yet"),
      el("div", {}, state.meta.ai_enabled
        ? "In Find jobs, click “Tailor automatically” on a job, or tick several jobs and tailor them together."
        : "This page lists CVs tailored automatically with an API key. Without one, use “Copy for Claude” on a job and paste it into Claude.")));
    return;
  }
  box.replaceChildren(...items.map((t) => el("div", { class: "trow" },
    el("div", { class: `score ${scoreClass(t.fit_score || 0)}`, title: "Fit score" }, String(t.fit_score ?? "–"), el("small", {}, "fit")),
    el("div", {},
      el("button", { class: "ttl", onclick: () => openTailored(t.id) }, t.job_title || "Job"),
      el("div", { class: "meta" }, [t.job_company, "made " + fmtDateTime(t.created_at)].filter(Boolean).join(" · ")),
      el("div", { class: "muted", style: "margin-top:4px;font-size:13.5px" }, t.fit_summary || "")),
    el("div", { class: "acts" },
      el("button", { class: "small primary", onclick: () => openTailored(t.id) }, "View"),
      el("a", { class: "btn small", href: `/api/tailored/${t.id}/docx` }, "Word (.docx)"),
      el("a", { class: "btn small", href: `/api/tailored/${t.id}/view`, target: "_blank", rel: "noopener" }, "Printable / PDF"),
      el("button", { class: "small ghost", onclick: async () => {
        if (!confirm("Delete this tailored CV?")) return;
        await api(`/api/tailored/${t.id}`, { method: "DELETE" });
        loadTailored();
      } }, "Delete")))));
}

/* ================= start ================= */
// The public demo on the web (app/hosted.py): the visitor's own copy of the sample data.
function showHostedDemo() {
  document.body.classList.add("hosted");
  $("#cvText").readOnly = true;
  const source = state.meta.source_url;
  $("#demoBanner").replaceChildren(
    el("b", {}, "You're trying the online demo."),
    " The CV, companies and jobs are made up, and searches don't go online. You have your own copy to play with, deleted after an hour without use. ",
    isHttp(source) ? el("a", { href: source, target: "_blank", rel: "noopener" }, "Code and setup on GitHub") : null);
}

async function init() {
  try {
    [state.meta, state.profile] = await Promise.all([api("/api/meta"), api("/api/profile")]);
  } catch (err) {
    toast("Couldn't reach the app server: " + err.message, true);
    return;
  }
  // The browser gets new page files immediately, but the running program only updates on restart.
  $("#updateBanner").classList.toggle("hidden", state.meta.version === APP_VERSION);
  $("#demoBanner").classList.toggle("hidden", !state.meta.demo);
  if (state.meta.hosted) showHostedDemo();
  $("#apiCard").classList.toggle("hidden", !!state.meta.demo);
  renderAiStatus();
  buildProfileForm();
  renderProfile();
  renderPeriodHint();
  renderSearchSummary();
  $("#heroTitle").replaceChildren("Loading", " ", el("em", {}, "your jobs…"));
  await loadJobs();
  refreshTailoredCount();
  if (!state.profile.titles.length && !(state.profile.required_terms || []).length) showTab("profile");
}

/* ================= start fresh: clear search history ================= */
$("#freshBtn").addEventListener("click", openStartFresh);

async function openStartFresh() {
  const body = openDrawer("Start fresh", "Clear your search history", "Your profile, CV and settings stay as they are.");
  body.append(el("div", { class: "loading" }, el("span", { class: "spinner" }), "Loading…"));
  let c;
  try { c = await api("/api/history"); } catch (err) { body.replaceChildren(el("p", {}, err.message)); return; }
  if (!c.searches && !c.jobs && !c.tailored) {
    body.replaceChildren(el("p", {}, "There's no search history yet, so you're already starting fresh."));
    return;
  }
  const keepSaved = el("input", { type: "checkbox", checked: true });
  const keepTailored = el("input", { type: "checkbox", checked: true });
  const go = el("button", { class: "danger" }, "Clear search history");
  body.replaceChildren(
    el("p", {}, `This deletes your ${plural(c.searches, "past search")} and the ${plural(c.jobs, "job")} found so far, `
      + "so your next search starts on a clean sheet: every job counts as new again, and “Since last search” goes back to covering the last week."),
    el("p", { class: "muted" }, "This can't be undone."),
    el("div", { class: "stack" },
      c.saved ? el("label", { class: "check" }, keepSaved, ` Keep My applications (${plural(c.saved, "job")}, with their timelines)`) : null,
      c.tailored ? el("label", { class: "check" }, keepTailored, ` Keep my ${plural(c.tailored, "tailored CV")}`) : null),
    el("div", { class: "drawer-actions", style: "margin-top:18px" }, go, el("button", { onclick: closeDrawer }, "Cancel")));
  go.addEventListener("click", async () => {
    go.disabled = true;
    try {
      const r = await api("/api/history/clear", { method: "POST", body: { keep_saved: keepSaved.checked, keep_tailored: keepTailored.checked } });
      closeDrawer();
      state.details = {};
      state.activeId = null;
      state.meta = await api("/api/meta");
      renderPeriodHint();
      setView("search", false);
      await loadJobs();
      refreshTailoredCount();
      toast(`Cleared ${plural(r.searches, "search")} and ${plural(r.jobs, "job")}. You're starting fresh.`);
    } catch (err) {
      go.disabled = false;
      toast(err.message, true);
    }
  });
}

init();
