#!/usr/bin/env python3
"""Drive ARTEX over a large domain inventory: import, then scan in rounds.

    fleet.py import  --xlsx assets.xlsx     Excel -> inventory.json (+ companies)
    fleet.py setup                          apply the concurrency cap
    fleet.py cycle   [--limit N] [--dry-run]  create one task per domain
    fleet.py status                         progress of the current round

One task per domain; its subdomains are inserted as assets against that task,
which is what gives the task its authorised scope. Tasks beyond the concurrency
cap sit queued and ARTEX starts them as slots free, so a round walks the estate
domain by domain without any loop here.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import artex  # noqa: E402
import xlsx  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
INVENTORY = os.path.join(HERE, "inventory.json")
HOST_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")


def load_config():
    path = os.path.join(HERE, "config.json")
    if not os.path.exists(path):
        sys.exit("missing scanfleet/config.json — copy config.example.json and edit it")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def client(cfg):
    return artex.Artex(
        cfg["base_url"],
        cfg.get("username", "ARTEX"),
        artex.load_password(HERE),
    )


def norm_host(v):
    v = (v or "").strip().lower().rstrip(".")
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split(":")[0]
    return v if HOST_RE.match(v) else ""


# ---------------------------------------------------------------- import
def cmd_import(cfg, args):
    xl = cfg.get("excel", {})
    path = args.xlsx or xl.get("path")
    if not path or not os.path.exists(path):
        sys.exit(f"spreadsheet not found: {path}")

    rows = list(xlsx.rows(path, xl.get("sheet")))
    if not rows:
        sys.exit("spreadsheet has no rows")

    header = [c.strip().lower() for c in rows[0]]
    dom_name = xl.get("domain_col", "domain").lower()
    sub_name = xl.get("subdomain_col", "subdomain").lower()
    try:
        di, si = header.index(dom_name), header.index(sub_name)
    except ValueError:
        sys.exit(f"header {header} has no '{dom_name}'/'{sub_name}' column "
                 f"— set excel.domain_col / excel.subdomain_col in config.json")

    inv, skipped, mismatched = defaultdict(set), 0, 0
    for r in rows[1:]:
        dom = norm_host(r[di]) if di < len(r) else ""
        sub = norm_host(r[si]) if si < len(r) else ""
        if not dom:
            skipped += 1
            continue
        if sub:
            # a subdomain that is not under its stated domain would silently widen
            # the task's authorised scope, so it is reported rather than accepted
            if sub != dom and not sub.endswith("." + dom):
                mismatched += 1
                continue
            inv[dom].add(sub)
        else:
            inv.setdefault(dom, set())

    out = {d: sorted(s) for d, s in sorted(inv.items())}
    with open(INVENTORY, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    total_subs = sum(len(v) for v in out.values())
    print(f"domains: {len(out)}   subdomains: {total_subs}")
    if skipped:
        print(f"  {skipped} rows skipped (no usable domain)")
    if mismatched:
        print(f"  {mismatched} rows skipped (subdomain not under its domain)")
    print(f"wrote {INVENTORY}")

    if args.with_companies:
        a = client(cfg)
        name = cfg.get("company_name") or "Group"
        existing = {c.get("name"): c.get("id") for c in a.list_companies()}
        cid = existing.get(name) or a.create_company(name).get("id")
        print(f"company '{name}' id={cid}; adding {len(out)} domain scopes")
        for i, d in enumerate(out, 1):
            try:
                a.add_company_scope(cid, "domain", d)
            except artex.ArtexError as e:
                print(f"  scope {d}: {e}")
            if i % 50 == 0:
                print(f"  ...{i}/{len(out)}")
    return 0


# ---------------------------------------------------------------- setup
def cmd_setup(cfg, _args):
    a = client(cfg)
    limit = int(cfg.get("concurrency_limit", 2))
    a.set_concurrency(True, limit)
    print(f"task concurrency: enabled, limit={limit}")
    print("  tasks beyond the cap queue and auto-start as slots free")
    return 0


# ---------------------------------------------------------------- cycle
def round_name(cfg, explicit):
    if explicit:
        return explicit
    return f"{cfg.get('round_prefix', 'round')}-{date.today().isoformat()}"


def cmd_cycle(cfg, args):
    if not os.path.exists(INVENTORY):
        sys.exit("no inventory.json — run `fleet.py import` first")
    inv = json.load(open(INVENTORY, encoding="utf-8"))
    a = client(cfg)
    rnd = round_name(cfg, args.round)

    cats = {c.get("name"): c.get("id") for c in a.list_categories()}
    cat_id = cats.get(rnd)

    # A round can now run for days (3h per task), so the weekly timer can fire
    # while the previous one is still working through the queue. Stacking a
    # second round on top would double the queue and starve both.
    prefix = cfg.get("round_prefix", "round")
    round_ids = {cid for nm, cid in cats.items() if nm and nm.startswith(prefix)}
    all_tasks = a.list_tasks()
    stale = [t for t in all_tasks
             if t.get("category_id") in round_ids
             and t.get("category_id") != cat_id
             and t.get("status") not in ("done", "timeout", "failed")]
    if stale and not args.force:
        by_cat = Counter(t.get("category_id") for t in stale)
        names = {cid: nm for nm, cid in cats.items()}
        print(f"REFUSING: {len(stale)} tasks from an earlier round are still pending:")
        for cid, n in by_cat.most_common():
            print(f"  {names.get(cid, cid)}: {n} unfinished")
        print("Let it drain, or re-run with --force to queue this round anyway.")
        return 1

    if cat_id is None and not args.dry_run:
        cat_id = (a.create_category(rnd) or {}).get("id")
    print(f"round '{rnd}' (category id={cat_id})")

    # idempotent: a domain already carrying a task in this round is left alone,
    # so re-running after an interruption resumes instead of duplicating
    done = {t.get("name") for t in all_tasks
            if t.get("category_id") == cat_id and t.get("name")}
    todo = [d for d in inv if d not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"domains: {len(inv)} total, {len(done)} already in this round, {len(todo)} to create")
    if args.dry_run:
        for d in todo[:10]:
            print(f"  would create: {d} (+{len(inv[d])} subdomains)")
        if len(todo) > 10:
            print(f"  ... and {len(todo)-10} more")
        return 0

    import time
    delay = float(cfg.get("create_delay_ms", 200)) / 1000.0
    settle_timeout = float(cfg.get("settle_timeout_sec", 90))
    # ARTEX only counts a task against the concurrency cap once it is "ready",
    # which needs a seed + an LLM goal decomposition. Creating the next task
    # before that lands leaves the cap unenforced, so the first few tasks get
    # admitted together and one can end up holding a slot without ever running.
    # Wait for each task to settle until ARTEX starts queueing; from that point
    # the backlog rule queues everything, so the rest can go at full speed.
    settled = False
    tmo = int(cfg.get("timeout_seconds", 1800))
    hb = int(cfg.get("plan_heartbeat_seconds", 600))
    created = 0
    for d in todo:
        subs = inv[d]
        desc = cfg.get("description_template", "Scheduled assessment of {domain}").format(
            domain=d, count=len(subs))
        goal = cfg.get("goal_template",
                       "Assess {domain} and its {count} known subdomains. Report only "
                       "exploitable findings, each with reproducible evidence. Stay "
                       "strictly inside the listed scope.").format(domain=d, count=len(subs))
        try:
            t = a.create_task(d, desc, goal, cat_id, tmo, hb)
        except artex.ArtexError as e:
            print(f"  {d}: create failed: {e}")
            continue
        tid = t.get("id") if isinstance(t, dict) else None
        if not tid:
            print(f"  {d}: created but no id in response")
            continue
        assets = [{"type": "root_domain", "domain": d}]
        assets += [{"type": "subdomain", "domain": s} for s in subs if s != d]
        rejected = 0
        for i in range(0, len(assets), 200):  # chunked: some domains carry hundreds
            try:
                rejected += len(a.insert_assets(tid, assets[i:i + 200]))
            except artex.ArtexError as e:
                print(f"  {d}: asset chunk {i}: {e}")
        if rejected:
            # a rejected asset is a host that is NOT in the task's scope
            print(f"  {d}: {rejected}/{len(assets)} assets rejected — scope is short")
        created += 1
        if not settled:
            deadline = time.time() + settle_timeout
            while time.time() < deadline:
                time.sleep(2)
                try:
                    cur = a.get_task(tid) or {}
                except artex.ArtexError:
                    break
                if cur.get("queued"):
                    settled = True  # cap is now biting; the rest will queue
                    print(f"  cap reached at task #{tid} — remaining tasks will queue")
                    break
                if cur.get("status") == "running":
                    break  # holds a real slot; keep going without settling
        elif delay:
            time.sleep(delay)
        if created % 25 == 0:
            print(f"  ...{created}/{len(todo)} tasks created")
    print(f"created {created} tasks in round '{rnd}'")
    return 0


# ---------------------------------------------------------------- status
def cmd_status(cfg, args):
    a = client(cfg)
    rnd = round_name(cfg, args.round)
    cats = {c.get("name"): c.get("id") for c in a.list_categories()}
    cid = cats.get(rnd)
    tasks = [t for t in a.list_tasks() if cid is None or t.get("category_id") == cid]
    by = Counter(t.get("status", "?") for t in tasks)
    print(f"round '{rnd}': {len(tasks)} tasks")
    for k, v in by.most_common():
        print(f"  {k:<10} {v}")
    q = sum(1 for t in tasks if t.get("queued"))
    if q:
        print(f"  (of these, {q} are queued behind the concurrency cap)")
    return 0


def cmd_doctor(cfg, args):
    """A task that is not queued but still 'created' holds a concurrency slot
    without running — it starves the queue until something re-triggers it."""
    a = client(cfg)
    tasks = a.list_tasks()
    stuck = [t for t in tasks
             if t.get("status") == "created" and not t.get("queued")]
    running = [t for t in tasks if t.get("status") == "running"]
    print(f"running: {len(running)}   holding a slot but not running: {len(stuck)}")
    for t in stuck:
        print(f"  #{t.get('id')} {t.get('name')}")
    if not stuck:
        return 0
    if not args.kick:
        print("re-run with --kick to pause/resume them and hand the slot back")
        return 0
    for t in stuck:
        tid = t.get("id")
        try:
            a.control(tid, "pause")
            a.control(tid, "resume")
            print(f"  kicked #{tid} {t.get('name')}")
        except artex.ArtexError as e:
            print(f"  #{tid}: {e}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("import"); p.add_argument("--xlsx"); p.add_argument("--with-companies", action="store_true")
    sub.add_parser("setup")
    p = sub.add_parser("cycle"); p.add_argument("--round"); p.add_argument("--limit", type=int); p.add_argument("--dry-run", action="store_true"); p.add_argument("--force", action="store_true", help="queue this round even if an earlier one is still pending")
    p = sub.add_parser("status"); p.add_argument("--round")
    p = sub.add_parser("doctor"); p.add_argument("--kick", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    return {"import": cmd_import, "setup": cmd_setup, "cycle": cmd_cycle,
            "status": cmd_status, "doctor": cmd_doctor}[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
