// A stand-in for pi's extension API that records what the extension does with it.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import type { Action, Answer, Core, FindProject, Run } from "../extensions/core.ts";
import { createExtension } from "../extensions/index.ts";

const CORE = fileURLToPath(new URL("../core", import.meta.url));

/** The actions the real core offers in this state, so these fixtures cannot drift from it. */
export function offered(state: object, running: boolean): Action[] {
	const code = "import json,sys; sys.path.insert(0,sys.argv[1]); import swarm; "
		+ "print(json.dumps(swarm.actions(json.loads(sys.argv[2]), sys.argv[3] == '1')))";
	return JSON.parse(execFileSync("python3", ["-B", "-c", code, CORE, JSON.stringify(state), running ? "1" : "0"], { encoding: "utf8" }));
}
export const START: Action[] = JSON.parse(execFileSync("python3", ["-B", "-c",
	"import json,sys; sys.path.insert(0,sys.argv[1]); import swarm; print(json.dumps(swarm.START))", CORE], { encoding: "utf8" }));

export const RUN: Run = {
	topic: "fix-login-1", title: "The login page logs people out", phase: "discussing", label: "discussing",
	step: "pi-lead writes the plan", seconds: 75, is_running: true, check: "npm test", plan: null, objections: {}, error: null,
	team: [{ name: "pi-lead", model: null, role: "lead", state: "working" }, { name: "claude-builder", model: "sonnet", role: "builder", state: "waiting" }],
	actions: offered({ phase: "discussing" }, true), requirements: [], brief: "The login page logs people out",
};
export const PLANNED: Run = {
	...RUN, phase: "planned", label: "plan ready", is_running: false, plan: "**Goal:** keep the session",
	objections: { "agy-reviewer": "OBJECT the cookie is shared" }, actions: offered({ phase: "planned", plan_id: "004" }, false),
};
export const DONE: Run = {
	...PLANNED, phase: "done", label: "result ready", ready: true, objections: {}, summary: "READY: The login page logs people out\n- Check: passed\n- Keep it: /swarm apply",
	actions: offered({ phase: "done", review: "PASS", check_exit: 0 }, false), requirements: [{ met: true, text: '"logs people out" (auth.ts:12)' }],
};
export const FAILED: Run = { ...PLANNED, phase: "cancelled", label: "cancelled", plan: null, actions: offered({ phase: "cancelled" }, false) };
/** Applied, with a suggestion from the retro that nobody has answered. */
export const LESSON: Run = {
	...DONE, phase: "applied", label: "applied", actions: offered({ phase: "applied", lesson: { who: "team", text: "Ask early." } }, false),
};

export const theme = { fg: (_c: string, t: string) => t, bold: (t: string) => t } as never;

export function load(first: Run[], reply: (args: string[], script: string) => Partial<Answer> | undefined = () => undefined, over: object = {}, find?: FindProject) {
	const seen = {
		runs: first, calls: [] as string[][], cwds: [] as string[], comms: [] as string[][], renders: [] as string[][],
		stdins: [] as (string | undefined)[], notes: [] as [string, string][],
		widgets: [] as (string[] | undefined)[], opened: 0, typed: "",
		entries: [] as { type: string; data: any }[],
	};
	const core: Core = async (args, cwd, stdin, script = "swarm") => {
		if (script === "comm") {
			seen.comms.push(args);
			seen.stdins.push(stdin);
			return { ok: true, out: args.includes("post") ? "007-pi\n" : "[]", err: "", ...reply(args, script) };
		}
		if (script === "render") {
			seen.renders.push(args);
			return { ok: true, out: "**Swarm Board** (drawn)", err: "", ...reply(args, script) };
		}
		seen.calls.push(args);
		seen.cwds.push(cwd);
		seen.stdins.push(stdin);
		let out = "";
		if (args[0] === "status") out = args.includes("--json") ? JSON.stringify({ root: "/r", start: START, runs: seen.runs }) : "status text";
		if (args[0] === "board") out = "[]";
		if (args.includes("--background")) out = "topic=fix-login-1\n";
		return { ok: true, out, err: "", ...reply(args, script) };
	};
	const commands = new Map<string, any>();
	const tools = new Map<string, any>();
	const events = new Map<string, any>();
	const renderers = new Map<string, any>();
	createExtension(core, find)({
		registerEntryRenderer: (type: string, renderer: unknown) => renderers.set(type, renderer),
		appendEntry: (type: string, data: unknown) => seen.entries.push({ type, data }),
		registerCommand: (name: string, spec: unknown) => commands.set(name, spec),
		registerTool: (spec: { name: string }) => tools.set(spec.name, spec),
		on: (name: string, fn: unknown) => events.set(name, fn),
	} as never);
	const ctx = {
		cwd: "/repo", hasUI: true, mode: "tui", isIdle: () => true, ...over,
		ui: {
			theme, notify: (text: string, kind: string) => seen.notes.push([text, kind]),
			setWidget: (_k: string, lines: string[] | undefined) => seen.widgets.push(lines),
			getEditorText: () => seen.typed, setEditorText: (text: string) => { seen.typed = text; },
			custom: async () => { seen.opened += 1; },
		},
	} as never;
	const swarm = async (args: string) => {
		await commands.get("swarm").handler(args, ctx);
		return seen.notes.at(-1);
	};
	const board = async (args: string) => {
		await commands.get("swarm-board").handler(args, ctx);
		return seen.notes.at(-1);
	};
	const team = async (args: string) => {
		await commands.get("swarm-team").handler(args, ctx);
		return seen.notes.at(-1);
	};
	const ran = (name: string) => seen.calls.filter((c) => c[0] === name);
	const close = () => events.get("session_shutdown")?.({}, ctx);
	const settle = async () => {
		for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
	};
	const printed = (width = 100) => seen.entries.map((e) => renderers.get(e.type)({ data: e.data }, {}, theme).render(width).join("\n")).join("\n");
	return { seen, ctx, commands, tools, swarm, board, team, ran, close, settle, printed };
}
