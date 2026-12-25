/**
 * The scratchpad across the agent's own compaction (hook-only tier, no proxy): read the session's pad
 * and render it for hook output. The pad file is the one the MCP tool writes and the proxy reads
 * (`<store root>/scratchpad/<sid>.md`, docs/scratchpad.md).
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { askedPadChars, contextRoot, sanitizeSessionId, scratchpadMaxChars } from "./context-store.mjs";
import { scratchpadEnabled } from "./mcp/context-store.mjs";

// Same wrapper the proxy's trim note uses, so the agent reads one shape wherever the pad shows up.
const PAD_OPEN = "<compact-scratchpad>";
const PAD_CLOSE = "</compact-scratchpad>";
const PAD_CONTEXT_HEADER =
  "Your scratchpad, kept across compactions (possibly stale; update it with smart_compact_scratchpad if the goal, plan or a key fact changed):";
// PreCompact stdout is the compaction summary's instructions (Claude Code only; Codex ignores it).
const PAD_SUMMARY_HEADER =
  "This session keeps a scratchpad that must survive this compaction. Carry every fact in it into the summary, under its section headings:";

/** The session's pad text, capped; "" with the flag off, without a usable id, or with no pad file. */
export function sessionPadText(env = process.env, sessionId) {
  if (!scratchpadEnabled(env)) return "";
  let sid;
  try {
    sid = sanitizeSessionId(sessionId);
  } catch {
    return "";
  }
  const root = contextRoot(env.HOME || os.homedir(), env);
  const file = path.join(root, "scratchpad", `${sid}.md`);
  let text = "";
  try {
    text = fs.readFileSync(file, "utf8");
  } catch {
    return "";
  }
  return text.trim().slice(0, Math.max(scratchpadMaxChars(env), askedPadChars(root, sid)));
}

/** The SessionStart(compact) additionalContext: the pad under its wrapper, like the trim note. */
export function padContextText(pad) {
  return `${PAD_CONTEXT_HEADER}\n${PAD_OPEN}\n${pad}\n${PAD_CLOSE}`;
}

/** The PreCompact instructions: keep the pad's facts in the summary; plain text, under 10,000 chars at the default cap. */
export function padSummaryInstructions(pad) {
  return `${PAD_SUMMARY_HEADER}\n${PAD_OPEN}\n${pad}\n${PAD_CLOSE}\n`;
}
