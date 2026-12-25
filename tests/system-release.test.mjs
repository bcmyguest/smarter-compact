// CONTEXT_SYSTEM_KEEP_TOKENS in the plugin; same contract as proxy/tests/test_system_release.py.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { trimContext, trimSettings } from "../plugin/lib/context-trim.mjs";
import { closeSessions } from "../plugin/lib/session-db.mjs";

const SID = "ses_system_release";
const HEAD = "# Environment\nproject rules";

function session(steps) {
  const out = [{ role: "user", content: [{ type: "text", text: "Fix the failing build." }] }, { role: "system", content: HEAD }];
  for (let i = 0; i < steps; i++) {
    out.push({ role: "assistant", content: [{ type: "tool-call", id: `t${i}`, name: "read", input: { path: `/r/f${i}.py` } }] },
      { role: "tool", content: [{ type: "tool-result", id: `t${i}`, name: "read", result: { type: "text", value: `file ${i} ${"x".repeat(3000)}` } }] },
      { role: "system", content: `hook ${i} ${"y".repeat(1500)}` });
  }
  return out;
}

const hooks = (view) => view.filter((m) => m.role === "system" && String(m.content).startsWith("hook"));
const wholeResults = (view) => view.filter((m) => m.role === "tool" && JSON.stringify(m).includes("x".repeat(3000))).length;

async function withHome(fn) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-system-"));
  const send = (messages, env = {}) => trimContext({ sessionID: SID, messages }, trimSettings({
    CONTEXT_TRIM_AT_TOKENS: "40000", CONTEXT_TRIM_TO_TOKENS: "20000", CONTEXT_CLEAR_KEEP_RESULTS: "0", CONTEXT_SCRATCHPAD: "0", CONTEXT_MASK_OBSERVATIONS: "0",
    CONTEXT_STANDING_INSTRUCTION: "0", CONTEXT_TRIM_MIN_GAIN_TOKENS: "0", CONTEXT_SYSTEM_KEEP_TOKENS: "2000",
    SMARTER_COMPACT_STATE_DIR: home, ...env }, home));
  try { return await fn(send, home); } finally {
    closeSessions();
    fs.rmSync(home, { recursive: true, force: true, maxRetries: 5 });
  }
}

test("old system messages leave on a trim and recent results keep their room", async () => {
  await withHome(async (send) => {
    const view = await send(session(120), { CONTEXT_SYSTEM_KEEP_TOKENS: "0" });
    assert.equal(hooks(view).length, 120);
    assert.ok(wholeResults(view) <= 3);
  });
  await withHome(async (send, home) => {
    const messages = session(120);
    const view = await send(messages);
    assert.ok(wholeResults(view) > 10, String(wholeResults(view)));
    assert.ok(JSON.stringify(hooks(view)).length < 2000 * 5);
    assert.equal(hooks(view).at(-1), messages.at(-1));
    assert.ok(view.some((m) => m.content === HEAD));
    const id = JSON.stringify(view).match(/Older system messages.*?smart_compact_get\(id=\\*"([^"\\]+)/)[1];
    const file = fs.readdirSync(home, { recursive: true }).find((f) => String(f).endsWith(`${id}.txt`));
    assert.match(fs.readFileSync(path.join(home, String(file)), "utf8"), /hook 0 /);
  });
});

test("the view stays byte-identical until the next trim", async () => {
  await withHome(async (send) => {
    const first = await send(session(120));
    const second = await send(session(122));
    assert.equal(JSON.stringify(second.slice(0, first.length)), JSON.stringify(first));
  });
});

test("clearing keeps as many recent results as fit the target, and 2 when they are huge", async () => {
  const plain = session(45).filter((m) => m.role !== "system");
  const clearing = { CONTEXT_CLEAR_KEEP_RESULTS: "10", CONTEXT_COMPRESS_OVER_TOKENS: "0" };
  await withHome(async (send) => assert.equal(wholeResults(await send(plain, { ...clearing, CONTEXT_CLEAR_FILL: "0" })), 10));
  await withHome(async (send) => {
    const view = await send(plain, clearing);
    assert.ok(wholeResults(view) > 12, String(wholeResults(view)));
    assert.ok(JSON.stringify(view).length < 20000 * 4);
  });
  const huge = structuredClone(plain);
  for (const m of huge) if (m.role === "tool") m.content[0].result.value += "z".repeat(90000);
  await withHome(async (send) => assert.equal(wholeResults(await send(huge, clearing)), 2));
});
