import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  recallToolNames, recapInstruction, recapRestartText, SCRATCHPAD_LABEL, SCRATCHPAD_MAX_CHARS, scratchpadBlock, scratchpadNudge,
} from "../plugin/lib/context-trim.mjs";
import { callContextStoreTool, contextStoreTools } from "../plugin/lib/mcp/context-store.mjs";
import { rmHome } from "./rm-home.mjs";

// The six-section scratchpad on the MCP tool: update, create, migration; free-text cases stay in tests/scratchpad.test.mjs.

const SID = "sess-1";
const REMINDER = "The pad lists unproven items: go back to each one before you say the task is done.";
const padEnv = (home) => ({ HOME: home, SMARTER_COMPACT_STATE_DIR: home, CONTEXT_SCRATCHPAD: "1" });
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
  assert.match(tool.description, /seven sections/);
});

test("an update that omits unproven keeps it, and an empty string clears it", withHome(async (home) => {
  await call(home, { command: "update", verification: "suite green", unproven: "the import check: I guessed its input" });
  await call(home, { command: "update", verification: "all green", remaining_plan: "report" });
  assert.equal(readPad(home), "## Verification\nall green\n\n## Unproven\nthe import check: I guessed its input\n\n## Remaining plan\nreport");
  assert.ok(scratchpadBlock(readPad(home)).endsWith(`</compact-scratchpad>\n${REMINDER}`));
  await call(home, { command: "update", unproven: "" });
  assert.equal(readPad(home), "## Verification\nall green\n\n## Remaining plan\nreport");
  assert.ok(!scratchpadBlock(readPad(home)).includes(REMINDER));
}));

test("a pad stored without unproven takes the field and loses nothing", withHome(async (home) => {
  const old = "## Objective\ngoal\n\n## Verification\ngreen\n\n## Dead ends\nyaml";
  writePad(home, old);
  await call(home, { command: "update", objective: "goal" });
  assert.equal(readPad(home), old);
  await call(home, { command: "update", unproven: "the cause: not found" });
  assert.equal(readPad(home), "## Objective\ngoal\n\n## Verification\ngreen\n\n## Unproven\nthe cause: not found\n\n## Dead ends\nyaml");
}));

test("the notes remind of unproven items only when the pad shows some", () => {
  for (const pad of ["goal: X", "unproven: free text", "## Objective\no", "## Unproven\n \n\n## Remaining plan\nstep",
    `${"x".repeat(SCRATCHPAD_MAX_CHARS)}\n## Unproven\ncut off`,
    "## Unproven\nnone\n\n## Remaining plan\nstep", "## Unproven\n None. \n", "## Unproven\n\x1c\x85\ufeff\xa0"]) {
    const shown = `<compact-scratchpad>\n${pad.slice(0, SCRATCHPAD_MAX_CHARS)}\n</compact-scratchpad>`;
    assert.equal(scratchpadBlock(pad), `${SCRATCHPAD_LABEL}\n${shown}`);
    assert.ok(recapRestartText(SID, pad).endsWith(shown));
  }
  const pad = "## Unproven\na guess";
  assert.equal(scratchpadBlock(pad), `${SCRATCHPAD_LABEL}\n<compact-scratchpad>\n${pad}\n</compact-scratchpad>\n${REMINDER}`);
  assert.ok(recapRestartText(SID, pad).endsWith(`</compact-scratchpad>\n${REMINDER}`));
});

test("none with more text is an unproven item", () => {
  for (const body of ["none of the checks ran", "none\nthe cause", "\ufeffa guess"]) {
    assert.ok(scratchpadBlock(`## Unproven\n${body}`).endsWith(REMINDER), body);
  }
});

test("a pad full in every section is accepted and shown whole", withHome(async (home) => {
  const tool = contextStoreTools({}).find((t) => t.name === "smart_compact_scratchpad");
  const keys = ["objective", "facts", "changes", "verification", "unproven", "dead_ends", "remaining_plan"];
  const full = Object.fromEntries(keys.map((key) =>
    [key, "x".repeat(Number(/at most (\d+) characters$/.exec(tool.inputSchema.properties[key].description)[1]))]));
  await call(home, { command: "update", ...full });
  const pad = readPad(home);
  assert.equal(pad.length, SCRATCHPAD_MAX_CHARS);
  assert.ok(scratchpadBlock(pad).includes(`\n${pad}\n</compact-scratchpad>`));
}));

test("the schema, the nudge and the recap instruction ask for unproven in the same words", () => {
  const tool = contextStoreTools({}).find((t) => t.name === "smart_compact_scratchpad");
  const names = recallToolNames([{ name: "smart_compact_scratchpad" }]);
  const gloss = tool.inputSchema.properties.unproven.description.replace(/; at most \d+ characters$/, "");
  assert.match(gloss, /^unproven: what is not proven yet and why/);
  for (const text of [scratchpadNudge(SID, names), recapInstruction(SID, names)]) {
    assert.ok(text.includes("unproven=..."));
    assert.ok(text.includes(`- ${gloss}\n`));
  }
});
