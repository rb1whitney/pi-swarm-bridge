import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import { test } from "node:test";

import { initTheme } from "@earendil-works/pi-coding-agent";

import { clean, type FindProject, findProject } from "../extensions/core.ts";
import { createExtension } from "../extensions/index.ts";
import { DONE, FAILED, LESSON, load, PLANNED, RUN } from "./fake-pi.ts";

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
	close();
});

test("a problem in plain words is solved without the word solve", async () => {
	const { seen, swarm, close } = load([RUN]);
	const problem = "using my team please review the login page.\ntest the checks";
	assert.match((await swarm(problem))![0], /plan comes to you/);
	assert.equal(seen.stdins[seen.calls.findIndex((c) => c[0] === "solve")], problem);
	close();
});

test("a mistyped, moved or single word starts nobody", async () => {
	const { swarm, ran, close } = load([PLANNED]);
	assert.match((await swarm("aprove fix-login-1"))![0], /Did you mean \/swarm approve fix-login-1\?/);
	assert.match((await swarm("stauts"))![0], /Did you mean \/swarm status\?/);
	assert.match((await swarm("learn always run lint"))![0], /now \/swarm-team learn always run lint/);
	assert.match((await swarm("login"))![0], /There is no command 'login'/);
	assert.equal(ran("solve").length + ran("approve").length, 0);
	close();
});

test("a new problem that starts with a command word says how to ask it", async () => {
	const { swarm, close } = load([]);
	assert.match((await swarm("change the login page"))![0], /\/swarm solve change the login page/);
	close();
});

// `/repo` has no commit, `/work/app` is a project.
const inHome: FindProject = async (folder) => (["~/app", "/work/app"].includes(folder)
	? { ok: true, project: "/work/app" } : { ok: false, why: `${folder} is a git repository without a commit.` });

test("a folder without a project keeps the request until one is named", async () => {
	let isHome = true;
	const { seen, swarm, ran, close } = load([], (args) => (args[0] === "solve" && isHome ? { ok: false, err: "Make one first" } : undefined), {}, inHome);
	const said = (await swarm('--check "npm t" fix the login'))![0];
	assert.match(said, /without a commit[\s\S]*request is kept[\s\S]*\/swarm --in <folder>/);
	assert.doesNotMatch(said, /Make one first/);
	assert.match((await swarm("--in /nowhere"))![0], /without a commit/);
	isHome = false;
	assert.match((await swarm("--in ~/app"))![0], /plan comes to you/);
	assert.ok(ran("solve")[1]!.includes("npm t"));
	const i = seen.calls.findLastIndex((c) => c[0] === "solve");
	assert.equal(seen.stdins[i], "fix the login");
	assert.equal(seen.cwds[i], "/work/app");
	assert.match((await swarm("--in ~/app"))![0], /Describe a problem/);
	assert.equal(ran("solve").length, 2);
	close();
});

test("one solve can span several repositories, and a wrong one is reported as it is", async () => {
	const good = load([RUN]);
	await good.swarm('--repo ~/app --repo "/work/my infra" unify the accounts');
	assert.deepEqual(good.ran("solve")[0], ["solve", "--background", "--host", "pi", "--repo", "~/app", "--repo", "/work/my infra", "-"]);
	good.close();
	const bad = load([], (args) => (args[0] === "solve" ? { ok: false, err: "Directory does not exist: /nope" } : undefined), {}, inHome);
	assert.equal((await bad.swarm("--repo /nope fix the login"))![0], "Directory does not exist: /nope");
	bad.close();
});

test("a kept request does not start after the user asked for something else", async () => {
	const { swarm, ran, close } = load([], (args) => (args[0] === "solve" ? { ok: false, err: "no commit" } : undefined), {}, inHome);
	await swarm("fix the login");
	await swarm("--in ~/app status");
	assert.match((await swarm("--in ~/app"))![0], /Describe a problem/);
	assert.equal(ran("solve").length, 1);
	close();
});

test("the project does not change while agents work", async () => {
	const { swarm, ran, close } = load([RUN], undefined, {}, inHome);
	assert.match((await swarm("--in ~/app fix it now"))![0], /still working in \/repo/);
	assert.equal(ran("solve").length, 0);
	close();
});

test("findProject tells a project from an empty repository, a plain folder and nothing", async () => {
	const dir = realpathSync(mkdtempSync(join(tmpdir(), "swarm-find-")));
	try {
		const git = (...args: string[]) => execFileSync("git", ["-C", join(dir, "app"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", ...args]);
		mkdirSync(join(dir, "app", "src"), { recursive: true });
		assert.match(JSON.stringify(await findProject("app", dir)), /not in a git repository/);
		git("init", "-q");
		assert.match(JSON.stringify(await findProject("app", dir)), /without a commit/);
		git("commit", "-q", "--allow-empty", "-m", "x");
		assert.deepEqual(await findProject("app/src", dir), { ok: true, project: join(dir, "app") });
		assert.match(JSON.stringify(await findProject("nope", dir)), /There is no folder/);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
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
	await tools.get("swarm_post").execute("2b", { topic: "notes", to: ["human"], type: "blocker", body: "need approval" }, undefined, undefined, ctx);
	await assert.rejects(() => tools.get("swarm_post").execute("2c", { topic: "notes", to: ["human"], type: "reply", body: "hi" }, undefined, undefined, ctx), /only for type 'blocker'/);
	assert.equal(seen.comms.length, 2);
	// Started since the last look, for example in another terminal.
	seen.runs = [PLANNED, { ...PLANNED, topic: "notes" }];
	await assert.rejects(() => tools.get("swarm_post").execute("3", { topic: "notes", to: ["agy"], type: "reply", body: "hi" }, undefined, undefined, ctx), /only the user/);
	assert.equal(seen.comms.length, 2);
	close();
});

test("text is drawn without characters that hide or reorder it", () => {
	assert.equal(clean("a\u009bb\u202ec\u2066d\u200be\u{e0041}f\ng"), "abcdef\ng");
});

test("a report is drawn from the board, and /swarm report only points there", async () => {
	const { seen, swarm, board, ran, close } = load([DONE]);
	await board("fix-login-1 report");
	assert.deepEqual(seen.renders.map((r) => r.slice(r.indexOf("board"))), [["board", "fix-login-1", "report"]]);
	for (const word of ["report", "Report"]) assert.match((await swarm(`${word} fix-login-1`))![0], /\/swarm-board fix-login-1 report/);
	assert.equal(ran("solve").length, 0);
	await swarm("report the login bug to the user");
	assert.equal(ran("solve").length, 1);
	close();
});

test("a lesson can be kept, edited or dismissed, with the commands that are shown", async () => {
	const { swarm, team, ran, printed, close } = load([LESSON]);
	await swarm("show fix-login-1");
	assert.match(printed(), /\/swarm-team learn fix-login-1/);
	assert.match(printed(), /\/swarm-team dismiss fix-login-1/);
	assert.doesNotMatch(printed(), /\/swarm learn/);
	await team("learn fix-login-1");
	await team("learn fix-login-1 builder: Ask first");
	await team("dismiss fix-login-1");
	assert.deepEqual(ran("learn"), [["learn", "fix-login-1"], ["learn", "fix-login-1", "builder: Ask first"]]);
	assert.deepEqual(ran("dismiss"), [["dismiss", "fix-login-1"]]);
	close();
});

test("the user hears of a suggested lesson when the work is finished", async (t) => {
	t.mock.timers.enable({ apis: ["setInterval"] });
	const { seen, swarm, settle, close } = load([RUN]);
	await swarm("status");
	seen.runs = [{ ...LESSON, phase: "done", label: "result ready" }];
	t.mock.timers.tick(2000);
	await settle();
	assert.match(seen.notes.at(-1)![0], /result ready.*lesson/);
	close();
});

// Written so the pattern does not match its own source, and this file is scanned like any other.
const BYPASS_RE = /(?<![\w-])--?(?:no-verify|no-gpg-sign|yes|auto-approve|yolo|(?:allow-)?dangerously-[a-z-]+)\b|bypass[P]ermissions/;
const INDEX_RE = /^\|([^\s:|]+):\{([^}]*)\}/gm;
const INDEXED_DIRS = ["extensions", "core", "skills/agent-board", "test", "bench", "docs", ".github/workflows"];

function repoFiles(root: string): string[] {
	const out = execFileSync("git", ["-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"], { encoding: "utf8" });
	return [...new Set(out.split("\0").filter(Boolean))].sort();
}

function scanProblems(root: string): string[] {
	const found: string[] = [];
	for (const rel of repoFiles(root)) {
		const full = join(root, rel);
		if (!existsSync(full) && !lstatSync(full, { throwIfNoEntry: false })) continue;
		const st = lstatSync(full);
		if (st.isSymbolicLink()) {
			found.push(`${rel}: symlink`);
		} else if (st.isFile()) {
			const m = BYPASS_RE.exec(readFileSync(full, "utf8"));
			if (m) found.push(`${rel}: ${m[0]}`);
		}
	}
	return found;
}

function isInside(target: string, root: string): boolean {
	const rel = relative(realpathSync(root), target);
	return rel !== "" && !rel.startsWith("..") && !rel.startsWith("/");
}

test("package ships the agent-board skill with valid in-repo script references and safety rules", () => {
	const root = resolve(dirname(new URL(import.meta.url).pathname), "..");
	const pkg = JSON.parse(readFileSync(join(root, "package.json"), "utf8")) as {
		files: string[];
		pi: { skills?: string[] };
	};
	assert.ok(pkg.files.includes("skills"));
	assert.deepEqual(pkg.pi.skills, ["./skills"]);

	const skillPath = join(root, "skills", "agent-board", "SKILL.md");
	assert.ok(existsSync(skillPath));
	const text = readFileSync(skillPath, "utf8");
	assert.match(text, /^---\nname: agent-board\ndescription: .+\n---\n/);
	const skillCore = (f: string) => `../` + `../core/${f}`;
	for (const required of [
		...["comm.py", "proof.py", "render.py", "swarm.py"].map(skillCore),
		"swarm_read", "swarm_post", "swarm_wait", "sig_status", "`valid`", "`nokey`", "`unsigned`", "`invalid`", "board.key",
	]) {
		assert.ok(text.includes(required), `missing ${required}`);
	}
	assert.match(text, /`lead show`[^\n]*exits `0`/);
	assert.match(text, /allows `human` only for `type: "blocker"`/);
	for (const match of text.matchAll(/\.\.\/[^\s`'"{}]+\.py/g)) {
		const target = resolve(dirname(skillPath), match[0]);
		assert.ok(existsSync(target), `missing script ${match[0]}`);
		assert.ok(isInside(realpathSync(target), root), `script escapes repo: ${match[0]}`);
	}
});

test("AGENTS.md index matches tracked repository files", () => {
	const root = resolve(dirname(new URL(import.meta.url).pathname), "..");
	const guide = readFileSync(join(root, "AGENTS.md"), "utf8");
	for (const part of ["retrieval-led reasoning", "[Skills Index]", "[Repo Index]", "claude plugin validate --strict ."]) {
		assert.ok(guide.includes(part), `AGENTS.md missing ${part}`);
	}
	const listed = new Map<string, Set<string>>();
	for (const m of guide.matchAll(INDEX_RE)) {
		listed.set(m[1]!, new Set(m[2]!.split(",").filter(Boolean)));
	}
	const files = repoFiles(root);
	for (const folder of INDEXED_DIRS) {
		const actual = new Set(files.filter((f) => dirname(f) === folder).map((f) => f.slice(folder.length + 1)));
		assert.deepEqual(listed.get(folder), actual, `AGENTS.md index mismatch for ${folder}`);
	}
});

test("no symlinks or approval-bypass flags exist, and the scanner catches planted faults", () => {
	const root = resolve(dirname(new URL(import.meta.url).pathname), "..");
	assert.deepEqual(scanProblems(root), []);

	const tmp = mkdtempSync(join(tmpdir(), "swarm-scan-"));
	try {
		const fake = join(tmp, "core", "repo");
		mkdirSync(join(fake, "extensions"), { recursive: true });
		execFileSync("git", ["init", "-q", fake]);
		writeFileSync(join(fake, "extensions", "a.ts"), "run --no-" + "verify\n");
		writeFileSync(join(fake, "ci.yml"), "run --dangerously-" + "skip-permissions\n");
		writeFileSync(join(fake, "tf.md"), "terraform apply -" + "auto-approve\n");
		writeFileSync(join(fake, "fine.md"), "say yes or --yesterday; no approval-skipping\n");
		symlinkSync("fine.md", join(fake, "link.md"));
		const found = new Set(scanProblems(fake).map((s) => s.split(":")[0]));
		assert.deepEqual(found, new Set(["extensions/a.ts", "ci.yml", "tf.md", "link.md"]));
	} finally {
		rmSync(tmp, { recursive: true, force: true });
	}
});
