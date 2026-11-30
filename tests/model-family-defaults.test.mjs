/** Built-in model family defaults: the Python and JS tables match, and open-weight families trim late. */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { applyTrimConfigToEnv, setTrimAssignment } from "../plugin/lib/context-config.mjs";
import {
  DEFAULT_TRIM_AT_TOKENS,
  DEFAULT_TRIM_TO_TOKENS,
  MODEL_TRIM_AT_TOKENS,
  MODEL_TRIM_TO_TOKENS,
  trimAtFor,
  trimSettings,
  trimToFor,
} from "../plugin/lib/context-trim.mjs";

const repoRoot = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const pySource = fs.readFileSync(path.join(repoRoot, "proxy/smarter_compact/settings.py"), "utf8");

/** Rows of a `NAME = (("family", 123), ...)` tuple in settings.py, in table order. */
function pyFamilyTable(name) {
  const block = pySource.match(new RegExp(`^${name} = \\(([\\s\\S]*?)^\\)`, "m"));
  assert.ok(block, `${name} missing from settings.py`);
  return [...block[1].matchAll(/\("([a-z0-9_-]+)",\s*(\d+)\)/g)].map((m) => [m[1], Number(m[2])]);
}

/** Value of a `NAME = 123` constant in settings.py. */
function pyConstant(name) {
  const m = pySource.match(new RegExp(`^${name} = (\\d+)$`, "m"));
  assert.ok(m, `${name} missing from settings.py`);
  return Number(m[1]);
}

function defaults() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-families-"));
  return trimSettings({ HOME: home }, home);
}

test("the Python and JS built-in tables are identical", () => {
  assert.deepEqual(MODEL_TRIM_AT_TOKENS, pyFamilyTable("MODEL_TRIM_AT_TOKENS"));
  assert.deepEqual(MODEL_TRIM_TO_TOKENS, pyFamilyTable("MODEL_TRIM_TO_TOKENS"));
  assert.equal(DEFAULT_TRIM_AT_TOKENS, pyConstant("DEFAULT_TRIM_AT_TOKENS"));
  assert.equal(DEFAULT_TRIM_TO_TOKENS, pyConstant("DEFAULT_TRIM_TO_TOKENS"));
});

test("open-weight families trim late and keep a larger budget", () => {
  const settings = defaults();
  assert.equal(trimAtFor(settings, "qwen3-coder-next"), 220000);
  assert.equal(trimAtFor(settings, "Qwen/Qwen3-Coder:480B"), 220000);
  assert.equal(trimAtFor(settings, "qwen3-32b"), 220000);
  assert.equal(trimAtFor(settings, "glm-4.6"), 170000);
  assert.equal(trimAtFor(settings, "kimi-k2-instruct-0905"), 220000);
  assert.equal(trimAtFor(settings, "deepseek/deepseek-chat-v3-2"), 125000);
  assert.equal(trimAtFor(settings, "gpt-oss:120b"), 125000);
  assert.equal(trimAtFor(settings, "llama3.3:70b"), 125000);
  assert.equal(trimAtFor(settings, "mistral-small-3.2"), 125000);
  assert.deepEqual([trimToFor(settings, "qwen3-coder-next"), trimToFor(settings, "glm-4.6"),
    trimToFor(settings, "deepseek-chat")], [132000, 102000, 75000]);
});

test("haiku and unknown models keep their thresholds", () => {
  const settings = defaults();
  assert.equal(trimAtFor(settings, "claude-haiku-5-5"), 95000);
  assert.equal(trimToFor(settings, "claude-haiku-5-5"), 50000);
  assert.equal(trimAtFor(settings, "claude-sonnet-5"), 125000);
  assert.equal(trimToFor(settings, "claude-sonnet-5"), 66000);
});

test("specific family names are not shadowed by general ones", () => {
  const names = MODEL_TRIM_AT_TOKENS.map(([family]) => family);
  assert.ok(names.indexOf("qwen3-coder") < names.indexOf("qwen"));
  assert.ok(names.indexOf("devstral") < names.indexOf("mistral"));
  assert.ok(names.indexOf("halogen") < names.indexOf("qwen"));
  const settings = defaults();
  assert.equal(trimAtFor(settings, "mistral:devstral-2"), 220000);
  assert.equal(trimAtFor(settings, "halogen-qwen3.8-flash-next"), 125000);
});

test("open-weight thresholds sit at or above the default and above their targets", () => {
  const at = new Map(MODEL_TRIM_AT_TOKENS);
  const to = new Map(MODEL_TRIM_TO_TOKENS);
  assert.deepEqual([...to.keys()], [...at.keys()]);
  for (const [family, tokens] of at) {
    if (family === "haiku") continue;
    assert.ok(tokens >= DEFAULT_TRIM_AT_TOKENS, family);
    assert.ok(to.get(family) < tokens, family);
  }
});

test("user config still overrides the built-in families", () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-families-"));
  setTrimAssignment(home, { key: "qwen", tokens: 150000 });
  const env = { HOME: home };
  applyTrimConfigToEnv(env, home);
  const settings = trimSettings(env, home);
  assert.equal(trimAtFor(settings, "qwen3-32b"), 150000);
  assert.equal(trimAtFor(settings, "glm-4.6"), 170000);
  const over = trimSettings({ HOME: home, CONTEXT_TRIM_AT_OVERRIDES: '{"glm": 160000}' }, home);
  assert.equal(trimAtFor(over, "glm-4.6"), 160000);
});
