"""Runtime settings for the context proxy, read from environment variables."""

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .store import ASCII_WHITESPACE
from .tokens import DEFAULT_CHARS_PER_TOKEN

DEFAULT_TRIM_AT_TOKENS = 125000
# Trim thresholds by model family (a substring of the lowercased model id, first match wins), used while
# CONTEXT_TRIM_AT_TOKENS is unset. Haiku's prompts over 100k tokens bill at a higher tier, so its sessions trim
# below it. Open-weight families collapse under tight budgets (docs/roadmap.md source 1), so they trim at about
# 85% of their usual context window, never below the default; windows and sources: docs/configuration.md.
# Specific names precede the general names they contain (qwen3-coder before qwen, devstral before mistral), and
# halogen precedes them all: its ids may name another family while its window is unverified.
MODEL_TRIM_AT_TOKENS = (
    ("haiku", 95000),
    ("halogen", 125000),
    ("qwen3-coder", 220000),
    ("qwen", 220000),
    ("devstral", 220000),
    ("mistral", 125000),
    ("deepseek", 125000),
    ("glm", 170000),
    ("kimi", 220000),
    ("gpt-oss", 125000),
    ("llama", 125000),
)
# A trim keeps older in-turn exchanges while the request stays under this many tokens, by model family like the
# threshold, used while CONTEXT_TRIM_TO_TOKENS is unset. Open-weight families keep 60% of their threshold, above
# the default's 53%, because models without compaction training recover worse from a thin kept context.
DEFAULT_TRIM_TO_TOKENS = 66000
MODEL_TRIM_TO_TOKENS = (
    ("haiku", 50000),
    ("halogen", 75000),
    ("qwen3-coder", 132000),
    ("qwen", 132000),
    ("devstral", 132000),
    ("mistral", 75000),
    ("deepseek", 75000),
    ("glm", 102000),
    ("kimi", 132000),
    ("gpt-oss", 75000),
    ("llama", 75000),
)
DEFAULT_SCRATCHPAD_NUDGE_AT = 0.75
# The pad's cap in characters and the range CONTEXT_SCRATCHPAD_MAX_CHARS accepts; same as plugin/lib/context-store.mjs.
DEFAULT_SCRATCHPAD_MAX_CHARS = 2500
# The default with CONTEXT_RECAP_RESTART on, where the pad is the whole recap.
RESTART_SCRATCHPAD_MAX_CHARS = 6000
SCRATCHPAD_MAX_CHARS_RANGE = (500, 50000)
# While the recap instruction is out, a Claude prompt may pass trim_at by this percentage, never past the 200K window
# less a 32K reply, and for Haiku not past its 100K billing tier. Other models' windows are unknown: no headroom.
RECAP_HEADROOM_PERCENT = 15
RECAP_CLAUDE_MAX_TOKENS = 168000
RECAP_HAIKU_MAX_TOKENS = 100000
# A cleared tool call's input strings over this many characters become placeholders (docs/clearing.md).
DEFAULT_CLEAR_INPUTS_OVER_CHARS = 2000
DEFAULT_COMPRESS_OVER_TOKENS = 4000
DEFAULT_TTL_DAYS = 30
# OpenAI-compatible embeddings base URL (POST <url>/embeddings): Ollama on the host. compose.yaml sets the
# container's view (host.docker.internal).
DEFAULT_EMBEDDING_URL = "http://127.0.0.1:11434/v1"
# Seconds per row of an embeddings call, and characters of a row's head sent (docs/context-store.md, "Vectors").
DEFAULT_EMBEDDING_TIMEOUT_S = 30.0
DEFAULT_EMBEDDING_MAX_CHARS = 4000
# Server-side tool-result clearing (CONTEXT_SERVER_CLEAR=1): Anthropic's trigger and keep defaults, and the docs'
# example clear_at_least (the API itself has none).
DEFAULT_SERVER_CLEAR_TRIGGER_TOKENS = 100000
DEFAULT_SERVER_CLEAR_KEEP_TOOL_USES = 3
DEFAULT_SERVER_CLEAR_AT_LEAST_TOKENS = 5000
# Lifecycle eviction (CONTEXT_EVICTION=1, docs/eviction.md): assistant steps per batch, and tool results after an
# unreferenced one before it may go (K, picked by the offline replay).
DEFAULT_EVICTION_BATCH = 3
DEFAULT_EVICTION_KEEP = 12
# Batched reasoning strip (CONTEXT_STRIP_REASONING_EVERY, off by default): the least reasoning, in estimated tokens,
# a move of its bound must strip, so each cache rewrite pays off.
DEFAULT_STRIP_REASONING_MIN_TOKENS = 8000
# Cold-cache trim (CONTEXT_COLD_TRIM, off by default): the cache lifetime assumed when the request names none
# (OpenAI in_memory retention lasts up to one hour), and the least a cold trim must free.
DEFAULT_COLD_TRIM_SECONDS = 3600
DEFAULT_COLD_TRIM_MIN_GAIN_TOKENS = 5000
# A trim freeing less than this waits for a bigger one: each trim rewrites the prompt cache and the pointer note.
DEFAULT_TRIM_MIN_GAIN_TOKENS = 15000
# Newest client system messages (hook output, reminders) a trim keeps, in estimated tokens; older ones leave with the turns.
DEFAULT_SYSTEM_KEEP_TOKENS = 8000
# Trims in a row without one new tool result before the trim note warns the agent (arXiv 2612.29384 stops at three).
DEFAULT_STALL_TRIMS = 3


def _int(env, name, default):
    raw = str(env.get(name, "")).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float(env, name, default):
    raw = str(env.get(name, "")).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _positive_float(env, name, default):
    value = _float(env, name, default)
    return value if math.isfinite(value) and value > 0 else default


def _fraction(env, name, default):
    """A float strictly between 0 and 1, else default."""
    value = _float(env, name, default)
    return value if math.isfinite(value) and 0 < value < 1 else default


def _positive_int(env, name, default):
    value = _int(env, name, default)
    return value if value > 0 else default


def _scratchpad_max_chars(env):
    """CONTEXT_SCRATCHPAD_MAX_CHARS when it is plain digits within SCRATCHPAD_MAX_CHARS_RANGE, else the default, which
    is higher with CONTEXT_RECAP_RESTART on and CONTEXT_EVICTION, which replaces the restart, off."""
    raw = str(env.get("CONTEXT_SCRATCHPAD_MAX_CHARS", "")).strip()
    value = int(raw) if re.fullmatch(r"[0-9]{1,9}", raw) else 0
    low, high = SCRATCHPAD_MAX_CHARS_RANGE
    if low <= value <= high:
        return value
    restarts = _flag(env, "CONTEXT_RECAP_RESTART") and not _flag(env, "CONTEXT_EVICTION", "0")
    return RESTART_SCRATCHPAD_MAX_CHARS if restarts else DEFAULT_SCRATCHPAD_MAX_CHARS


def _flag(env, name, default="1"):
    """True unless the variable is 0, false, no or off (or unset with a default of "0")."""
    return str(env.get(name, default) or default).strip().lower() not in ("0", "false", "no", "off")


def _trim_overrides(env):
    """JSON from CONTEXT_TRIM_AT_OVERRIDES: per-family tokens and optional default fallback."""
    raw = str(env.get("CONTEXT_TRIM_AT_OVERRIDES", "")).strip()
    if not raw:
        return {}, None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}, None
    if not isinstance(parsed, dict):
        return {}, None
    families = {}
    default = None
    for key, value in parsed.items():
        try:
            tokens = int(value)
        except (TypeError, ValueError):
            continue
        if tokens <= 0:
            continue
        name = str(key).lower()
        if name == "default":
            default = tokens
        else:
            families[name] = tokens
    return families, default


@dataclass(frozen=True)
class Settings:
    enabled: bool = True
    # STANDING_INSTRUCTION in every request's system prompt (CONTEXT_STANDING_INSTRUCTION=0 turns it off).
    standing_instruction: bool = True
    # The standing instruction ends with REUSE_RULES, don't-repeat-work rules (CONTEXT_REUSE_RULES=0 drops them).
    reuse_rules: bool = True
    # A new tool result identical to one still shown in full becomes a pointer to it (CONTEXT_DEDUP_RESULTS=0 off).
    dedup_results: bool = True
    # Execution ledger: files read and changed appended to new tool results, repeated reads pointed at or nudged
    # (CONTEXT_LEDGER=1 turns it on).
    ledger: bool = False
    # Every N assistant steps, strip signed reasoning before the latest assistant message; 0 is off
    # (CONTEXT_STRIP_REASONING_EVERY), gated by strip_reasoning_min_tokens (CONTEXT_STRIP_REASONING_MIN_TOKENS).
    strip_reasoning_every: int = 0
    strip_reasoning_min_tokens: int = DEFAULT_STRIP_REASONING_MIN_TOKENS
    # A new test/build tool result over N chars keeps its failure lines and tail; 0 is off (CONTEXT_LOG_REDUCE_OVER_CHARS).
    log_reduce_over_chars: int = 6000
    # The K newest error tool results stay whole through trim clearing and masking; 0 is off (CONTEXT_KEEP_ERRORS).
    keep_errors: int = 3
    # A cleared test run keeps its outcome, and the newest unresolved failed one stays whole; 0 is off (CONTEXT_TEST_OUTCOMES).
    test_outcomes: bool = True
    trim_at_tokens: int = DEFAULT_TRIM_AT_TOKENS
    # MODEL_TRIM_AT_TOKENS picks the threshold, trim_at_tokens being the fallback (CONTEXT_TRIM_AT_TOKENS unset).
    trim_at_by_model: bool = False
    # A trim lands under this many tokens, capped at the trim threshold (CONTEXT_TRIM_TO_TOKENS, positive).
    trim_to_tokens: int = DEFAULT_TRIM_TO_TOKENS
    # MODEL_TRIM_TO_TOKENS picks the target, trim_to_tokens being the fallback (CONTEXT_TRIM_TO_TOKENS unset).
    trim_to_by_model: bool = False
    # Kept items before the strip bound lose their tool_use/tool_result pairs, text stays (off by default; CONTEXT_STRIP_PROSE=1 turns it on).
    strip_prose: bool = False
    # Same region keeps tool_use, masks tool_result; wins over strip_prose (on by default; CONTEXT_MASK_OBSERVATIONS=0 turns it off).
    mask_observations: bool = True
    # Each trim first masks every tool_result but the newest N, keeping turns and calls; turns drop only when that
    # is not enough. 0 is off (CONTEXT_CLEAR_KEEP_RESULTS, default 10).
    clear_keep_results: int = 10
    # Wherever a tool result is cleared or masked, each string of its call's input over N characters becomes a
    # placeholder naming its blob; 0 is off (CONTEXT_CLEAR_INPUTS_OVER_CHARS).
    clear_inputs_over_chars: int = DEFAULT_CLEAR_INPUTS_OVER_CHARS
    # Strip signed reasoning before the latest assistant message, never emptying one, and charge signatures (CONTEXT_STRIP_OLD_REASONING).
    strip_old_reasoning: bool = True
    # A trim that would free fewer estimated tokens than this is skipped; 0 is off (CONTEXT_TRIM_MIN_GAIN_TOKENS).
    trim_min_gain_tokens: int = DEFAULT_TRIM_MIN_GAIN_TOKENS
    # A trim keeps more (or fewer) results than clear_keep_results whole: every one that fits the target (CONTEXT_CLEAR_FILL).
    clear_fill: bool = True
    # Mid-conversation system messages a trim keeps, newest first; 0 keeps every one (CONTEXT_SYSTEM_KEEP_TOKENS).
    system_keep_tokens: int = DEFAULT_SYSTEM_KEEP_TOKENS
    # The trim note warns after this many trims in a row without a new tool result; 0 is off (CONTEXT_STALL_TRIMS).
    stall_trims: int = DEFAULT_STALL_TRIMS
    # The proxy refuses the session's requests after this many, until a new user message; 0 is never (CONTEXT_STALL_STOP).
    stall_stop: int = 0
    # After an idle gap longer than the prompt cache lives, trim to the target below the threshold (CONTEXT_COLD_TRIM=1);
    # the lifetime comes from the request's cache_control, else cold_trim_seconds (CONTEXT_COLD_TRIM_SECONDS).
    cold_trim: bool = False
    cold_trim_seconds: int = DEFAULT_COLD_TRIM_SECONDS
    # A cold trim that would free fewer estimated tokens than this is skipped (CONTEXT_COLD_TRIM_MIN_GAIN_TOKENS).
    cold_trim_min_gain_tokens: int = DEFAULT_COLD_TRIM_MIN_GAIN_TOKENS
    # Anthropic route: message cache_control ttl "1h" becomes "5m" while tools/system keep "1h", until the thread's Nth
    # idle gap over 5 minutes; 0 is off (CONTEXT_CACHE_TTL_SPLIT).
    cache_ttl_split: int = 0
    # Anthropic requests to Claude gain a clear_tool_uses_20250919 context edit (CONTEXT_SERVER_CLEAR=1 turns it on).
    server_clear: bool = False
    server_clear_trigger_tokens: int = DEFAULT_SERVER_CLEAR_TRIGGER_TOKENS
    server_clear_keep_tool_uses: int = DEFAULT_SERVER_CLEAR_KEEP_TOOL_USES
    # The edit applies only when it frees at least this many input tokens, so a cache break pays off; 0 omits it.
    server_clear_at_least_tokens: int = DEFAULT_SERVER_CLEAR_AT_LEAST_TOKENS
    # Lifecycle eviction replaces the threshold trim: every eviction_batch assistant steps, rule-picked old tool
    # results become their mask placeholder (CONTEXT_EVICTION=1; CONTEXT_EVICTION_BATCH, CONTEXT_EVICTION_KEEP).
    eviction: bool = False
    eviction_batch: int = DEFAULT_EVICTION_BATCH
    eviction_keep: int = DEFAULT_EVICTION_KEEP
    # Recap restart replaces the threshold trim: at the threshold the agent is told to write the whole six-section
    # pad, and the next request after that write restarts to system prompt + task + pad + newest turn
    # (CONTEXT_RECAP_RESTART=0 turns it off; needs scratchpad on; docs/context-management.md#recap-restart).
    recap_restart: bool = True
    # Each new trim appends a mechanical progress note (edited files, build/test runs) (CONTEXT_PROGRESS_NOTE=0 turns it off).
    progress_note: bool = True
    # Agent scratchpad: one nudge near the threshold, the pad in every trim note (CONTEXT_SCRATCHPAD, default on).
    scratchpad: bool = True
    # The nudge fires once the prompt passes this fraction of trim_at, 0 < x < 1 (CONTEXT_SCRATCHPAD_NUDGE_AT).
    scratchpad_nudge_at: float = DEFAULT_SCRATCHPAD_NUDGE_AT
    # Over 0: instead, one nudge per this many new estimated tokens since the last pad write or nudge
    # (CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS).
    scratchpad_nudge_every_tokens: int = 0
    # The pad's cap in characters; the MCP server reads the same variable (CONTEXT_SCRATCHPAD_MAX_CHARS).
    scratchpad_max_chars: int = DEFAULT_SCRATCHPAD_MAX_CHARS
    compress_over_tokens: int = DEFAULT_COMPRESS_OVER_TOKENS
    # Characters per token for the trim estimate until the session reports usage (CONTEXT_CHARS_PER_TOKEN).
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN
    context_dir: Path = Path.home() / ".local" / "share" / "smarter-compact" / "context"
    # Session files older than this are deleted at start, at most once a day; 0 keeps them (CONTEXT_STORE_TTL_DAYS).
    ttl_days: int = DEFAULT_TTL_DAYS
    # Embedding model for the session databases' vectors; empty turns vectors off (CONTEXT_EMBEDDING_MODEL).
    embedding_model: str = ""
    embedding_url: str = DEFAULT_EMBEDDING_URL
    embedding_api_key: str = ""
    # An embeddings call of n rows times out after n times this (CONTEXT_EMBEDDING_TIMEOUT_S).
    embedding_timeout_s: float = DEFAULT_EMBEDDING_TIMEOUT_S
    # Each row's first this many characters are embedded (CONTEXT_EMBEDDING_MAX_CHARS).
    embedding_max_chars: int = DEFAULT_EMBEDDING_MAX_CHARS
    trim_families: tuple = ()
    trim_default: int = DEFAULT_TRIM_AT_TOKENS

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        # OPENMEM_STATE_DIR is the pre-rename name of the same setting and still configures it.
        state_dir = str(env.get("SMARTER_COMPACT_STATE_DIR") or env.get("OPENMEM_STATE_DIR") or "")
        state_dir = state_dir.strip(ASCII_WHITESPACE)
        if state_dir:
            root = Path(state_dir)
        else:
            root = Path.home() / ".local" / "share" / "smarter-compact"
            legacy = Path.home() / ".local" / "share" / "openmem"
            # Same fallback as contextRoot() in the plugin: a setup that never set the variable
            # keeps reading the store it already has rather than silently starting empty.
            if not root.joinpath("context").exists() and legacy.joinpath("context").exists():
                root = legacy
        families, default = _trim_overrides(env)
        return cls(
            enabled=_flag(env, "CONTEXT_PROXY_ENABLED"),
            standing_instruction=_flag(env, "CONTEXT_STANDING_INSTRUCTION"),
            reuse_rules=_flag(env, "CONTEXT_REUSE_RULES"),
            dedup_results=_flag(env, "CONTEXT_DEDUP_RESULTS"),
            ledger=_flag(env, "CONTEXT_LEDGER", "0"),
            strip_reasoning_every=max(_int(env, "CONTEXT_STRIP_REASONING_EVERY", 0), 0),
            strip_reasoning_min_tokens=max(_int(env, "CONTEXT_STRIP_REASONING_MIN_TOKENS",
                                                DEFAULT_STRIP_REASONING_MIN_TOKENS), 0),
            log_reduce_over_chars=max(_int(env, "CONTEXT_LOG_REDUCE_OVER_CHARS", 6000), 0),
            keep_errors=max(_int(env, "CONTEXT_KEEP_ERRORS", 3), 0),
            test_outcomes=_flag(env, "CONTEXT_TEST_OUTCOMES"),
            trim_at_tokens=_int(env, "CONTEXT_TRIM_AT_TOKENS", DEFAULT_TRIM_AT_TOKENS),
            trim_at_by_model=_int(env, "CONTEXT_TRIM_AT_TOKENS", None) is None,
            trim_to_tokens=_positive_int(env, "CONTEXT_TRIM_TO_TOKENS", DEFAULT_TRIM_TO_TOKENS),
            trim_to_by_model=_positive_int(env, "CONTEXT_TRIM_TO_TOKENS", 0) == 0,
            strip_prose=_flag(env, "CONTEXT_STRIP_PROSE", "0"),
            mask_observations=_flag(env, "CONTEXT_MASK_OBSERVATIONS", "1"),
            clear_keep_results=max(_int(env, "CONTEXT_CLEAR_KEEP_RESULTS", 10), 0),
            clear_inputs_over_chars=max(_int(env, "CONTEXT_CLEAR_INPUTS_OVER_CHARS",
                                             DEFAULT_CLEAR_INPUTS_OVER_CHARS), 0),
            strip_old_reasoning=_flag(env, "CONTEXT_STRIP_OLD_REASONING", "1"),
            trim_min_gain_tokens=_int(env, "CONTEXT_TRIM_MIN_GAIN_TOKENS", DEFAULT_TRIM_MIN_GAIN_TOKENS),
            clear_fill=_flag(env, "CONTEXT_CLEAR_FILL", "1"),
            system_keep_tokens=max(_int(env, "CONTEXT_SYSTEM_KEEP_TOKENS", DEFAULT_SYSTEM_KEEP_TOKENS), 0),
            stall_trims=max(_int(env, "CONTEXT_STALL_TRIMS", DEFAULT_STALL_TRIMS), 0),
            stall_stop=max(_int(env, "CONTEXT_STALL_STOP", 0), 0),
            cold_trim=_flag(env, "CONTEXT_COLD_TRIM", "0"),
            cold_trim_seconds=_positive_int(env, "CONTEXT_COLD_TRIM_SECONDS", DEFAULT_COLD_TRIM_SECONDS),
            cold_trim_min_gain_tokens=max(_int(env, "CONTEXT_COLD_TRIM_MIN_GAIN_TOKENS",
                                               DEFAULT_COLD_TRIM_MIN_GAIN_TOKENS), 0),
            cache_ttl_split=max(_int(env, "CONTEXT_CACHE_TTL_SPLIT", 0), 0),
            server_clear=_flag(env, "CONTEXT_SERVER_CLEAR", "0"),
            server_clear_trigger_tokens=_positive_int(env, "CONTEXT_SERVER_CLEAR_TRIGGER_TOKENS",
                                                      DEFAULT_SERVER_CLEAR_TRIGGER_TOKENS),
            server_clear_keep_tool_uses=max(_int(env, "CONTEXT_SERVER_CLEAR_KEEP_TOOL_USES",
                                                 DEFAULT_SERVER_CLEAR_KEEP_TOOL_USES), 0),
            server_clear_at_least_tokens=max(_int(env, "CONTEXT_SERVER_CLEAR_AT_LEAST_TOKENS",
                                                  DEFAULT_SERVER_CLEAR_AT_LEAST_TOKENS), 0),
            eviction=_flag(env, "CONTEXT_EVICTION", "0"),
            eviction_batch=_positive_int(env, "CONTEXT_EVICTION_BATCH", DEFAULT_EVICTION_BATCH),
            eviction_keep=_positive_int(env, "CONTEXT_EVICTION_KEEP", DEFAULT_EVICTION_KEEP),
            recap_restart=_flag(env, "CONTEXT_RECAP_RESTART"),
            progress_note=_flag(env, "CONTEXT_PROGRESS_NOTE"),
            scratchpad=_flag(env, "CONTEXT_SCRATCHPAD"),
            scratchpad_nudge_at=_fraction(env, "CONTEXT_SCRATCHPAD_NUDGE_AT", DEFAULT_SCRATCHPAD_NUDGE_AT),
            scratchpad_nudge_every_tokens=max(_int(env, "CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS", 0), 0),
            scratchpad_max_chars=_scratchpad_max_chars(env),
            compress_over_tokens=_int(env, "CONTEXT_COMPRESS_OVER_TOKENS", DEFAULT_COMPRESS_OVER_TOKENS),
            chars_per_token=_positive_float(env, "CONTEXT_CHARS_PER_TOKEN", DEFAULT_CHARS_PER_TOKEN),
            context_dir=root / "context",
            ttl_days=_int(env, "CONTEXT_STORE_TTL_DAYS", DEFAULT_TTL_DAYS),
            embedding_model=str(env.get("CONTEXT_EMBEDDING_MODEL", "")).strip(),
            embedding_url=(str(env.get("CONTEXT_EMBEDDING_URL", "")).strip() or DEFAULT_EMBEDDING_URL).rstrip("/"),
            embedding_api_key=str(env.get("CONTEXT_EMBEDDING_API_KEY", "")).strip(),
            embedding_timeout_s=_positive_float(env, "CONTEXT_EMBEDDING_TIMEOUT_S", DEFAULT_EMBEDDING_TIMEOUT_S),
            embedding_max_chars=_positive_int(env, "CONTEXT_EMBEDDING_MAX_CHARS", DEFAULT_EMBEDDING_MAX_CHARS),
            trim_families=tuple(families.items()),
            trim_default=default if default is not None else DEFAULT_TRIM_AT_TOKENS,
        )

    def _merged_trim_families(self):
        merged = dict(MODEL_TRIM_AT_TOKENS)
        merged.update(dict(self.trim_families))
        return merged.items()

    def trim_at_for(self, model):
        """The trim threshold for a request to model (its id, or None)."""
        if self.trim_at_by_model and isinstance(model, str):
            name = model.lower()
            for family, tokens in self._merged_trim_families():
                if family in name:
                    return tokens
            return self.trim_default
        return self.trim_at_tokens

    def recap_limit_for(self, model):
        """The prompt size at which a trim to model no longer waits for the recap (RECAP_HEADROOM_PERCENT)."""
        trim_at = self.trim_at_for(model)
        name = model.lower() if isinstance(model, str) else ""
        if "claude" not in name:
            return trim_at
        limit = min(trim_at * (100 + RECAP_HEADROOM_PERCENT) // 100, RECAP_CLAUDE_MAX_TOKENS)
        if "haiku" in name and trim_at < RECAP_HAIKU_MAX_TOKENS:
            limit = min(limit, RECAP_HAIKU_MAX_TOKENS)
        return max(limit, trim_at)

    def trim_to_for(self, model):
        """The token count a trim of a request to model (its id, or None) lands under."""
        if self.trim_to_by_model and isinstance(model, str):
            name = model.lower()
            for family, tokens in MODEL_TRIM_TO_TOKENS:
                if family in name:
                    return tokens
        return self.trim_to_tokens
