/** Hook side of the context store contract (docs/context-store.md). */
import fs from "node:fs";
import path from "node:path";

/** Marker in the installed smarter-compact command body; survives command expansion. */
export const SMART_COMPACT_MARKER = "smarter-compact:instruction";
/** Markers written by earlier releases; a command file installed before the rename is still recognized. */
export const SMART_COMPACT_MARKER_LEGACIES = ["openmem:smarter-compact", "openmem:smart-compact"];
/** Prompt that `/smarter-compact` sends in every agent (Claude Code command file, OpenCode 2 command). */
export const SMART_COMPACT_BODY = `<!-- ${SMART_COMPACT_MARKER} -->
Smarter Compact will trim this session's earlier context on the next request. Reply with one short line acknowledging this; do not summarize the conversation. After the trim, use \`smart_compact_search\` with this session's id to look up anything earlier.`;
/** Claude Code command file (`~/.claude/commands/smarter-compact.md`): frontmatter plus SMART_COMPACT_BODY. */
export const SMART_COMPACT_COMMAND = `---
description: Trim this session's context on the next request (Smarter Compact)
---
${SMART_COMPACT_BODY}
`;
const SMART_COMPACT_PREFIX = /^\s*\/(?:smarter-compact|smart-compact)(?:\s|$)/;
const SMART_COMPACT_TAG = /<command-name>\/(?:smarter-compact|smart-compact)<\/command-name>/;
/** ASCII whitespace only, so the hooks and the proxy trim the same characters (session ids, SMARTER_COMPACT_STATE_DIR). */
const ASCII_TRIM_RE = /^[ \t\n\v\f\r]+|[ \t\n\v\f\r]+$/g;
const SID_UNSAFE_RE = /[^A-Za-z0-9._-]/gu;
/** The scratchpad's cap in characters and the range CONTEXT_SCRATCHPAD_MAX_CHARS accepts; same as proxy settings.py. */
export const SCRATCHPAD_MAX_CHARS = 2500;
/** The default with CONTEXT_RECAP_RESTART on, where the pad is the whole recap. */
export const RESTART_SCRATCHPAD_MAX_CHARS = 6000;
const SCRATCHPAD_MAX_CHARS_RANGE = [500, 50000];

/** True when CONTEXT_RECAP_RESTART is on (default off), with the proxy's flag spelling. */
export function recapRestartOn(env = process.env) {
  return !["0", "false", "no", "off"].includes(String(env.CONTEXT_RECAP_RESTART || "0").trim().toLowerCase());
}

/** CONTEXT_SCRATCHPAD_MAX_CHARS when it is plain digits within SCRATCHPAD_MAX_CHARS_RANGE, else null. */
export function scratchpadSetChars(env = process.env) {
  const raw = String(env.CONTEXT_SCRATCHPAD_MAX_CHARS ?? "").trim();
  const value = /^[0-9]{1,9}$/.test(raw) ? Number(raw) : 0;
  const [low, high] = SCRATCHPAD_MAX_CHARS_RANGE;
  return value >= low && value <= high ? value : null;
}

/** The pad's cap: the set value, else the default, which is higher with CONTEXT_RECAP_RESTART on. */
export function scratchpadMaxChars(env = process.env) {
  return scratchpadSetChars(env) ?? (recapRestartOn(env) ? RESTART_SCRATCHPAD_MAX_CHARS : SCRATCHPAD_MAX_CHARS);
}

/** The cap for one session's pad: at least the one the proxy told the agent (trim state pad_cap), so no pad written to it is cut. */
export function sessionPadChars(env, root, sid) {
  let asked = 0;
  try { asked = JSON.parse(fs.readFileSync(path.join(root, "sessions", `${sid}.trim.json`), "utf8")).pad_cap; } catch { /* none recorded */ }
  return Math.max(scratchpadMaxChars(env), Number.isInteger(asked) ? asked : 0);
}

/**
 * `$SMARTER_COMPACT_STATE_DIR/context` (value trimmed). `OPENMEM_STATE_DIR` is still read for setups
 * written before the rename, and so is the old default directory when it exists and the new one does
 * not: silently pointing recall at an empty store would look like amnesia, not a rename.
 */
export function contextRoot(home, env = process.env) {
  const trimmed = (v) => String(v || "").replace(ASCII_TRIM_RE, "");
  const legacy = path.join(home, ".local", "share", "openmem", "context");
  const current = path.join(home, ".local", "share", "smarter-compact", "context");
  const state = trimmed(env.SMARTER_COMPACT_STATE_DIR) || trimmed(env.OPENMEM_STATE_DIR);
  if (state) return path.join(state, "context");
  if (!fs.existsSync(current) && fs.existsSync(legacy)) return legacy;
  return current;
}

/**
 * Contract sanitizer (docs/context-store.md): trim surrounding ASCII whitespace, replace every character
 * outside `[A-Za-z0-9._-]` with `_`, throw on an empty result.
 */
export function sanitizeSessionId(sessionId) {
  const sid = String(sessionId ?? "").replace(ASCII_TRIM_RE, "").replace(SID_UNSAFE_RE, "_");
  if (!sid) throw new Error("empty session id");
  return sid;
}

function sessionsDir(home, env) {
  const root = contextRoot(home, env);
  const dir = path.join(root, "sessions");
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  fs.chmodSync(root, 0o700);
  fs.chmodSync(dir, 0o700);
  return dir;
}

function writePrivate(file, text) {
  const temporary = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(temporary, text, { mode: 0o600 });
  fs.renameSync(temporary, file);
}

/** Write `sessions/<sid>.json`. Returns the path, or null without a session id. */
export function registerSession({ home, env, sessionId, agent, cwd, now = new Date() }) {
  if (!sessionId) return null;
  const sid = sanitizeSessionId(sessionId);
  const file = path.join(sessionsDir(home, env), `${sid}.json`);
  const registration = {
    session_id: sid,
    agent,
    cwd,
    registered_at: now.toISOString().replace(/\.\d{3}Z$/, "Z"),
  };
  writePrivate(file, `${JSON.stringify(registration)}\n`);
  return file;
}

/** Write the empty `sessions/<sid>.force` flag. Returns the path, or null without a session id. */
export function writeForceFlag({ home, env, sessionId }) {
  if (!sessionId) return null;
  const file = path.join(sessionsDir(home, env), `${sanitizeSessionId(sessionId)}.force`);
  writePrivate(file, "");
  return file;
}

/** True for `/smarter-compact …`, Claude Code's command tag, or the expanded command body. */
export function isSmartCompactPrompt(prompt) {
  const text = String(prompt || "");
  return (
    SMART_COMPACT_PREFIX.test(text) ||
    SMART_COMPACT_TAG.test(text) ||
    text.includes(SMART_COMPACT_MARKER) ||
    SMART_COMPACT_MARKER_LEGACIES.some((marker) => text.includes(marker))
  );
}
