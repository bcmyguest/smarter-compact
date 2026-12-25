import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { OUTCOME_MAX_CHARS, runOutcome } from "../plugin/lib/context-ledger.mjs";
import { blobId, maskPlaceholder, requestChars, trimContext, trimSettings } from "../plugin/lib/context-trim.mjs";
import { rmHome } from "./rm-home.mjs";

// CONTEXT_TEST_OUTCOMES: same contracts as proxy/tests/test_test_outcomes.py.
const SID = "sess-1";
const OK = ["ls", "ok ".repeat(1000)];
const fail = (n = 1, size = 2500, command = "pytest -q") => [command,
  `Exit code 1\n${"E   assert ".repeat(Math.floor(size / 11))}\nFAILED tests/a.py::t${n} - boom\n${n} failed, 3 passed in 0.10s`];
const passing = (command = "pytest -q") => [command, `${".".repeat(600)}\n4 passed in 0.10s`];

function withHome(fn) {
  return async () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-outcomes-"));
    try { await fn(home); } finally { rmHome(home); }
  };
}

const steps = (calls) => [{ role: "user", content: [{ type: "text", text: "the task" }] }, ...calls.flatMap(([command, value], k) => [
  { role: "assistant", content: [{ type: "tool-call", id: `p${k}`, name: "bash", input: { command } }] },
  { role: "tool", content: [{ type: "tool-result", id: `p${k}`, name: "bash", result: { type: "text", value } }] }])];
const resultsOf = (view) => Object.fromEntries(view.flatMap((m) => m.content)
  .filter((p) => p?.type === "tool-result").map((p) => [p.id, p.result.value]));
const threadOf = (home) => Object.values(JSON.parse(fs.readFileSync(
  path.join(home, "context", "sessions", `${SID}.trim.json`), "utf8")).threads)[0];

/** The view of a request trimmed at 0.8 of its own size, which clearing settles, unless env sets the threshold. */
async function run(home, calls, env = {}) {
  const messages = steps(calls);
  const size = JSON.stringify(messages).length;
  const settings = trimSettings({ CONTEXT_COMPRESS_OVER_TOKENS: "0", CONTEXT_LOG_REDUCE_OVER_CHARS: "0", CONTEXT_STANDING_INSTRUCTION: "0",
    CONTEXT_PROGRESS_NOTE: "0", CONTEXT_MASK_OBSERVATIONS: "0", CONTEXT_SCRATCHPAD: "0", CONTEXT_CLEAR_FILL: "0", CONTEXT_CLEAR_KEEP_RESULTS: "1",
    CONTEXT_STRIP_OLD_REASONING: "0", CONTEXT_DEDUP_RESULTS: "0", CONTEXT_CHARS_PER_TOKEN: "1", CONTEXT_TRIM_MIN_GAIN_TOKENS: "0",
    CONTEXT_TRIM_AT_TOKENS: String(Math.floor(size * 0.8)), CONTEXT_TRIM_TO_TOKENS: String(size), SMARTER_COMPACT_STATE_DIR: home, ...env }, home);
  return trimContext({ sessionID: SID, messages }, settings);
}

test("the placeholder of a cleared test run matches the proxy's byte for byte", () => {
  for (const { name, text, placeholder } of JSON.parse(fs.readFileSync(new URL("./fixtures/test-outcomes.json", import.meta.url), "utf8"))) {
    assert.equal(maskPlaceholder(text, true), placeholder, name);
  }
});

test("a pass is never inferred, and the outcome stays under its cap", () => {
  assert.deepEqual(runOutcome(passing()[1]), ["4 passed in 0.10s", false, true]);
  assert.deepEqual(runOutcome("Ran 12 tests in 0.1s\n\nFAILED (failures=2)"), ["Ran 12 tests in 0.1s; FAILED (failures=2)", true, false]);
  assert.equal(runOutcome("all checks passed\nOK\n"), null);
  for (const text of ["no tests ran in 0.01s", "Ran 0 tests in 0.000s\n\nNO TESTS RAN", "ok  \tx\t0.1s [no tests to run]", "3 skipped in 0.01s"]) {
    assert.deepEqual(runOutcome(text).slice(1), [false, false], text);
  }
  assert.deepEqual(runOutcome("Exit code 1\n4 passed in 0.10s").slice(1), [true, false]);
  const many = Array.from({ length: 50 }, (_, k) => `FAILED tests/a.py::t${k}_${"x".repeat(90)}\n`).join("");
  const [outcome] = runOutcome(`${many}50 failed in 1.00s`);
  assert.ok(outcome.length <= OUTCOME_MAX_CHARS && outcome.startsWith("50 failed in 1.00s; FAILED") && outcome.endsWith(" more"));
});

test("a vitest run with an Errors line failed", () => {
  assert.deepEqual(runOutcome(" Test Files  2 passed (2)\n      Tests  9 passed (9)\n     Errors  1 error\n"),
    ["Test Files 2 passed (2); Tests 9 passed (9); Errors 1 error", true, false]);
});

test("one-megabyte lines finish", () => {
  // A quadratic pass over any of these takes minutes; the limit only has to tell the two apart.
  const n = 1_000_000;
  const start = performance.now();
  for (const run of [" ", "\r", "=", "1", "0"]) {
    assert.equal(runOutcome(`a${run.repeat(n)}x`), null);
    if (run !== "\r") assert.deepEqual(runOutcome(`Tests: 1 ${run.repeat(n)}x total`).slice(1), [false, false]);
  }
  const many = Array.from({ length: Math.floor(n / 14) }, (_, k) => `ok p${k} 0.1s\n`).join("");
  assert.ok(runOutcome(`${many}FAIL\tz\t0.1s`)[0].startsWith("FAIL z 0.1s; ok p0 0.1s; "));
  assert.ok(performance.now() - start < 60_000);
});

test("a cleared test run keeps its outcome and its blob; 0 restores the old placeholder", withHome(async (home) => {
  assert.equal(trimSettings({}, os.tmpdir()).testOutcomes, true);
  const calls = [passing(), OK, OK];
  assert.equal(resultsOf(await run(home, calls)).p0, `${maskPlaceholder(calls[0][1])}\nTest outcome: 4 passed in 0.10s`);
  assert.equal(fs.readFileSync(path.join(home, "context", "blobs", `${blobId(calls[0][1])}.txt`), "utf8"), calls[0][1]);
  await withHome(async (off) => {
    const failed = [fail(), OK, OK];
    assert.equal(resultsOf(await run(off, failed, { CONTEXT_TEST_OUTCOMES: "0" })).p0, maskPlaceholder(failed[0][1]));
  })();
}));

test("the newest failed run stays whole and earlier messages do not change on the next request", withHome(async (home) => {
  const calls = [fail(1), fail(2), OK, OK];
  const view = await run(home, calls);
  const r = resultsOf(view);
  assert.equal(r.p1, calls[1][1]);
  assert.equal(r.p0, maskPlaceholder(calls[0][1], true));
  assert.equal(threadOf(home).keep_test, "p1");
  const again = await run(home, [...calls, passing()], { CONTEXT_TRIM_AT_TOKENS: "10000000" });
  assert.equal(JSON.stringify(again.slice(0, view.length)), JSON.stringify(view));
}));

for (const [command, whole] of [["pytest -q tests/b.py", true], ["pytest  -q", false]]) {
  test(`a failed run is ${whole ? "kept" : "cleared"} once \`${command}\` passes`, withHome(async (home) => {
    const calls = [fail(), OK, OK];
    await run(home, calls);
    assert.equal(threadOf(home).keep_test, "p0");
    const r = resultsOf(await run(home, [...calls, passing(command), OK, OK], { CONTEXT_TRIM_AT_TOKENS: "7000" }));
    assert.equal(r.p3, maskPlaceholder(passing()[1], true)); // the second trim ran
    assert.equal(r.p0, whole ? calls[0][1] : maskPlaceholder(calls[0][1], true));
    assert.equal(threadOf(home).keep_test, whole ? "p0" : undefined);
  }));
}

test("only a shell test command's failure is kept", withHome(async () => {
  for (const [command, whole] of [["cat old.log", false], ["grep -n pytest old.log", false], ["cd a && pytest -q", true]]) {
    await withHome(async (home) => {
      const calls = [fail(1, 600, command), OK, OK];
      assert.equal(resultsOf(await run(home, calls)).p0 === calls[0][1], whole, command);
      assert.equal(threadOf(home).keep_test, whole ? "p0" : undefined);
    })();
  }
  await withHome(async (home) => { // a log shown after the run does not hide the run that can still pass
    const calls = [fail(), fail(2, 2500, "cat old.log"), OK, OK];
    assert.equal(resultsOf(await run(home, calls)).p0, calls[0][1]);
    assert.equal(threadOf(home).keep_test, "p0");
  })();
}));

test("short superseded failures keep only their outcome", withHome(async (home) => {
  const calls = [fail(1, 600), fail(2, 600), fail(3, 600), OK, OK];
  const whole = (r) => [0, 1, 2].map((k) => r[`p${k}`] === calls[k][1]);
  assert.deepEqual(whole(resultsOf(await run(home, calls))), [false, false, true]);
  await withHome(async (off) => {
    assert.deepEqual(whole(resultsOf(await run(off, calls, { CONTEXT_TEST_OUTCOMES: "0" }))), [true, true, true]);
  })();
}));

for (const fill of ["0", "1"]) {
  for (const [size, whole] of [[2500, true], [30000, false]]) {
    test(`the trim reaches its target (fill ${fill}, failed run of ${size} characters)`, withHome(async (home) => {
      const calls = [fail(1, size), ...Array(12).fill(OK)];
      const view = await run(home, calls, { CONTEXT_TRIM_TO_TOKENS: "15000", CONTEXT_CLEAR_FILL: fill });
      assert.equal(resultsOf(view).p0 === calls[0][1], whole);
      assert.equal("keep_test" in threadOf(home), whole);
      assert.ok(requestChars(view) - threadOf(home).note.length < 15000);
    }));
  }
}
