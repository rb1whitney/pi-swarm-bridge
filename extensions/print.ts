// What a command prints: an entry of its own, so it stays in the scrollback and out of the model's context.
import { getMarkdownTheme, type Theme } from "@earendil-works/pi-coding-agent";
import { type Component, Markdown, wrapTextWithAnsi } from "@earendil-works/pi-tui";

import { clean } from "./core.ts";

export const PRINTED = "swarm-print";
const LIMIT = 60_000;
export type Printed = { kind: "plan" | "diff" | "text"; text: string };

/** Control characters out, and it says when text was cut. */
export function printable(kind: Printed["kind"], text: string): Printed {
	const all = clean(text).replace(/^\n+|\s+$/g, "");
	const body = all.slice(0, LIMIT);
	return { kind, text: all.length > LIMIT ? `${body}\n\n[Cut: only the first ${body.length} characters are shown.]` : body };
}

export function renderPrinted(data: Printed | undefined, theme: Theme): Component | undefined {
	if (!data) return undefined;
	// Cleaned again: an entry is read back from the session file.
	const text = clean(data.text);
	return {
		invalidate() {},
		render(width: number): string[] {
			if (data.kind === "plan") return [...new Markdown(text, 0, 0, getMarkdownTheme()).render(width)];
			const lines = text.split("\n").map((line) => {
				if (data.kind !== "diff") return line;
				if (/^(\+\+\+|---|diff |index )/.test(line)) return theme.fg("dim", line);
				if (line.startsWith("+")) return theme.fg("toolDiffAdded", line);
				return line.startsWith("-") ? theme.fg("toolDiffRemoved", line) : line;
			});
			return lines.flatMap((line) => wrapTextWithAnsi(line, width));
		},
	};
}
