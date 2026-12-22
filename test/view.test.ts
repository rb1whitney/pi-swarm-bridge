import assert from "node:assert/strict";
import { test } from "node:test";

import { initTheme } from "@earendil-works/pi-coding-agent";
import { visibleWidth } from "@earendil-works/pi-tui";
import { clean, parseSolve, type Run, since, swarm } from "../extensions/core.ts";
import type { Action } from "../extensions/core.ts";
import { choices, SwarmView, type Tab } from "../extensions/view.ts";
import { DONE, FAILED, offered, PLANNED, RUN, START, theme } from "./fake-pi.ts";

initTheme("dark");
const settle = () => new Promise((r) => setImmediate(r));

function show(run: Run | undefined, tab: Tab = "overview", rows = 30) {
	const chosen: (string | undefined)[] = [];
	const view = new SwarmView(theme, {
		run: () => run,
		start: () => START,
		posts: async () => [{ id: "001-pi", ts: "2026-01-01T10:20:30Z", from: "pi-lead", to: ["all"], type: "reply", body: "hi\u001b]52;c;Zm9v\u0007" }],
		diff: async () => "--- a/x\n+++ b/x\n-old\n+new\n",
	}, tab, () => rows, () => {}, (c: Action | undefined) => chosen.push(c?.id));
	return { view, chosen, text: (width = 100) => view.render(width).join("\n") };
}

test("every line fits, however narrow the terminal or long the plan", () => {
	const long = { ...PLANNED, plan: Array.from({ length: 80 }, (_, i) => `- step ${i} 漢字 ${"word ".repeat(30)}`).join("\n") };
	for (const run of [undefined, RUN, long, DONE]) {
		for (const width of [30, 61, 140]) {
			const lines = show(run).view.render(width);
			for (const line of lines) assert.ok(visibleWidth(line) <= width, `${visibleWidth(line)} > ${width}`);
			assert.ok(lines.length <= 30, `${lines.length} lines in 30 rows`);
		}
	}
});

test("a long plan scrolls and its keys stay in sight", () => {
	const { view, text } = show({ ...PLANNED, plan: Array.from({ length: 80 }, (_, i) => `- step ${i}`).join("\n") });
	assert.match(text(), /more lines/);
	assert.match(text(), /b build it/);
	for (let i = 0; i < 20; i++) view.handleInput("\u001b[6~");
	assert.match(text(), /Still objects, agy-reviewer: the cookie is shared/);
	assert.match(text(), /tested with: npm test/);
	assert.match(text(), /b build it/);
});

test("the first look explains itself and offers a safe try", () => {
	const { view, chosen, text } = show(undefined);
	assert.match(text(), /One problem|one problem/);
	view.handleInput("t");
	assert.deepEqual(chosen, ["demo"]);
});

test("questions wait for an answer, and a suggested lesson can be kept", () => {
	const asking = show({ ...RUN, phase: "asking", label: "waiting for your answer", is_running: false, summary: "The agents want to know:\n- Keep the old name?", actions: offered({ phase: "asking" }, false) });
	assert.match(asking.text(), /Keep the old name\?/);
	asking.view.handleInput("r");
	assert.deepEqual(asking.chosen, ["answer"]);
	const lesson = { who: "reviewer", text: "Do not reject what you cannot check." };
	const done = show({ ...DONE, actions: offered({ phase: "done", lesson }, false) });
	assert.match(done.text(140), /Blameless retro suggests, for the reviewer, in every project: Do not reject/);
	done.view.handleInput("l");
	assert.deepEqual(done.chosen, ["learn"]);
});

test("keys come from the core and do only what it offers now", async () => {
	const plan = show(PLANNED);
	plan.view.handleInput("a"); // apply is not offered yet
	assert.deepEqual(plan.chosen, []);
	plan.view.handleInput("b");
	assert.deepEqual(plan.chosen, ["approve"]);
	assert.match(plan.text(), /b build it {3}c change it {3}x drop it/);
	const done = show(DONE);
	done.view.handleInput("d"); // the diff is a page here, not a command
	await settle();
	assert.deepEqual(done.chosen, []);
	assert.match(done.text(), /\+new/);
	done.view.handleInput("a");
	assert.deepEqual(done.chosen, ["apply"]);
	const stopped = show(FAILED);
	stopped.view.handleInput("b"); // offered but not possible: there is no plan
	assert.deepEqual(stopped.chosen, []);
	assert.match(stopped.text(), /b build again \(there is no plan yet\)/);
	assert.deepEqual(choices(undefined, START).map((a) => a.id), ["demo", "solve"]);
});

test("a result whose review did not pass says so beside the keys", () => {
	const shaky = { ...DONE, ready: false, actions: DONE.actions.map((a) => (a.id === "apply" ? { ...a, primary: false, note: "the tests or the review did not pass; look at the diff first" } : a)) };
	assert.match(show(shaky).text(), /the tests or the review did not pass/);
});

test("the checklist and the request word for word are part of the overview", () => {
	const text = show(DONE, "overview", 60).text(140);
	assert.match(text, /What the request asked for/);
	assert.match(text, /met {2}"logs people out" \(auth\.ts:12\)/);
	assert.match(text, /The request, word for word/);
});

test("tab walks to the discussion and the diff", async () => {
	const { view, text } = show(DONE);
	assert.doesNotMatch(text(), /Keep it/);
	view.handleInput("\t");
	await settle();
	assert.match(text(), /pi-lead.*10:20 reply/);
	assert.doesNotMatch(text(), /\u0007|\u001b\]52/);
	view.handleInput("\t");
	await settle();
	assert.match(text(), /\+new/);
});

test("options are read only from the front, and quotes hold a command together", () => {
	assert.deepEqual(parseSolve(`--check "make -j t" --omnigent fix --check now`), { options: ["--check", "make -j t", "--omnigent"], problem: "fix --check now" });
	for (const bad of ["", "--check", "--unknown x"]) assert.equal(parseSolve(bad), undefined);
});

test("small things", () => {
	assert.deepEqual([since(5), since(75), since(7300)], ["5s", "1m", "2h"]);
	assert.equal(clean("a\u001b[31mb\tc\nd"), "a[31mb    c\nd");
});

test("the real core answers", async () => {
	const r = await swarm(["--version"], process.cwd());
	assert.equal(r.ok, true, r.err);
	assert.match(r.out, /^\d+\.\d+\.\d+/);
	const bad = await swarm(["show", "no-such-run"], process.cwd());
	assert.equal(bad.ok, false);
	assert.match(bad.err, /no solve named 'no-such-run'/);
});
