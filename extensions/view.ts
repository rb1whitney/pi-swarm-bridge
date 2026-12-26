// The swarm screen: what is going on, what the agents say, and keys for the user's next step.
import { getMarkdownTheme, type Theme } from "@earendil-works/pi-coding-agent";
import { type Component, Markdown, matchesKey, truncateToWidth, visibleWidth, wrapTextWithAnsi } from "@earendil-works/pi-tui";

import { type Action, clean, oneLine, type Post, type Run, since } from "./core.ts";

export type Tab = "overview" | "talk" | "diff";
export type Source = {
	run: () => Run | undefined;
	runs?: () => Run[];
	pick?: (topic: string) => void;
	start: () => Action[];
	posts: (topic: string) => Promise<Post[]>;
	diff: (topic: string) => Promise<string>;
};

const DOT: Record<string, string> = { working: "●", waiting: "○", stopped: "·", blocked: "!" };

/** The keys on offer: the run's own actions, or what can be started when there is no run. Seeing the diff is a page here. */
export function choices(run: Run | undefined, start: Action[]): Action[] {
	return run ? run.actions : start;
}

export class SwarmView implements Component {
	private tab: Tab;
	private scroll = 0;
	private extra = "";
	private readonly theme: Theme;
	private readonly source: Source;
	private readonly rows: () => number;
	private readonly redraw: () => void;
	private readonly done: (choice: Action | undefined) => void;

	constructor(theme: Theme, source: Source, tab: Tab, rows: () => number, redraw: () => void, done: (choice: Action | undefined) => void) {
		this.theme = theme;
		this.source = source;
		this.tab = tab;
		this.rows = rows;
		this.redraw = redraw;
		this.done = done;
		void this.refresh();
	}

	invalidate(): void {}

	private tabs(): Tab[] {
		const run = this.source.run();
		if (!run) return ["overview"];
		return run.actions.some((a) => a.id === "diff") ? ["overview", "talk", "diff"] : ["overview", "talk"];
	}

	async refresh(): Promise<void> {
		const run = this.source.run();
		if (!this.tabs().includes(this.tab)) this.tab = "overview";
		if (run && this.tab === "talk") {
			const posts = await this.source.posts(run.topic);
			this.extra = posts.map((p) => `**${p.from}** ${p.ts.slice(11, 16)} ${p.type}\n\n${clean(p.body).trim()}`).join("\n\n---\n\n");
		} else if (run && this.tab === "diff") {
			this.extra = clean(await this.source.diff(run.topic));
		}
		this.redraw();
	}

	private go(tab: Tab): void {
		this.tab = tab;
		this.scroll = 0;
		this.extra = "";
		void this.refresh();
	}

	handleInput(data: string): void {
		const page = Math.max(1, this.rows() - 12);
		if (matchesKey(data, "escape") || matchesKey(data, "q")) return this.done(undefined);
		if (matchesKey(data, "tab") || matchesKey(data, "right") || matchesKey(data, "left")) {
			const tabs = this.tabs();
			const step = matchesKey(data, "left") ? tabs.length - 1 : 1;
			return this.go(tabs[(tabs.indexOf(this.tab) + step) % tabs.length]!);
		}
		if (matchesKey(data, "down")) this.scroll += 1;
		else if (matchesKey(data, "up")) this.scroll -= 1;
		else if (matchesKey(data, "pageDown") || matchesKey(data, "space")) this.scroll += page;
		else if (matchesKey(data, "pageUp")) this.scroll -= page;
		else if (/^[1-9]$/.test(data) && this.source.runs && this.source.pick) {
			const list = this.source.runs().filter((r) => !["applied", "discarded"].includes(r.phase));
			const target = list[Number(data) - 1];
			if (target) {
				this.source.pick(target.topic);
				this.scroll = 0;
				this.extra = "";
				void this.refresh();
				return;
			}
		} else {
			const hit = choices(this.source.run(), this.source.start()).find((a) => a.enabled && matchesKey(data, a.key as "a"));
			if (hit?.id === "diff") return this.go("diff");
			if (hit) this.done(hit);
			return;
		}
		this.scroll = Math.max(0, this.scroll);
		this.redraw();
	}

	private body(run: Run | undefined, width: number): readonly string[] {
		const th = this.theme;
		const markdown = (text: string) => new Markdown(text, 0, 0, getMarkdownTheme()).render(width);
		if (!run) {
			return wrapTextWithAnsi([
				"Several agents, one problem. They agree on a plan, you approve it, one builds and another reviews.",
				"Your files stay as they are until you apply the result.", "", th.fg("accent", "/swarm solve the login page logs people out"),
			].join("\n"), width);
		}
		if (this.tab === "talk") return this.extra ? markdown(this.extra) : [th.fg("dim", "Nobody has written anything yet.")];
		if (this.tab === "diff") {
			return this.extra.split("\n").map((line) => {
				if (/^(\+\+\+|---|diff |index )/.test(line)) return th.fg("dim", line);
				if (line.startsWith("+")) return th.fg("toolDiffAdded", line);
				return line.startsWith("-") ? th.fg("toolDiffRemoved", line) : line;
			});
		}
		const lines: string[] = run.team.map((m) => {
			const text = `${DOT[m.state] ?? "○"} ${m.name}${m.model ? ` (${m.model})` : ""}`;
			return m.state === "working" ? th.fg("accent", text) : th.fg("muted", text);
		});
		lines.push("");
		if (run.is_running) lines.push(th.fg("accent", run.step));
		else if (run.phase === "planned") {
			lines.push(...markdown(clean(run.plan ?? "")), "");
			for (const [name, text] of Object.entries(run.objections)) {
				lines.push(...wrapTextWithAnsi(th.fg("warning", `Still objects, ${name}: ${oneLine(text.replace(/^\W*OBJECT\W*/, ""), 300)}`), width));
			}
			lines.push(th.fg("muted", run.check ? `Will be tested with: ${run.check}` : "No test command found, so nothing will be tested."));
		} else if (run.phase === "asking") {
			lines.push(...wrapTextWithAnsi(clean(run.summary ?? ""), width));
		} else if (run.phase === "done") {
			const summary = clean(run.summary ?? "").split("\n").filter((l) => !/^- (See|Keep|Change|Drop) it/.test(l));
			lines.push(...wrapTextWithAnsi(th.fg(run.ready ? "success" : "warning", summary[0] ?? ""), width), ...wrapTextWithAnsi(summary.slice(1).join("\n"), width));
		} else if (run.phase === "applied") lines.push(th.fg("success", "In your files, not committed."));
		else lines.push(...wrapTextWithAnsi(th.fg("error", clean(run.error ?? run.label)), width));
		if (run.requirements.length) {
			lines.push("", th.bold("What the request asked for"));
			for (const r of run.requirements) {
				lines.push(...wrapTextWithAnsi(`${r.met ? th.fg("success", "met") : th.fg("error", "not met")}  ${clean(r.text)}`, width));
			}
		}
		if (run.brief) lines.push("", th.bold("The request, word for word"), ...wrapTextWithAnsi(clean(run.brief), width));
		return lines;
	}

	render(width: number): string[] {
		const th = this.theme;
		const inner = Math.max(20, width - 4);
		const run = this.source.run();
		const line = (text: string) => {
			const cut = truncateToWidth(text, inner);
			return `${th.fg("border", "│")} ${cut}${" ".repeat(Math.max(0, inner - visibleWidth(cut)))} ${th.fg("border", "│")}`;
		};
		const head = [th.bold(run ? run.title : "Swarm")];
		if (run) {
			head.push(th.fg("dim", `${run.label}, ${since(run.seconds)}, ${run.topic}`));
			const active = this.source.runs ? this.source.runs().filter((r) => !["applied", "discarded"].includes(r.phase)) : [];
			if (active.length > 1) {
				head.push(active.slice(0, 9).map((r, i) => {
					const label = `${i + 1} ${oneLine(r.title, 22)}`;
					return r.topic === run.topic ? th.fg("accent", label) : th.fg("dim", label);
				}).join("  "));
			}
			head.push(this.tabs().map((t) => {
				const name = { overview: "Overview", talk: "Discussion", diff: "Diff" }[t];
				return t === this.tab ? th.fg("accent", th.bold(name)) : th.fg("muted", name);
			}).join("   "));
		}
		const body = this.body(run, inner);
		const offered = choices(run, this.source.start());
		const notes = offered.filter((a) => a.enabled && a.note)// In full: a note can be a lesson that every agent will follow once the user presses the key.
			.flatMap((a) => wrapTextWithAnsi(th.fg("warning", clean(a.note!)), inner));
		const room = Math.max(3, this.rows() - head.length - 6 - notes.length);
		this.scroll = Math.min(this.scroll, Math.max(0, body.length - room));
		const shown = body.slice(this.scroll, this.scroll + room);
		const below = body.length - this.scroll - shown.length;
		const keys = [...offered.map((a) => a.enabled
			? `${th.fg("accent", a.key)} ${a.label.toLowerCase()}`
			: th.fg("dim", `${a.key} ${a.label.toLowerCase()} (${a.reason})`)),
		...(run ? [`${th.fg("accent", "tab")} next page`] : []), `${th.fg("accent", "esc")} close`].join("   ");
		return [
			th.fg("border", `╭${"─".repeat(inner + 2)}╮`), ...head.map(line), line(""), ...shown.map(line),
			line(below > 0 ? th.fg("dim", `${below} more lines, use the arrow keys`) : ""), ...notes.map(line), line(keys),
			th.fg("border", `╰${"─".repeat(inner + 2)}╯`),
		].map((l) => truncateToWidth(l, width));
	}
}
