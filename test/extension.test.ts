import assert from "node:assert/strict";
import { test } from "node:test";

import { initTheme } from "@earendil-works/pi-coding-agent";

import { createExtension } from "../extensions/index.ts";
import { DONE, FAILED, load, PLANNED, RUN } from "./fake-pi.ts";

initTheme("dark");

test("registers three namespaced commands and never opens an overlay", () => {
	const { commands, seen } = load([RUN]);
	assert.deepEqual([...commands.keys()].sort(), ["swarm", "swarm-board", "swarm-team"]);
	assert.equal(seen.calls.length, 0);
	assert.equal(seen.opened, 0);
});

test("agents started by a solve do not get the extension", () => {
	process.env.SWARM_TURN = "1";
	try {
		createExtension()({} as never);
	} finally {
		delete process.env.SWARM_TURN;
	}
});

test("solve sends the problem over stdin and its options as arguments", async () => {
	const { seen, swarm, close } = load([RUN]);
	const note = await swarm(`solve --check "npm run t" --team pi,claude it's "broken"; $(id)`);
	assert.match(note![0], /plan comes to you/);
	const i = seen.calls.findIndex((c) => c[0] === "solve");
	assert.deepEqual(seen.calls[i], ["solve", "--background", "--host", "pi", "--check", "npm run t", "--team", "pi,claude", "-"]);
	assert.equal(seen.stdins[i], `it's "broken"; $(id)`);
	assert.match((await swarm("fix the login"))![0], /\/swarm solve fix the login/);
	close();
});

test("an empty solve asks what to solve, without an error, and starts nothing", async () => {
	const { swarm, ran, close } = load([RUN]);
	const [text, kind] = (await swarm("solve"))!;
	assert.match(text, /What would you like to solve/);
	assert.equal(kind, "info");
	assert.equal(ran("solve").length, 0);
	close();
});

test("approve forwards --parallel, before or after the topic", async () => {
	const { seen, swarm, ran, close } = load([PLANNED]);
	for (const typed of ["approve --parallel fix-login-1", "approve fix-login-1 --parallel", "approve --parallel", "approve"]) await swarm(typed);
	const parallel = ["approve", "--background", "--host", "pi", "--parallel", "fix-login-1"];
	assert.deepEqual(ran("approve"), [parallel, parallel, parallel, ["approve", "--background", "--host", "pi", "fix-login-1"]]);
	assert.equal(seen.stdins[seen.calls.findIndex((c) => c[0] === "approve")], undefined);
	close();
});

test("discard requires a second confirmation before dropping a run", async () => {
	const { swarm, ran, close } = load([PLANNED]);
	const first = await swarm("discard");
	assert.match(first![0], /again to confirm/);
	assert.equal(ran("discard").length, 0);
	await swarm("discard fix-login-1");
	assert.deepEqual(ran("discard"), [["discard", "fix-login-1"]]);
	close();
});

test("with multiple unfinished runs, bare commands refuse to guess", async () => {
	const other = { ...PLANNED, topic: "other-2", title: "Another fix" };
	const { swarm, ran, printed, close } = load([PLANNED, other]);
	await swarm("");
	assert.match(printed(), /Which one\?/);
	const note = await swarm("approve");
	assert.match(note![0], /Which one\?/);
	assert.equal(ran("approve").length, 0);
	close();
});

test("a ready plan is announced inline and never opens an overlay", async (t) => {
	t.mock.timers.enable({ apis: ["setInterval"] });
	const { seen, swarm, settle, close } = load([RUN]);
	await swarm("status");
	seen.runs = [PLANNED];
	t.mock.timers.tick(2000);
	await settle();
	assert.match(seen.notes.at(-1)![0], /plan ready: The login page/);
	assert.equal(seen.opened, 0);
	assert.match(seen.widgets.at(-1)![0]!, /plan ready.*\/swarm-board/);
	close();
});

test("/swarm-board renders list, detail, diff, and inline replies via core/render.py", async () => {
	const { seen, board, printed, close } = load([DONE], (args, script) => {
		if (script === "render" && args.includes("diff")) return { out: "diff --git a/x b/x\n+ok\n" };
		return undefined;
	});
	await board("");
	await board("1");
	await board("1 diff");
	await board("1 say looks good");
	assert.equal(seen.opened, 0);
	assert.deepEqual(seen.renders.map((r) => r.slice(r.indexOf("board"))), [
		["board"],
		["board", "1"],
		["board", "1", "diff"],
		["board", "1", "say", "looks good"],
	]);
	assert.match(printed(), /Swarm Board/);
	assert.match(printed(), /\+ok/);
	close();
});

test("/swarm-team compose renders team summary + capabilities inline, and subcommands forward cleanly", async () => {
	const { seen, team, ran, printed, close } = load([FAILED], (args, script) => {
		if (script === "render") return { out: "**Swarm Team**\n- Saved: agy,claude:sonnet,agy" };
		if (args[0] === "capabilities") return { out: "claude: sonnet, opus" };
		return undefined;
	});
	await team("");
	assert.match(printed(), /Swarm Team/);
	assert.match(printed(), /claude: sonnet, opus/);
	assert.equal(seen.opened, 0);
	for (const typed of ["set agy,claude:sonnet,agy", "save regular agy,claude:sonnet,agy", "use regular", "list", "delete regular", "auto"]) {
		await team(typed);
	}
	assert.deepEqual(ran("team").map((c) => c.slice(3)), [
		["agy,claude:sonnet,agy"],
		["save", "regular", "agy,claude:sonnet,agy"],
		["use", "regular"],
		["list"],
		["delete", "regular"],
		["auto"],
	]);
	close();
});

test("printed plans and diffs are scrollback entries stripped of escape sequences", async () => {
	const fenced = "diff --git a/x b/x\n+```\n+\u001b]52;c;Zm9v\u0007 done\n";
	const { seen, swarm, printed, close } = load([DONE], (args) => {
		if (args[0] === "show") return { out: "**Goal:** keep the session\u001b[2J\n" };
		return args[0] === "diff" ? { out: fenced } : undefined;
	});
	await swarm("show");
	await swarm("diff");
	await swarm("nonsense");
	assert.equal(seen.notes.length, 1);
	assert.deepEqual(seen.entries.map((e) => e.type), ["swarm-print", "swarm-print"]);
	const text = printed();
	assert.match(text, /keep the session/);
	assert.match(text, /\/swarm apply fix-login-1/);
	assert.match(text, /done/);
	assert.doesNotMatch(text, /\u001b\[2J|\u001b\]52|\u0007/);
	assert.equal(seen.opened, 0);
	close();
});

test("swarm_read and swarm_post enforce safety guards", async () => {
	const { tools, ctx, seen, close } = load([PLANNED]);
	await assert.rejects(() => tools.get("swarm_post").execute("1", { topic: "fix-login-1", to: ["all"], type: "reply", body: "hi" }, undefined, undefined, ctx), /only the user/);
	await tools.get("swarm_post").execute("2", { topic: "notes", to: ["agy"], type: "reply", body: "hello" }, undefined, undefined, ctx);
	assert.equal(seen.comms.length, 1);
	close();
});
