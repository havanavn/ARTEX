---
name: finding-validation
description: Invoke BEFORE calling report_finding, when retesting or judging a reported vulnerability, or when writing/rewording a finding report. Runs four gates (attack execution, reachability, unprivileged trigger, impact), assigns confidence, decides FINDING vs LEAD vs reject, and gives the plain-English writing rules for titles and summaries.
---

# Finding validation

Every candidate passes **four sequential gates**. Fail a gate → **REJECT** or **DEMOTE to lead**
(record with `add_hint`, not `report_finding`). Later gates are not evaluated after a failure.

You are not defending the application. The gates check that the claimed attack **actually fires
end to end**, in this deployment, with real traffic. Only something that interrupts the attack
between the attacker's request and the harm disqualifies it.

## Gate 1 — Attack execution

Replay the full attack path from the attacker's request to the harm. Read every response on the
way. Confirm no control interrupts it (authorization error, CSRF token, signature check, WAF block,
the action silently no-ops, the "leaked" data is actually the attacker's own or public/demo data).
- A specific control interrupts it (quote the request and response that show it) → **REJECT**
  (or **DEMOTE** if a related weakness remains).
- The interruption is speculative ("the user would probably notice", "ops would see it in
  logs") → clears.
- Never accept a 200 status by itself: compare the response body against a baseline / negative
  control (unauthenticated, wrong id, benign payload). WAFs and SPAs return 200 for errors.

## Gate 2 — Reachability

The vulnerable state exists in the live deployment.
- Impossible without conditions that cannot occur (feature disabled, endpoint unreachable from the
  internet, staging-only host out of scope) → **REJECT**.
- Requires privileged or internal access outside normal use → **DEMOTE**.
- Reachable through normal use (any registered user, any guest, any org member) → clears.

## Gate 3 — Trigger

An unprivileged or lower-privileged actor triggers it.
- Only a trusted role (super admin, support staff) can trigger it, harming only what that role
  already controls → **REJECT**. Do not even emit a lead.
- Admin-only triggers clear **only** with a concrete unprivileged amplifier:
  - *access gap* — the "admin" endpoint is reachable by a normal user or another tenant's admin;
  - *race* — a user exploits the window while an admin change propagates;
  - *cross-tenant* — a tenant admin affects another tenant or the platform;
  - *stored payload* — a low-privileged user plants input that executes in an admin's context.
- Self-only effects (self-XSS, changing your own data) need a delivery vector to another victim
  (CSRF, shared link, stored content) or → **REJECT**.

## Gate 4 — Impact

Material harm to an identifiable victim (another user, tenant, or the business).
- No harm beyond the attacker's own account → **REJECT**.
- Trivial, non-compounding (a non-sensitive field, a counter off by one) → **DEMOTE**.
- Data of other users/tenants, account takeover, financial loss, privilege escalation, code
  execution, internal network access → **CONFIRMED**.

## Confidence and severity

Start at **100**, deduct: path only partly reproduced **−20**; impact bounded/non-compounding
**−15**; needs a specific but achievable state (victim must click, specific plan, timing) **−10**.
- ≥ 75 → `report_finding` with summary, evidence and fix.
- < 75 → `add_hint` as a lead (title, smells, which step is unproven).

**Never silently drop a high-impact candidate.** If the potential impact is account takeover,
cross-tenant data, money or code execution but confidence is below 75, record it as a lead with the
exact next test that would confirm or kill it, so another worker picks it up.

Severity follows demonstrated impact, never the bug class: an IDOR that leaks only a display name is
low; an "info leak" that exposes a session token is critical. Escalate to the worst variant you
actually proved; do not claim a variant you did not prove.

## Lead promotion

- **Echo:** the same root cause is confirmed on one endpoint → re-test the siblings; each one you
  reproduce is its own finding (or one finding listing all endpoints if the fix is the same).
- **Convergence:** two independent workers/intents flagged the same area → re-test with the
  combined evidence before dropping.
- **Partial path:** the only gap is one untested step that is reachable and unguarded → spend one
  focused attempt on that step before demoting.

## Do not report

Missing security headers, cookie flags, banner/version disclosure, clickjacking on pages without
sensitive actions, CSRF on logout/login, rate limiting without a concrete abuse, self-XSS without a
vector, "admin can do admin things", missing best practices, scanner output you did not reproduce,
theoretical issues with no request/response proof. Never access third-party customers' data beyond
the minimum needed to prove access (prefer your own second test account as the victim).

## Writing the finding (Simplified Technical English)

Applies to the title and the summary — **not** to endpoint paths, parameter names, payloads or
quoted responses, which stay exactly as observed.

1. One sentence, one idea. Summary first sentence ≤ 25 words.
2. Active voice, actor first: "Any logged-in user can read other users' invoices, because
   `GET /api/invoices/{id}` does not check the owner." — not "Invoices can be accessed…".
3. Simple present tense. Not "could potentially allow". If the path is uncertain it is a lead.
4. No `-ing` clauses that hide the actor ("Missing check allowing…" → "The endpoint has no check,
   so any user can…").
5. Keep articles (the, a, an). No telegraphic style.
6. Max three nouns in a row ("password reset token reuse issue" → "the app accepts a password
   reset token more than once").
7. Name what the attacker gets: data, money, account, role, code execution.

Evidence: numbered reproduction steps with the exact requests (or `traffic_refs` with roles
`baseline` → `proof` → `verification`), the observed response proving the impact, and the
negative control. Fix: one sentence naming the missing control and where it belongs.

---
*Gates, confidence model and report-language rules adapted for web/API testing from pashov/skills
(solidity-auditor judging.md and report-language.md), MIT licence.*
