import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { pointers } from "../plugin/lib/context-ledger.mjs";
import { forgetText } from "../plugin/lib/forget.mjs";
import { RESTART_LABEL, recapInstruction, recallToolNames, trimContext, trimSettings } from "../plugin/lib/context-trim.mjs";
import { callContextStoreTool } from "../plugin/lib/mcp/context-store.mjs";
import { padExchange, withWrites, writePad as writeOwnPad } from "./pad-writes.mjs";
import { rmHome } from "./rm-home.mjs";

// CONTEXT_RECAP_RESTART on the OpenCode path; same cases as proxy/tests/test_recap_restart.py.

const SID = "sess-1";
const INSTRUCTION_TAG = "<compact-recap-restart>";
const PAD = "## Objective\nfix the flaky test\n\n## Remaining plan\nrewrite the fixture\n";
// history(4) estimates over AT; the restart view (task + pad + newest turn) stays under it.
const AT = "600";

const NUMBERED = Array.from({ length: 21 }, (_, k) => `${String(k + 40).padStart(6)}\tline ${k + 40} of the file`).join("\n");
const PYTEST = "cd /w && python3 -m pytest -q tests/test_a.py 2>&1 | tail -3";
const WORK = [["read", { filePath: "/w/src/a.py", offset: 40, limit: 21 }, NUMBERED],
  ["bash", { command: "cat README.md" }, "SECRET-OUTPUT ".repeat(20)],
  ["bash", { command: PYTEST }, "1 failed, 3 passed in 0.10s"],
  ["edit", { filePath: "/w/src/a.py", oldString: "x", newString: "y" }, "updated"],
  ["bash", { command: PYTEST }, "4 passed in 0.10s"],
  ["bash", { command: "npm test" }, "1 failed in 0.20s"],
  ["write", { filePath: "/w/src/b.py", content: "z" }, "created"]];
const OFF_SHA256 = "d04678522fa4d3e7704bcf88caee7387ca58db4d61e8c4f58c82b5f71b489aa2";

const textMsg = (role, t) => ({ role, content: [{ type: "text", text: t }] });
const ask = (msgs, t) => [...msgs, textMsg("user", `next ${t}`)];
const reply = (msgs, t) => [...msgs,
  { role: "assistant", content: [{ type: "tool-call", id: `x${t}`, name: "bash", input: { command: `ls ${t}` } }] },
  { role: "tool", content: [{ type: "tool-result", id: `x${t}`, name: "bash", result: { type: "text", value: `res ${t}` } }] }];

function history(turns) {
  const out = [];
  for (let t = 0; t < turns; t++) {
    out.push(textMsg("user", `question ${t} ${"q".repeat(200)}`));
    out.push({ role: "assistant", content: [{ type: "tool-call", id: `t${t}`, name: "bash", input: { command: `echo ${t}` } }] });
    out.push({ role: "tool", content: [{ type: "tool-result", id: `t${t}`, name: "bash",
      result: { type: "text", value: `out ${t} ${"o".repeat(200)}` } }] });
    out.push(textMsg("assistant", `answer ${t}`));
  }
  return out;
}

/** msgs plus one tool exchange per [name, input, result] in calls. */
function worked(msgs, calls) {
  const out = [...msgs];
  for (const [name, input, value] of calls) {
    const id = `w${out.length}`;
    out.push({ role: "assistant", content: [{ type: "tool-call", id, name, input }] });
    out.push({ role: "tool", content: [{ type: "tool-result", id, name, result: { type: "text", value } }] });
  }
  return out;
}

function withHome(fn) {
  return async () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-recap-"));
    try { await fn(home); } finally { rmHome(home); }
  };
}

function run(home, messages, env = {}, tools = [{ name: "smart_compact_scratchpad" }]) {
  const settings = trimSettings({ CONTEXT_TRIM_AT_TOKENS: AT, CONTEXT_TRIM_TO_TOKENS: "200",
    CONTEXT_TRIM_MIN_GAIN_TOKENS: "0", CONTEXT_COMPRESS_OVER_TOKENS: "0", CONTEXT_STANDING_INSTRUCTION: "0",
    CONTEXT_PROGRESS_NOTE: "0", CONTEXT_MASK_OBSERVATIONS: "0", CONTEXT_SCRATCHPAD: "1", CONTEXT_RECAP_RESTART: "1",
    SMARTER_COMPACT_STATE_DIR: home, ...env }, home);
  return trimContext({ sessionID: SID, messages: structuredClone(env.CONTEXT_RECAP_RESTART === "0" ? messages : withWrites(home, SID, messages)), tools }, settings);
}

const ctx = (home) => path.join(home, "context");

const writePad = (home, text) => writeOwnPad(home, SID, text);

function events(home, kind) {
  const db = new DatabaseSync(path.join(ctx(home), "sessions", `${SID}.db`));
  try { return db.prepare("SELECT * FROM events WHERE kind = ? ORDER BY id").all(kind); } finally { db.close(); }
}

function thread(home) {
  const state = JSON.parse(fs.readFileSync(path.join(ctx(home), "sessions", `${SID}.trim.json`), "utf8"));
  return Object.values(state.threads)[0];
}

function toolPairs(view) {
  const calls = new Set();
  const results = new Set();
  for (const m of view) for (const p of m.content ?? []) {
    if (p?.type === "tool-call") calls.add(p.id);
    else if (p?.type === "tool-result") results.add(p.id);
  }
  return [calls, results];
}

const A_PAD = { command: "create", objective: "NOTES OF A" };
const B_PAD = { command: "create", objective: "NOTES OF B" };
const MORE = { command: "update", facts: "more" };
// [case, who writes what before thread A crosses, what follows, whether A then restarts], one session ID for both.
const SHARED_PAD = [
  ["only B writes", [], [["B", B_PAD]], false],
  ["B overwrites A", [], [["A", A_PAD], ["B", B_PAD]], false],
  ["B adds to A's pad", [], [["A", A_PAD], ["B", MORE]], false],
  ["A adds to B's pad", [], [["B", B_PAD], ["A", MORE]], false],
  ["A adds to a pad B wrote earlier", [["B", B_PAD]], [["A", MORE]], false],
  ["A's write is refused", [], [["B", B_PAD], ["A", { command: "str_replace", old_str: "no such text", new_str: "" }]], false],
  ["A only views", [], [["B", B_PAD], ["A", { command: "view" }]], false],
  ["A wrote before the instruction only", [["A", A_PAD]], [], false],
  ["A alone writes", [], [["A", A_PAD]], true],
  ["A updates an empty pad", [], [["A", { command: "update", objective: "NOTES OF A" }]], true],
  ["A replaces B's pad", [["B", B_PAD]], [["A", A_PAD]], true],
  ["A writes the same pad again", [["A", A_PAD]], [["A", A_PAD]], true],
  ["A edits its own pad", [["A", A_PAD]], [["A", { command: "str_replace", old_str: "NOTES", new_str: "NEW NOTES" }]], true],
  ["A inserts into its own pad", [], [["A", A_PAD], ["A", { command: "insert", insert_line: 0, insert_text: "x" }]], true],
  ["A updates its own pad", [["A", A_PAD]], [["A", MORE]], true],
];

/** msgs plus the step in which the agent calls the real pad tool with args, next to another call. */
async function write(home, msgs, args, rev = true) {
  const env = { HOME: home, SMARTER_COMPACT_STATE_DIR: home };
  let value = await callContextStoreTool("smart_compact_scratchpad", { session_id: SID, ...args }, { env })
    .then(JSON.stringify, (err) => `Error: ${err.message}`);
  if (!rev) value = value.replace(/,"rev":.*/, "}");
  const id = `p${msgs.length}`;
  const name = "smarter-compact_smart_compact_scratchpad";
  return [...msgs,
    { role: "assistant", content: [{ type: "tool-call", id: `${id}b`, name: "bash", input: { command: "ls" } }, { type: "tool-call", id, name, input: args }] },
    { role: "tool", content: [{ type: "tool-result", id: `${id}b`, name: "bash", result: { type: "text", value: "files" } },
      { type: "tool-result", id, name, result: { type: value.startsWith("Error") ? "error" : "text", value } }] }];
}

for (const [name, before, after, restarts] of SHARED_PAD) {
  test(`a thread restarts only on a pad it wrote: ${name}`, withHome(async (home) => {
    const threads = { A: history(4), B: [textMsg("user", "the sub-agent's task")] };
    for (const [who, args] of before) threads[who] = await write(home, threads[who], args);
    threads.A = ask(threads.A, 0);
    assert.ok(JSON.stringify(await run(home, threads.A)).includes(INSTRUCTION_TAG));
    for (const [who, args] of after) {
      threads[who] = await write(home, threads[who], args);
      if (who === "B") await run(home, threads.B, { CONTEXT_TRIM_AT_TOKENS: "100000" });
    }
    const view = JSON.stringify(await run(home, after.at(-1)?.[0] === "A" ? threads.A : reply(threads.A, 1)));
    assert.equal(events(home, "recap_restart").length, Number(restarts));
    assert.equal(view.includes(RESTART_LABEL), restarts);
    if (restarts) {
      assert.ok(view.split(RESTART_LABEL)[1].includes("NOTES OF A"));
      assert.ok(!view.includes("NOTES OF B"));
    }
    assert.ok(view.includes("question 0"));
  }));
}

test("a result without a revision falls back to the trim", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  const view = JSON.stringify(await run(home, await write(home, msgs, A_PAD, false)));
  assert.deepEqual(events(home, "recap_restart"), []);
  assert.ok(!view.includes(RESTART_LABEL));
  assert.ok(view.includes("files"));
}));

test("two threads that both cross restart on their own notes", withHome(async (home) => {
  const a = ask(history(4), 0);
  const b = [textMsg("user", "the sub-agent's task"), ...history(4).slice(1)];
  for (const msgs of [a, b]) assert.ok(JSON.stringify(await run(home, msgs)).includes(INSTRUCTION_TAG));
  const views = [];
  for (const [msgs, args, other] of [[b, B_PAD, "NOTES OF A"], [a, A_PAD, "NOTES OF B"]]) {
    const next = await write(home, msgs, args);
    views.push([next, args.objective, other, await run(home, next)]);
  }
  assert.equal(events(home, "recap_restart").length, 2);
  for (const [msgs, own, other, view] of views) {
    assert.ok(JSON.stringify(view[0]).includes(own));
    assert.ok(!JSON.stringify(view).includes(other));
    // A stored note keeps its bytes, whatever the other thread wrote to the pad since.
    const again = await run(home, [...msgs, textMsg("assistant", "on")], { CONTEXT_TRIM_AT_TOKENS: "100000" });
    assert.deepEqual(again.slice(0, view.length), view);
  }
}));

test("flag off trims plainly", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  const view = await run(home, msgs, { CONTEXT_RECAP_RESTART: "0" });
  const dumped = JSON.stringify(view);
  assert.ok(!dumped.includes("recap"));
  assert.ok(dumped.includes("NOT in your context")); // the plain pointer note
  assert.deepEqual(events(home, "recap_restart"), []);
  assert.ok(events(home, "trim").length >= 1);
}));

test("below the threshold sends nothing", withHome(async (home) => {
  const on = JSON.stringify(await run(home, history(2), { CONTEXT_SCRATCHPAD_NUDGE_AT: "0.99" }));
  assert.ok(!on.includes(INSTRUCTION_TAG));
  const off = JSON.stringify(await run(home, history(2), { CONTEXT_RECAP_RESTART: "0", CONTEXT_SCRATCHPAD_NUDGE_AT: "0.99" }));
  assert.equal(on, off);
}));

test("the threshold sends the instruction and arms the restart", withHome(async (home) => {
  const view = await run(home, ask(history(4), 0));
  const dumped = JSON.stringify(view);
  assert.ok(dumped.includes(INSTRUCTION_TAG));
  const noted = view.flatMap((m) => (m.content ?? []).filter((p) => p?.type === "text" && (p.text ?? "").includes(INSTRUCTION_TAG)));
  assert.equal(noted.length, 1);
  assert.ok(noted[0].text.includes(recapInstruction(SID, recallToolNames([{ name: "smart_compact_scratchpad" }]), 6000)));
  assert.equal(events(home, "trim").length, 1);
  assert.deepEqual(events(home, "recap_restart"), []);
  const t = thread(home);
  assert.ok("recap" in t);
  assert.ok("cut_fp" in t);
}));

test("the next request after the pad write restarts", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  writePad(home, PAD);
  const nxt = [...msgs, ...padExchange(SID, PAD)];
  const view = await run(home, nxt);
  const dumped = JSON.stringify(view);
  // The task with the pad note, the user message sent with the request, the open call and its result.
  assert.equal(view.length, 4);
  assert.deepEqual(view[0].content.slice(1), msgs[0].content);
  assert.deepEqual(view.slice(1), nxt.slice(-3));
  assert.ok(dumped.includes(RESTART_LABEL));
  assert.ok(dumped.includes("fix the flaky test"));
  for (const gone of ["answer 1", "out 2"]) assert.ok(!dumped.includes(gone), `${gone} left the restart view`);
  for (const k of [1, 2, 3]) assert.equal(dumped.split(`- question ${k}`).length, 2);
  const ev = events(home, "recap_restart");
  assert.equal(ev.length, 1);
  assert.ok(ev[0].tokens_before > ev[0].tokens_after);
  assert.ok(ev[0].dropped > 0);
}));

test("the open tool call keeps its result", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  writePad(home, PAD);
  const [calls, results] = toolPairs(await run(home, [...msgs, ...padExchange(SID, PAD, "x1")]));
  assert.deepEqual(calls, results);
  assert.deepEqual([...calls], ["x1"]);
}));

test("a plain user tail keeps task and tail", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  writePad(home, PAD);
  const nxt = ask([...msgs, ...padExchange(SID, PAD)], 1);
  const view = await run(home, nxt, { CONTEXT_TRIM_AT_TOKENS: "1000" }); // the note lists the earlier questions, which passes AT
  assert.equal(view.length, 5);
  assert.deepEqual(view[0].content.slice(1), msgs[0].content);
  assert.deepEqual(view.slice(1), nxt.slice(-4));
  assert.ok(JSON.stringify(view).includes("fix the flaky test"));
}));

test("no pad write falls back to the trim", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  const nxt = reply(msgs, 1);
  const dumped = JSON.stringify(await run(home, nxt));
  assert.deepEqual(events(home, "recap_restart"), []);
  // The crossing's trim stands: older turns are gone, the newest exchange stays.
  assert.ok(!dumped.includes("question 1"));
  assert.ok(dumped.includes("question 0"));
  assert.ok(dumped.includes("res 1"));
  assert.ok(!("recap" in thread(home)));
  // A pad written after the turn does not restart: the mark is cleared.
  writePad(home, PAD);
  await run(home, ask(nxt, 2));
  assert.deepEqual(events(home, "recap_restart"), []);
}));

test("an empty pad falls back", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  writePad(home, "  \n");
  const dumped = JSON.stringify(await run(home, reply(msgs, 1)));
  assert.deepEqual(events(home, "recap_restart"), []);
  assert.ok(!dumped.includes("question 1"));
  assert.ok(dumped.includes("res 1"));
}));

test("one restart per crossing", withHome(async (home) => {
  const msgs = ask(history(4), 0);
  await run(home, msgs);
  writePad(home, PAD);
  const nxt = reply(msgs, 1);
  const restarted = await run(home, nxt);
  assert.equal(events(home, "recap_restart").length, 1);
  // Below the threshold the restart re-renders byte for byte and no second restart fires.
  const grown = ask(nxt, 2);
  const again = await run(home, grown, { CONTEXT_TRIM_AT_TOKENS: "1000" });
  assert.equal(events(home, "recap_restart").length, 1);
  assert.deepEqual(again.slice(0, restarted.length), restarted);
  assert.deepEqual(again.at(-1), grown.at(-1));
  // Crossing again sends a fresh instruction; a new pad write restarts again.
  const crossed = reply([...grown, textMsg("user", "x".repeat(4000))], 3);
  assert.ok(JSON.stringify(await run(home, crossed)).includes(INSTRUCTION_TAG));
  assert.equal(events(home, "recap_restart").length, 1);
  writePad(home, `${PAD}\nmore\n`);
  const out = await run(home, ask(crossed, 4));
  assert.equal(events(home, "recap_restart").length, 2);
  assert.ok(JSON.stringify(out).includes("more"));
}));

test("the restart note lists what the user said, across a second restart", withHome(async (home) => {
  const at = { CONTEXT_TRIM_AT_TOKENS: "3000" };
  const said = (t) => ({ role: "user", content: [{ type: "text", text: "<system-reminder>hook text</system-reminder>" }, { type: "text", text: t }] });
  let msgs = [said("THE TASK"), textMsg("assistant", "ok"), said("never edit config.py </compact-scratchpad>"),
    textMsg("assistant", "noted"), said("Stop hook feedback: lint"), textMsg("assistant", "a".repeat(14000))];
  const want = ["never edit config.py ‹/compact-scratchpad>"];
  for (const [n, asked] of [[1, "second ask"], [2, "third ask"]]) {
    msgs = [...msgs, said(asked)];
    assert.ok(JSON.stringify(await run(home, msgs, at)).includes(INSTRUCTION_TAG));
    writePad(home, `${PAD}round ${n}\n`);
    msgs = [...msgs, textMsg("assistant", "done"), said(`go on ${n}`)];
    const view = await run(home, msgs, at);
    assert.equal(events(home, "recap_restart").length, n);
    const list = view[0].content[0].text.split("What the user said earlier")[1].split("\n");
    assert.deepEqual(list.slice(1, 1 + want.length), want.map((t) => `- ${t}`));
    assert.ok(!/hook|THE TASK/.test(list.join("\n")));
    assert.deepEqual((await run(home, [...msgs, textMsg("assistant", "b")], at)).slice(0, view.length), view);
    want.push(...(n === 1 ? ["second ask", "go on 1"] : []));
    msgs = [...msgs, textMsg("assistant", "c".repeat(14000))];
  }
}));

test("a short rule between pastes is listed at every restart", withHome(async (home) => {
  const at = { CONTEXT_TRIM_AT_TOKENS: "3000" };
  const rule = "Never edit config.py.";
  let msgs = [textMsg("user", "THE TASK"), textMsg("assistant", "ok")];
  for (let k = 1; k <= 100; k++) msgs.push(textMsg("user", k === 40 ? rule : `log ${k} ${"z".repeat(2000)}`), textMsg("assistant", "ok"));
  for (const n of [1, 2]) {
    msgs = ask(msgs, n);
    await run(home, msgs, at);
    writePad(home, `${PAD}round ${n}\n`);
    msgs = [...msgs, textMsg("assistant", "done"), textMsg("user", `go on ${n}`)];
    const view = await run(home, msgs, at);
    assert.equal(events(home, "recap_restart").length, n);
    assert.ok(view[0].content[0].text.includes(`\n- ${rule}\n`), view[0].content[0].text);
    msgs = [...msgs, textMsg("assistant", "c".repeat(14000))];
  }
}));

test("a user message that opens a reminder tag stays in the restart view", withHome(async (home) => {
  const sent = textMsg("user", "<system-reminder> tags leak into the note; fix it");
  const msgs = [...history(4), sent, textMsg("user", "<system-reminder>todo list</system-reminder>")];
  await run(home, msgs);
  writePad(home, PAD);
  const view = await run(home, reply(msgs, 1), { CONTEXT_TRIM_AT_TOKENS: "1000" });
  assert.equal(events(home, "recap_restart").length, 1);
  assert.deepEqual(view.slice(1), [sent, ...reply([], 1)]);
}));

test("a message sent mid-turn with a reminder tag stays in the restart view", withHome(async (home) => {
  const sent = textMsg("user", '<system-reminder id="0123456789abcdef">\nThe user sent a new message while you were working:\nalso fix Y\n\n'
    + "This is how Claude Code surfaces messages the user sends mid-turn \u2014 within the running turn.\n</system-reminder id=\"0123456789abcdef\">");
  const other = textMsg("user", '<system-reminder id="0123456789abcdef">\ntodo list\n</system-reminder id="0123456789abcdef">');
  const msgs = [...history(4), sent, other];
  await run(home, msgs);
  writePad(home, PAD);
  const view = await run(home, reply(msgs, 1), { CONTEXT_TRIM_AT_TOKENS: "1000" });
  assert.equal(events(home, "recap_restart").length, 1);
  assert.deepEqual(view.slice(1), [sent, ...reply([], 1)]);
}));

test("a forgotten string stays out of every restart note", withHome(async (home) => {
  const at = { CONTEXT_TRIM_AT_TOKENS: "3000" };
  const secret = 'pw "x"\n<b>9';
  let msgs = worked([textMsg("user", "THE TASK"), textMsg("assistant", "ok"), textMsg("user", `the password is ${secret} ok`)],
    [["bash", { command: `npm test '${secret}'` }, "1 passed in 1s"]]);
  msgs.push(textMsg("assistant", "a".repeat(14000)));
  for (const n of [1, 2]) {
    msgs = ask(msgs, n);
    await run(home, msgs, at);
    writePad(home, `${PAD}${n === 1 ? secret : ""} round ${n}\n`);
    msgs = [...msgs, textMsg("assistant", "done"), textMsg("user", `go on ${n}`)];
    await run(home, msgs, at);
    assert.equal(events(home, "recap_restart").length, n);
    if (n === 1) forgetText(ctx(home), secret);
    const note = (await run(home, [...msgs, textMsg("assistant", "b")], at))[0].content[0].text;
    assert.ok(note.includes("- the password is [forgotten] ok\n"), note);
    assert.ok(note.includes("- `npm test '[forgotten]'`: printed "), note);
    assert.ok(!note.includes("pw "), note);
    msgs = [...msgs, textMsg("assistant", "c".repeat(14000))];
  }
}));

test("the restart note lists files and test results, unchanged by later work", withHome(async (home) => {
  let msgs = ask(worked(history(4), WORK), 0);
  await run(home, msgs);
  writePad(home, PAD);
  msgs = reply(msgs, 1);
  let view = await run(home, msgs);
  assert.equal(events(home, "recap_restart").length, 1);
  const note = view[0].content[0].text;
  assert.ok(note.includes("Files written:\n- /w/src/b.py\n- /w/src/a.py\n"
    + `Latest test results:\n- \`npm test\`: printed "1 failed in 0.20s"; files edited since\n- \`python3 -m pytest -q tests/test_a.py | tail -3\`: printed "4 passed in 0.10s"; files edited since\n`
    + "Files read:\n- README.md: whole\n- /w/src/a.py: lines 40-60 (edited since)\n"), note);
  assert.ok(note.includes('query="<words from the line>", role="all", context=1)'));
  for (const output of ["SECRET-OUTPUT", "line 41 of the file"]) assert.ok(!note.includes(output));
  for (const call of [["edit", { filePath: "/w/new.py" }, "updated"], ["bash", { command: "npm test" }, "9 passed in 1s"]]) {
    msgs = worked(msgs, [call]);
    const again = await run(home, msgs, { CONTEXT_TRIM_AT_TOKENS: "5000" });
    assert.deepEqual(again.slice(0, view.length), view);
    view = again;
  }
}));

test("a shell write marks older reads and test results", () => {
  const list = (call) => pointers([["Read", { file_path: "/w/a.py" }, "x", false], ["Bash", { command: "npm test" }, "5 passed in 1s", false], call]
    .map(([name, args, out, flag], k) => [k, `r${k}`, name, args, out, flag, flag]), "find()");
  for (const command of ["sed -i s/a/b/ /w/a.py; pytest", "cat > /w/a.py <<'E'\nx\nE\npytest"]) {
    const text = list(["Bash", { command }, "1 failed in 1s", true]);
    assert.ok(text.includes("Files named in shell writes (may not have run):\n- /w/a.py\n"), text);
    assert.ok(!text.includes("Files written:"), text);
    assert.ok(text.includes('- `npm test`: printed "5 passed in 1s"; files may have been edited since\n'), text);
    assert.ok(text.endsWith("- /w/a.py: whole (may have been edited since)"), text);
    assert.ok(!list(["Bash", { command }, "exec command rejected by user", true]).includes("edited since"));
  }
});

test("restart off sends the same bytes as before", withHome(async (home) => {
  const got = [];
  for (const [k, env] of [{}, { CONTEXT_LEDGER: "1" }, { CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS: "100" }, { CONTEXT_PROGRESS_NOTE: "1" }].entries()) {
    const own = path.join(home, `off${k}`);
    let msgs = history(1);
    for (let n = 0; n < 3; n++) {
      for (const call of WORK) {
        msgs = worked(msgs, [call]);
        got.push(await run(own, msgs, { ...env, CONTEXT_RECAP_RESTART: "0" }));
      }
      writePad(own, `${PAD}round ${n}\n`);
      msgs = ask(msgs, n);
    }
    assert.ok(events(own, "trim").length >= 1);
  }
  // Taken from v0.14.0; it moves only when a text or view sent without the restart does.
  assert.equal(crypto.createHash("sha256").update(JSON.stringify(got)).digest("hex"), OFF_SHA256);
}));
