// The page draws what the core says: runs with their actions, topics, posts. It never decides what is possible.
"use strict";

const hash = new URLSearchParams(location.hash.slice(1));
const token = hash.get("token") || "";
// A link can name a run or topic to open, as in #token=...&topic=fix-login-1.
let linked = hash.get("topic") || "";
const $ = (id) => document.getElementById(id);
const state = { tab: "active", filter: "", runs: [], start: [], topics: [], open: null, view: "overview", detail: null, asking: null };
const FINISHED = ["applied", "discarded", "cancelled", "failed"];

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    // aria-* states are read as "true"/"false"; an empty string would match neither.
    else if (k.startsWith("aria-")) node.setAttribute(k, String(v));
    else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null) node.append(c instanceof Node ? c : String(c));
  return node;
}

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-Swarm-Token": token, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({ error: `${r.status}` }));
  if (!r.ok) throw new Error(data.error || `${r.status}`);
  return data;
}

function ago(seconds) {
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  return seconds < 86400 ? `${Math.floor(seconds / 3600)}h` : `${Math.floor(seconds / 86400)}d`;
}

function problem(text) {
  $("problem").hidden = !text;
  $("problem").textContent = text || "";
}

async function load() {
  if (!token) return problem("Open this page with the address that `swarm.py dashboard` printed: it carries the key.");
  try {
    const [runs, topics] = await Promise.all([api("/api/runs"), api("/api/topics")]);
    state.runs = runs.runs;
    state.start = runs.start;
    state.topics = topics.topics;
    $("repo").textContent = runs.repo;
    $("updated").textContent = `updated ${new Date().toLocaleTimeString()}`;
    problem("");
    draw();
    if (linked) {
      const wanted = linked;
      linked = "";
      if (state.runs.some((r) => r.topic === wanted) || state.topics.some((t) => t.topic === wanted)) await openDrawer(wanted);
    } else if (state.open) await openDrawer(state.open, false);
  } catch (err) {
    problem(`Cannot reach the dashboard: ${err.message}. Is it still running?`);
  }
}

function waiting(r) { return !r.is_running && ["asking", "planned", "done"].includes(r.phase); }

function cards() {
  const runs = state.runs;
  const items = [
    ["Working", runs.filter((r) => r.is_running).length],
    ["Waiting for you", runs.filter(waiting).length, true],
    ["Needs a look", runs.filter((r) => r.phase === "done" && !r.ready).length],
    ["Finished", runs.filter((r) => FINISHED.includes(r.phase)).length],
    ["Board topics", state.topics.filter((t) => !t.is_run).length],
    ["Unsigned or altered posts", state.topics.reduce((n, t) => n + t.untrusted, 0)],
  ];
  $("cards").replaceChildren(...items.map(([label, n, hot]) => el("div", { class: `card${hot && n ? " hot" : ""}` }, el("b", {}, n), label)));
}

function tabs() {
  const all = [["active", "Active", "1"], ["finished", "Finished", "2"], ["topics", "Topics", "3"]];
  $("tabs").replaceChildren(...all.map(([id, label, key]) => el("button", {
    role: "tab", type: "button", "aria-selected": state.tab === id, title: `${label} (${key})`,
    onclick: () => { state.tab = id; draw(); },
  }, label)));
}

function actionButton(a, topic, quiet = false) {
  return el("button", {
    type: "button", class: a.primary && !quiet ? "primary" : "", disabled: !a.enabled, title: a.reason || a.note || "",
    onclick: (ev) => { ev.stopPropagation(); act(a, topic); },
  }, a.label, el("span", { class: "key" }, a.key));
}

function matches(...texts) {
  const f = state.filter.toLowerCase();
  return !f || texts.some((t) => (t || "").toLowerCase().includes(f));
}

function runRow(r) {
  const status = r.phase === "done" ? (r.ready ? "ready" : "attention") : r.phase;
  const main = r.actions.find((a) => a.primary && a.enabled);
  return el("div", { class: "row", tabindex: 0, onclick: () => openDrawer(r.topic), onkeydown: (e) => e.key === "Enter" && openDrawer(r.topic) },
    el("div", {}, el("div", { class: "title" }, r.title),
      el("div", { class: "meta" }, el("span", { class: `badge ${status}` }, r.label), r.is_running ? r.step : `${ago(r.seconds)} ago`, "  ",
        r.team.map((m) => `${m.state === "working" ? "\u25cf" : "\u25cb"} ${m.name}`).join("  "))),
    main ? actionButton(main, r.topic) : el("span"));
}

function topicRow(t) {
  const roster = t.roster.map((m) => `${m.name} (${m.state})`).join(", ");
  return el("div", { class: "row", tabindex: 0, onclick: () => openDrawer(t.topic), onkeydown: (e) => e.key === "Enter" && openDrawer(t.topic) },
    el("div", {}, el("div", { class: "title" }, t.topic),
      el("div", { class: "meta" }, `${t.posts} posts`, t.lead ? `, lead ${t.lead}` : "", roster ? `, ${roster}` : "",
        t.untrusted ? `, ${t.untrusted} unsigned or altered` : "")),
    el("span", { class: "dim" }, t.last ? t.last.slice(0, 16).replace("T", " ") : ""));
}

function draw() {
  cards();
  tabs();
  // Once there is a run, its own next step is the one to stand out.
  $("start").replaceChildren(...state.start.map((a) => actionButton(a, null, state.runs.length > 0)));
  let rows;
  if (state.tab === "topics") {
    rows = state.topics.filter((t) => !t.is_run && matches(t.topic, ...t.roster.map((m) => m.name))).map(topicRow);
  } else {
    const finished = state.tab === "finished";
    rows = state.runs.filter((r) => FINISHED.includes(r.phase) === finished && matches(r.title, r.topic, r.label)).map(runRow);
  }
  const empty = state.tab === "active" && !state.runs.length
    ? "Nothing here yet. Try it on a throwaway project, or start a solve."
    : "Nothing to show.";
  $("list").replaceChildren(...(rows.length ? rows : [el("p", { class: "empty" }, empty)]));
}

function diffView(text) {
  const lines = (text || "").split("\n").map((line) => {
    const kind = line.startsWith("diff --git") ? "file" : line.startsWith("@@") ? "hunk"
      : line.startsWith("+") && !line.startsWith("+++") ? "add" : line.startsWith("-") && !line.startsWith("---") ? "del" : "";
    return kind ? el("span", { class: kind }, line) : `${line}\n`;
  });
  return el("pre", { class: "diff" }, lines);
}

function overview(run, detail) {
  const parts = [];
  if (run) {
    parts.push(el("p", {}, run.team.map((m) => `${m.state === "working" ? "\u25cf" : "\u25cb"} ${m.name}${m.model ? ` (${m.model})` : ""}`).join("   ")));
    if (run.is_running) parts.push(el("p", {}, run.step));
    if (run.phase === "planned" && run.plan) parts.push(el("h3", {}, "Plan"), el("div", { class: "post-body" }, run.plan));
    for (const [name, text] of Object.entries(run.objections || {})) parts.push(el("p", { class: "note" }, `Still objects, ${name}: ${text}`));
    for (const a of run.actions.filter((x) => x.enabled && x.note)) parts.push(el("p", { class: "note" }, a.note));
    if (run.summary) parts.push(el("div", { class: "post-body" }, run.summary.split("\n").filter((l) => !/^- (See|Keep|Change|Drop) it/.test(l)).join("\n")));
    if (run.requirements && run.requirements.length) {
      parts.push(el("h3", {}, "What the request asked for"), el("ul", { class: "req" },
        run.requirements.map((q) => el("li", { class: q.met ? "met" : "unmet" }, ` ${q.text}`))));
    }
    if (run.error && !run.is_running) parts.push(el("p", { class: "note" }, run.error));
    parts.push(el("p", { class: "dim" }, run.check ? `Tested with: ${run.check}` : "No test command."));
  }
  const brief = detail && detail.brief;
  if (brief) parts.push(el("h3", {}, "The request, word for word"), el("div", { class: "post-body" }, brief));
  return parts;
}

function discussion(detail) {
  if (!detail.posts.length) return [el("p", { class: "dim" }, "Nobody has written anything yet.")];
  return detail.posts.map((p) => el("div", { class: "post" },
    el("div", {}, el("span", { class: "who" }, p.from), el("span", { class: "dim" }, ` to ${p.to.join(", ")}, ${p.type}, ${p.ts.slice(11, 16)}`)),
    el("div", { class: "post-body" }, p.body)));
}

async function openDrawer(topic, reset = true) {
  if (reset) { state.view = "overview"; state.asking = null; $("d-message").hidden = true; }
  state.open = topic;
  try {
    state.detail = await api(`/api/topic/${encodeURIComponent(topic)}`);
  } catch (err) {
    state.detail = { posts: [], brief: null, diff: null };
  }
  const run = state.runs.find((r) => r.topic === topic);
  $("drawer").hidden = false;
  $("d-title").textContent = run ? run.title : topic;
  $("d-meta").textContent = run ? `${run.label}, ${ago(run.seconds)}, ${topic}` : `board topic, ${state.detail.posts.length} posts`;
  $("d-actions").replaceChildren(...(run ? run.actions.map((a) => actionButton(a, topic)) : []));
  const views = [["overview", "Overview"], ["talk", "Discussion"], ...(state.detail.diff ? [["diff", "Diff"]] : [])];
  if (!views.some(([id]) => id === state.view)) state.view = "overview";
  $("d-tabs").replaceChildren(...views.map(([id, label]) => el("button", {
    role: "tab", type: "button", "aria-selected": state.view === id, onclick: () => { state.view = id; openDrawer(topic, false); },
  }, label)));
  const body = state.view === "talk" ? discussion(state.detail) : state.view === "diff" ? [diffView(state.detail.diff)] : overview(run, state.detail);
  $("d-body").replaceChildren(...body);
}

function closeDrawer() {
  state.open = null;
  state.asking = null;
  $("drawer").hidden = true;
}

function say(text, isError) {
  const m = $("d-message");
  m.hidden = false;
  m.className = `message${isError ? " error" : ""}`;
  m.textContent = text;
  if ($("drawer").hidden) problem(isError ? text : "");
}

async function act(a, topic, input) {
  if (!a.enabled) return;
  if (a.input && input == null) {
    state.asking = { a, topic };
    if (topic && state.open !== topic) await openDrawer(topic);
    if (!topic) { $("drawer").hidden = false; $("d-title").textContent = a.label; $("d-meta").textContent = ""; $("d-actions").replaceChildren(); $("d-tabs").replaceChildren(); $("d-body").replaceChildren(); }
    $("d-input").hidden = false;
    $("d-label").textContent = a.input;
    $("d-text").value = "";
    $("d-text").focus();
    return;
  }
  try {
    const r = await api("/api/action", { id: a.id, topic, input });
    const started = /^topic=(\S+)/m.exec(r.out || "");
    say(started ? "Started. It shows here as it goes." : (r.out || "Done."), false);
    if (started) state.open = started[1];
  } catch (err) {
    say(err.message, true);
  }
  await load();
}

function bind() {
  $("refresh").addEventListener("click", load);
  $("filter").addEventListener("input", (e) => { state.filter = e.target.value; draw(); });
  $("d-close").addEventListener("click", closeDrawer);
  $("d-cancel").addEventListener("click", () => { $("d-input").hidden = true; state.asking = null; });
  $("d-send").addEventListener("click", async () => {
    const text = $("d-text").value.trim();
    if (!text || !state.asking) return;
    const { a, topic } = state.asking;
    $("d-input").hidden = true;
    state.asking = null;
    await act(a, topic, text);
  });
  document.addEventListener("keydown", (e) => {
    const typing = ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName);
    if (e.key === "Escape") { if (typing) document.activeElement.blur(); else closeDrawer(); return; }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); $("filter").focus(); return; }
    if (e.key === "r") return load();
    const tab = { 1: "active", 2: "finished", 3: "topics" }[e.key];
    if (tab) { state.tab = tab; draw(); return; }
    // With a run open, its keys are the same as in Claude Code and pi.
    const run = state.runs.find((r) => r.topic === state.open);
    const hit = run && run.actions.find((a) => a.key === e.key);
    if (hit) act(hit, run.topic);
  });
}

bind();
load();
setInterval(load, 3000);
