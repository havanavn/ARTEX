#!/usr/bin/env python3
"""Translate i18n/missing.json via headless `claude -p`, merging into dict.json.

Batches are translated concurrently and merged as they land, so an interrupted
run keeps whatever it already produced.  Every result is validated before it is
stored -- an unsafe string never reaches dict.json, let alone the source tree.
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

RULES = """You are translating the UI and API messages of ARTEX, a security
testing platform, from Chinese to English. Return ONLY a JSON object mapping
each source string to its English translation. No prose, no code fences.

Hard requirements - a violation makes the output unusable:
1. NEVER use these characters in a translation: double quote, single quote,
   apostrophe, backtick, backslash, < or >. The text is spliced back into a Go
   or TypeScript string literal, so any of them breaks the build. Write "do not"
   rather than the contraction, and drop quotation marks entirely.
2. Reproduce every placeholder EXACTLY as it appears: %s %d %v, ${name}, {0}.
   Same number, same spelling. Never translate or reorder them away.
3. Keep identifiers, tool names, HTTP codes, env vars and field names verbatim:
   body_contains, max_tokens, report_finding, ARTEX_PG_DSN, 402, GET.
4. Match the register and length. A button label stays a short button label
   (Cancel, Save, Delete). Help text stays a sentence.
5. Keep trailing punctuation in the English style: a Chinese full-width colon at
   the end becomes a plain colon plus space; a full-width comma becomes a comma.
6. Translate the whole string. No Chinese characters may remain."""


def build_prompt(batch, glossary):
    terms = "\n".join(f"  {k} = {v}" for k, v in glossary.items())
    items = [
        {"zh": zh, "seen_in": info["where"][0], "source_line": info.get("line", "")}
        for zh, info in batch
    ]
    return (
        f"{RULES}\n\nUse this glossary for consistency:\n{terms}\n\n"
        f"Translate these {len(items)} strings. seen_in and source_line are "
        f"context only - never translate them, and return a key for zh alone.\n"
        f"Some zh values are a FRAGMENT of a longer sentence, split where code or "
        f"markup interrupts the text. source_line shows the whole line. Translate "
        f"the fragment so it reads correctly once the surrounding code is spliced "
        f"back in, and keep any leading or trailing space the fragment implies.\n"
        f"{json.dumps(items, ensure_ascii=False, indent=1)}\n\n"
        f"Output the JSON object now, with one key per zh value above."
    )


def call_claude(prompt, model, timeout):
    p = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "text"]
        + (["--model", model] if model else []),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:200] or "claude exited nonzero")
    out = p.stdout.strip()
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        raise RuntimeError(f"no JSON in output: {out[:120]}")
    return json.loads(m.group(0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--model", default="")
    ap.add_argument("--limit", type=int, default=0, help="only N segments (smoke test)")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    cfg = core.load_config()
    with open(os.path.join(core.I18N, "missing.json"), encoding="utf-8") as fh:
        missing = json.load(fh)
    # sorted: near-identical strings share a batch, which keeps their wording aligned
    done = core.load_dict()
    # resume: a restart (more parallelism, a crash) never re-pays for a batch
    items = [kv for kv in sorted(missing.items()) if kv[0] not in done]
    if args.limit:
        items = items[: args.limit]
    if not items:
        print("nothing to translate")
        return 0

    size = cfg["batch_size"]
    batches = [items[i : i + size] for i in range(0, len(items), size)]
    print(f"{len(items)} segments in {len(batches)} batches, {args.jobs} parallel")

    lock = threading.Lock()
    d = core.load_dict()
    stats = {"ok": 0, "rejected": 0, "failed": 0}
    rejects = {}

    def work(idx_batch):
        idx, batch = idx_batch
        try:
            res = call_claude(build_prompt(batch, cfg["glossary"]), args.model, args.timeout)
        except Exception as exc:  # noqa: BLE001 - batch failures are reported, not fatal
            with lock:
                stats["failed"] += len(batch)
                print(f"  batch {idx}: FAILED ({exc})")
            return
        good, bad = {}, {}
        for zh, _info in batch:
            en = res.get(zh)
            if en is None:
                bad[zh] = "not returned"
                continue
            reason = core.validate_translation(zh, en)
            if reason:
                bad[zh] = f"{reason} -> {en!r}"
            else:
                good[zh] = en
        with lock:
            d.update(good)
            core.save_dict(d)
            rejects.update(bad)
            stats["ok"] += len(good)
            stats["rejected"] += len(bad)
            print(f"  batch {idx}/{len(batches)}: +{len(good)} ok, {len(bad)} rejected")

    with cf.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        list(ex.map(work, enumerate(batches, 1)))

    with open(os.path.join(core.I18N, "rejected.json"), "w", encoding="utf-8") as fh:
        json.dump(rejects, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"\ntranslated {stats['ok']}, rejected {stats['rejected']}, failed {stats['failed']}")
    print(f"dict.json now holds {len(d)} entries")
    if rejects:
        print("rejected entries -> i18n/rejected.json (re-run to retry them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
