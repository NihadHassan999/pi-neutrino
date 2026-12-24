/**
 * tok/s metric — live generation speed in the footer.
 *
 * Providers only report authoritative `usage.output` when a response
 * finishes, so during streaming the rate is estimated from streamed
 * deltas (chars / 4, accumulated fractionally) over the time since the
 * first delta (i.e. excluding time-to-first-token). On `message_end`
 * the estimate is replaced by the authoritative output count.
 *
 * Footer status (built-in footer, via ctx.ui.setStatus):
 *   live:  ⚡ 42.3 tok/s
 *   idle:  ⚡ 42.3 tok/s · avg 38.1 tok/s
 *
 * `/toks` prints the last response and session-average rates.
 */

import type { AssistantMessage } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const STATUS_KEY = "tok/s";
const UPDATE_INTERVAL_MS = 100;

export default function (pi: ExtensionAPI) {
	let streaming = false;
	let startAt = 0; // message_start
	let firstDeltaAt = 0; // first streamed delta (generation start)
	let estTokens = 0; // fractional estimate from deltas
	let lastUpdateAt = 0;

	let lastRate: number | undefined;
	let lastOutput: number | undefined;
	let sessionOutput = 0;
	let sessionGenMs = 0;

	const fmtRate = (r: number) => (r >= 100 ? r.toFixed(0) : r.toFixed(1));

	type UiCtx = { hasUI: boolean; ui: { setStatus(k: string, v: string | undefined): void; theme: { fg(c: string, t: string): string } } };

	function setStatus(ctx: UiCtx, text: string | undefined) {
		if (!ctx.hasUI) return;
		ctx.ui.setStatus(STATUS_KEY, text ? ctx.ui.theme.fg("dim", text) : undefined);
	}

	function showIdle(ctx: UiCtx) {
		if (lastRate === undefined) {
			setStatus(ctx, undefined);
			return;
		}
		const avg = sessionGenMs > 0 ? (sessionOutput / (sessionGenMs / 1000)) : undefined;
		setStatus(
			ctx,
			avg !== undefined && avg !== lastRate
				? `⚡ ${fmtRate(lastRate)} tok/s · avg ${fmtRate(avg)} tok/s`
				: `⚡ ${fmtRate(lastRate)} tok/s`,
		);
	}

	pi.on("session_start", async (_event, ctx) => {
		streaming = false;
		lastRate = undefined;
		lastOutput = undefined;
		sessionOutput = 0;
		sessionGenMs = 0;
		setStatus(ctx, undefined);
	});

	pi.on("session_shutdown", async (_event, ctx) => {
		streaming = false;
		setStatus(ctx, undefined);
	});

	pi.on("message_start", async (event, ctx) => {
		if (event.message.role !== "assistant") return;
		streaming = true;
		startAt = Date.now();
		firstDeltaAt = 0;
		estTokens = 0;
		lastUpdateAt = 0;
		setStatus(ctx, "⚡ … tok/s");
	});

	pi.on("message_update", async (event, ctx) => {
		if (!streaming || event.message.role !== "assistant") return;
		const ev = event.assistantMessageEvent;
		if (ev.type !== "text_delta" && ev.type !== "thinking_delta" && ev.type !== "toolcall_delta") return;
		const now = Date.now();
		if (!firstDeltaAt) firstDeltaAt = now;
		estTokens += ev.delta.length / 4;
		if (now - lastUpdateAt < UPDATE_INTERVAL_MS) return;
		lastUpdateAt = now;
		const elapsed = (now - firstDeltaAt) / 1000;
		if (elapsed > 0 && estTokens > 0) {
			setStatus(ctx, `⚡ ${fmtRate(estTokens / elapsed)} tok/s`);
		}
	});

	pi.on("message_end", async (event, ctx) => {
		if (event.message.role !== "assistant") return;
		streaming = false;
		const usage = (event.message as AssistantMessage).usage;
		const output = usage?.output ?? 0;
		const genMs = Math.max(1, firstDeltaAt ? Date.now() - firstDeltaAt : Date.now() - startAt);
		if (output > 0 && genMs > 0) {
			lastRate = output / (genMs / 1000);
			lastOutput = output;
			sessionOutput += output;
			sessionGenMs += genMs;
		}
		showIdle(ctx);
	});

	pi.registerCommand("toks", {
		description: "Show last response and session-average tok/s",
		handler: async (_args, ctx) => {
			if (lastRate === undefined || lastOutput === undefined) {
				ctx.ui.notify("No completed response yet — tok/s appears after the first reply.", "info");
				return;
			}
			const avg = sessionGenMs > 0 ? sessionOutput / (sessionGenMs / 1000) : undefined;
			ctx.ui.notify(
				`Last: ${fmtRate(lastRate)} tok/s (${lastOutput} output tokens)` +
					(avg !== undefined ? ` · Session avg: ${fmtRate(avg)} tok/s (${sessionOutput} output tokens)` : ""),
				"info",
			);
		},
	});
}
