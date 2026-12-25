"""The agent's side of a pad write in tests: the pad file, and the tool call that wrote it in the thread's history."""

import hashlib
import json

from test_context_proxy import SID

PAD_TOOL = "smart_compact_scratchpad"


def pad_result(text):
    """What the MCP tool returns for a `create` of text."""
    rev = hashlib.sha256(text.encode()).hexdigest()[:12]
    return json.dumps({"session_id": SID, "command": "create", "chars": len(text), "max_chars": 6000, "rev": rev}, separators=(",", ":"))


def pad_exchange(text, cid="pad", shape="anthropic_messages"):
    """The call that writes text and its result, in the request shape of a client."""
    args = {"command": "create", "file_text": text}
    if shape in ("responses", "aresponses"):
        return [{"type": "function_call", "call_id": cid, "name": PAD_TOOL, "arguments": json.dumps(args)},
                {"type": "function_call_output", "call_id": cid,
                 "output": "Wall time: 0.1 seconds\nOutput:\n" + json.dumps([{"type": "text", "text": pad_result(text)}])}]
    if shape in ("completion", "acompletion"):
        return [{"role": "assistant", "content": None, "tool_calls": [
            {"id": cid, "type": "function", "function": {"name": PAD_TOOL, "arguments": json.dumps(args)}}]},
            {"role": "tool", "tool_call_id": cid, "content": pad_result(text)}]
    return [{"role": "assistant", "content": [{"type": "tool_use", "id": cid, "name": PAD_TOOL, "input": args}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": cid, "content": pad_result(text)}]}]


class PadWrites:
    """pad() writes the pad as the thread's next step: later requests carry the call where the last request ended."""

    def pad(self, text):
        (self.ctx / "scratchpad").mkdir(parents=True, exist_ok=True)
        (self.ctx / "scratchpad" / f"{SID}.md").write_text(text)
        at, writes = self.__dict__.setdefault("pad_log", {}).setdefault(self.ctx, [None, []])
        if at is not None:
            writes.append((at, text))

    def with_writes(self, items, shape="anthropic_messages"):
        log = self.__dict__.setdefault("pad_log", {}).setdefault(self.ctx, [None, []])
        log[0] = len(items)
        log[1] = [w for w in log[1] if w[0] <= len(items)]
        dumped, out = json.dumps(items), list(items)
        for k, (at, text) in reversed(list(enumerate(log[1]))):
            exchange = pad_exchange(text, f"pad{k}", shape)
            if at < len(items) and json.dumps(pad_result(text))[1:-1] not in dumped:
                out[at:at] = exchange
        return out
