#!/usr/bin/env python3
"""Scan the tree and report every in-scope Chinese segment missing from dict.json.

Writes i18n/missing.json (what still needs translating) and i18n/report.json
(per-file counts, so a scanner desync or an unexpected new package is visible).
"""

import json
import os
import sys

import core


def main():
    cfg = core.load_config()
    d = core.load_dict()
    missing = {}
    report = {}
    held = {}
    for rel in core.in_scope_files(cfg):
        path = os.path.join(core.ROOT, rel)
        try:
            src = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        ext = os.path.splitext(rel)[1]
        counts = {"code": 0, "comment": 0, "missing": 0, "held": 0, "llm": 0}
        prot = core.protected_in(rel, cfg)
        for start, _end, text, is_comment, llm in core.segments(src, ext, cfg, prot):
            if is_comment and not cfg["translate_comments"]:
                counts["comment"] += 1
                continue
            if llm:
                counts["llm"] += 1
                held.setdefault("llm_facing", {}).setdefault(text, []).append(rel)
                continue
            counts["code"] += 1
            if not core.translatable(text, ext, cfg):
                counts["held"] += 1
                line0 = src.count("\n", 0, start) + 1
                held.setdefault("too_long", {}).setdefault(
                    text, []
                ).append(f"{rel}:{line0}")
                continue
            if text in d:
                continue
            counts["missing"] += 1
            line = src.count("\n", 0, start) + 1
            entry = missing.setdefault(text, {"n": 0, "where": [], "line": ""})
            entry["n"] += 1
            if len(entry["where"]) < 3:
                entry["where"].append(f"{rel}:{line}")
            if not entry["line"]:
                bol = src.rfind("\n", 0, start) + 1
                eol = src.find("\n", start)
                entry["line"] = src[bol : eol if eol != -1 else len(src)].strip()[:300]
        if counts["code"] or counts["comment"]:
            report[rel] = counts

    out = os.path.join(core.I18N, "missing.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(missing, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(core.I18N, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(
            {"files": report, "held_back": held},
            fh,
            ensure_ascii=False,
            indent=1,
            sort_keys=True,
        )
        fh.write("\n")

    tot_code = sum(c["code"] for c in report.values())
    tot_cmt = sum(c["comment"] for c in report.values())
    print(f"files in scope : {len(report)}")
    print(f"segments (code): {tot_code}   (comment, skipped): {tot_cmt}")
    tot_llm = sum(c["llm"] for c in report.values())
    print(f"held back (LLM-facing arg: {tot_llm} occurrences, >{cfg['max_segment_han']} han): {sum(len(v) for v in held.values())} unique")
    print(f"already translated: {len(d)}")
    print(f"MISSING (unique): {len(missing)}  -> i18n/missing.json")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
