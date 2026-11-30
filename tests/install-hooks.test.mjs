/** The hook-only tier installer: idempotent writes to Claude settings and Codex hooks, surgical removal. */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import assert from "node:assert/strict";
import { HOOK_TIER_AGENTS, installPadHooks, padHookCommand, uninstallPadHooks } from "../plugin/lib/install-hooks.mjs";

const SELF = import.meta.url;

function tmpHome() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "sc-hookinst-"));
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

test("claude install adds SessionStart(compact) and PreCompact and keeps other settings", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const file = path.join(home, ".claude", "settings.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({ env: { FOO: "bar" } }));
  const r = installPadHooks("claude", { home, importMetaUrl: SELF });
  assert.equal(r.ok, true, r.message);
  assert.equal(r.changed, true);
  const settings = readJson(file);
  assert.deepEqual(settings.env, { FOO: "bar" });
  assert.equal(settings.hooks.SessionStart.length, 1);
  assert.equal(settings.hooks.SessionStart[0].matcher, "compact");
  const handler = settings.hooks.SessionStart[0].hooks[0];
  assert.equal(handler.type, "command");
  assert.match(handler.command, /smarter-compact-pad-hook\.mjs/);
  assert.equal(handler.timeout, 10);
  assert.equal(settings.hooks.PreCompact[0].hooks[0].command, handler.command);
});

test("claude install is idempotent", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const file = path.join(home, ".claude", "settings.json");
  const first = installPadHooks("claude", { home, importMetaUrl: SELF });
  assert.equal(first.ok, true, first.message);
  const text = fs.readFileSync(file, "utf8");
  const second = installPadHooks("claude", { home, importMetaUrl: SELF });
  assert.equal(second.ok, true, second.message);
  assert.equal(second.changed, false);
  assert.equal(fs.readFileSync(file, "utf8"), text);
  const settings = readJson(file);
  assert.equal(settings.hooks.SessionStart.length, 1);
  assert.equal(settings.hooks.PreCompact.length, 1);
});

test("codex install creates hooks.json, keeps existing hooks, skips PreCompact", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const file = path.join(home, ".codex", "hooks.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({
    description: "mine",
    hooks: { UserPromptSubmit: [{ hooks: [{ type: "command", command: "other.sh" }] }] },
  }));
  const r = installPadHooks("codex", { home, importMetaUrl: SELF });
  assert.equal(r.ok, true, r.message);
  const config = readJson(file);
  assert.equal(config.description, "mine");
  assert.equal(config.hooks.UserPromptSubmit.length, 1);
  assert.equal(config.hooks.SessionStart[0].matcher, "compact");
  assert.equal(config.hooks.PreCompact, undefined);
  const again = installPadHooks("codex", { home, importMetaUrl: SELF });
  assert.equal(again.changed, false);
  assert.equal(readJson(file).hooks.SessionStart.length, 1);
});

test("uninstall removes only our entries", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const file = path.join(home, ".claude", "settings.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({
    hooks: { SessionStart: [{ hooks: [{ type: "command", command: "theirs.sh" }] }] },
  }));
  assert.equal(installPadHooks("claude", { home, importMetaUrl: SELF }).ok, true);
  const r = uninstallPadHooks("claude", { home });
  assert.equal(r.ok, true, r.message);
  assert.equal(r.changed, true);
  const settings = readJson(file);
  assert.equal(settings.hooks.SessionStart.length, 1);
  assert.equal(settings.hooks.SessionStart[0].hooks[0].command, "theirs.sh");
  assert.equal(settings.hooks.PreCompact, undefined);
  const again = uninstallPadHooks("claude", { home });
  assert.equal(again.ok, true);
  assert.equal(again.changed, false);
});

test("uninstall without a file is a no-op", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const r = uninstallPadHooks("codex", { home });
  assert.equal(r.ok, true, r.message);
  assert.equal(r.changed, false);
  assert.equal(fs.existsSync(path.join(home, ".codex", "hooks.json")), false);
});

test("a malformed config file is left unchanged", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  const file = path.join(home, ".claude", "settings.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, "{oops");
  const r = installPadHooks("claude", { home, importMetaUrl: SELF });
  assert.equal(r.ok, false);
  assert.equal(fs.readFileSync(file, "utf8"), "{oops");
});

test("unknown agents are rejected", (t) => {
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const home = tmpHome();
  assert.equal(installPadHooks("cursor", { home, importMetaUrl: SELF }).ok, false);
  assert.equal(uninstallPadHooks("cursor", { home }).ok, false);
});

test("the hook command points at the packaged script", () => {
  const cmd = padHookCommand("/pkg/root");
  assert.ok(cmd.startsWith("node "));
  assert.ok(cmd.includes(path.join("plugin", "scripts", "smarter-compact-pad-hook.mjs")));
  assert.ok(HOOK_TIER_AGENTS.includes("claude") && HOOK_TIER_AGENTS.includes("codex"));
});
