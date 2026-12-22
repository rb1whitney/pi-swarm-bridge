// A stand-in for pi's extension API that records what the extension does with it.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import type { Action, Answer, Core, Run } from "../extensions/core.ts";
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

export const theme = { fg: (_c: string, t: string) => t, bold: (t: string) => t } as never;

export function load(first: Run[], reply: (args: string[], script: string) => Partial<Answer> | undefined = () => undefined, over: object = {}) {
	const seen = {
		runs: first, calls: [] as string[][], comms: [] as string[][], stdins: [] as (string | undefined)[], notes: [] as [string, string][],
		hold: undefined as Promise<void> | undefined,
		widgets: [] as (string[] | undefined)[], opened: 0, typed: "", input: "", choice: undefined as string | undefined,
	};
	const core: Core = async (args, _cwd, stdin, script = "swarm") => {
		if (script === "comm") {
			seen.comms.push(args);
			seen.stdins.push(stdin);
			return { ok: true, out: args.includes("post") ? "007-pi\n" : "[]", err: "", ...reply(args, script) };
		}
		seen.calls.push(args);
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
	createExtension(core)({
		registerCommand: (name: string, spec: unknown) => commands.set(name, spec),
		registerTool: (spec: { name: string }) => tools.set(spec.name, spec),
		on: (name: string, fn: unknown) => events.set(name, fn),
	} as never);
	const ctx = {
		cwd: "/repo", hasUI: true, mode: "tui", isIdle: () => true, ...over,
		ui: {
			theme, notify: (text: string, kind: string) => seen.notes.push([text, kind]),
			setWidget: (_k: string, lines: string[] | undefined) => seen.widgets.push(lines),
			getEditorText: () => seen.typed, setEditorText: (text: string) => { seen.typed = text; }, input: async () => seen.input,
			custom: async (draw: (...args: unknown[]) => unknown) => {
				seen.opened += 1;
				if (seen.hold) {
					// The screen stays open until the test lets go, as it does while a user reads it.
					draw({ terminal: { rows: 40 }, requestRender() {} }, theme, {}, () => {});
					await seen.hold;
					seen.hold = undefined;
				}
				const choice = seen.choice ? [...seen.runs.flatMap((r) => r.actions), ...START].find((a) => a.id === seen.choice) : undefined;
				seen.choice = undefined;
				return choice;
			},
		},
	} as never;
	const swarm = async (args: string) => {
		await commands.get("swarm").handler(args, ctx);
		return seen.notes.at(-1);
	};
	const ran = (name: string) => seen.calls.filter((c) => c[0] === name);
	const close = () => events.get("session_shutdown")?.({}, ctx);
	return { seen, ctx, commands, tools, swarm, ran, close };
}
