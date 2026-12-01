---
name: hunting-lenses
description: Invoke when an endpoint/feature "looks clean", when known payloads found nothing, or before deciding an area has no bugs. Gives a senior-tester mindset (Feynman, Socratic, Inversion) and six attack lenses — asymmetry, boundary, invariant, flow-gap, trust-gap, first-principles — for business-logic, authorization and state bugs that scanners and payload lists miss.
---

# Hunting Lenses — finding the bugs with no name

Payload lists find the obvious bugs. High-impact bugs (IDOR chains, business-logic abuse, auth
bypass, broken state machines) come from **how you reason about the application**, not from
which payloads you know. This skill gives you the reasoning tools and a set of lenses. Pick the
lens that fits the surface in front of you; read its reference file only when you use it.

A finding is not real until you have **reproduced it with concrete requests and responses**.
You are an attacker, not a defender: when you find a bug, deepen it (more victims, lower
preconditions, chain it) — never argue yourself out of it.

## 1. Mindset tools (use them, do not write them in your output)

**Feynman test — always first.** Before you test a feature, explain in plain words what it does
for the business: "it moves the user's store credit to the order and marks the voucher used".
Where your explanation gets fuzzy ("it handles the voucher") you are hiding an assumption. That
is where the bug lives. Then ask: what if the credit is in another currency? what if the voucher
belongs to another user? what if the order is cancelled after?

**Socratic questioning.** For every check you observe (a 403, a validation error, a disabled
button), ask *why is it here, what does it assume, where else should it also be?* Drill two or
three "whys" deep. Example: the web UI hides "Delete" for viewers → why? role check → is it on
the server or only the UI? → the mobile API `/v2/` route has no check. Bug.

**Inversion.** Every clean path gets a backward pass. You know what the feature should do —
now ask "how do I make it NOT do that?" Read each response field and ask "what value slips past
the check?", read each step and ask "what state am I in just before this?"

| Moment | Tool |
|---|---|
| Opening any new feature/endpoint | Feynman (always) |
| A check / error you don't fully understand | Socratic |
| Everything returns 200 and looks right | Inversion |
| You found a bug | Amplify: chain it, more victims, cheaper preconditions |

## 2. The lenses

| Lens | Use when you see | Reference |
|---|---|---|
| **Asymmetry** | Paired operations (create/read/update/delete, export/import, invite/accept), user vs admin variants, web vs mobile vs API v1/v2, single vs bulk endpoints | `${SKILL_DIR}/references/asymmetry.md` |
| **Boundary** | Any input that crosses a trust boundary: IDs, amounts, file uploads, URLs, redirects, webhooks, imports, parsers | `${SKILL_DIR}/references/boundary.md` |
| **Invariant** | Money, credits, quotas, limits, coupons, stock, votes, seats, rate limits, "one per user" rules | `${SKILL_DIR}/references/invariant.md` |
| **Flow gap** | Multi-step flows: checkout, signup/verify, password reset, KYC, approvals, OAuth, async jobs, races | `${SKILL_DIR}/references/flow-gap.md` |
| **Trust gap** | Roles, tenants, organisations, invitations, sharing, impersonation, where *who may act* meets *who profits* | `${SKILL_DIR}/references/trust-gap.md` |
| **First principles** | Nothing named fits; custom logic; you have run out of ideas | `${SKILL_DIR}/references/first-principles.md` |

Read a reference with your shell tool, e.g. `cat ${SKILL_DIR}/references/asymmetry.md`.

Companion skills for specific mechanics: `guard-consistency` (endpoint × guard matrix across many
endpoints), `race-conditions` (limit overrun / TOCTOU, with a race script), `replay-analysis`
(OTP, reset links, JWT, signatures, webhooks).

**Mindset traps:** "standard feature" can behave non-standardly in this context; "admin is
trusted" — check what a compromised or lower admin can reach; "small value" compounds when
repeated or raced; "trusted third party" — verify what the app actually checks in its response.

## 3. Cross-surface rule

When one endpoint has a bug, **weaponize the pattern across every sibling**: same verb on other
resources, same resource through other channels (web, mobile API, GraphQL, export, websocket,
legacy `/v1/`), same parameter in other positions (query, body, JSON, header, cookie). A missed
repeat instance is a missed finding. Then escalate each finding to its worst variant (a
"harmless" info leak may hold the token that turns it into account takeover).

## 4. Output discipline

Two kinds of result:

- **FINDING** — a concrete, reproduced, unguarded path from attacker action to harm. Must have a
  proof: the exact requests and responses (or traffic ids), with the values that show the break.
  Validate it with the `finding-validation` skill, then record it with `report_finding`.
- **LEAD** — a real smell with an incomplete path (e.g. "export returns other tenants' ids, but I
  could not yet read their data"). Record it with `add_hint` saying which step is unproven.
  Prefer LEAD over silently dropping.

One root cause = one item. Different fixes = separate items. For every item state:
`lens`, `surface` (method + path / feature), `assumption broken`, `proof`.

---
*Methodology adapted for web/API testing from pashov/skills (solidity-auditor hacking agents and
senior-auditor SOP), MIT licence.*
