// Everything the extension knows about solves comes from core/swarm.py, which also works on its own.
import { execFile } from "node:child_process";
import { fileURLToPath } from "node:url";

/** Something the user can do now. The core decides; this extension only draws it. */
export type Action = {
	id: string;
	label: string;
	key: string;
	primary: boolean;
	user_only: boolean;
	enabled: boolean;
	reason: string | null;
	note: string | null;
	input: string | null;
};

export type Run = {
	topic: string;
	title: string;
	phase: string;
	label: string;
	step: string;
	seconds: number;
	is_running: boolean;
	check: string | null;
	plan: string | null;
	objections: Record<string, string>;
	summary?: string;
	ready?: boolean;
	error: string | null;
	team: { name: string; model: string | null; role: string; state: string }[];
	actions: Action[];
	requirements: { met: boolean; text: string }[];
	brief: string | null;
	dirty_base?: boolean | null;
};
export type Status = { root: string; start: Action[]; runs: Run[] };
export type Post = { id: string; ts: string; from: string; to: string[]; type: string; body: string };
export type Topic = { topic: string; is_run: boolean; posts: number; untrusted: number };
export type Answer = { ok: boolean; out: string; err: string };
/** Runs core/swarm.py, core/comm.py, or core/render.py with these arguments. Tests put a fake in its place. */
export type Core = (args: string[], cwd: string, stdin?: string, script?: "swarm" | "comm" | "render") => Promise<Answer>;

export const swarm: Core = (args, cwd, stdin, script = "swarm") =>
	new Promise((resolve) => {
		const path = fileURLToPath(new URL(`../core/${script}.py`, import.meta.url));
		const child = execFile("python3", ["-B", path, ...args], { cwd, timeout: args.includes("--live") ? 180_000 : 60_000, maxBuffer: 32 << 20 }, (error, out, stderr) => {
			if (error && "code" in error && error.code === "ENOENT") {
				resolve({ ok: false, out: "", err: "python3 was not found. Swarm needs Python 3.11 or newer on PATH." });
				return;
			}
			// The last line is the reason; anything before it is notes.
			const err = stderr.trim().split("\n").pop() ?? "";
			resolve({ ok: !error, out, err: clean(err.replace(/^swarm: /, "")) || (error ? "It stopped without saying why." : "") });
		});
		// A child that ends before reading its input is reported above, not as a broken pipe here.
		child.stdin?.on("error", () => {});
		child.stdin?.end(stdin ?? "");
	});

export const DIRTY = "Warning: you have uncommitted changes. They are not part of this run; the agents build from your last commit.";

/** Applied or discarded: nothing left to do with it but read. */
export function isOver(run: Run): boolean {
	return run.phase === "applied" || run.phase === "discarded";
}

/** Agent text, safe to draw: line breaks stay, escape sequences go. */
export function clean(text: string): string {
	return text.replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g, "").replaceAll("\t", "    ");
}

export function oneLine(text: string, limit: number): string {
	const line = clean(text).split("\n").find((l) => l.trim() !== "")?.trim() ?? "";
	return line.length > limit ? `${line.slice(0, limit - 3)}...` : line;
}

export function since(seconds: number): string {
	if (seconds < 60) return `${seconds}s`;
	return seconds < 3600 ? `${Math.floor(seconds / 60)}m` : `${Math.floor(seconds / 3600)}h`;
}

/** Options first, then the problem in plain words. The problem travels over stdin, so nothing in it is an option. */
export function parseSolve(text: string): { options: string[]; problem: string } | undefined {
	const options: string[] = [];
	let problem = text.trim();
	for (;;) {
		const m = /^--(omnigent|no-check|(check|team|topic)\s+(?:"([^"]*)"|(\S+)))(?:\s+|$)/.exec(problem);
		if (!m) break;
		options.push(...(m[2] ? [`--${m[2]}`, m[3] ?? m[4] ?? ""] : [`--${m[1]}`]));
		problem = problem.slice(m[0].length);
	}
	return problem && !problem.startsWith("--") ? { options, problem } : undefined;
}
