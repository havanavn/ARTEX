---
name: guard-consistency
description: Invoke after API recon / when many endpoints are known, to find missing authorization, ownership, tenant, CSRF, step-up/2FA, verification, plan or rate-limit checks. Builds an endpoint × guard matrix from observed traffic and flags endpoints that skip a guard the application applies to most of their siblings ("the app is its own specification").
---

# Guard consistency (the app is its own specification)

Do not compare the target with an external rulebook. Learn what the application **enforces on
itself**, then find the endpoints that break its own rule. If 9 of 10 endpoints that change an
order check the owner, the 10th is very likely a bug.

## Step 1 — Build the State Interaction Matrix

Group endpoints by the **resource / state they read or write** (order, user profile, org members,
balance, file, API key, settings). Sources: `traffic_search`, API recon output, JS bundles,
OpenAPI/GraphQL schema.

For each endpoint record: method + path, read or write, and which **guards** it shows:

| Guard | How to observe it |
|---|---|
| auth | request without session → 401/redirect? |
| ownership | same request with your second account's session on your first account's object → 403/404? |
| tenant | swap org/tenant id, header or subdomain → rejected? |
| role | as a lower role (member vs admin) → rejected? |
| CSRF / origin | request without CSRF token / with foreign `Origin` → rejected? |
| step-up / 2FA | sensitive change without re-auth or OTP → rejected? |
| verified state | as an unverified / KYC-pending / suspended account → rejected? |
| plan / quota | as a free-plan account or over the limit → rejected? |
| rate limit / captcha | repeated quickly → throttled? |
| input binding | server ignores client-sent `user_id`, `price`, `role`, `org_id`? |

Example matrix for resource `order`:

```
order (write)              auth  owner  tenant  csrf  2fa
PATCH /api/orders/{id}      ✓     ✓      ✓      ✓     -
POST  /api/orders/{id}/cancel ✓   ✓      ✓      ✓     -
POST  /api/orders/{id}/refund ✓   ✓      ✓      ✓     ✓
POST  /api/v1/orders/{id}/address ✓  ✗   ✗      ✗     -   ⚠
POST  /api/orders/bulk-update ✓   ✗      ✓      ✓     -   ⚠
```

## Step 2 — Infer the rule

For each resource and guard: `frequency = endpoints applying the guard / endpoints touching the
resource` (same read/write kind).

| Frequency | Meaning | Action |
|---|---|---|
| ≥ 80% | strong rule | every endpoint missing it is a high-priority suspect |
| 50–79% | weak rule | suspects worth testing |
| < 50% | no rule | do not infer; judge each endpoint on its own |

Composite rules matter too: "role=admin AND 2FA" for settings changes, "owner OR shared" for files.

## Step 3 — Find the anomalies

`V = endpoints touching the resource − endpoints applying the rule`. Typical members of V: legacy
`/v1/` routes, mobile-only routes, bulk/batch and export endpoints, GraphQL mutations, websocket
messages, "internal" or debug endpoints, newly added features, admin "force" variants.

## Step 4 — Privilege overlay (remove legitimate bypasses)

Compare only within the same privilege tier: a public endpoint must follow the rules of other
public endpoints; admin endpoints must be consistent with other admin endpoints. Legitimate
exceptions: login/register/reset entry points, public share links by design, webhooks
authenticated by signature, health checks. Flag a bypass only when it is inconsistent within its tier.

## Step 5 — Prove it

A matrix gap is a hypothesis, not a finding. For each suspect: send the request with the guard
violated (second account, other tenant, no CSRF token, no OTP) and show the state change or the
data returned, next to the sibling endpoint that correctly rejects the same violation. That
side-by-side pair is the proof. Validate with `finding-validation`.

Report fields: `resource`, `guard`, `frequency` (e.g. 9/10 write endpoints check ownership),
`bypassing endpoint`, `sibling that enforces it`, `proof`.

---
*Adapted for web/API testing from QuillShield semantic-guard-analysis (MIT licence).*
