#!/usr/bin/env node
/**
 * Hook-only tier hook: keeps the session's scratchpad alive across the agent's own compaction. No proxy.
 * SessionStart with source "compact" returns the pad as additionalContext (Claude Code and Codex).
 * PreCompact prints the pad as summary instructions: Claude Code uses that stdout, Codex ignores it.
 * A failure prints nothing and exits 0: the session continues unchanged.
 */
import { ensureProductEnv } from "../lib/brand.mjs";
import { padContextText, padSummaryInstructions, sessionPadText } from "../lib/compact-pad.mjs";

ensureProductEnv();

function readStdin() {
  return new Promise((resolve) => {
    const chunks = [];
    process.stdin.on("data", (chunk) => chunks.push(chunk));
    process.stdin.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
    process.stdin.on("error", () => resolve(""));
  });
}

function emit(value) {
  process.stdout.write(`${JSON.stringify(value)}\n`);
}

const raw = await readStdin();
let msg = {};
try {
  msg = raw.trim() ? JSON.parse(raw) : {};
} catch {
  process.exit(0);
}
if (!msg || typeof msg !== "object" || Array.isArray(msg)) process.exit(0);

try {
  const event = String(msg.hook_event_name || "").toLowerCase();
  if (event === "precompact") {
    const pad = sessionPadText(process.env, msg.session_id);
    if (pad) process.stdout.write(padSummaryInstructions(pad));
  } else if (event === "sessionstart" && msg.source === "compact") {
    const pad = sessionPadText(process.env, msg.session_id);
    if (pad) {
      const text = padContextText(pad);
      emit({
        hookSpecificOutput: { hookEventName: msg.hook_event_name || "SessionStart", additionalContext: text },
        additional_context: text,
      });
    } else {
      emit({});
    }
  } else {
    emit({});
  }
} catch {
  // never fail the session: no output, exit 0
}
