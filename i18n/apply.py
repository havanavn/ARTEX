#!/usr/bin/env python3
"""Rewrite in-scope Chinese segments using dict.json.  Deterministic, idempotent.

Runs against a pristine upstream checkout: nothing here is committed, so a new
release is adopted by `git checkout -- . && git pull && ./i18n/sync.sh`.
"""

import argparse
import json
import os
import sys

import core


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = core.load_config()
    d = core.load_dict()

    bad = {zh: r for zh, en in d.items() if (r := core.validate_translation(zh, en))}
    if bad:
        print(f"REFUSING: {len(bad)} unsafe entries in dict.json", file=sys.stderr)
        for zh, reason in list(bad.items())[:10]:
            print(f"  {zh[:40]!r}: {reason}", file=sys.stderr)
        return 2

    changed_files = []
    replaced = skipped = 0
    for rel in core.in_scope_files(cfg):
        path = os.path.join(core.ROOT, rel)
        try:
            src = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        ext = os.path.splitext(rel)[1]
        edits = []
        prot = core.protected_in(rel, cfg)
        for start, end, text, is_comment, llm in core.segments(src, ext, cfg, prot):
            if is_comment and not cfg["translate_comments"]:
                continue
            if llm or not core.translatable(text, ext, cfg):
                continue
            if text not in d:
                skipped += 1
                continue
            edits.append((start, end, d[text]))
        if not edits:
            continue
        # right to left: earlier offsets stay valid as we splice
        out = src
        for start, end, en in reversed(edits):
            out = out[:start] + en + out[end:]
        replaced += len(edits)
        changed_files.append(rel)
        if not args.dry_run:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(out)

    if not args.dry_run:
        # the exact set sync.sh reverts before re-applying, so a pull never has
        # to fight a modified tree and the user's own edits are left alone
        prev = []
        prev_path = os.path.join(core.I18N, "applied.json")
        if os.path.exists(prev_path):
            prev = json.load(open(prev_path, encoding="utf-8"))
        with open(prev_path, "w", encoding="utf-8") as fh:
            json.dump(sorted(set(prev) | set(changed_files)), fh, indent=1)
            fh.write("\n")
    verb = "would change" if args.dry_run else "changed"
    print(f"{verb} {len(changed_files)} files, {replaced} segments replaced")
    if skipped:
        print(f"{skipped} occurrences left in Chinese (not in dict) - run extract.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
