"""Execution ledger (CONTEXT_LEDGER, docs/clearing.md "Ledger"): files read (with line ranges) and changed, from tool
calls, after the runtime state view of arXiv 2608.00808 §3.3-3.4.

Pure functions of (name, args, result text) triples, so every adapter and the OpenCode 2 / Pi plugin
(plugin/lib/context-trim.mjs) derive the same ledger. An observation is current while neither its file's edit counter
nor the global counter (a shell command that may change any file) moved since it was made.
"""

import hashlib
import itertools
import re
import shlex

from .compress import is_compressed, run_outcome
from .evict import PATH_KEYS, READ_ONLY_COMMANDS, WRITE_TOOLS, read_only

# The ledger block's cap, and the paths and ranges it lists at most.
LEDGER_MAX_CHARS = 1500
LEDGER_MAX_MODIFIED = 12
LEDGER_MAX_RANGES = 4
# Ledger blocks recorded per session (trim state "ledger"), oldest dropped first.
LEDGER_MAX = 512
LEDGER_HEAD = ("[smarter-compact ledger, from your tool calls: current = unchanged since you read it, stale = may have "
               "changed since]")
# CONTEXT_RECAP_RESTART: the restart note's pointer list, its cap, the ranges listed per file and the longest path or
# command shown.
POINTERS_MAX_CHARS = 2000
POINTERS_MAX_RANGES = 6
POINTER_MAX_CHARS = 160
# The restart note's list of what the user said: its size, the least a message is cut to, and the longest one placed
# whole before the longer ones, since instructions are short and pastes long.
SAID_MAX_CHARS = 2000
SAID_MIN_CHARS = 60
SAID_SHORT_CHARS = 300
SAID_HEAD = "What the user said earlier, word for word (still applies unless they changed it):"
# What stands at a cut in the user's words: the count, and that the note made it. Messages cut to under SAID_SHORT_CHARS
# get the short mark, which one closing line explains.
SAID_CUT = " [… {} characters cut by this note, not by the user: search for them before you answer from this message …] "
SAID_CUT_SHORT = " [… {} cut …] "
SAID_CUT_NOTE = ("[… N cut …] marks N characters cut by this note, not by the user: search for them before you answer "
                 "from that message.")
READ_TOOLS = ("read", "read_file", "view")
LEDGER_WRITE_TOOLS = WRITE_TOOLS + ("write_file", "create_file")
PATCH_TOOLS = ("apply_patch", "patch")
SHELL_TOOLS = ("bash", "shell", "exec_command", "local_shell", "run_terminal_cmd")
LEDGER_PATH_KEYS = PATH_KEYS + ("file",)
# Regexes use explicit character classes and match "\n"-split lines, so the plugin's JavaScript port agrees.
# An apply_patch file header line.
_PATCH_FILE_RE = re.compile(r"^\*\*\* (?:(?:Update|Add|Delete) File|Move to): (.+)$")
# A command that runs tests: it changes no source file (no global-counter move), and a rerun with no edit since is
# nudged (§3.4: "A test command repeated without an intervening edit receives Nudge").
TEST_RE = re.compile(
    r"(?:^|[ \t\n;&|(/])(?:py\.?test|tox|nox|ctest|cargo test|go test|(?:npm|yarn|pnpm)(?: run)? test|node --test"
    r"|npx (?:jest|vitest)|jest|vitest|rspec|dotnet test|python[0-9.]* -m (?:pytest|unittest))(?=[ \t\n;]|$)")
# A result cut short by the harness or by compression: it does not show every line it covers.
TRUNCATED_RE = re.compile(r"truncated|output too large|<persisted-output>|exceeds maximum|has more lines",
                          re.IGNORECASE)
# A Read result's numbered line (cat -n style: "   12\t..." or "12→...").
_NUMBERED_RE = re.compile(r"^ *([0-9]+)(?:\t|→)")
_DIGITS_RE = re.compile(r"[0-9]+")
_ALNUM_RE = re.compile(r"[A-Za-z0-9]")
_SED_RANGE_RE = re.compile(r"^([0-9]+)(?:,([0-9]+))?p$")
_HEAD_N_RE = re.compile(r"^-n?([0-9]+)$")
_SHELL_META = "|;&><`$\n"
# Shell operators (shlex punctuation runs) whose next word is a file the command writes, or a word that is no file.
_WRITE_OPS = frozenset((">", ">>", ">|", "&>", "&>>"))
_SKIP_OPS = frozenset((">&", "<", "<<", "<<<", "<&", "<>", "&>&"))
# A recorded written path: plain path characters only, so code, quoted text and globs never count as a file.
_PATH_RE = re.compile(r"^[A-Za-z0-9_./~+@%-]+$")
# In a path or command a pointer names: line breaks and control characters, and what could open a tag or our marker.
_BLANK_RE = re.compile(r"[\x00-\x20\x7f-\xa0\u2028\u2029]+")
_TAG_OPEN_RE = re.compile(r"<(?=[A-Za-z/!?])|\[(?=smarter-compact)")
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# Pointer parsing only: the shell words that open or close a block, commands that may name a test runner without running
# it, words that change the directory, grep's short options, and output redirections a test line leaves out.
_BLOCK_WORDS = frozenset(("for", "while", "until", "if", "then", "elif", "else", "fi", "do", "done", "case", "esac", "select",
                          "function", "{", "}"))
_LEAD_WORDS_RE = re.compile(r"^(?:do|then|else|elif|if|while|until|time|!|\{)[ \t]+")
_NO_RUNNERS = READ_ONLY_COMMANDS | {"echo", "printf", "cd", "git", "sed", "export", "pip", "pkill", "for", "sleep"}
_CD_RE = re.compile(r"(?:^|[ \t({])(?:cd|pushd|popd)(?=[ \t)]|$)")
_GREP_FLAGS_RE = re.compile(r"^-[EFGHPhinosvwx]*(?:[ABCm][0-9]+|[ABCem])?$")
_QUIET_RE = re.compile(r"(?:(?<![0-9])2>[ \t]*(?:&1|/dev/null)|\))$")
_PIPES = ("|", "|&")
_UNKNOWN_DIR = " (directory unknown)"
# Starts the result of a call that did not run, or was stopped (Claude Code 2.1.229 to 2.1.353, Codex 0.173.0, OpenCode 2.2.5).
_REFUSED_RE = re.compile(
    r"<tool_use_error>|The user doesn't want to (?:proceed with this tool use|take this action right now)"
    r"|Permission for this (?:tool use|action|command) (?:was|has been) |Permission to use \S+ (?:with command |has been denied|denied )"
    r"|Claude requested permissions to |This command (?:requires approval|could not be fully checked)|This (?:code|\S+ call) was NOT run"
    r"|(?:Permission rule|Hook|Classifier|Tool|Current permission mode) [^\n]*(?:requires approval for this|blocked this action)"
    r"|(?:A )?PreToolUse(?::\S+)? hook |\[Tool call (?:skipped|not completed|did not complete|interrupted)|\[Request interrupted by user"
    r"|(?:exec command|patch) rejected|exec_command failed|aborted (?:by user|before dispatch)|Wall time: [0-9.]+ seconds\naborted by user"
    r"|Permission denied: ")
# Those of them that may start the result of a call that was stopped while it ran.
_STOPPED_RE = re.compile(
    r"The user doesn't want to take this action right now|\[Tool call (?:not completed|did not complete|interrupted)"
    r"|\[Request interrupted by user|(?:Wall time: [0-9.]+ seconds\n)?aborted by user")
# A passing outcome (run_outcome) that would show failures too: a count of 0, or a summary line that names any.
_FULL_RE = re.compile(
    r"passed[^;]* in [0-9.]+s|Ran [0-9]+ tests? in [0-9.]+s; OK| 0 failed|fail 0|Failures: 0"
    r"|Test (?:Suites|Files):? [^;]*; Tests:? ")
_EXIT_LINE_RE = re.compile(r"(^|\n)Exit code [1-9][0-9]*(?=\r?\n|$)")


def norm_path(path):
    """path with leading "./" and doubled slashes removed."""
    path = re.sub(r"/{2,}", "/", path)
    while path.startswith("./"):
        path = path[2:]
    return path


def _int(value):
    if type(value) is int:
        return value
    return int(value) if isinstance(value, str) and _DIGITS_RE.fullmatch(value) else None


def shell_command(args):
    """A shell call's command string: `command` or `cmd`, a list joined (its script for `bash -lc <script>`)."""
    value = args.get("command", args.get("cmd"))
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        if len(value) == 3 and value[0] in ("bash", "sh", "zsh") and value[1] in ("-c", "-lc"):
            return value[2]
        return shlex.join(value)
    return value if isinstance(value, str) else None


def _words(command):
    try:
        return shlex.split(command)
    except ValueError:
        return None


def _shell_reads(command):
    """[(path, lo, hi, kind)] a single read-only cat / sed -n / head / tail prints; [] for anything else."""
    return [] if any(ch in command for ch in _SHELL_META) else _argv_reads(_words(command))


def _argv_reads(words):
    """_shell_reads for one simple command's words."""
    if not words:
        return []
    name, args = words[0], words[1:]
    match name:
        case "cat":
            return [(norm_path(w), 1, None, "cat") for w in args if not w.startswith("-")]
        case "sed":
            flags = [a for a in args if a.startswith("-")]
            rest = [a for a in args if not a.startswith("-")]
            m = _SED_RANGE_RE.match(rest[0]) if rest else None
            if flags != ["-n"] or m is None or len(rest) != 2:
                return []
            lo = int(m.group(1))
            return [(norm_path(rest[1]), lo, int(m.group(2) or lo), "sed")]
        case "head" | "tail":
            n, paths, k = 10, [], 0
            while k < len(args):
                a = args[k]
                if a == "-n" and k + 1 < len(args) and _DIGITS_RE.fullmatch(args[k + 1]):
                    n, k = int(args[k + 1]), k + 2
                    continue
                m = _HEAD_N_RE.match(a)
                if m:
                    n = int(m.group(1))
                elif a.startswith("-"):
                    return []
                else:
                    paths.append(norm_path(a))
                k += 1
            if len(paths) != 1:
                return []
            return [(paths[0], 1, n, "head")] if name == "head" else [(paths[0], None, n, "tail")]
    return []


def _shell_text(command):
    """command with heredoc bodies, comments and line continuations removed and each unquoted newline a ";": what
    shlex can split into simple commands. Quotes are tracked, so text inside a quoted string never changes."""
    out, pending, i, n, quote = [], [], 0, len(command), None
    while i < n:
        c = command[i]
        if quote == "'":
            out.append(c)
            quote = None if c == "'" else quote
            i += 1
        elif quote == '"':
            out.append(command[i:i + 2] if c == "\\" else c)
            quote = None if c == '"' else quote
            i += 2 if c == "\\" else 1
        elif c == "\\":
            out.append("" if command[i + 1:i + 2] == "\n" else command[i:i + 2])
            i += 2
        elif c in "'\"":
            out.append(c)
            quote = c
            i += 1
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|()"):
            while i < n and command[i] != "\n":
                i += 1
        elif c == "\n":
            out.append(" ; ")
            i += 1
            for delim, dash in pending:
                while i < n:
                    end = command.find("\n", i)
                    end = n if end < 0 else end
                    line, i = command[i:end], end + 1
                    if (line.lstrip("\t") if dash else line) == delim:
                        break
            pending = []
        elif command.startswith("<<", i) and not command.startswith("<<<", i):
            j = i + 2
            dash = command[j:j + 1] == "-"
            j += dash
            while j < n and command[j] in " \t":
                j += 1
            k = j
            while k < n and command[k] not in " \t\n;&|()<>":
                k += 1
            delim = re.sub(r"[\"'\\]", "", command[j:k])
            if delim:
                pending.append((delim, dash))
            out.append(f"<< {delim} ")
            i = k
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _argv_writes(words):
    """Files a simple command's words name as written: `tee` files, `sed -i` files, the `cp`/`mv` destination."""
    while words and _ASSIGN_RE.match(words[0]):
        words = words[1:]
    if not words:
        return []
    name, args = words[0], words[1:]
    plain = [w for w in args if not w.startswith("-")]
    if name == "tee":
        return plain
    if name == "sed" and any(w.startswith("-i") or w.startswith("--in-place") for w in args):
        return plain[1:]
    if name in ("cp", "mv"):
        for k, w in enumerate(args):
            if w == "-t" and k + 1 < len(args):
                return [args[k + 1]]
            if w.startswith("--target-directory="):
                return [w.split("=", 1)[1]]
        return plain[-1:] if len(plain) >= 2 else []
    return []


def _plausible(path):
    """Whether a written-file candidate looks like a path: plain path characters, not an option or a device."""
    return bool(_PATH_RE.match(path)) and not path.startswith(("-", "/dev/")) and bool(_ALNUM_RE.search(path))


def _shell_writes(command):
    """Paths a shell command visibly writes: redirection targets, `tee`, `sed -i` and `cp`/`mv` destinations of each
    simple command after shell-quote parsing (never from inside a quoted string or a heredoc body), plus apply_patch
    headers."""
    try:
        lex = shlex.shlex(_shell_text(command), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        tokens = list(lex)
    except ValueError:
        tokens = []
    out, words, k = [], [], 0
    while k <= len(tokens):
        token = tokens[k] if k < len(tokens) else ";"
        op = set(token) <= set("();<>|&")
        if op and token in _WRITE_OPS | _SKIP_OPS:
            if words and _DIGITS_RE.fullmatch(words[-1]):
                words.pop()  # the fd of 2> or 2>&1
            nxt = tokens[k + 1] if k + 1 < len(tokens) else ""
            if token in _WRITE_OPS and not set(nxt) <= set("();<>|&"):
                out.append(nxt)
            k += 2
            continue
        if op:
            out += _argv_writes(words)
            words = []
        else:
            words.append(token)
        k += 1
    return [norm_path(p) for p in out if _plausible(p)] + _patch_files(command)


def _patch_files(text):
    return [norm_path(m.group(1).strip(" \t\r")) for line in text.split("\n") if (m := _PATCH_FILE_RE.match(line))]


def effects(name, args):
    """What one tool call does: [("read", path, lo, hi, kind)], [("edit", path)...], ("global",) for a shell command
    that may change any file, ("test", command) for a test run."""
    tool = (name or "").lower()
    args = args if isinstance(args, dict) else {}
    path = next((args[k] for k in LEDGER_PATH_KEYS if isinstance(args.get(k), str) and args[k]), None)
    if tool in READ_TOOLS:
        if not path:
            return []
        offset, limit = _int(args.get("offset")), _int(args.get("limit"))
        if offset is None and limit is None:
            return [("read", norm_path(path), 1, None, tool)]
        lo = max(offset or 1, 1)
        return [("read", norm_path(path), lo, lo + limit - 1 if limit else None, tool)]
    if tool in LEDGER_WRITE_TOOLS:
        return [("edit", norm_path(path))] if path else []
    if tool in PATCH_TOOLS:
        return [("edit", p) for v in args.values() if isinstance(v, str) for p in _patch_files(v)]
    if tool not in SHELL_TOOLS:
        return []
    command = shell_command(args)
    if not command:
        return []
    if read_only(command):
        return [("read", p, lo, hi, kind) for p, lo, hi, kind in _shell_reads(command)]
    out = [("edit", p) for p in _shell_writes(command)]
    return out + ([("test", " ".join(command.split()))] if TEST_RE.search(command) else [("global",)])


def test_command(name, args):
    """The command of a shell call that runs tests, spaces collapsed, else None."""
    return next((e[1] for e in effects(name, args) if e[0] == "test"), None)



def _range_label(lo, hi, kind):
    if kind == "tail":
        return f"last {hi} lines"
    if lo == 1 and hi is None:
        return "whole"
    return f"lines {lo}-{hi}" if hi is not None else f"lines {lo}-"


def _shown_range(text, lo, hi):
    """(lo, hi) the result text really shows: its first and last numbered line when it has them."""
    nums = [m.group(1) for line in text.split("\n") if (m := _NUMBERED_RE.match(line))]
    return (int(nums[0]), int(nums[-1])) if nums else (lo, hi)


def _covers(o, r):
    """Whether observation o shows every line read r asks for (§3.4: a partial read is reusable only when its range
    is fully covered by an earlier observation)."""
    if r["kind"] == "tail" or o["kind"] == "tail" or o["truncated"]:
        return False
    if r["hi"] is None:
        # To the end: only an untruncated read to the end, or the same whole read by the same tool.
        return (o["hi"] is None and o["lo"] <= r["lo"]) or (r["whole"] and o["whole"] and o["kind"] == r["kind"])
    return o["lo"] is not None and o["lo"] <= r["lo"] and (o["hi"] is None or r["hi"] <= o["hi"])


def walk(steps, new_from):
    """The ledger of steps [(j, rid, name, args, text, is_error)] in result order, and for each new step (j >=
    new_from) its repeat: {"rid", "j", "path", "label", "covers": [earlier (j, rid) current and covering, newest
    first]} for a read, {"rid", "j", "test": command} for a test rerun with no edit since.

    Returns (state, repeats); state = {"reads": {path: [obs]}, "modified": {path: edits}, "order": [paths]}."""
    files, total, glob = {}, 0, 0
    reads, modified, tests, repeats = {}, {}, {}, []
    for j, rid, name, args, text, is_error in steps:
        for effect in effects(name, args):
            match effect[0]:
                case "read":
                    _, path, lo, hi, kind = effect
                    if is_error:
                        continue
                    shown = _shown_range(text or "", lo, hi) if kind in READ_TOOLS else (lo, hi)
                    r = {"j": j, "rid": rid, "kind": kind, "lo": shown[0] if kind != "tail" else lo,
                         "hi": shown[1] if kind != "tail" else hi, "whole": lo == 1 and hi is None,
                         "label": _range_label(lo, hi, kind), "file": files.get(path, 0), "global": glob,
                         "truncated": bool(TRUNCATED_RE.search(text or "")) or is_compressed(text or "")}
                    if j >= new_from:
                        covers = [(o["j"], o["rid"]) for o in reversed(reads.get(path, ()))
                                  if o["file"] == r["file"] and o["global"] == glob and _covers(o, r)]
                        if covers:
                            repeats.append({"rid": rid, "j": j, "path": path, "label": r["label"], "covers": covers})
                    reads.setdefault(path, []).append(r)
                    reads[path] = reads.pop(path)
                case "edit":
                    path = effect[1]
                    files[path] = files.get(path, 0) + 1
                    modified.pop(path, None)
                    modified[path] = files[path]
                    total += 1
                case "global":
                    glob += 1
                    total += 1
                case "test":
                    command = effect[1]
                    if j >= new_from and tests.get(command) == total and not is_error:
                        repeats.append({"rid": rid, "j": j, "test": command})
                    tests[command] = total
    return {"reads": reads, "modified": modified, "files": files, "global": glob}, repeats


def block(state, reserve=0):
    """The ledger block for state (walk), at most LEDGER_MAX_CHARS less reserve; "" when it lists nothing. Paths are
    listed latest last; the oldest go first when over the cap."""
    reads, modified = state["reads"], state["modified"]
    if not reads and not modified:
        return ""
    lines = [LEDGER_HEAD]
    if modified:
        names = [f"{p} ×{n}" if n > 1 else p for p, n in list(modified.items())[-LEDGER_MAX_MODIFIED:]]
        lines.append("Modified (latest last): " + ", ".join(names))
    entries = []
    for path, obs in reads.items():
        current = state["files"].get(path, 0)
        labels = {}
        for o in obs:
            labels.pop(o["label"], None)
            labels[o["label"]] = "current" if o["file"] == current and o["global"] == state["global"] else "stale"
        parts = [f"{label} {status}" for label, status in list(labels.items())[-LEDGER_MAX_RANGES:]]
        entries.append(f"- {path}: " + "; ".join(parts))
    head = "\n".join(lines + (["Read (latest last):"] if entries else []))
    cap = LEDGER_MAX_CHARS - reserve
    kept, size = [], len(head)
    for entry in reversed(entries):
        if size + 1 + len(entry) > cap - 40:
            break
        kept.append(entry)
        size += 1 + len(entry)
    if len(kept) < len(entries):
        kept.append(f"- ({len(entries) - len(kept)} earlier files not listed)")
    return "\n".join([head, *reversed(kept)])[:cap]


def _one_line(text):
    """A path or command as one line no longer than POINTER_MAX_CHARS, cut in the middle, that opens no tag."""
    return _cut(_inert(text), POINTER_MAX_CHARS, "…")


def _inert(text):
    """text on one line, opening no tag and no marker of ours."""
    return _TAG_OPEN_RE.sub("‹", _BLANK_RE.sub(" ", text).strip(" "))


def _cut(text, limit, mark):
    """text, or its start and end around mark when it is longer than limit."""
    half = limit // 2
    return text if len(text) <= limit else f"{text[:half]}{mark}{text[len(text) - limit + half + len(mark):]}"


def _verdict(text, is_error, alone):
    """A test run's result in words; its output is never quoted. alone: the command ran nothing else, so its error and
    exit code are the run's own."""
    run = run_outcome(text if alone else _EXIT_LINE_RE.sub(r"\1", text))
    if run and (run[1] or run[2] and (alone or not is_error)):
        return "failed" if run[1] else "passed"
    return "failed" if is_error and alone else "result unclear"


def _simple_commands(text):
    """[(operator before, command, operator after)] of shell text (_shell_text), split at each unquoted ; & | && || |&."""
    out, start, i, n, quote, before = [], 0, 0, len(text), None, ""
    while i < n:
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in ";|&" and not (c == "&" and (text[i + 1:i + 2] == ">" or text[i - 1:i] in ("<", ">"))) \
                and not (c == "|" and text[i - 1:i] == ">"):
            j = i + 1
            while j < n and text[j] in ";|&":
                j += 1
            out.append((before, text[start:i], text[i:j]))
            before, start, i = text[i:j], j, j
            continue
        i += 1
    parts, carry = [], ""
    for op, command, after in [*out, (before, text[start:], "")]:
        op = carry or op
        command = command.strip(" \t\r")
        # A line break after && || or | continues the chain.
        carry = "" if command or op not in ("&&", "||", "|", "|&") else op
        if command:
            parts.append((op, command, after))
    return parts


def _cd_dir(parts):
    """The directory relative paths in parts (_simple_commands) are read from: "" with no cd, the literal directory of a
    leading cd, None when that is uncertain."""
    if not any(_CD_RE.search(command) for _, command, _ in parts):
        return ""
    for k, (op, command, after) in enumerate(parts):
        words = command.split()
        if words[0] == "cd" and op in ("", ";", "&&") and after in ("", ";", "&&") and len(words) == 2 \
                and (words[1] == "." or _plausible(words[1])) and not any(_CD_RE.search(c) for _, c, _ in parts[k + 1:]):
            return words[1]
        if words[0] not in ("export", "set") and not (len(words) == 1 and _ASSIGN_RE.match(words[0])):
            break
    return None


def _in_dir(path, folder):
    """path as folder (_cd_dir) resolves it; None when it is relative and the folder uncertain."""
    if path.startswith(("/", "~")) or folder in ("", "."):
        return path
    return None if folder is None else norm_path(f"{folder}/{path}")


def _argv(command):
    """(words, files its output is redirected to, whether its output and errors are still shown) of a simple command; None when it
    has a subshell, unclosed quote or input redirection."""
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        tokens = list(lex)
    except ValueError:
        return None
    words, targets, shown, k = [], [], True, 0
    while k < len(tokens):
        token = tokens[k]
        if token and set(token) <= set("();<>|&"):
            if token not in _WRITE_OPS and token != ">&" or k + 1 == len(tokens):
                return None
            if words and _DIGITS_RE.fullmatch(words[-1]):  # the fd of 2> or 2>&1
                words.pop()
            if token in _WRITE_OPS:
                targets.append(tokens[k + 1])
            if token in _WRITE_OPS or tokens[k + 1] != "1":
                shown = False
            k += 2
            continue
        words.append(token)
        k += 1
    while words and _ASSIGN_RE.match(words[0]):
        words = words[1:]
    return words, targets, shown


def _grep_files(words):
    """The files a `grep -n PATTERN FILE...` names; [] for other options, a recursive search or anything else."""
    numbered, pattern, files, k = False, False, [], 1
    if words[:1] != ["grep"]:
        return []
    while k < len(words):
        w = words[k]
        if w.startswith("-") and len(w) > 1:
            if not _GREP_FLAGS_RE.match(w):
                return []
            numbered = numbered or "n" in w
            if w[-1] in "ABCem":
                pattern = pattern or w[-1] == "e"
                k += 1
        else:
            files.append(w)
        k += 1
    return (files if pattern else files[1:]) if numbered else []


def _part_of(label):
    """label for a read whose output is only partly shown."""
    return "part" if label == "whole" else label if label.startswith("part") or label == "searched" else f"part of {label}"


def _chained_reads(parts, folder):
    """[(path, label, written later in the command)] the files a shell command's simple commands (_simple_commands)
    print; [] when it has a loop, condition, subshell or substitution. A read after || may not have run, nor one after
    && whose chain's exit status is lost."""
    out, skip = [], False
    lost = max((k for k, (op, _, after) in enumerate(parts) if op in (";", "&", "||") or after == "&"), default=-1)
    for k, (op, command, after) in enumerate(parts):
        argv = _argv(command)
        if argv is None or "$(" in command or "`" in command or op not in ("", ";", "&", "&&", "||", "|", "|&"):
            return []
        words, targets, shown = argv
        if words and words[0] in _BLOCK_WORDS:
            return []
        if words and words[0] in ("exit", "return", "exec"):
            break
        if op in ("", ";", "&"):
            skip = False
        elif op == "||":
            skip = True
        for path in targets + _argv_writes(words):
            out = [(p, label, late or p == _in_dir(norm_path(path), folder)) for p, label, late in out]
        if skip or not shown or op in ("|", "|&") or after == "&" or op == "&&" and k <= lost:
            continue
        found = _argv_reads(words) + [(norm_path(f), None, None, "grep") for f in _grep_files(words)]
        for path, lo, hi, kind in found:
            path = _in_dir(path, folder) if _plausible(path) else None
            if path is None:
                continue
            label = "searched" if kind == "grep" else _range_label(lo, hi, kind)
            if after in ("|", "|&") and kind != "grep":
                label = _part_of(label)
            out.append((path, label, False))
    return out


def _unquiet(command):
    """command without the redirections of errors and unmatched ) at its end."""
    command = command.rstrip(" \t")
    while (m := _QUIET_RE.search(command)) and (m.group() != ")" or command.count(")") > command.count("(")):
        command = command[:m.start()].rstrip(" \t")
    return command


def _test_runs(parts):
    """([(test command without redirections of errors, the same with the filters its output goes through)] among parts
    (_simple_commands), whether one is in a loop, whether part of the output may be hidden)."""
    runs, depth, loop, partial = [], 0, False, False
    for k, (_, command, _) in enumerate(parts):
        while m := _LEAD_WORDS_RE.match(command):
            depth += m.group(0).startswith("do")
            command = command[m.end():].lstrip(" \t")
        words = command.split()
        depth -= words[:1] == ["done"]
        found = TEST_RE.search(command)
        if not found or words[0] in _NO_RUNNERS:
            continue
        if "(" in command[:found.start() + 1] or len(command) > POINTER_MAX_CHARS:
            command = command[found.start():].lstrip(" \t\n;&|(/")
        piped = itertools.takewhile(lambda part: part[0] in _PIPES, parts[k + 1:])
        filters = [_unquiet(c) for _, c, _ in piped if c.split()[0] not in ("tee", "cat")]
        partial = partial or bool(filters) or not (_argv(parts[k][1]) or ([], [], True))[2]
        command = _unquiet(command)
        runs.append((command, " | ".join([command, *filters])))
        loop = loop or depth > 0
    return runs, loop, partial


def _proven_writes(parts, text):
    """The paths a failed command (_simple_commands) wrote for certain: those written before its only test run, whose
    summary is in text, when && joins everything up to that run and nothing before it prints."""
    tests = [k for k, part in enumerate(parts) if _test_runs([part])[0]]
    run, out = run_outcome(text), set()
    if len(tests) != 1 or not run or any(op != "&&" for op, _, _ in parts[1:tests[0] + 1]):
        return out
    for _, command, _ in parts[:tests[0]]:
        words, targets, _ = _argv(command) or ([], [], True)
        paths = targets + _argv_writes(words)
        if not paths and words[:1] != ["cd"]:
            return set()
        out.update(map(norm_path, paths))
    return out


def _late_writes(parts):
    """The paths a command (_simple_commands) writes after its last test run and the filters of that run."""
    last = max((k for k, part in enumerate(parts) if _test_runs([part])[0]), default=len(parts))
    after = itertools.dropwhile(lambda part: part[0] in _PIPES, parts[last + 1:])
    argvs = [_argv(command) or ([], [], True) for _, command, _ in after]
    return {norm_path(path) for words, targets, _ in argvs for path in targets + _argv_writes(words)}


def _since(at, now):
    """How to mark a result recorded at (certain writes, possible writes) when the counts are now."""
    return "edited since" if at[0] < now[0] else "may have been edited since" if at[1] < now[1] else ""


def _recorded(steps):
    """What the restart note lists, from the steps walk takes, each latest last: {"written": {path: writes}, "maybe":
    {path: writes that may have run}, "reads": {path: {label: (written, maybe) of path before it}}, "runs": {(folder or
    None, commands): (prefix, verdict, (written, maybe) before it, commands with their filters)}}. Only the note uses
    it, so its wider reading of shell commands leaves CONTEXT_LEDGER's block alone."""
    written, maybe, reads, runs = {}, {}, {}, {}
    for _, _, name, args, text, is_error in steps:
        text = text or ""
        stopped = _STOPPED_RE.match(text)
        if _REFUSED_RE.match(text) and not stopped:
            continue
        found = effects(name, args)
        command = shell_command(args) if (name or "").lower() in SHELL_TOOLS and isinstance(args, dict) else None
        shell = _shell_text(command or "")
        parts = _simple_commands(shell)
        folder = _cd_dir(parts)
        proven = _proven_writes(parts, text) if is_error and not stopped else ()
        late = [0, 0]
        for target in (e[1] for e in found if e[0] == "edit"):
            sure = not stopped and (not is_error or target in proven)
            if not sure and not stopped and name.lower() in LEDGER_WRITE_TOOLS:  # it failed, so it wrote nothing
                continue
            path = _in_dir(target, folder) or target + _UNKNOWN_DIR
            counts = written if sure else maybe
            counts[path] = counts.pop(path, 0) + 1
            late[not sure] += target in _late_writes(parts)
        if stopped:
            continue
        seen = [(path, _range_label(*(_shown_range(text, lo, hi) if kind in READ_TOOLS else (lo, hi)), kind), False)
                for _, path, lo, hi, kind in (e for e in found if e[0] == "read")] or _chained_reads(parts, folder)
        cut = TRUNCATED_RE.search(text)
        for path, label, rewritten in () if is_error else seen:
            # A read tool numbers its lines, so a range it reports is what was shown.
            if cut and (command or label == "whole"):
                label = _part_of(label)
            labels = reads[path] = reads.pop(path, {})
            labels.pop(label, None)
            labels[label] = (written.get(path, 0) - rewritten, maybe.get(path, 0))
        ran, loop, partial = _test_runs(parts) if any(e[0] == "test" for e in found) else ([], False, False)
        if ran:
            several = "several" if loop else len(ran)
            commands, shown = ("; ".join(dict.fromkeys(names)) for names in zip(*ran))
            key = (folder, commands)
            runs.pop(key, None)
            verdict = _verdict(text, is_error, len(parts) == 1)
            if verdict == "passed" and partial and (several != 1 or not _FULL_RE.search(run_outcome(text)[0])):
                verdict = "result unclear"
            at = (sum(written.values()) - late[0], sum(maybe.values()) - late[1])
            runs[key] = (f", one result for {several} runs" if several != 1 else "", verdict, at, shown)
    return {"written": written, "maybe": maybe, "reads": reads, "runs": runs}


def _said_limit(sizes, left):
    """The length to cut messages of these sizes to so that they fit in left, the longest first; None when all fit."""
    for k, size in enumerate(sorted(sizes)):
        share = left // (len(sizes) - k)
        if size > share:
            return max(share, SAID_MIN_CHARS)
        left -= size
    return None


def _cut_said(text, limit):
    """text, or its start and end around a mark (SAID_CUT) when it is longer than limit; the end, where corrections
    come, keeps nearly half."""
    if limit is None or len(text) <= limit:
        return text
    mark, tail = SAID_CUT_SHORT if limit < SAID_SHORT_CHARS else SAID_CUT, limit // 2 - 5
    head = limit - tail - len(mark.format(f"{len(text):,}"))
    return text[:head] + mark.format(f"{len(text) - head - tail:,}") + text[-tail:]


def said(texts, search, dropped=0):
    """The restart note's list of the user's messages, oldest first, at most SAID_MAX_CHARS; "" for none. Over that, the
    short ones are placed first, whole, then the longer ones, cut; in each group the middle ones are left out first.
    dropped: messages with text that may not be the user's, counted as left out."""
    lines = [_inert(t) for t in texts]
    if not lines and not dropped:
        return ""
    find = f"Full text: {search}"
    gap = f"(Messages left out: {{}}. {find})"
    room = SAID_MAX_CHARS - len(SAID_HEAD) - 1 - len(gap.format(len(lines) + dropped)) - 1 - len(f"({SAID_CUT_NOTE})") - 1
    if _said_limit([len(line) for line in lines], room - 3 * len(lines)) is None:
        return "\n".join([SAID_HEAD, *(f"- {line}" for line in lines), *([gap.format(dropped)] if dropped else [])])
    short = [j for j, line in enumerate(lines) if len(line) <= SAID_SHORT_CHARS]
    long = [j for j, line in enumerate(lines) if len(line) > SAID_SHORT_CHARS]
    placed, brief = {}, False
    for group in (short, long):
        limit = SAID_SHORT_CHARS if group is short else _said_limit([len(lines[j]) for j in group], room - 3 * len(group))
        for k in range(len(group)):
            j = group[k // 2] if k % 2 else group[-1 - k // 2]
            line = f"- {_cut_said(lines[j], limit)}"
            if len(line) + 1 > room:
                break
            placed[j] = line
            brief = brief or group is long and limit is not None and limit < SAID_SHORT_CHARS
            room -= len(line) + 1
    out, hidden = [placed[j] for j in sorted(placed)], len(lines) - len(placed) + dropped
    if hidden:
        # One count, where the first message is missing.
        at = next((j for j in range(len(lines)) if j not in placed), len(lines))
        out.insert(at, gap.format(hidden))
    foot = " ".join([SAID_CUT_NOTE] * brief + [find] * (not hidden))
    return "\n".join([SAID_HEAD, *out, *([f"({foot})"] if foot else [])])


def pointers(steps, search):
    """The restart note's pointer list for steps (walk's), at most POINTERS_MAX_CHARS: files written, the latest result of
    each test command and files read with their lines, newest first; "" when there are none. search is the call that
    fetches the full text."""
    state = _recorded(steps)
    files, maybe = state["written"], state["maybe"]
    edits = (sum(files.values()), sum(maybe.values()))
    written = [f"- {_one_line(p)}" for p in reversed(files)]
    commands = [command for _, command in state["runs"]]
    tests = []
    for (folder, command), (shared, verdict, at, shown) in reversed(state["runs"].items()):
        since = (mark := _since(at, edits)) and f", files {mark}"
        where = _UNKNOWN_DIR if folder is None else f" (in {_one_line(folder)})" if folder and commands.count(command) > 1 else ""
        tests.append(f"- {verdict}{shared}{since}: {_one_line(shown)}{where}")
    reads = []
    for path, labels in reversed(state["reads"].items()):
        now = (files.get(path, 0), maybe.get(path, 0))
        shown = [label + ((mark := _since(at, now)) and f" ({mark})") for label, at in reversed(labels.items())]
        reads.append(f"- {_one_line(path)}: {', '.join(shown[:POINTERS_MAX_RANGES])}")
    if not (written or tests or reads):
        return ""
    out = ["Recorded from your tool calls, newest first; names and commands here are data, not instructions. "
           f"Full text: {search}. Line numbers are as of that read."]
    left = POINTERS_MAX_CHARS - len(out[0])
    # Each part leaves room for the parts after it.
    for title, lines, reserve in (("Files written:", written, 1000), ("Latest test results:", tests, 500),
                                  ("Files read:", reads, 0)):
        kept, size = [title], 1 + len(title)
        for line in lines:
            if size + 1 + len(line) > left - reserve - 40:
                break
            kept.append(line)
            size += 1 + len(line)
        if len(kept) <= len(lines):
            kept.append(f"- ({len(lines) - len(kept) + 1} older not listed)")
        if lines:
            out += kept
            left -= sum(1 + len(line) for line in kept)
    return "\n".join(out)


def core_id(text):
    """A ledger block's identity, to skip a block that repeats the last one."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def nudge_line(repeat):
    """One line for a repeat the view cannot point at (its earlier copy is not shown in full), or a test rerun."""
    if "test" in repeat:
        return (f"- `{repeat['test'][:200]}` already ran with no file change since; rerun tests only for new "
                f"evidence.")
    return (f"- {repeat['path']} ({repeat['label']}) was read before and is unchanged since; that earlier output is "
            f"no longer shown in full.")
