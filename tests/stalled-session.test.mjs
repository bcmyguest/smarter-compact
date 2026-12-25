// CONTEXT_STALL_TRIMS in the plugin; same contract as proxy/tests/test_stalled_session.py. The plugin never stops a session.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";

import { closeSessions } from "../plugin/lib/session-db.mjs";
import { trimContext, trimSettings } from "../plugin/lib/context-trim.mjs";

const SID = "ses_stalled";
const WARNING = "You are repeating yourself: the last";
const FILES = ["a", "b", "c"];

const user = (text) => ({ role: "user", content: [{ type: "text", text }] });
/** One tool exchange per [tool, input, result text, result type]. */
const exchanges = (start, calls) => calls.flatMap(([name, input, value, type = "text"], i) => [
  { role: "assistant", content: [{ type: "tool-call", id: `t${start + i}`, name, input }] },
  { role: "tool", content: [{ type: "tool-result", id: `t${start + i}`, name, result: { type, value } }] },
]);
const reads = (start, names) => exchanges(start, names.map((name) => ["read", { path: name },
  `file ${name}\n${`${name} line\n`.repeat(1000)}`]));
const edit = (filePath, ...result) => ["edit", { filePath, oldString: "a", newString: "b" }, ...result];
const bash = (command, text = "") => ["bash", { command }, text];
const patch = (file) => ["apply_patch", { patchText: `*** Begin Patch\n*** Update File: ${file}\n+x\n*** End Patch` }, "Done!"];

/** Runs fn with a client that resends its whole history; each read adds enough to force a trim. */
async function withSession(fn, env = {}) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-stall-"));
  const s = {
    items: [user("Fix the build.")],
    calls: 0,
    read(names = FILES) {
      s.items.push(...reads(s.calls, names));
      s.calls += names.length;
      return s;
    },
    call(...calls) {
      s.items.push(...exchanges(s.calls, calls));
      s.calls += calls.length;
      return s;
    },
    async send(extra = {}) {
      return JSON.stringify(await trimContext({ sessionID: SID, messages: structuredClone(s.items) }, trimSettings({
        CONTEXT_TRIM_AT_TOKENS: "8000", CONTEXT_TRIM_TO_TOKENS: "4000", CONTEXT_TRIM_MIN_GAIN_TOKENS: "0",
        CONTEXT_COMPRESS_OVER_TOKENS: "0", CONTEXT_DEDUP_RESULTS: "0", CONTEXT_SCRATCHPAD: "0", CONTEXT_MASK_OBSERVATIONS: "0",
        SMARTER_COMPACT_STATE_DIR: home, ...env, ...extra }, home)));
    },
    async stalled(trims) {
      let view = await s.read().read().send();
      for (let i = 0; i < trims; i++) view = await s.read().send();
      return view;
    },
    events(kind) {
      const db = new DatabaseSync(path.join(home, "context", "sessions", `${SID}.db`), { readOnly: true });
      try { return db.prepare("SELECT dropped FROM events WHERE kind = ?").all(kind).map((r) => r.dropped); } finally { db.close(); }
    },
  };
  try { await fn(s); } finally {
    closeSessions();
    fs.rmSync(home, { recursive: true, force: true, maxRetries: 5 });
  }
}

test("the third stalled trim warns, the second does not", () => withSession(async (s) => {
  assert.ok(!(await s.stalled(2)).includes(WARNING));
  assert.deepEqual(s.events("stall"), []);
  assert.ok((await s.read().send()).includes(`${WARNING} 3 trims`));
  assert.equal(s.events("trim").length, 4);
  assert.deepEqual(s.events("stall"), [3]);
}));

test("new content, a user turn and a rewind reset the count; a reminder does not", async () => {
  const cases = [
    [(s) => s.read(["a", "new", "c"]), false],
    [(s) => { s.items.push(user("Try the other file.")); s.read(); }, false],
    [(s) => { s.items.splice(-2, 2, ...reads(90, ["a"])); s.read(); }, false],
    [(s) => { s.items.push(user("<system-reminder>\nhook\n</system-reminder>")); s.read(); }, true],
  ];
  for (const [change, warned] of cases) {
    await withSession(async (s) => {
      await s.stalled(2);
      change(s);
      assert.equal((await s.send()).includes(WARNING), warned);
    });
  }
});

test("a result that is not text only counts as new", () => withSession(async (s) => {
  await s.stalled(2);
  s.read();
  s.items.at(-1).content[0].result = { type: "content", value: [{ type: "file", data: "AAAA" }] };
  assert.ok(!(await s.send()).includes(WARNING));
}));

test("a new successful edit resets; the same edit, a new read, an unknown tool or a failed edit with known text does not", async () => {
  const cases = [
    [edit("/r/a", "ok"), edit("/r/b", "ok"), false],
    [edit("/r/a", "ok"), edit("/r/a", "ok"), true],
    [bash("sed -i s/a/b/ a.py"), bash("sed -i s/a/b/ b.py"), false],
    [bash("sed -i s/a/b/ a.py"), bash("sed -i s/a/b/ a.py"), true],
    [patch("a"), patch("b"), false],
    [patch("a"), patch("a"), true],
    [bash("cat f", "one\ntwo"), bash("sed -n 1,2p f", "one\ntwo"), true],
    [bash("cat f", "one\ntwo"), bash("head -n 2 f | cat", "one\ntwo"), true],
    [bash("cat f", "one\ntwo"), ["mcp__x__update", { id: 2 }, "one\ntwo"], true],
    [edit("/r/a", "String not found", "error"), edit("/r/b", "String not found", "error"), true],
    [edit("/r/a", "Error: no match"), edit("/r/b", "Error: no match"), true],
  ];
  for (const [first, then, warned] of cases) {
    await withSession(async (s) => {
      s.call(first);
      await s.stalled(2);
      assert.equal((await s.call(then).read().send()).includes(WARNING), warned, JSON.stringify(then));
    });
  }
});

test("0 turns the warning off", () => withSession(async (s) => {
  assert.ok(!(await s.stalled(5)).includes(WARNING));
  assert.deepEqual(s.events("stall"), []);
}, { CONTEXT_STALL_TRIMS: "0" }));

test("the note is byte-identical between trims", () => withSession(async (s) => {
  const first = await s.stalled(3);
  s.items.push(user("go on"));
  assert.ok(first.includes(WARNING));
  assert.ok((await s.send({ CONTEXT_TRIM_AT_TOKENS: "1000000" })).startsWith(first.slice(0, -1)));
}));

test("CONTEXT_STALL_STOP only warns here", () => withSession(async (s) => {
  assert.ok((await s.stalled(3)).includes(WARNING));
}, { CONTEXT_STALL_STOP: "1" }));
