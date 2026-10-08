"""Shared core: scope resolution, comment masking, Chinese segment extraction.

The unit of translation is a *segment*: a maximal run of CJK text, allowed to
absorb inner ASCII "glue" (spaces, placeholders like ${x} or %d, punctuation)
when it sits between two CJK runs.  Glue may never contain a quote, backslash,
angle bracket or newline, so a segment can never span a string boundary or a
JSX element boundary -- that is what makes blind textual replacement safe.
"""

import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(ROOT, "i18n")

HAN = "㐀-䶿一-鿿豈-﫿"
CJKP = "　-〿！-･"
CJK = HAN + CJKP
GLUE = rf"[^\"'`<>\n\\{CJK}]"

SEG_RE = re.compile(rf"[{CJK}]+(?:{GLUE}{{1,40}}[{CJK}]+)*")
HAN_RE = re.compile(f"[{HAN}]")


def load_config():
    with open(os.path.join(I18N, "config.json"), encoding="utf-8") as fh:
        return json.load(fh)


def load_dict():
    path = os.path.join(I18N, "dict.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_dict(d):
    with open(os.path.join(I18N, "dict.json"), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")


def _match(path, patterns):
    import fnmatch

    return any(fnmatch.fnmatch(path, p) for p in patterns)


def in_scope_files(cfg):
    """Tracked files selected by extension, minus excludes.

    Extension-based inclusion is deliberate: a package added by a future
    upstream release lands in scope automatically, with no config edit.
    """
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    exts = tuple(cfg["extensions"])
    files = []
    for rel in out:
        if not rel.endswith(exts):
            continue
        if _match(rel, cfg["exclude"]):
            continue
        files.append(rel)
    return files


GO_DECL_RE = re.compile(
    r"^(?:func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)"
    r"|(?:const|var)\s+\(?\s*([A-Za-z_]\w*))",
    re.M,
)


def decl_spans(src):
    """Top-level Go declarations as (start, end, name).

    Prompt text that steers the agent is not syntactically distinct from a UI
    message, but it clusters in declarations whose names say so -- toolSpawnTask,
    reseedWorkerPrompt, InitialMessage.  Matching on the declaration keeps that
    judgement in config.json instead of scattered per-string decisions.
    """
    marks = [(m.start(), m.group(1) or m.group(2)) for m in GO_DECL_RE.finditer(src)]
    out = []
    for i, (pos, name) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(src)
        out.append((pos, end, name))
    return out


def scan(src, ext):
    """Single pass yielding comment ranges and call-argument spans.

    Call spans are what separate an LLM-facing tool description from an ordinary
    message: both are plain Go string literals, but the first is an argument to
    roTool/strParam/... .  Parentheses inside strings and comments are ignored
    because the same pass tracks those states.

    Returns (comment_ranges, arg_spans) where arg_spans is
    [(start, end, call_name, arg_index)].
    """
    jsx = ext in (".tsx", ".jsx")
    go = ext == ".go"
    n = len(src)
    comments = []
    args = []
    literals = []  # (content_start, content_end, kind) for " ' ` strings
    lit_start = None
    stack = []  # frames: [name, arg_index, arg_start]
    i = 0
    state = "code"
    start = 0
    tmpl = []
    ident_re = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")

    def close_arg(end):
        if stack:
            name, idx, astart = stack[-1]
            args.append((astart, end, name, idx))

    while i < n:
        c = src[i]
        if state == "code":
            if c == "/" and i + 1 < n and src[i + 1] == "/":
                state, start = "line", i
                i += 2
                continue
            if c == "/" and i + 1 < n and src[i + 1] == "*":
                state, start = "block", i
                i += 2
                continue
            if c == "(":
                m = ident_re.search(src[max(0, i - 64):i])
                stack.append([m.group(0) if m else "", 0, i + 1])
                i += 1
                continue
            if c == ")":
                close_arg(i)
                if stack:
                    stack.pop()
                i += 1
                continue
            if c == "," and stack:
                close_arg(i)
                stack[-1][1] += 1
                stack[-1][2] = i + 1
                i += 1
                continue
            if c == '"':
                state = "dq"
                lit_start = i + 1
            elif c == "`":
                state = "bt"
                lit_start = i + 1
                if not go:
                    tmpl.append(0)
            elif c == "'":
                prev = src[:i].rstrip()
                if not jsx or (prev and prev[-1] in "([,=:+?&|!{;"):
                    state = "sq"
                    lit_start = i + 1
            elif tmpl and not go:
                if c == "{":
                    tmpl[-1] += 1
                elif c == "}":
                    if tmpl[-1] == 0:
                        tmpl.pop()
                        state = "bt"
                    else:
                        tmpl[-1] -= 1
            i += 1
            continue
        if state == "line":
            if c == "\n":
                comments.append((start, i))
                state = "code"
            i += 1
            continue
        if state == "block":
            if c == "*" and i + 1 < n and src[i + 1] == "/":
                comments.append((start, i + 2))
                state = "code"
                i += 2
                continue
            i += 1
            continue
        if c == "\\" and not (go and state == "bt"):
            i += 2
            continue
        if state == "dq" and c == '"':
            literals.append((lit_start, i, '"'))
            state = "code"
        elif state == "sq" and c == "'":
            literals.append((lit_start, i, "'"))
            state = "code"
        elif state == "bt" and c == "`":
            literals.append((lit_start, i, "`"))
            state = "code"
            if tmpl:
                tmpl.pop()
        elif state == "bt" and not go and c == "$" and i + 1 < n and src[i + 1] == "{":
            state = "code"
            if not tmpl:
                tmpl.append(0)
            i += 2
            continue
        elif state in ("dq", "sq") and c == "\n":
            state = "code"
        i += 1
    if state in ("line", "block"):
        comments.append((start, n))
    return comments, args, literals


def protected_in(rel, cfg):
    """Segments this file matches against data it did not write itself.

    Translating one of these silently breaks a parser: db/company_scope.go looks
    for the Chinese word for an ICP filing inside scope text the *user* typed,
    so that literal has to stay Chinese even though the same word is a column
    header elsewhere.  Keyed by (file, segment) rather than line, so it survives
    upstream reshuffling the file.
    """
    import fnmatch

    out = set()
    for glob, segs in cfg.get("never_translate_in", {}).items():
        if fnmatch.fnmatch(rel, glob):
            out.update(segs)
    return out


def segments(src, ext, cfg, protected=frozenset()):
    """Yield (start, end, text, is_comment, llm_facing) for every CJK segment."""
    comments, args, _lits = scan(src, ext)
    block = cfg["llm_facing_args"]
    prefixes = [re.compile(p) for p in cfg.get("llm_facing_prefixes", [])]
    decls = []
    if ext == ".go" and cfg.get("llm_facing_decls"):
        pat = re.compile("|".join(cfg["llm_facing_decls"]))
        decls = [(a, b) for a, b, nm in decl_spans(src) if nm and pat.search(nm)]
    for m in SEG_RE.finditer(src):
        text = m.group(0)
        if not HAN_RE.search(text):
            continue
        s0 = m.start()
        is_comment = any(a <= s0 < b for a, b in comments)
        llm = any(
            a <= s0 < b and idx in block.get(name, [])
            for a, b, name, idx in args
        ) or text in protected or any(a <= s0 < b for a, b in decls) or any(
            p.search(src[max(0, s0 - 100):s0]) for p in prefixes
        )
        yield s0, m.end(), text, is_comment, llm


def translatable(text, ext, cfg):
    """Prompt-sized blobs in Go are held back: they steer the LLM agent (and some
    are persisted into the tool catalog), so translating them changes behaviour.

    The cap is Go-only on purpose.  In the web tree a long run of Chinese is
    prose the user reads -- the login disclaimer, a field's help text -- and
    capping it there would leave the most visible copy untranslated.
    """
    if ext != ".go":
        return True
    return len(HAN_RE.findall(text)) <= cfg["max_segment_han"]


# ${...} first, then a bare {expr}: in JSX text a brace opens a JS expression,
# so a segment can legitimately contain one and it must survive verbatim.
PLACEHOLDER_RE = re.compile(
    r"\$\{[^{}]*\}|\{[^{}]*\}|%[0-9]*\.?[0-9]*[sdvqtxfTbcoe%]"
)
# A translation is spliced back into a Go/TS string literal verbatim, so any of
# these would terminate the literal early or open a JSX tag.  ${...} is allowed
# only where the source already had it, which placeholder equality enforces.
FORBIDDEN_RE = re.compile(r"[\"'`\\<>]")


def validate_translation(zh, en):
    """Return a reason string if `en` is unsafe to splice in, else None."""
    if not en or not en.strip():
        return "empty"
    if HAN_RE.search(en):
        return "still contains Chinese"
    holes = PLACEHOLDER_RE.sub("\x00", en)
    if FORBIDDEN_RE.search(holes):
        bad = sorted(set(FORBIDDEN_RE.findall(holes)))
        return f"contains {bad} - would break the enclosing string literal"
    want = sorted(PLACEHOLDER_RE.findall(zh))
    got = sorted(PLACEHOLDER_RE.findall(en))
    if want != got:
        return f"placeholder mismatch: source {want} vs translation {got}"
    return None
