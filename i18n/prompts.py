#!/usr/bin/env python3
"""Second pass: translate the LLM-facing text the main pass deliberately skips.

The UI pass works on short segments, which is wrong for a prompt: an instruction
block needs to be translated as a whole or it turns into disconnected fragments.
So here the unit is an entire string literal (Go) or an entire paragraph
(Markdown), and the dictionary is separate -- dict.prompts.json.

    python3 prompts.py extract | translate [--jobs N] | apply [--dry-run] | restore
"""

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import threading

import core

PDICT = os.path.join(core.I18N, "dict.prompts.json")
PMISS = os.path.join(core.I18N, "missing.prompts.json")
PAPPLIED = os.path.join(core.I18N, "applied.prompts.json")

RULES = """You are translating the operating instructions of ARTEX, an autonomous
security-testing system, from Chinese to English. These texts are prompts and
tool descriptions read by a large language model that drives a penetration test,
so they are operational instructions, not prose: a lost constraint changes what
the agent does.

Return ONLY a JSON object mapping each source text to its English translation.
No prose, no code fences.

Requirements:
1. Translate completely and faithfully. Keep every constraint, prohibition,
   ordering rule and numeric limit exactly as strong and as specific as the
   original. Do not soften, summarise, merge or drop a clause.
2. Preserve the structure verbatim: line breaks, blank lines, markdown headings,
   bullet markers, numbering, tables, and any JSON or code example. An example
   block stays byte-identical except for Chinese inside it.
3. Keep identifiers exactly: tool names (report_finding, traffic_search),
   field names (finding_id, evidence_version), parameter names, HTTP verbs,
   file paths, env vars, numbers and units.
4. Reproduce every placeholder exactly: %s %d %v, ${name}, {name}. Escape
   sequences such as \\n and \\t must appear the same number of times.
5. Obey the per-item "format" field:
   - markdown: normal Markdown. Backticks, quotes and code fences are expected;
     keep every fence and code span exactly as it is.
   - go-string: no raw newline and no unescaped double quote. Keep \\n and \\t
     sequences exactly as many times as the source has them.
   - go-raw: never emit a backtick; it would end the literal.
   In all formats, Chinese full-width brackets 【】「」 become plain [ ].
6. Write direct, imperative technical English in the register the model reads
   best. No Chinese characters may remain."""


def load(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def save(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")


def prompt_files(cfg):
    """Files whose Chinese is LLM-facing: the packages the UI pass excludes."""
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=core.ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    out = []
    for rel in tracked:
        if rel.endswith("_test.go"):
            continue
        if rel.startswith(("agent/", "skills/")) or rel == "intercept/prompt.go":
            if rel.endswith((".go", ".md")):
                out.append(rel)
    return out


FENCE_RE = re.compile(r"^```.*?^```", re.S | re.M)


def md_units(src):
    """Markdown paragraphs, kept whole so a numbered list survives as a list.

    A fenced code block is atomic even when it contains a blank line: splitting
    one would hand the translator half a fence and corrupt the file.
    """
    def paras(text, base):
        pos = base
        for block in re.split(r"(\n\s*\n)", text):
            if core.HAN_RE.search(block):
                yield pos, pos + len(block), block
            pos += len(block)

    last = 0
    for m in FENCE_RE.finditer(src):
        yield from paras(src[last:m.start()], last)
        if core.HAN_RE.search(m.group(0)):
            yield m.start(), m.end(), m.group(0)
        last = m.end()
    yield from paras(src[last:], last)


def go_units(src, ext, only_held=None, cfg=None):
    """Whole string literals containing Chinese.

    `only_held` restricts the pass to literals the UI pass held back, so a file
    that is mostly UI text contributes just its tool descriptions.
    """
    _comments, _args, lits = core.scan(src, ext)
    held = None
    if only_held:
        held = set()
        for s0, _e, t, isc, llm in core.segments(src, ext, cfg, only_held):
            if isc or t in only_held:
                # never_translate_in marks a literal as llm-facing to keep pass 1
                # off it; without this guard pass 2 would translate it anyway and
                # silently undo the protection (it did, to the ICP sentinel).
                continue
            if llm or not core.translatable(t, ext, cfg):
                held.add(s0)
    for a, b, kind in lits:
        text = src[a:b]
        if not core.HAN_RE.search(text):
            continue
        if held is not None and not any(a <= h < b for h in held):
            continue
        yield a, b, text, kind


def units(cfg):
    """(rel, start, end, text, kind) for everything this pass owns."""
    for rel in prompt_files(cfg):
        src = open(os.path.join(core.ROOT, rel), encoding="utf-8").read()
        if rel.endswith(".md"):
            for a, b, t in md_units(src):
                yield rel, a, b, t, "md"
        else:
            for a, b, t, k in go_units(src, ".go"):
                yield rel, a, b, t, k
    # tool descriptions sitting inside files the UI pass otherwise translates
    for rel in core.in_scope_files(cfg):
        if not rel.endswith(".go"):
            continue
        src = open(os.path.join(core.ROOT, rel), encoding="utf-8").read()
        prot = core.protected_in(rel, cfg)
        for a, b, t, k in go_units(src, ".go", only_held=prot or frozenset({""}), cfg=cfg):
            yield rel, a, b, t, k


ESCAPE_RE = re.compile(r"\\[nt\"\\]")
# Deliberately stricter than core.PLACEHOLDER_RE: a prompt routinely embeds a
# JSON example like {"decision":"allow","comment":"..."}, and a generic
# "any {...}" rule would demand it come back byte-identical -- impossible, since
# the Chinese inside that example is exactly what has to be translated.
P_RE = re.compile(
    r"\{\{[^{}]*\}\}"                                   # Go template action
    r"|\$\{[^{}]*\}"                                     # JS interpolation
    r"|%[0-9]*\.?[0-9]*[sdvqtxfTbcoe%]"                   # printf verb
    r"|\{[A-Za-z_][A-Za-z0-9_]*\}"                        # {name}
)


def validate(zh, en, kind):
    """Per-format: what would corrupt the file differs by where the text lives.

    A backtick is fatal inside a Go raw string and harmless in Markdown, where
    it is a code span -- forbidding it everywhere was rejecting good Markdown.
    """
    if not en or not en.strip():
        return "empty"
    if core.HAN_RE.search(en):
        return "still contains Chinese"
    if kind == "`":
        if "`" in en:
            return "backtick would close the Go raw string"
    elif kind == '"':
        if re.search(r'(?<!\\)"', en):
            return "unescaped double quote"
        if "\n" in en:
            return "raw newline inside an interpreted string"
        if sorted(ESCAPE_RE.findall(zh)) != sorted(ESCAPE_RE.findall(en)):
            return "escape sequences differ"
    elif kind == "'":
        if "'" in en:
            return "single quote would close the literal"
    # kind == "md": Markdown owns its own punctuation, nothing to forbid
    want = sorted(P_RE.findall(zh))
    got = sorted(P_RE.findall(en))
    if want != got:
        return f"placeholder mismatch: {want} vs {got}"
    return None


def cmd_extract(cfg, _args):
    d = load(PDICT)
    miss, kinds, seen = {}, {}, 0
    for rel, _a, _b, text, kind in units(cfg):
        seen += 1
        if text in d:
            continue
        e = miss.setdefault(text, {"n": 0, "where": [], "kind": kind})
        e["n"] += 1
        if len(e["where"]) < 2:
            e["where"].append(rel)
        kinds[kind] = kinds.get(kind, 0) + 1
    save(PMISS, miss)
    han = sum(len(core.HAN_RE.findall(t)) for t in miss)
    print(f"prompt units found: {seen}   already translated: {len(d)}")
    print(f"MISSING: {len(miss)} units, {han:,} han chars -> missing.prompts.json")
    return 0 if not miss else 1


def cmd_translate(cfg, args):
    miss = load(PMISS)
    d = load(PDICT)
    items = [(k, v) for k, v in sorted(miss.items()) if k not in d]
    if not items:
        print("nothing to translate")
        return 0
    # batch by weight: prompts vary from a one-line tool name to a 2 KB ruleset
    batches, cur, w = [], [], 0
    for it in items:
        cur.append(it)
        w += len(it[0])
        if w >= args.chars or len(cur) >= 12:
            batches.append(cur)
            cur, w = [], 0
    if cur:
        batches.append(cur)
    print(f"{len(items)} units in {len(batches)} batches, {args.jobs} parallel")

    lock = threading.Lock()
    rej = {}
    stats = {"ok": 0, "rejected": 0, "failed": 0}

    def work(ib):
        idx, batch = ib
        fmt = {"md": "markdown", '"': "go-string", "`": "go-raw", "'": "go-string"}
        payload = [
            {"text": k, "seen_in": v["where"][0], "format": fmt.get(v["kind"], "go-string")}
            for k, v in batch
        ]
        prompt = (
            RULES
            + "\n\nTranslate these "
            + str(len(payload))
            + " texts. seen_in is context only; return one key per text value.\n"
            + json.dumps(payload, ensure_ascii=False, indent=1)
            + "\n\nOutput the JSON object now."
        )
        try:
            p = subprocess.run(
                ["claude", "-p", prompt, "--output-format", "text"],
                capture_output=True, text=True, timeout=args.timeout,
            )
            if p.returncode != 0:
                raise RuntimeError(p.stderr.strip()[:200])
            m = re.search(r"\{.*\}", p.stdout, re.S)
            if not m:
                raise RuntimeError("no JSON in reply")
            res = json.loads(m.group(0))
        except Exception as exc:  # noqa: BLE001
            with lock:
                stats["failed"] += len(batch)
                print(f"  batch {idx}: FAILED ({exc})")
            return
        good, bad = {}, {}
        for zh, meta in batch:
            en = res.get(zh)
            if en is None:
                bad[zh] = "not returned"
                continue
            why = validate(zh, en, meta["kind"])
            (bad if why else good)[zh] = f"{why} -> {en[:80]!r}" if why else en
        with lock:
            d.update(good)
            save(PDICT, d)
            rej.update(bad)
            stats["ok"] += len(good)
            stats["rejected"] += len(bad)
            print(f"  batch {idx}/{len(batches)}: +{len(good)} ok, {len(bad)} rejected")

    with cf.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        list(ex.map(work, enumerate(batches, 1)))
    save(os.path.join(core.I18N, "rejected.prompts.json"), rej)
    print(f"\ntranslated {stats['ok']}, rejected {stats['rejected']}, failed {stats['failed']}")
    return 0


def cmd_apply(cfg, args):
    d = load(PDICT)
    bad = {k: r for k, v in d.items() if (r := validate(k, v, "md"))}
    if bad:
        print(f"REFUSING: {len(bad)} unsafe entries", file=sys.stderr)
        for k, r in list(bad.items())[:5]:
            print(f"   {k[:40]!r}: {r}", file=sys.stderr)
        return 2
    per = {}
    for rel, a, b, text, _k in units(cfg):
        if text in d:
            per.setdefault(rel, []).append((a, b, d[text]))
    changed = 0
    for rel, edits in per.items():
        path = os.path.join(core.ROOT, rel)
        src = open(path, encoding="utf-8").read()
        for a, b, en in sorted(edits, reverse=True):
            src = src[:a] + en + src[b:]
        if not args.dry_run:
            open(path, "w", encoding="utf-8").write(src)
        changed += 1
    if not args.dry_run:
        # union, never overwrite: applying to an already-translated tree only
        # matches the leftovers, and a short list here would make restore miss
        # files -- which would then collide with the next git pull
        save(PAPPLIED, sorted(set(load(PAPPLIED)) | set(per)))
    verb = "would change" if args.dry_run else "changed"
    print(f"{verb} {changed} files, {sum(len(v) for v in per.values())} prompt units")
    return 0


def cmd_restore(_cfg, _args):
    files = load(PAPPLIED)
    if not files:
        print("nothing applied")
        return 0
    subprocess.run(["git", "checkout", "--"] + list(files), cwd=core.ROOT, check=False)
    print(f"reverted {len(files)} prompt files")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("extract")
    t = sub.add_parser("translate")
    t.add_argument("--jobs", type=int, default=8)
    t.add_argument("--chars", type=int, default=2500)
    t.add_argument("--timeout", type=int, default=900)
    a = sub.add_parser("apply")
    a.add_argument("--dry-run", action="store_true")
    sub.add_parser("restore")
    args = ap.parse_args()
    cfg = core.load_config()
    return {"extract": cmd_extract, "translate": cmd_translate,
            "apply": cmd_apply, "restore": cmd_restore}[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
