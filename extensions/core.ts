// Everything the extension knows about solves comes from core/swarm.py, which also works on its own.
import { execFile } from "node:child_process";
import { realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { resolve as absolute } from "node:path";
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

/** Runs a core script without a shell, so no argument can become a command. Never rejects; `err` is one line for the user. */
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

/** The repository a folder belongs to, or in one line why agents could not work there. */
export type Place = { ok: true; project: string } | { ok: false; why: string };
export type FindProject = (folder: string, cwd: string) => Promise<Place>;

export const findProject: FindProject = async (folder, cwd) => {
	let path = absolute(cwd, folder.replace(/^~(?=\/|$)/, homedir()));
	try {
		path = realpathSync(path);
		if (!statSync(path).isDirectory()) return { ok: false, why: `${path} is not a folder.` };
	} catch {
		return { ok: false, why: `There is no folder ${path}.` };
	}
	const git = (...args: string[]) => new Promise<string | undefined>((done) => {
		execFile("git", ["-C", path, ...args], { timeout: 10_000 }, (error, out) => done(error ? undefined : out.trim()));
	});
	const project = await git("rev-parse", "--show-toplevel");
	if (!project) return { ok: false, why: `${path} is not in a git repository.` };
	if (!(await git("rev-parse", "--verify", "HEAD"))) return { ok: false, why: `${project} is a git repository without a commit.` };
	return { ok: true, project };
};

export const DIRTY = "Warning: you have uncommitted changes. They are not part of this run; the agents build from your last commit.";

/** Applied or discarded: nothing left to do with it but read. */
export function isOver(run: Run): boolean {
	return run.phase === "applied" || run.phase === "discarded";
}

/** Agent text, safe to draw: line breaks stay; control characters and those that hide or reorder text go, as in core/comm.py. */
export function clean(text: string): string {
	return text.replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff\u{e0000}-\u{e007f}]/gu, "").replaceAll("\t", "    ");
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
		const m = /^--(omnigent|no-check|(check|team|topic|repo)\s+(?:"([^"]*)"|(\S+)))(?:\s+|$)/.exec(problem);
		if (!m) break;
		options.push(...(m[2] ? [`--${m[2]}`, m[3] ?? m[4] ?? ""] : [`--${m[1]}`]));
		problem = problem.slice(m[0].length);
	}
	return problem && !problem.startsWith("--") ? { options, problem } : undefined;
}

/** `--in <folder>` in front of a command or a problem, also after `solve`. */
export function splitFolder(text: string): { folder: string; text: string } | undefined {
	const m = /^(solve\s+)?--in(?:\s+(?:"([^"]*)"|(\S+)))?(?:\s+([\s\S]*))?$/.exec(text);
	return m ? { folder: m[2] ?? m[3] ?? "", text: m[4] ? `${m[1] ?? ""}${m[4]}` : "" } : undefined;
}

/** One letter wrong, missing, extra, or two swapped. */
export function isTypo(word: string, command: string): boolean {
	if (command.length < 4 || Math.abs(word.length - command.length) > 1) return false;
	let i = 0;
	while (i < word.length && word[i] === command[i]) i += 1;
	const a = word.slice(i);
	const b = command.slice(i);
	return a.slice(1) === b.slice(1) || a.slice(1) === b || a === b.slice(1)
		|| (a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2));
}
