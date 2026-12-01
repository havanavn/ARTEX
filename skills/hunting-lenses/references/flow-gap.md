# Flow-gap lens

Hunt bugs that only appear when you reason about **control flow, external touchpoints and the
feature's purpose at the same time**. If one lens alone (a missing check, a bad payload) explains
the bug, it belongs to another lens — this one is for bugs that need the combination.

## Seams

**Seam 1 — flow × integration.** Each step is correct, but a third-party response (payment
gateway, OAuth/SSO provider, SMS/email OTP, webhook, storage, LLM) derails the flow.
Examples: the app marks an order paid from the browser redirect (`?status=success`) before the
server-side webhook confirms it; the OAuth callback trusts `email` from an unverified provider
account; the webhook is accepted for an order of another user or a different amount.

**Seam 2 — integration × purpose.** A call that is safe by itself defeats the feature's promise.
Examples: "only verified emails can join this org" but SSO login with an unverified IdP email
skips the check; "the link expires in 24h" but the CDN caches the file forever.

**Seam 3 — flow × purpose.** Every step completes without error, but the end state contradicts the
purpose. Examples: skip step 2 of 3 (go from `/checkout/address` straight to `/checkout/confirm`);
replay step 3 after step 1 changed; KYC "pending" users can already withdraw; a password reset
token issued before the email change still works after it.

**Seam 4 — three-way.** A flow calls an integration whose result sends it down a branch that
violates the purpose (a failed payment callback branch that still grants the subscription).

## What to try in every multi-step flow

1. Draw the state machine: states, transitions, which request performs each, what each checks.
2. **Skip** a step, **repeat** a step, **reorder** steps, **go back** after a later step.
3. **Swap identifiers between steps** (start with your cart, confirm with another user's order
   id; start reset for your email, finish with victim's user id).
4. **Race** two transitions from the same state (confirm + cancel, two redemptions).
5. **Act between steps** — change price/plan/email/role while the flow is pending.
6. **Forge the integration leg** — call the callback/webhook endpoint directly, tamper signed
   fields, replay an old callback, send it for another order.
7. Check that async jobs (export, report, email) re-check authorization when they *run*, not only
   when they were queued.

## Discipline

Each finding names the trace (the request sequence), the integration involved, and the business
promise the end state breaks. Prove it with the actual traffic.

## Proof fields

`seam` · `trace`: step → integration interaction → end state · `violated_promise` · `proof`.
