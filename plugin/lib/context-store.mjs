/** Hook side of the context store contract (docs/context-store.md). */
import crypto from "node:crypto";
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
/** What each pad section holds, for the nudge, the recap instruction and the tool; proxy SCRATCHPAD_GLOSS. */
export const SCRATCHPAD_GLOSS = {
  objective: "the goal and how it is checked",
  facts: "facts you would otherwise re-discover (paths, commands, values) and decisions and why",
  changes: "files you wrote (paths) and what each holds",
  verification: "what you ran and what passed or failed",
  dead_ends: "approaches that failed and why",
  remaining_plan: "your next steps",
};
/** The same with CONTEXT_RECAP_RESTART on, where the pad stands in for the turns; proxy RESTART_GLOSS. */
export const RESTART_GLOSS = {
  ...SCRATCHPAD_GLOSS,
  objective: "the goal, how it is checked, and the user's rules and corrections",
  verification: "what you ran and what passed or failed; which changes are not run yet",
  remaining_plan: "what you were in the middle of and the exact next action first; then each open item with what you "
    + "already know about it (the symptom, the suspected place)",
};

const flagOn = (value, fallback = "0") => !["0", "false", "no", "off"].includes(String(value || fallback).trim().toLowerCase());

/** True when CONTEXT_RECAP_RESTART is on (default on), with the proxy's flag spelling. */
export const recapRestartOn = (env = process.env) => flagOn(env.CONTEXT_RECAP_RESTART, "1");

/** Whether the pad's rules are the restart's: CONTEXT_RECAP_RESTART on and CONTEXT_EVICTION, which replaces it in the proxy, off. */
export const restartPadOn = (env = process.env) => recapRestartOn(env) && !flagOn(env.CONTEXT_EVICTION);

/** The pad's cap: CONTEXT_SCRATCHPAD_MAX_CHARS when it is plain digits within SCRATCHPAD_MAX_CHARS_RANGE, else the default. */
export function scratchpadMaxChars(env = process.env) {
  const raw = String(env.CONTEXT_SCRATCHPAD_MAX_CHARS ?? "").trim();
  const value = /^[0-9]{1,9}$/.test(raw) ? Number(raw) : 0;
  const [low, high] = SCRATCHPAD_MAX_CHARS_RANGE;
  if (value >= low && value <= high) return value;
  return restartPadOn(env) ? RESTART_SCRATCHPAD_MAX_CHARS : SCRATCHPAD_MAX_CHARS;
}

/** Names a pad's text in the tool result that wrote it; proxy pad_rev. */
export const padRev = (text) => crypto.createHash("sha256").update(text).digest("hex").slice(0, 12);

/** The cap a restarting proxy or plugin told this session's agent (trim state pad_cap; pad_limit: one that only trims), 0 when none. */
export function askedPadChars(root, sid, key = "pad_cap") {
  try {
    const asked = JSON.parse(fs.readFileSync(path.join(root, "sessions", `${sid}.trim.json`), "utf8"))[key];
    return Number.isInteger(asked) ? asked : 0;
  } catch { return 0; }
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
