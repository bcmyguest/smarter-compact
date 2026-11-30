import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { blobId, readCallPaths, sourceRecord, trimContext, trimSettings } from "../plugin/lib/context-trim.mjs";
import { callContextStoreTool, toolResultText } from "../plugin/lib/mcp/context-store.mjs";
import { rmHome } from "./rm-home.mjs";

// Freshness marks (docs/context-store.md): a blob from a single-file read carries blobs/<id>.json, and
// smart_compact_get marks the result stale when that file changed or vanished since store time.

const ID = "0123456789abcdef";
const BODY = "int main() { return 0; }\n";
const AT = "2026-11-29T17:00:00Z";

function store() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-fresh-"));
  const blobs = path.join(home, "context", "blobs");
  fs.mkdirSync(blobs, { recursive: true });
  fs.writeFileSync(path.join(blobs, `${ID}.txt`), BODY);
  const opts = { env: { ...process.env, HOME: home, SMARTER_COMPACT_STATE_DIR: home } };
  const writeRecord = (rec) => fs.writeFileSync(path.join(blobs, `${ID}.json`), JSON.stringify(rec));
  return { home, blobs, opts, writeRecord };
}

function tempFile() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sc-fresh-file-"));
  const file = path.join(dir, "main.c");
  fs.writeFileSync(file, BODY);
  return file;
}

const get = async (s, args = {}) => callContextStoreTool("smart_compact_get", { id: ID, ...args }, s.opts);

test("get: an unchanged file returns the result as today", async () => {
  const s = store();
  const file = tempFile();
  const st = fs.statSync(file);
  s.writeRecord({ path: file, mtime_ms: Math.floor(st.mtimeMs), size: st.size, at: AT });
  const got = await get(s);
  assert.equal(got.stale, undefined);
  assert.equal(got.text, BODY);
  assert.equal(toolResultText("smart_compact_get", got),
    `[smart_compact_get id=${ID}: characters 0-${BODY.length} of ${BODY.length}, complete]\n${BODY}`);
});

test("get: a modified file marks the result stale, and the line comes first", async () => {
  const s = store();
  const file = tempFile();
  const st = fs.statSync(file);
  s.writeRecord({ path: file, mtime_ms: Math.floor(st.mtimeMs) - 1, size: st.size, at: AT });
  const got = await get(s);
  assert.match(got.stale, new RegExp(`^\\[smarter-compact: stale — ${file.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} changed since this result \\(${AT.replace(":", "\\:")}\\); re-read it before relying on it\\]$`));
  assert.ok(toolResultText("smart_compact_get", got).startsWith(got.stale));
});

test("get: a size change with an unchanged mtime marks the result stale", async () => {
  const s = store();
  const file = tempFile();
  const st = fs.statSync(file);
  s.writeRecord({ path: file, mtime_ms: Math.floor(st.mtimeMs), size: st.size - 1, at: AT });
  assert.match((await get(s)).stale, / changed since this result/);
});

test("get: a deleted file says was deleted", async () => {
  const s = store();
  const file = tempFile();
  const st = fs.statSync(file);
  s.writeRecord({ path: file, mtime_ms: Math.floor(st.mtimeMs), size: st.size, at: AT });
  fs.unlinkSync(file);
  const got = await get(s);
  assert.match(got.stale, new RegExp(`was deleted since this result \\(${AT.replace(":", "\\:")}\\)`));
});

test("get: an old blob without a record, or a result that read no file, returns as today", async () => {
  const s = store();
  const got = await get(s);
  assert.equal(got.stale, undefined);
  assert.equal(got.text, BODY);
});

test("get: every check error returns the result as today and never throws", async () => {
  const s = store();
  const file = tempFile();
  fs.writeFileSync(path.join(s.blobs, `${ID}.json`), "{ not json");
  assert.equal((await get(s)).stale, undefined);
  s.writeRecord({ path: "relative/main.c", mtime_ms: 1, size: 1, at: AT });
  assert.equal((await get(s)).stale, undefined, "a relative path has no baseline to trust");
  s.writeRecord({ path: file, mtime_ms: null, size: null, at: AT });
  assert.equal((await get(s)).stale, undefined, "no stat figures: cannot tell");
  // A path under a regular file stats as ENOTDIR on POSIX; Windows reports ENOENT for it.
  if (process.platform !== "win32") {
    s.writeRecord({ path: path.join(file, "child.c"), mtime_ms: 1, size: 1, at: AT });
    assert.equal((await get(s)).stale, undefined, "a stat error that is not ENOENT marks nothing");
  }
  s.writeRecord({ path: file, mtime_ms: 1, size: 1 });
  assert.equal((await get(s)).stale, undefined, "no timestamp to name");
});

test("get: a paged stale result carries the mark on every page", async () => {
  const s = store();
  fs.writeFileSync(path.join(s.blobs, `${ID}.txt`), "x".repeat(50));
  const file = tempFile();
  s.writeRecord({ path: file, mtime_ms: 1, size: 1, at: AT });
  const page = await get(s, { offset: 10, max_chars: 10 });
  assert.equal(page.text.length, 10);
  assert.match(page.stale, / changed since this result/);
});

test("sourceRecord stats the file and gives up when it cannot", () => {
  const file = tempFile();
  const st = fs.statSync(file);
  const rec = sourceRecord(file);
  assert.deepEqual(rec, { path: file, mtime_ms: Math.floor(st.mtimeMs), size: st.size, at: rec.at });
  assert.match(rec.at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  assert.equal(sourceRecord(path.join(path.dirname(file), "gone.c")), null);
  assert.equal(sourceRecord("main.c", path.dirname(file)).path, file);
});

const call = (id, name, input) => ({ role: "assistant", content: [{ type: "tool-call", id, name, input }] });
const result = (id, name, value) => ({ role: "tool", content: [{ type: "tool-result", id, name, result: { type: "text", value } }] });

test("readCallPaths names single-file reads (read, view, cat) and nothing else", () => {
  const items = [
    call("a", "read", { path: "/x/f.py" }), result("a", "read", "out"),
    call("b", "view", { filePath: "rel/f.py" }), result("b", "view", "out"),
    call("c", "bash", { command: "cat /x/f.py" }), result("c", "bash", "out"),
    call("d", "bash", { command: "cat /x/a /x/b" }), result("d", "bash", "out"),
    call("e", "bash", { command: "echo hi" }), result("e", "bash", "hi"),
    call("f", "write", { path: "/x/f.py" }), result("f", "write", "ok"),
  ];
  assert.deepEqual([...readCallPaths(items)], [["a", "/x/f.py"], ["b", "rel/f.py"], ["c", "/x/f.py"]]);
});

test("a compressed read result stores its freshness record beside the blob", async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sc-fresh-trim-"));
  try {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sc-fresh-trim-file-"));
    const file = path.join(dir, "big.c");
    const body = "int main(void) {\n}\n".repeat(500);
    fs.writeFileSync(file, body);
    const settings = trimSettings({ CONTEXT_COMPRESS_OVER_TOKENS: "100", CONTEXT_STANDING_INSTRUCTION: "0",
      CONTEXT_SCRATCHPAD: "0", SMARTER_COMPACT_STATE_DIR: home }, home);
    const messages = [{ role: "user", content: [{ type: "text", text: "read it" }] },
      call("r0", "read", { path: file }), result("r0", "read", body)];
    const view = await trimContext({ sessionID: "fresh-sess", messages: structuredClone(messages) }, settings);
    const shown = view.flatMap((m) => m.content).find((p) => p?.type === "tool-result").result.value;
    const id = /smart_compact_get\(id="([0-9a-f]{16})"\)/.exec(shown)[1];
    assert.equal(id, blobId(body));
    const st = fs.statSync(file);
    const rec = JSON.parse(fs.readFileSync(path.join(home, "context", "blobs", `${id}.json`), "utf8"));
    assert.equal(rec.path, file);
    assert.equal(rec.mtime_ms, Math.floor(st.mtimeMs));
    assert.equal(rec.size, st.size);
    assert.match(rec.at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  } finally {
    rmHome(home);
  }
});
