"""Freshness records for blobs (docs/context-store.md "Freshness marks"): what smart_compact_get re-checks.

When a blob is written from a tool result that read exactly one file, the proxy records the path plus its
mtime and size at store time in blobs/<id>.json. smart_compact_get compares that against the file now and
marks the result stale when it changed or vanished. A proxy in its container cannot see the agent's files:
the stat fails, nothing is recorded, and get marks nothing.
"""

import json
import os
import time

from .ledger import effects

# Sidecar next to blobs/<id>.txt naming the file the stored result read.
SOURCE_SUFFIX = ".json"


def read_paths(steps):
    """{result id: path} for results of calls that read exactly one file, from _ledger_steps-shaped tuples.

    The tool names and argument keys are ledger.effects'; a call that reads several files or none records
    nothing."""
    out = {}
    for _, rid, name, args, _, _ in steps:
        reads = [e for e in effects(name, args) if e[0] == "read"]
        if len(reads) == 1 and reads[0][1]:
            out[rid] = reads[0][1]
    return out


def source_record(path, cwd=None, now=None):
    """The record for a blob read from path: absolute when cwd resolves it, plus mtime (integer ms) and size.

    None when the file cannot be stat'ed: with no baseline there is nothing for get to compare against."""
    full = path
    if not os.path.isabs(full) and isinstance(cwd, str) and cwd:
        full = os.path.normpath(os.path.join(cwd, full))
    try:
        st = os.stat(full)
    except OSError:
        return None
    return {"path": full, "mtime_ms": st.st_mtime_ns // 1_000_000, "size": st.st_size,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}


def encode(record):
    """Record bytes, the same shape the JavaScript port writes."""
    return json.dumps(record, sort_keys=True).encode("utf-8")
