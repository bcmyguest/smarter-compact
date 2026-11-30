/**
 * Install or remove the hook-only tier's pad hooks in the agent's own config (no proxy):
 * Claude Code `~/.claude/settings.json`, Codex `~/.codex/hooks.json`. Entries are marked by the
 * pad hook's script name, so install is idempotent and uninstall removes exactly what it added.
 */
import os from "node:os";
import path from "node:path";
import { readJson, writeJson } from "./file-io.mjs";
import { packageRoot } from "./proxy-daemon.mjs";

export const HOOK_TIER_AGENTS = ["claude", "codex"];
const PAD_HOOK_SCRIPT = path.join("plugin", "scripts", "smarter-compact-pad-hook.mjs");
const PAD_HOOK_MARKER = "smarter-compact-pad-hook.mjs";
const PAD_HOOK_TIMEOUT = 10;

/** Shell-form command line; JSON.stringify quotes the path against spaces and Windows backslashes. */
export function padHookCommand(root) {
  return `node ${JSON.stringify(path.join(root, PAD_HOOK_SCRIPT))}`;
}

function hooksFile(agent, home) {
  return agent === "claude" ? path.join(home, ".claude", "settings.json") : path.join(home, ".codex", "hooks.json");
}

function isOurGroup(group) {
  return Array.isArray(group?.hooks) && group.hooks.some((h) => String(h?.command || "").includes(PAD_HOOK_MARKER));
}

function hasOurs(groups) {
  return (Array.isArray(groups) ? groups : []).some(isOurGroup);
}

/** Drop our handlers from each group; a group left without handlers goes with them. */
function stripOurs(groups) {
  const kept = [];
  let removed = 0;
  for (const group of Array.isArray(groups) ? groups : []) {
    if (!isOurGroup(group)) {
      kept.push(group);
      continue;
    }
    const handlers = group.hooks.filter((h) => !String(h?.command || "").includes(PAD_HOOK_MARKER));
    removed += group.hooks.length - handlers.length;
    if (handlers.length) kept.push({ ...group, hooks: handlers });
  }
  return { kept, removed };
}

function hooksObject(config) {
  if (config.hooks === undefined || config.hooks === null) return {};
  return typeof config.hooks === "object" && !Array.isArray(config.hooks) ? config.hooks : null;
}

/** Add the pad hooks for one agent; already-present entries are left alone. */
export function installPadHooks(agent, { home = os.homedir(), importMetaUrl = import.meta.url } = {}) {
  if (!HOOK_TIER_AGENTS.includes(agent)) return { ok: false, message: `unknown agent ${agent}` };
  const root = packageRoot(importMetaUrl);
  if (!root) return { ok: false, message: "package root not found (reinstall smarter-compact)" };
  const file = hooksFile(agent, home);
  let config;
  try {
    config = readJson(file);
  } catch (err) {
    return { ok: false, message: `left ${file} unchanged (${err.message})` };
  }
  const hooks = hooksObject(config);
  if (!hooks) return { ok: false, message: `${file}: hooks is not an object; unchanged` };
  const handler = { type: "command", command: padHookCommand(root), timeout: PAD_HOOK_TIMEOUT };
  const added = [];
  if (!hasOurs(hooks.SessionStart)) {
    hooks.SessionStart = [...(Array.isArray(hooks.SessionStart) ? hooks.SessionStart : []), { matcher: "compact", hooks: [handler] }];
    added.push("SessionStart(compact)");
  }
  // Codex's PreCompact ignores stdout, so it gets no instructions hook (docs/agents.md "Hook-only tier").
  if (agent === "claude" && !hasOurs(hooks.PreCompact)) {
    hooks.PreCompact = [...(Array.isArray(hooks.PreCompact) ? hooks.PreCompact : []), { hooks: [{ ...handler }] }];
    added.push("PreCompact");
  }
  if (!added.length) return { ok: true, changed: false, file, message: `${agent}: pad hooks already installed (${file})` };
  config.hooks = hooks;
  try {
    writeJson(file, config);
  } catch (err) {
    return { ok: false, message: `writing ${file} failed (${err.message})` };
  }
  return { ok: true, changed: true, file, message: `${agent}: ${added.join(", ")} → ${file}` };
}

/** Remove the pad hooks this installer added; every other hook stays. */
export function uninstallPadHooks(agent, { home = os.homedir() } = {}) {
  if (!HOOK_TIER_AGENTS.includes(agent)) return { ok: false, message: `unknown agent ${agent}` };
  const file = hooksFile(agent, home);
  let config;
  try {
    config = readJson(file);
  } catch (err) {
    return { ok: false, message: `left ${file} unchanged (${err.message})` };
  }
  const hooks = hooksObject(config);
  let removed = 0;
  if (hooks) {
    for (const event of ["SessionStart", "PreCompact"]) {
      const { kept, removed: n } = stripOurs(hooks[event]);
      removed += n;
      if (kept.length) hooks[event] = kept;
      else delete hooks[event];
    }
  }
  if (!removed) return { ok: true, changed: false, file, message: `${agent}: no pad hooks in ${file}` };
  if (!Object.keys(hooks).length) delete config.hooks;
  try {
    writeJson(file, config);
  } catch (err) {
    return { ok: false, message: `writing ${file} failed (${err.message})` };
  }
  return { ok: true, changed: true, file, message: `${agent}: removed ${removed} pad hook${removed === 1 ? "" : "s"} from ${file}` };
}
