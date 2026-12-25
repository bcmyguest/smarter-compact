import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { sessionPadText } from "../plugin/lib/compact-pad.mjs";
import {
  RESTART_END, SCRATCHPAD_MAX_CHARS, addContextNotice, contextNotice, recallToolNames, trimContext, trimSettings,
} from "../plugin/lib/context-trim.mjs";
import {
  SCRATCHPAD_MCP_TOOL, SCRATCHPAD_SECTIONS, callContextStoreTool, contextStoreTools,
} from "../plugin/lib/mcp/context-store.mjs";
import { RESTART_GLOSS } from "../plugin/lib/context-store.mjs";
import { padExchange, withWrites, writePad as writeOwnPad } from "./pad-writes.mjs";
import { rmHome } from "./rm-home.mjs";

// Same cases as proxy/tests/test_long_notes.py on the OpenCode path, and the pad cap in the MCP server and the hook.

const SID = "sess-1";
const HAIKU = "claude-haiku-5-5";
const RECAP_TAG = "<compact-recap-restart>";
const NUDGE_TAG = "<compact-scratchpad-nudge>";
const RESULT_CHARS = 5000;
const LONG_PAD = `## Objective\nfix every bug\n\n## Remaining plan\n${Array.from({ length: 300 }, (_, k) => `- bug ${k}: cause not found`).join("\n")}`;
const TASK = { role: "user", content: [{ type: "text", text: "THE TASK" }] };
const RECAP = { CONTEXT_RECAP_RESTART: "1" };
const NO_RECAP = { CONTEXT_RECAP_RESTART: "0" };
const EVERY = { CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS: "20000" };

const step = (k, size = RESULT_CHARS) => [
  { role: "assistant", content: [{ type: "tool-call", id: `s${k}`, name: "bash", input: { command: `cat f${k}` } }] },
  { role: "tool", content: [{ type: "tool-result", id: `s${k}`, name: "bash",
    result: { type: "text", value: `file ${k} ${String.fromCharCode(97 + (k % 26)).repeat(size)}` } }] }];
const has = (view, text) => JSON.stringify(view).includes(JSON.stringify(text).slice(1, -1));
const count = (view, text) => JSON.stringify(view).split(text).length - 1;

function withHome(fn) {
  return async () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-long-"));
    try { await fn(home); } finally { rmHome(home); }
  };
}

function send(home, messages, env, model = HAIKU) {
  const settings = trimSettings({ CONTEXT_TRIM_AT_TOKENS: "95000", CONTEXT_SCRATCHPAD_MAX_CHARS: "12000",
    CONTEXT_RECAP_RESTART: "0", CONTEXT_COMPRESS_OVER_TOKENS: "0", SMARTER_COMPACT_STATE_DIR: home, ...env }, home);
  return trimContext({ sessionID: SID, model, system: "S".repeat(40000), messages: structuredClone((env?.CONTEXT_RECAP_RESTART ?? "0") === "0" ? messages : withWrites(home, SID, messages)),
    tools: [{ name: "smart_compact_scratchpad" }] }, settings);
}

async function grow(home, msgs, env, until, start = 0) {
  const views = [];
  for (let k = start; k < start + 60; k++) {
    msgs = [...msgs, ...step(k)];
    views.push(await send(home, msgs, env));
    if (until(views.at(-1))) return [msgs, views];
  }
  throw new Error("never reached");
}

const writePad = (home, text) => writeOwnPad(home, SID, text);

function events(home, kind) {
  const db = new DatabaseSync(path.join(home, "context", "sessions", `${SID}.db`));
  try { return db.prepare("SELECT * FROM events WHERE kind = ? ORDER BY id").all(kind); } finally { db.close(); }
}

const rewrites = (views) => views.slice(1).filter((b, k) => JSON.stringify(b.slice(0, views[k].length)) !== JSON.stringify(views[k])).length;
const asked = (view) => count(view, RECAP_TAG) > 0;

test("a cycle restarts from a long pad with one cache rewrite", withHome(async (home) => {
  let [msgs, views] = await grow(home, [TASK], RECAP, asked);
  assert.equal(count(views, NUDGE_TAG), 0);
  writePad(home, LONG_PAD);
  assert.ok(LONG_PAD.length > SCRATCHPAD_MAX_CHARS);
  msgs = [...msgs, ...step(100)];
  views.push(await send(home, msgs, RECAP));
  const restarted = views.at(-1);
  assert.ok(has(restarted[0], "THE TASK") && has(restarted[0], LONG_PAD) && has(restarted[0], RESTART_END));
  assert.deepEqual(restarted.slice(1), msgs.slice(-2));
  for (let k = 101; k < 105; k++) {
    msgs = [...msgs, ...step(k)];
    views.push(await send(home, msgs, RECAP));
  }
  assert.equal(rewrites(views), 1);
  assert.equal(events(home, "trim").length, 0);
  assert.equal(events(home, "recap_restart").length, 1);
  assert.ok(events(home, "recap_restart")[0].tokens_after < 25000);
  const [next, more] = await grow(home, msgs, RECAP, asked, 200);
  writePad(home, `${LONG_PAD}\n- one more`);
  more.push(await send(home, [...next, ...step(300)], RECAP));
  assert.equal(rewrites([views.at(-1), ...more]), 1);
  assert.equal(more.at(-1).length, 3);
}));

test("without a pad write the wait ends in one ordinary trim", withHome(async (home) => {
  let [msgs, views] = await grow(home, [TASK], RECAP, asked);
  for (let k = 100; k < 104; k++) {
    msgs = [...msgs, ...step(k, 500)];
    views.push(await send(home, msgs, RECAP));
  }
  assert.equal(events(home, "trim").length, 1);
  assert.equal(rewrites(views), 1);
  assert.equal(rewrites(views.slice(0, -1)), 0);
  assert.equal(asked(views.at(-1)), false);
}));

const say = (role, text) => ({ role, content: [{ type: "text", text }] });
const FIX_Y = say("user", "also fix Y");
const DONE = say("assistant", "done");

/** The view of the restart after the agent writes its pad, checked for a sticky next request. */
async function restartAfter(home, msgs) {
  writePad(home, LONG_PAD);
  msgs = [...msgs, ...padExchange(SID, LONG_PAD)];
  const view = await send(home, msgs, RECAP);
  assert.equal(events(home, "recap_restart").length, 1);
  assert.deepEqual((await send(home, [...msgs, ...step(900)], RECAP)).slice(0, view.length), view);
  return view;
}

test("a restart keeps a user message sent with the pad request", withHome(async (home) => {
  let [msgs] = await grow(home, [TASK], RECAP, asked);
  rmHome(path.join(home, "context")); // a fresh session whose first request over the threshold ends with the message
  msgs = [...msgs, DONE, FIX_Y];
  assert.ok(asked((await send(home, msgs, RECAP)).slice(-1)));
  const view = await restartAfter(home, msgs);
  assert.deepEqual(view.slice(1), [FIX_Y, ...padExchange(SID, LONG_PAD)]);
}));

test("a restart keeps every user message sent while it waits", withHome(async (home) => {
  let [msgs] = await grow(home, [TASK], RECAP, asked);
  msgs = [...msgs, DONE, FIX_Y];
  await send(home, msgs, RECAP);
  msgs = [...msgs, ...step(100, 100), say("user", "and fix Z")];
  await send(home, msgs, RECAP);
  assert.deepEqual((await restartAfter(home, msgs)).slice(1, 5), msgs.slice(-4));
}));

test("a restart keeps an unanswered earlier user message without the steps since", withHome(async (home) => {
  const [msgs] = await grow(home, [TASK, ...step(500), DONE, say("user", "answered long ago"), ...step(501), DONE, FIX_Y], RECAP, asked);
  assert.deepEqual((await restartAfter(home, msgs)).slice(1), [FIX_Y, ...padExchange(SID, LONG_PAD)]);
}));

test("a restart keeps no client reminder", withHome(async (home) => {
  const [msgs] = await grow(home, [TASK, ...step(500), say("user", "<system-reminder>todo list</system-reminder>")], RECAP, asked);
  assert.deepEqual((await restartAfter(home, msgs)).slice(1), padExchange(SID, LONG_PAD));
}));

test("growth past the bound trims at once", withHome(async (home) => {
  const [msgs] = await grow(home, [TASK], RECAP, asked);
  const view = await send(home, [...msgs, ...step(100, 60000)], RECAP);
  assert.equal(events(home, "trim").length, 1);
  assert.equal(asked(view), false);
}));

test("nudges come every N tokens, stay byte-identical and restart at a pad write", withHome(async (home) => {
  let msgs = [TASK];
  const views = [];
  for (let k = 0; k < 36; k++) {
    if (k === 26) writePad(home, LONG_PAD);
    msgs = [...msgs, ...step(k)];
    views.push(await send(home, msgs, EVERY));
  }
  assert.deepEqual(views.map((v) => count(v, NUDGE_TAG)), [...Array(9).fill(0), ...Array(10).fill(1), ...Array(17).fill(2)]);
  assert.equal(rewrites(views), 0);
}));

test("nudges leave the restart cycle one instruction and go on after it", withHome(async (home) => {
  const env = { ...RECAP, ...EVERY };
  let [msgs, views] = await grow(home, [TASK], env, asked);
  assert.equal(count(views.at(-1).at(-1), NUDGE_TAG), 0);
  writePad(home, LONG_PAD);
  msgs = [...msgs, ...step(100)];
  views.push(await send(home, msgs, env));
  assert.equal(count(views.at(-1), NUDGE_TAG), 0);
  const [next, more] = await grow(home, msgs, env, (v) => count(v, NUDGE_TAG) > 0, 101);
  assert.equal(more.length, 10);
  more.push(await send(home, [...next, ...step(200)], env));
  assert.equal(rewrites([...views, ...more]), 1);
}));

test("a long pad rides ordinary trims whole", withHome(async (home) => {
  writePad(home, LONG_PAD);
  const [, views] = await grow(home, [TASK], {}, (v) => count(v, "<compact-scratchpad>") > 0);
  assert.ok(has(views.at(-1), LONG_PAD));
  assert.deepEqual(events(home, "trim").map((e) => e.scratchpad_chars), [LONG_PAD.length]);
}));

test("up to the default the MCP server scales the section caps and a pad full in every section fits", withHome(async (home) => {
  for (const cap of [500, 2499, 2500]) {
    const env = { HOME: home, SMARTER_COMPACT_STATE_DIR: home, CONTEXT_SCRATCHPAD_MAX_CHARS: String(cap), ...NO_RECAP };
    const tool = contextStoreTools(env).at(-1);
    assert.match(tool.description, new RegExp(`At most ${cap} characters in all`));
    const caps = Object.fromEntries(SCRATCHPAD_SECTIONS.map((key) => [key,
      Number(tool.inputSchema.properties[key].description.match(/at most (\d+) characters$/)[1])]));
    const full = Object.fromEntries(SCRATCHPAD_SECTIONS.map((key) => [key, "x".repeat(caps[key])]));
    const call = (args) => callContextStoreTool("smart_compact_scratchpad", { session_id: SID, ...args }, { env });
    const written = await call({ command: "create", ...full });
    assert.ok(written.chars <= cap && written.chars > cap - 52, `${written.chars} of ${cap}`);
    assert.equal(written.max_chars, cap);
    assert.equal(sessionPadText(env, SID).length, written.chars);
    await assert.rejects(async () => call({ command: "update", facts: "x".repeat(caps.facts + 1) }), /facts would be/);
    await assert.rejects(async () => call({ command: "create", file_text: "x".repeat(cap + 1) }), new RegExp(`over the ${cap} cap`));
  }
  for (const raw of [undefined, "", "499", "50001", "12k"]) {
    assert.deepEqual(contextStoreTools({ CONTEXT_SCRATCHPAD_MAX_CHARS: raw, ...NO_RECAP }).at(-1), SCRATCHPAD_MCP_TOOL);
  }
}));

test("a raised cap limits only the whole pad, not a section", withHome(async (home) => {
  const env = { HOME: home, SMARTER_COMPACT_STATE_DIR: home, CONTEXT_SCRATCHPAD_MAX_CHARS: "12000" };
  const call = (args) => callContextStoreTool("smart_compact_scratchpad", { session_id: SID, ...args }, { env });
  const file = path.join(home, "context", "scratchpad", `${SID}.md`);
  const others = { objective: "goal", remaining_plan: "next" };
  // The four sizes a Haiku session was refused at this cap.
  for (const [key, size] of [["verification", 2347], ["changes", 2809], ["facts", 3454], ["objective", 2775]]) {
    for (const command of ["create", "update"]) {
      const { chars } = await call({ command, ...others, [key]: "x".repeat(size) });
      const pad = fs.readFileSync(file, "utf8");
      assert.equal(chars, pad.length);
      assert.ok(pad.includes("x".repeat(size)));
      assert.equal(sessionPadText(env, SID), pad); // the compaction hook reads it back whole
    }
  }
  const heading = "## Facts and decisions\n".length;
  assert.equal((await call({ command: "create", facts: "y".repeat(12000 - heading) })).chars, 12000);
  await assert.rejects(async () => call({ command: "create", facts: "z".repeat(12001 - heading) }),
    /the pad would be 12001 characters, over the 12000 cap \(now 12000\); unchanged/);
  await assert.rejects(async () => call({ command: "update", objective: "o" }), /over the 12000 cap/);
  assert.match(fs.readFileSync(file, "utf8"), /\ny+$/);
}));

test("the tool text allows quoted lines only with the restart on", () => {
  const described = (value) => contextStoreTools({ CONTEXT_RECAP_RESTART: value }).at(-1).description;
  assert.equal(described("0"), SCRATCHPAD_MCP_TOOL.description);
  for (const on of [undefined, ""]) assert.equal(described(on), described("1"));
  assert.match(SCRATCHPAD_MCP_TOOL.description, /; no logs, code or command output\. It persists/);
  assert.equal(described("1"), SCRATCHPAD_MCP_TOOL.description
    .replace("no logs, code or command output", "no long output").replace("At most 2500", "At most 6000")
    .replace("the goal and how it is checked", RESTART_GLOSS.objective)
    .replace("what you ran and what passed or failed", RESTART_GLOSS.verification)
    .replace("your next steps", RESTART_GLOSS.remaining_plan)
    .replace("per section: objective 300, facts 600, changes 400, verification 400, dead_ends 300, remaining_plan 350",
      "a section may use the room the others leave").replace("in all;", "in all, headings included;"));
});

test("the restart raises the default cap for the server and the compaction hook; a set cap wins", withHome(async (home) => {
  const on = { HOME: home, SMARTER_COMPACT_STATE_DIR: home, CONTEXT_RECAP_RESTART: "1" };
  const write = (env, size) => callContextStoreTool("smart_compact_scratchpad",
    { session_id: SID, command: "create", file_text: "x".repeat(size) }, { env });
  assert.equal((await write(on, 6000)).max_chars, 6000);
  assert.equal(sessionPadText(on, SID).length, 6000);
  const plan = { session_id: SID, command: "create", remaining_plan: "p".repeat(2000) }; // no section cap, at any total
  for (const cap of ["", "2500"]) await callContextStoreTool("smart_compact_scratchpad", plan, { env: { ...on, CONTEXT_SCRATCHPAD_MAX_CHARS: cap } });
  await assert.rejects(async () => write(on, 6001), /over the 6000 cap/);
  await assert.rejects(async () => write({ ...on, CONTEXT_SCRATCHPAD_MAX_CHARS: "2500" }, 2501), /over the 2500 cap/);
}));

test("eviction turns the restart off, so the server and the hook keep the default cap", () => {
  const env = { CONTEXT_RECAP_RESTART: "1", CONTEXT_EVICTION: "1" };
  assert.deepEqual(contextStoreTools(env).at(-1), SCRATCHPAD_MCP_TOOL);
});

test("a server that does not see the restart takes the cap the proxy recorded for the session", withHome(async (home) => {
  const env = { HOME: home, SMARTER_COMPACT_STATE_DIR: home, ...NO_RECAP };
  const facts = { session_id: SID, command: "create", facts: "x".repeat(5000) };
  await assert.rejects(async () => callContextStoreTool("smart_compact_scratchpad", facts, { env }), /facts would be/);
  const sessions = path.join(home, "context", "sessions");
  fs.mkdirSync(sessions, { recursive: true });
  fs.writeFileSync(path.join(sessions, `${SID}.trim.json`), JSON.stringify({ version: 1, threads: {}, pad_cap: 6000 }));
  const written = await callContextStoreTool("smart_compact_scratchpad", facts, { env });
  assert.equal(written.max_chars, 6000);
  assert.equal(sessionPadText(env, SID).length, written.chars);
}));

test("a server that does not see that the restart is off takes no more than a trim shows", withHome(async (home) => {
  const env = { HOME: home, SMARTER_COMPACT_STATE_DIR: home };
  const write = (size) => callContextStoreTool("smart_compact_scratchpad", { session_id: SID, command: "create", file_text: "x".repeat(size) }, { env });
  assert.equal((await write(6000)).max_chars, 6000);
  await send(home, [TASK], { CONTEXT_SCRATCHPAD_MAX_CHARS: "" });
  await assert.rejects(async () => write(2501), /over the 2500 cap/);
  assert.equal((await write(2500)).max_chars, 2500);
  await send(home, [TASK], { CONTEXT_SCRATCHPAD_MAX_CHARS: "", ...RECAP });
  assert.equal((await write(6000)).max_chars, 6000);
}));

test("with the variable unset the restart is on, and a request without the pad tool or the pad trims as with it off", async () => {
  const sent = async (env, tools) => {
    let out;
    await withHome(async (home) => {
      const settings = trimSettings({ CONTEXT_TRIM_AT_TOKENS: "95000", CONTEXT_COMPRESS_OVER_TOKENS: "0", SMARTER_COMPACT_STATE_DIR: home, ...env }, home);
      const views = [];
      let msgs = [TASK];
      for (let k = 0; k < 60; k++) {
        msgs = [...msgs, ...step(k)];
        views.push(await trimContext({ sessionID: SID, model: HAIKU, system: "S".repeat(40000), messages: structuredClone(msgs), tools }, settings));
      }
      assert.ok(events(home, "trim").length > 0);
      for (const view of views) assert.ok(has(view, "THE TASK"));
      assert.deepEqual(views.at(-1).at(-1), msgs.at(-1));
      out = views;
    })();
    return out;
  };
  const pad = [{ name: "smart_compact_scratchpad" }];
  for (const [env, tools] of [[{}, []], [{}, [{ name: "bash" }]], [{}, undefined], [{ CONTEXT_SCRATCHPAD: "0" }, pad]]) {
    assert.deepEqual(await sent(env, tools), await sent({ ...env, ...NO_RECAP }, tools));
  }
  for (const env of [{}, { CONTEXT_RECAP_RESTART: "" }]) assert.ok(count(await sent(env, pad), RECAP_TAG) > 0);
});

test("only a raised cap's tool texts drop the section caps", () => {
  const texts = (cap) => {
    const tool = contextStoreTools({ CONTEXT_SCRATCHPAD_MAX_CHARS: cap, ...NO_RECAP }).at(-1);
    return [tool.description, ...SCRATCHPAD_SECTIONS.map((key) => tool.inputSchema.properties[key].description)];
  };
  const [described, ...fields] = texts("2501");
  assert.match(described, /At most 2501 characters in all, headings included; a section may use the room the others leave\.$/);
  for (const field of fields) assert.doesNotMatch(field, /at most/);
  assert.match(texts("2500")[0],
    /At most 2500 characters in all; per section: objective 300, facts 600, changes 400, verification 400, dead_ends 300, remaining_plan 350\.$/);
});

test("the restart waits out a tool load and two refused pad writes, and shows a long section whole", withHome(async (home) => {
  writePad(home, "## Objective\nold"); // a refused write leaves this file as it was
  let [msgs] = await grow(home, [TASK], RECAP, asked);
  for (const k of [100, 101, 102]) {
    msgs = [...msgs, ...step(k, 500)];
    await send(home, msgs, RECAP);
    assert.deepEqual([events(home, "recap_restart").length, events(home, "trim").length], [0, 0]);
  }
  const pad = `## Facts and decisions\n${"f".repeat(3454)}`;
  writePad(home, pad);
  const view = await send(home, [...msgs, ...step(103, 500)], RECAP);
  assert.deepEqual([events(home, "recap_restart").length, events(home, "trim").length], [1, 0]);
  assert.ok(has(view, pad));
}));

test("the notice goes on once, only for the requests that are on and an offered tool", () => {
  const names = recallToolNames([{ name: "smarter-compact.smart_compact_scratchpad" }]);
  const add = (env, offered = names) => {
    const system = [{ type: "text", text: "S" }];
    const settings = trimSettings(env, "/nonexistent");
    const pushed = addContextNotice(system, settings, offered);
    assert.equal(addContextNotice(system, settings, offered), false);
    assert.equal(system.length, pushed ? 2 : 1);
    return pushed ? system[1].text : null;
  };
  assert.equal(add(NO_RECAP), null);
  assert.equal(add({}), add(RECAP));
  assert.equal(add({ ...RECAP, CONTEXT_SCRATCHPAD: "0" }), null);
  assert.equal(add(RECAP, recallToolNames([{ name: "bash" }])), null);
  for (const [env, recap, nudges] of [[RECAP, true, false], [{ ...NO_RECAP, ...EVERY }, false, true], [{ ...RECAP, ...EVERY }, true, true]]) {
    const text = add(env);
    assert.equal(text, contextNotice(names, recap, nudges));
    assert.deepEqual([text.includes(RECAP_TAG), text.includes(NUDGE_TAG)], [recap, nudges]);
    assert.match(text, /with smarter-compact\.smart_compact_scratchpad/);
    assert.doesNotMatch(text, /inside tool output/);
  }
});
