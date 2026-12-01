---
name: threat-model
description: Invoke at the start of a target (after recon) or when planning which intents to try next. Classifies the application type, maps actors/assets/trust boundaries, and turns them into a prioritised list of attack hypotheses using app-type threat profiles, lifecycle phases and third-party integration risks.
---

# Threat model (web x-ray)

Goal: before spraying payloads, decide **where the high-impact bugs most likely are**, and produce
ranked, testable hypotheses. Keep it short and concrete — the output feeds the next intents.

## Step 1 — Classify the application

From recon (pages, API paths, JS bundles, docs, pricing page, sign-up flow), pick one or more types
(hybrids are common):

| Signal | Type |
|---|---|
| wallet, balance, top-up, withdraw, transfer, KYC, OTP on payment | Fintech / wallet / payments |
| cart, checkout, coupon, order, shipping, refund, seller | E-commerce / marketplace |
| org, workspace, team, invite, seat, plan, billing, SSO | Multi-tenant SaaS |
| chat, support bot, assistant, `/completions`, tools, file Q&A | Chat support / AI assistant |
| login, OAuth, SSO, SAML, `/authorize`, `/token`, MFA | Identity / auth provider |
| upload, media, document, preview, convert, share link | Content / file platform |
| booking, ticket, seat, voucher, loyalty points, referral | Booking / loyalty / promotions |
| admin, CMS, dashboard, internal tools exposed | Admin / back-office surface |

Then read the matching profiles in `${SKILL_DIR}/references/app-profiles.md`
(`cat` it and jump to the type's section).

## Step 2 — Map actors, assets and trust boundaries

- **Actors:** guest, registered user, verified user, paying user, org member/admin, seller,
  support/staff, super admin, third-party services (webhooks, IdP, payment gateway).
- **Assets:** PII, credentials/sessions/API keys, money/credits/points, other tenants' data,
  internal network, server execution, admin functions.
- **Trust boundaries:** browser ↔ API, API ↔ internal services, tenant ↔ tenant, user ↔ admin,
  app ↔ third parties (payment, IdP, storage, LLM), mobile app ↔ API (often weaker).

## Step 3 — Lifecycle phases

For each important object (account, org, order, subscription, file, conversation), walk the phases
in the "Lifecycle" section of the reference: creation/onboarding → steady state → change
(email/role/plan/owner) → recovery → deletion/offboarding. Bugs cluster at transitions.

## Step 4 — Integrations

List every third party the app trusts and apply the "Integrations" section of the reference
(webhooks, OAuth/SSO, payment gateways, storage/CDN, email/SMS OTP, LLM tools).

## Step 5 — Output: ranked hypotheses

Produce at most ~10 hypotheses, highest expected impact × likelihood first:

```
H1 | type: e-commerce | asset: money | actor: registered user
hypothesis: refund endpoint trusts client-side amount after partial cancellation
where: POST /api/orders/{id}/refund, POST /api/orders/{id}/cancel-item
test: lens=invariant (round-trip), compare refund vs paid with two items + coupon
```

Each hypothesis must name the endpoint/feature, the asset, the actor, and the first test. Use the
`hunting-lenses` skill to pick the lens; record hypotheses as intents/hints for workers.
Point workers at the specialised skills when they fit: many endpoints known → `guard-consistency`;
limits / one-shot actions → `race-conditions`; tokens, OTP, links, signatures → `replay-analysis`.

**Engine selection by app type** (skip what has no surface — say "N/A" and move on):

| Type | Value / economic | Access control | State integrity |
|---|---|---|---|
| Fintech / e-commerce / loyalty | full | full | full |
| Multi-tenant SaaS | lite | full | full |
| Chat / AI assistant | lite | full | lite |
| Identity provider | — | full | full |
| Content / file platform | — | full | lite |

*Lite* = test only the top hypothesis of that dimension.
Respect the task scope and rules: no destructive actions, no real customers' data.

---
*Structure adapted for web applications from pashov/skills x-ray (threat profiles, temporal and
composability analysis), MIT licence.*
