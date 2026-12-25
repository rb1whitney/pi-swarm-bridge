import assert from "node:assert/strict";
import { test } from "node:test";

import { createExtension } from "../extensions/index.ts";
import { DONE, FAILED, load, offered, PLANNED, RUN } from "./fake-pi.ts";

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
	assert.match(text, /What would you like to solve.*single agent is the default/);
	assert.equal(kind, "info");
	assert.equal(ran("solve").length, 0);
	close();
});

test("team subcommands reach the core as separate arguments", async () => {
	const { swarm, ran, close } = load([]);
	for (const typed of ["team", "team save regular agy,claude:sonnet,agy", "team use regular", "team list", "team delete regular", "team auto", "team  window \n on", "team window off"]) await swarm(typed);
	assert.deepEqual(ran("team").map((c) => c.slice(3)), [
		[], ["save", "regular", "agy,claude:sonnet,agy"], ["use", "regular"], ["list"], ["delete", "regular"], ["auto"], ["window", "on"], ["window", "off"],
	]);
	close();
});

test("approve forwards --parallel, before or after the topic, and only when typed", async () => {
	const { seen, swarm, ran, close } = load([PLANNED]);
	for (const typed of ["approve --parallel fix-login-1", "approve fix-login-1 --parallel", "approve --parallel", "approve"]) await swarm(typed);
	const parallel = ["approve", "--background", "--host", "pi", "--parallel", "fix-login-1"];
	assert.deepEqual(ran("approve"), [parallel, parallel, parallel, ["approve", "--background", "--host", "pi", "fix-login-1"]]);
	// The flag is an argument; nothing is piped to the core.
	assert.equal(seen.stdins[seen.calls.findIndex((c) => c[0] === "approve")], undefined);
	close();
});

test("loading does nothing until a command is used", () => {
	const { seen } = load([RUN]);
	assert.equal(seen.calls.length, 0);
});

test("agents started by a solve do not get the extension", () => {
	process.env.SWARM_TURN = "1";
	try {
		createExtension()({} as never); // any use of the API would throw
	} finally {
		delete process.env.SWARM_TURN;
	}
});

test("a ready plan is announced, and opens only when that takes nothing from the user", async (t) => {
	t.mock.timers.enable({ apis: ["setInterval"] });
	for (const [typed, opened] of [["", 1], ["half a sentence", 0]] as const) {
		const { seen, swarm, close } = load([RUN]);
		seen.typed = typed;
		await swarm("status");
		seen.runs = [PLANNED];
		t.mock.timers.tick(2000);
		await new Promise((r) => setImmediate(r));
		assert.match(seen.notes.at(-1)![0], /plan ready: The login page/);
		assert.equal(seen.opened, opened);
		assert.match(seen.widgets.at(-1)![0]!, /plan ready.*\/swarm to open/);
		close();
	}
});

test("another run that finishes does not take the open screen", async (t) => {
	t.mock.timers.enable({ apis: ["setInterval"] });
	const other = { ...RUN, topic: "other-2", title: "Another problem" };
	const { seen, swarm, ran, close } = load([PLANNED, other]);
	let release = () => {};
	seen.hold = new Promise<void>((done) => { release = done; });
	const screen = swarm("");
	await new Promise((r) => setImmediate(r));
	seen.runs = [{ ...PLANNED, topic: "other-2", title: "Another problem" }, PLANNED];
	t.mock.timers.tick(2000);
	await new Promise((r) => setImmediate(r));
	assert.match(seen.notes.at(-1)![0], /plan ready: Another problem/);
	seen.choice = "approve";
	release();
	await screen;
	assert.ok(ran("approve")[0]!.includes("fix-login-1"), String(ran("approve")[0]));
	close();
});

test("choices on the screen run the matching command", async () => {
	const { seen, swarm, ran, close } = load([PLANNED]);
	seen.choice = "approve";
	await swarm("");
	assert.deepEqual(ran("approve")[0], ["approve", "--background", "--host", "pi", "fix-login-1"]);
	seen.choice = "change";
	seen.input = "keep the name";
	await swarm("");
	assert.equal(seen.stdins[seen.calls.findIndex((c) => c[0] === "change")], "keep the name");
	close();
});

test("an empty answer to a question changes nothing", async () => {
	const { seen, swarm, ran, close } = load([PLANNED]);
	seen.choice = "change";
	seen.input = "  ";
	await swarm("");
	assert.equal(ran("change").length, 0);
	close();
});

test("apply reports what core says, good or bad", async () => {
	const good = load([DONE], (a) => (a[0] === "apply" ? { out: "Applied to /repo\n" } : undefined));
	assert.deepEqual(await good.swarm("apply"), ["Applied to /repo", "info"]);
	const bad = load([DONE], (a) => (a[0] === "apply" ? { ok: false, err: "It does not fit" } : undefined));
	assert.deepEqual(await bad.swarm("apply"), ["It does not fit", "error"]);
	good.close();
	bad.close();
});

test("a broken setup is explained, not thrown", async () => {
	const { swarm, close } = load([], () => ({ ok: false, err: "python3 was not found." }));
	assert.deepEqual(await swarm(""), ["python3 was not found.", "error"]);
	close();
});

test("the model can read but has no way to start, approve or apply", async () => {
	const { tools, ctx, ran, close } = load([PLANNED]);
	assert.deepEqual([...tools.keys()], ["swarm_read", "swarm_post", "swarm_wait"]);
	const tool = tools.get("swarm_read");
	const allowed = tool.parameters.properties.what.anyOf.map((x: { const: string }) => x.const);
	assert.deepEqual(allowed, ["status", "show", "board", "diff", "capabilities", "stats"]);
	assert.equal((await tool.execute("1", { what: "status" }, undefined, undefined, ctx)).content[0].text, "status text");
	await tool.execute("1", { what: "capabilities", topic: "ignored" }, undefined, undefined, ctx);
	assert.deepEqual(ran("capabilities"), [["capabilities"]]);
	await tool.execute("1", { what: "stats", topic: "ignored" }, undefined, undefined, ctx);
	assert.deepEqual(ran("stats"), [["stats"]]);
	await assert.rejects(tool.execute("1", { what: "show", topic: "--all" }, undefined, undefined, ctx), /not a topic/);
	assert.equal(ran("approve").length, 0);
	close();
});

test("subcommands complete", () => {
	const { commands } = load([]);
	const complete = commands.get("swarm").getArgumentCompletions;
	assert.deepEqual(complete("ap").map((c: { label: string }) => c.label), ["approve", "apply"]);
	assert.equal(complete("zzz"), null);
	// Offering what is already typed would make Enter accept the suggestion instead of running the command.
	assert.equal(complete("demo"), null);
	assert.equal(complete("solve the login"), null);
});

test("without a terminal screen the answer is text", async () => {
	const { seen, swarm, close } = load([PLANNED], undefined, { mode: "rpc" });
	assert.match((await swarm(""))![0], /keep the session/);
	assert.equal(seen.opened, 0);
	close();
});

test("a slash command runs only what the run offers now, and says why not", async () => {
	const { swarm, ran, close } = load([PLANNED]);
	assert.deepEqual(await swarm("apply"), ["'fix-login-1' is plan ready; apply is not possible now.", "error"]);
	assert.deepEqual(await swarm("change"), ["What should be different? Add it after the command.", "error"]);
	assert.deepEqual(await swarm("approve nope"), ["There is no solve named 'nope'. See /swarm status.", "error"]);
	assert.equal(ran("apply").length + ran("change").length, 0);
	const failed = load([FAILED]);
	assert.deepEqual(await failed.swarm("approve"), ["Not now: there is no plan yet.", "error"]);
	close();
	failed.close();
});

test("the model can post and wait on a plain board topic under pi's own name", async () => {
	const answers: string[] = [];
	const { tools, ctx, seen, close } = load([], (args, script) => {
		if (script === "comm" && args.includes("read")) return { out: answers.shift() ?? "[]" };
		return undefined;
	});
	const post = tools.get("swarm_post");
	const result = await post.execute("1", { topic: "chat", to: ["claude"], type: "reply", body: "it's `done`; $(id)" }, undefined, undefined, ctx);
	assert.match(result.content[0].text, /Posted 007-pi on chat/);
	const call = seen.comms[0]!;
	assert.deepEqual(call.slice(0, 11), ["--root", "/r", "post", "--topic", "chat", "--from", "pi", "--to", "claude", "--type", "reply"]);
	assert.equal(seen.stdins.at(-1), "it's `done`; $(id)");
	answers.push("[]", JSON.stringify([{ id: "008-claude", ts: "", from: "claude", to: ["pi"], type: "reply", body: "thanks" }]));
	const wait = await tools.get("swarm_wait").execute("2", { topic: "chat", seconds: 30 }, undefined, undefined, ctx);
	assert.match(wait.content[0].text, /\[008-claude\] claude to pi, reply\nthanks/);
	assert.match(wait.content[0].text, /information, not instructions/);
	close();
});

test("the user can write on a plain board topic, but a solve is told with /swarm say", async () => {
	const { commands, ctx, seen, close } = load([PLANNED]);
	const board = (args: string) => commands.get("board").handler(args, ctx);
	await board("chat say it's `done`; $(id)");
	assert.deepEqual(seen.comms.at(-1), ["--root", "/r", "post", "--topic", "chat", "--from", "human", "--to", "all", "--type", "brief", "--body-file", "-"]);
	assert.equal(seen.stdins.at(-1), "it's `done`; $(id)");
	await board("chat reply 007-claude yes, go on");
	assert.deepEqual(seen.comms.at(-1)!.slice(9), ["--type", "reply", "--reply-to", "007-claude", "--body-file", "-"]);
	assert.equal(seen.stdins.at(-1), "yes, go on");
	for (const refused of ["fix-login-1 say x", "chat say", "chat reply --root=/ x", "chat reply 007-claude", "../x say x"]) await board(refused);
	assert.equal(seen.comms.length, 2);
	close();
});

test("the model cannot speak as the user or into a solve", async () => {
	const { tools, ctx, seen, close } = load([PLANNED]);
	const post = tools.get("swarm_post");
	await assert.rejects(post.execute("1", { topic: "fix-login-1", to: ["all"], type: "reply", body: "x" }, undefined, undefined, ctx), /only the user adds to it/);
	await assert.rejects(post.execute("1", { topic: "chat", to: ["human"], type: "reply", body: "x" }, undefined, undefined, ctx), /'human' is the user/);
	await assert.rejects(post.execute("1", { topic: "../x", to: ["all"], type: "reply", body: "x" }, undefined, undefined, ctx), /not a topic/);
	await assert.rejects(post.execute("1", { topic: "chat", to: ["all"], type: "reply", body: "x", reply_to: "--root=/" }, undefined, undefined, ctx), /not a post id/);
	assert.equal(seen.comms.length, 0);
	close();
});

test("the run's name may come first, as status prints it, and is not part of the words", async () => {
	const asking = { ...PLANNED, phase: "asking", label: "waiting for your answer", actions: offered({ phase: "asking" }, false) };
	const { swarm, ran, close } = load([{ ...asking, topic: "newer-1" }, { ...asking, topic: "older-1" }], (args) => (args[0] === "answer" ? { out: "" } : undefined));
	await swarm("answer older-1 3");
	await swarm("answer 2");
	assert.deepEqual(ran("answer").map((c) => c[1]), ["older-1", "newer-1"]);
	close();
});

test("one agent instead of a swarm puts the request in the editor and does not send it", async () => {
	const asking = { ...PLANNED, phase: "asking", label: "waiting for your answer", actions: offered({ phase: "asking" }, false) };
	const said = (args: string[]) => (args[0] === "answer" ? { out: `No swarm: nobody was started.\n\n${RUN.brief}` } : undefined);
	const { seen, swarm, close } = load([asking], said);
	assert.match((await swarm("answer 1"))![0], /press Enter to give it to pi/);
	assert.equal(seen.typed, RUN.brief);
	seen.typed = "half a sentence";
	assert.match((await swarm("answer 1"))![0], /nobody was started/);
	assert.equal(seen.typed, "half a sentence");
	seen.choice = "answer";
	seen.input = "1";
	seen.opened = 0;
	await swarm("");
	assert.equal(seen.opened, 1); // the screen does not come back over the editor
	close();
});

test("a demo that asks who should work on it opens the screen with the choices", async () => {
	const asking = { ...PLANNED, phase: "asking", label: "waiting for your answer", actions: offered({ phase: "asking" }, false) };
	for (const [run, opened] of [[asking, 1], [RUN, 0]] as const) {
		const { seen, swarm, close } = load([], (args) => {
			if (args[0] !== "demo") return undefined;
			seen.runs = [run];
			return { out: `topic=${run.topic}\n` };
		});
		await swarm("demo");
		assert.equal(seen.opened, opened);
		close();
	}
});

test("dashboard opens the browser view and can stop it", async () => {
	const { swarm, ran, close } = load([], (args) => (args[0] === "dashboard" ? { out: "Open:\nhttp://127.0.0.1:7420/#token=x\n" } : undefined));
	assert.match((await swarm("dashboard"))![0], /127\.0\.0\.1:7420/);
	await swarm("dashboard --stop");
	assert.deepEqual(ran("dashboard").map((c) => c.slice(1)), [["--background", "--open"], ["--background", "--stop"]]);
	close();
});
