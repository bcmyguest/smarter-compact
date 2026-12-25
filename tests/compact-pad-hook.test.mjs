/** The hook-only tier pad hook: compact SessionStart returns the pad, PreCompact prints it, nothing fails the session. */
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const HOOK = path.join(ROOT, "plugin/scripts/smarter-compact-pad-hook.mjs");
const PAD_TEXT = "## Objective\nShip the hook-only tier\n\n## Remaining plan\nLand the tests";

function tmpHome() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-pad-"));
  return { home, state: path.join(home, "state") };
}

function writePad(state, sid, text = PAD_TEXT) {
  const dir = path.join(state, "context", "scratchpad");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `${sid}.md`), text);
}

function runHook(msg, t, extraEnv = {}, raw = undefined) {
  return spawnSync(process.execPath, [HOOK], {
    input: raw === undefined ? JSON.stringify(msg) : raw,
    encoding: "utf8",
    env: { ...process.env, HOME: t.home, USERPROFILE: t.home, SMARTER_COMPACT_STATE_DIR: t.state, ...extraEnv },
  });
}

test("compact SessionStart returns the pad as additionalContext", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  writePad(tmp.state, "s1");
  const r = runHook({ hook_event_name: "SessionStart", source: "compact", session_id: "s1" }, tmp);
  assert.equal(r.status, 0, r.stderr);
  const out = JSON.parse(r.stdout);
  assert.match(out.hookSpecificOutput.additionalContext, /Ship the hook-only tier/);
  assert.match(out.hookSpecificOutput.additionalContext, /<compact-scratchpad>/);
  assert.match(out.hookSpecificOutput.additionalContext, /smart_compact_scratchpad/);
  assert.equal(out.hookSpecificOutput.hookEventName, "SessionStart");
});

test("other SessionStart sources return nothing", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  writePad(tmp.state, "s1");
  for (const source of ["startup", "resume", "clear", "fork"]) {
    const r = runHook({ hook_event_name: "SessionStart", source, session_id: "s1" }, tmp);
    assert.equal(r.status, 0, r.stderr);
    assert.deepEqual(JSON.parse(r.stdout), {}, source);
  }
});

test("compact SessionStart without a pad returns nothing", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  const r = runHook({ hook_event_name: "SessionStart", source: "compact", session_id: "no-pad" }, tmp);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout), {});
});

test("CONTEXT_SCRATCHPAD=0 returns nothing even with a pad", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  writePad(tmp.state, "s1");
  const r = runHook({ hook_event_name: "SessionStart", source: "compact", session_id: "s1" }, tmp, { CONTEXT_SCRATCHPAD: "0" });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout), {});
});

test("a pad over the cap is cut to 2,500 characters", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  writePad(tmp.state, "s1", "x".repeat(3000));
  const r = runHook({ hook_event_name: "SessionStart", source: "compact", session_id: "s1" }, tmp, { CONTEXT_RECAP_RESTART: "0" });
  assert.equal(r.status, 0, r.stderr);
  const ctx = JSON.parse(r.stdout).hookSpecificOutput.additionalContext;
  assert.ok(ctx.includes("x".repeat(2500)));
  assert.ok(!ctx.includes("x".repeat(2501)));
});

test("PreCompact prints the pad as plain-text summary instructions", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  writePad(tmp.state, "s1");
  const r = runHook({ hook_event_name: "PreCompact", trigger: "auto", session_id: "s1" }, tmp);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /summary/i);
  assert.match(r.stdout, /Ship the hook-only tier/);
  assert.throws(() => JSON.parse(r.stdout));
});

test("PreCompact without a pad prints nothing", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  const r = runHook({ hook_event_name: "PreCompact", trigger: "manual", session_id: "no-pad" }, tmp);
  assert.equal(r.status, 0, r.stderr);
  assert.equal(r.stdout, "");
});

test("malformed input never fails the session", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  const r = runHook(null, tmp, {}, "{not json");
  assert.equal(r.status, 0, r.stderr);
  assert.equal(r.stdout, "");
});

test("a missing session id never fails the session", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  const r = runHook({ hook_event_name: "SessionStart", source: "compact" }, tmp);
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout), {});
});

test("an unreadable store never fails the session", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  fs.mkdirSync(tmp.state, { recursive: true });
  const broken = path.join(tmp.home, "broken");
  fs.writeFileSync(broken, "not a directory");
  const r = spawnSync(process.execPath, [HOOK], {
    input: JSON.stringify({ hook_event_name: "SessionStart", source: "compact", session_id: "s1" }),
    encoding: "utf8",
    env: { ...process.env, HOME: tmp.home, SMARTER_COMPACT_STATE_DIR: broken },
  });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(JSON.parse(r.stdout), {});
});

test("a pad cap set in proxy.env reaches the hook", (t) => {
  t.after(() => fs.rmSync(tmp.home, { recursive: true, force: true }));
  const tmp = tmpHome();
  const config = path.join(tmp.home, ".config", "smarter-compact");
  fs.mkdirSync(config, { recursive: true });
  fs.writeFileSync(path.join(config, "proxy.env"), "CONTEXT_SCRATCHPAD_MAX_CHARS=8000\n");
  const pad = "x".repeat(7000);
  writePad(tmp.state, "s1", pad);
  const start = runHook({ hook_event_name: "SessionStart", source: "compact", session_id: "s1" }, tmp);
  assert.ok(JSON.parse(start.stdout).hookSpecificOutput.additionalContext.includes(pad));
  assert.ok(runHook({ hook_event_name: "PreCompact", session_id: "s1" }, tmp).stdout.includes(pad));
});
