import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  recapRestartText, SCRATCHPAD_LABEL, SCRATCHPAD_MAX_CHARS, scratchpadBlock,
} from "../plugin/lib/context-trim.mjs";
import { callContextStoreTool, contextStoreTools } from "../plugin/lib/mcp/context-store.mjs";
import { rmHome } from "./rm-home.mjs";

// The six-section scratchpad on the MCP tool: update, create, migration; free-text cases stay in tests/scratchpad.test.mjs.

const SID = "sess-1";
const padEnv = (home) => ({ HOME: home, SMARTER_COMPACT_STATE_DIR: home, CONTEXT_SCRATCHPAD: "1", CONTEXT_RECAP_RESTART: "0" });
const call = (home, args) => callContextStoreTool("smart_compact_scratchpad", { session_id: SID, ...args }, { env: padEnv(home) });
const padFile = (home) => path.join(home, "context", "scratchpad", `${SID}.md`);
const readPad = (home) => fs.readFileSync(padFile(home), "utf8");

function withHome(fn) {
  return async () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-sect-"));
    try { await fn(home); } finally { rmHome(home); }
  };
}

function writePad(home, text) {
  fs.mkdirSync(path.dirname(padFile(home)), { recursive: true });
  fs.writeFileSync(padFile(home), text);
}

test("update writes sections under headings, in order, empty ones omitted", withHome(async (home) => {
  await call(home, { command: "update", objective: "ship the pad", facts: "store root is ~/context" });
  assert.equal(readPad(home), "## Objective\nship the pad\n\n## Facts and decisions\nstore root is ~/context");
  await call(home, { command: "update", changes: "core.py: the nudge", verification: "npm test green",
    dead_ends: "yaml config: wrong key", remaining_plan: "docs" });
  assert.equal(readPad(home), [
    "## Objective", "ship the pad", "",
    "## Facts and decisions", "store root is ~/context", "",
    "## Changes", "core.py: the nudge", "",
    "## Verification", "npm test green", "",
    "## Dead ends", "yaml config: wrong key", "",
    "## Remaining plan", "docs",
  ].join("\n"));
}));

test("an omitted section keeps its value and an empty string clears it", withHome(async (home) => {
  await call(home, { command: "update", objective: "goal", facts: "keep me" });
  await call(home, { command: "update", objective: "new goal" });
  assert.equal(readPad(home), "## Objective\nnew goal\n\n## Facts and decisions\nkeep me");
  await call(home, { command: "update", facts: "   " });
  assert.equal(readPad(home), "## Objective\nnew goal");
}));

test("update needs at least one section and only takes strings", withHome(async (home) => {
  await assert.rejects(() => call(home, { command: "update" }), /update needs at least one of objective/);
  await assert.rejects(() => call(home, { command: "update", facts: 5 }), /update needs facts \(a string\)/);
  assert.ok(!fs.existsSync(padFile(home)));
}));

test("a free-text pad reads as the facts section and nothing is lost", withHome(async (home) => {
  writePad(home, "goal: X\nfact: the cap is 2500");
  await call(home, { command: "update", objective: "migrate me" });
  assert.equal(readPad(home), "## Objective\nmigrate me\n\n## Facts and decisions\ngoal: X\nfact: the cap is 2500");
}));

test("an unknown heading and its lines join the facts section", withHome(async (home) => {
  writePad(home, "## Notes\nloose end");
  await call(home, { command: "update", objective: "o" });
  assert.equal(readPad(home), "## Objective\no\n\n## Facts and decisions\n## Notes\nloose end");
}));

test("a section over its cap fails and leaves the pad unchanged", withHome(async (home) => {
  await call(home, { command: "update", objective: "o" });
  await assert.rejects(() => call(home, { command: "update", facts: "f".repeat(601) }),
    /facts would be 601 characters, over its 600 cap/);
  assert.equal(readPad(home), "## Objective\no");
}));

test("the total cap still guards a legacy free-text pad", withHome(async (home) => {
  writePad(home, "x".repeat(SCRATCHPAD_MAX_CHARS));
  // The rewrite adds "## Objective\no\n\n## Facts and decisions\n" (39 characters) ahead of the legacy text.
  await assert.rejects(() => call(home, { command: "update", objective: "o" }),
    new RegExp(`would be ${SCRATCHPAD_MAX_CHARS + 39} characters, over the ${SCRATCHPAD_MAX_CHARS} cap`));
  assert.equal(readPad(home), "x".repeat(SCRATCHPAD_MAX_CHARS));
}));

test("create with section fields replaces the whole pad", withHome(async (home) => {
  await call(home, { command: "update", facts: "old" });
  await call(home, { command: "create", objective: "fresh", remaining_plan: "step 1" });
  assert.equal(readPad(home), "## Objective\nfresh\n\n## Remaining plan\nstep 1");
  await assert.rejects(() => call(home, { command: "create", file_text: "t", objective: "x" }), /not both/);
  await assert.rejects(() => call(home, { command: "create" }), /create needs file_text/);
}));

test("str_replace and insert still edit a sectioned pad", withHome(async (home) => {
  await call(home, { command: "update", objective: "old goal", remaining_plan: "step 1" });
  await call(home, { command: "str_replace", old_str: "old goal", new_str: "new goal" });
  await call(home, { command: "insert", insert_line: 5, insert_text: "step 2" });
  assert.equal(readPad(home), "## Objective\nnew goal\n\n## Remaining plan\nstep 1\nstep 2");
}));

test("the schema offers update and the six section fields", () => {
  const tool = contextStoreTools({}).find((t) => t.name === "smart_compact_scratchpad");
  assert.ok(tool.inputSchema.properties.command.enum.includes("update"));
  for (const key of ["objective", "facts", "changes", "verification", "dead_ends", "remaining_plan"]) {
    assert.equal(tool.inputSchema.properties[key].type, "string", key);
  }
  assert.match(tool.description, /six sections/);
});

test("a pad with an unproven heading loses no text", withHome(async (home) => {
  const old = "## Facts and decisions\nf\n\n## Verification\ngreen\n\n## Unproven\nthe cause: not found\n\nthe import check\n\n## Dead ends\nyaml";
  const shown = `<compact-scratchpad>\n${old}\n</compact-scratchpad>`;
  assert.equal(scratchpadBlock(old), `${SCRATCHPAD_LABEL}\n${shown}`);
  assert.ok(recapRestartText(SID, old).endsWith(shown));
  writePad(home, old);
  const facts = "## Facts and decisions\nf\n\n## Unproven\nthe cause: not found\n\nthe import check\n\n";
  await call(home, { command: "update", verification: "all green" });
  assert.equal(readPad(home), `${facts}## Verification\nall green\n\n## Dead ends\nyaml`);
  await call(home, { command: "update", dead_ends: "" });
  assert.equal(readPad(home), `${facts}## Verification\nall green`);
}));

test("a pad full in every section is accepted and shown whole", withHome(async (home) => {
  const tool = contextStoreTools(padEnv(home)).find((t) => t.name === "smart_compact_scratchpad");
  const keys = ["objective", "facts", "changes", "verification", "dead_ends", "remaining_plan"];
  const full = Object.fromEntries(keys.map((key) =>
    [key, "x".repeat(Number(/at most (\d+) characters$/.exec(tool.inputSchema.properties[key].description)[1]))]));
  await call(home, { command: "update", ...full });
  const pad = readPad(home);
  assert.ok(pad.length <= SCRATCHPAD_MAX_CHARS);
  assert.ok(scratchpadBlock(pad).includes(`\n${pad}\n</compact-scratchpad>`));
}));

const SECTIONS = ["objective", "facts", "changes", "verification", "dead_ends", "remaining_plan"];
const HEADINGS = ["Objective", "Facts and decisions", "Changes", "Verification", "Dead ends", "Remaining plan"];
const padOf = (sections) => SECTIONS.map((key, i) => sections[key] && `## ${HEADINGS[i]}\n${sections[key]}`).filter(Boolean).join("\n\n");

test("a field that runs on into other sections is separated, on create and update", withHome(async (home) => {
  const shapes = [
    [{ facts: "f</facts>\n<changes>c</changes>\n<verification>v</verification>\n<dead_ends>d</dead_ends>\n<remaining_plan>r</remaining_plan>\n" },
      { facts: "f", changes: "c", verification: "v", dead_ends: "d", remaining_plan: "r" }],
    [{ changes: 'c</changes>\n<parameter name="verification">v</verification>\n<parameter name="dead_ends">d</dead_ends>\n<parameter name="remaining_plan">r</remaining_plan>\n' },
      { changes: "c", verification: "v", dead_ends: "d", remaining_plan: "r" }],
    [{ facts: 'f</parameter>\n<parameter name="changes">c</parameter>\n<parameter name="remaining_plan">r</parameter>\n' },
      { facts: "f", changes: "c", remaining_plan: "r" }],
    [{ dead_ends: 'd</dead_ends>\n<parameter name="remaining_plan">the last one never closes' },
      { dead_ends: "d", remaining_plan: "the last one never closes" }],
  ];
  for (const [fields, want] of shapes) {
    for (const command of ["create", "update"]) {
      await call(home, { command: "create", file_text: padOf({ objective: "old goal", remaining_plan: "old plan" }) });
      const result = await call(home, { command, ...fields });
      assert.equal(readPad(home), padOf(command === "create" ? want : { objective: "old goal", remaining_plan: "old plan", ...want }));
      const moved = SECTIONS.filter((key) => key in want && !(key in fields)).join(", ");
      assert.equal(result.note, `One field held several sections; saved ${moved} separately. Pass each section as its own field.`);
    }
  }
}));

test("the section caps apply after sections are separated", withHome(async (home) => {
  await call(home, { command: "create", facts: `${"f".repeat(600)}</facts>\n<changes>${"c".repeat(400)}</changes>` });
  assert.equal(readPad(home), padOf({ facts: "f".repeat(600), changes: "c".repeat(400) }));
  await assert.rejects(() => call(home, { command: "create", facts: `f</facts>\n<changes>${"c".repeat(401)}</changes>` }),
    /changes would be 401 characters, over its 400 cap; unchanged/);
}));

test("run-on text that already holds the section's own field is stored once", withHome(async (home) => {
  await call(home, { command: "create", facts: "f</facts>\n<changes>a.mjs\nb.mjs</changes>", changes: "a.mjs" });
  assert.equal(readPad(home), padOf({ facts: "f", changes: "a.mjs\nb.mjs" }));
}));

test("a field of closing tags and blank lines is scanned in linear time", withHome(async (home) => {
  const facts = `</facts>${"\n".repeat(49_000)}x`;
  const started = performance.now();
  await assert.rejects(call(home, { command: "create", facts }), /over its 600 cap/);
  assert.ok(performance.now() - started < 500);
}));

test("a closing tag that ends its own field is dropped without a note", withHome(async (home) => {
  const result = await call(home, { command: "create", remaining_plan: "next</remaining_plan>\n" });
  assert.equal(readPad(home), padOf({ remaining_plan: "next" }));
  assert.equal("note" in result, false);
}));

test("other tags stay in the field untouched", withHome(async (home) => {
  for (const facts of [
    "parse <name> and <file>a.xml</file>, then <changes>x</changes>",
    "the reply ends with </facts>",
    "Haiku runs fields on, e.g. </facts> <changes> inline",
    "a </facts> in a sentence, then <changes>",
    "wrong section closes</changes>\n<verification>v",
    "the same section opens</facts>\n<facts>again",
    "an unknown section opens</facts>\n<notes>n</notes>",
    'a broken tag opens</facts>\n<changes">c',
    "closed by the wrapper</facts>\n</invoke>",
    "if a < b && c > d: List<int>",
  ]) {
    const result = await call(home, { command: "create", objective: "o", facts });
    assert.equal(readPad(home), padOf({ objective: "o", facts }));
    assert.deepEqual(Object.keys(result), ["session_id", "command", "chars", "max_chars", "rev"]);
  }
  const text = "f</facts>\n<changes>c</changes>";
  await call(home, { command: "create", file_text: text });
  assert.equal(readPad(home), text);
}));

test("a section also given as its own field keeps that text first and loses neither", withHome(async (home) => {
  for (const command of ["create", "update"]) {
    for (const [changes, want] of [["mine", "mine\nrun on"], ["run on", "run on"], ["", "run on"], ["first\nrun on", "first\nrun on"], ["rerun on T12", "rerun on T12\nrun on"], ["run", "run\nrun on"]]) {
      const result = await call(home, { command, facts: "f</facts>\n<changes>run on</changes>", changes });
      assert.equal(readPad(home), padOf({ facts: "f", changes: want }));
      assert.match(result.note, /saved changes separately/);
    }
  }
}));
