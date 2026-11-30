#!/usr/bin/env bash
# Clone compact-bench upstream at the pinned commit into a cache dir (default ~/.cache/compact-bench).
# The adapter (cb_adapter.py) is a wrapper module, so upstream stays unmodified on disk.
set -euo pipefail
PIN=9dd9a3f5a91b2de5acdf56cee2fc0a4d16dcefc5
URL=https://github.com/cai-jianfeng/compact-bench
CACHE="${1:-${CB_CACHE:-$HOME/.cache/compact-bench}}"
if [ ! -d "$CACHE/.git" ]; then
  git clone --depth 1 "$URL" "$CACHE"
fi
if [ "$(git -C "$CACHE" rev-parse HEAD)" != "$PIN" ]; then
  git -C "$CACHE" fetch --depth 1 origin "$PIN"
  git -C "$CACHE" checkout --detach "$PIN"
fi
test "$(git -C "$CACHE" rev-parse HEAD)" = "$PIN"
echo "compact-bench at $PIN -> $CACHE"
