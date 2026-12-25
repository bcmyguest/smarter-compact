import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const logs = new Map();

/** What the MCP tool returns for a `create` of text. */
export const padResult = (sid, text) => JSON.stringify({ session_id: sid, command: "create", chars: text.length, max_chars: 6000,
  rev: crypto.createHash("sha256").update(text).digest("hex").slice(0, 12) });

/** The call that writes text, and its result. */
export function padExchange(sid, text, id = "pad") {
  const name = "smart_compact_scratchpad";
  return [{ role: "assistant", content: [{ type: "tool-call", id, name, input: { command: "create", file_text: text } }] },
    { role: "tool", content: [{ type: "tool-result", id, name, result: { type: "text", value: padResult(sid, text) } }] }];
}

/** Write the pad as the thread's next step: later requests carry the call where the last request ended (withWrites). */
export function writePad(home, sid, text) {
  const file = path.join(home, "context", "scratchpad", `${sid}.md`);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  const log = logs.get(home);
  if (log) log.writes.push([log.at, text]);
}

export function withWrites(home, sid, items) {
  const log = logs.get(home) ?? { writes: [] };
  logs.set(home, log);
  log.at = items.length;
  log.writes = log.writes.filter(([at]) => at <= items.length);
  const out = [...items];
  const dumped = JSON.stringify(items);
  for (const [k, [at, text]] of [...log.writes.entries()].reverse()) {
    if (at >= items.length || dumped.includes(JSON.stringify(padResult(sid, text)).slice(1, -1))) continue;
    out.splice(at, 0, ...padExchange(sid, text, `pad${k}`));
  }
  return out;
}
