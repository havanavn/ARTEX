---
name: replay-analysis
description: Invoke when the target uses one-time or signed artifacts — OTP, password-reset / magic / verification links, invite tokens, JWT / refresh tokens, OAuth code / state, SAML assertions, signed URLs, webhook or payment-callback signatures, idempotency keys, CSRF tokens. Tests reuse, cross-context use, missing binding and missing expiry.
---

# Replay analysis (tokens, signatures, one-time artifacts)

A token or signature is safe only if it is **single-use, bound to its context, and expires**. The
smart-contract replay taxonomy maps directly to web artifacts.

## 1. Inventory the artifacts

From traffic and emails/SMS (use `fetch_temp_mail` for test accounts): OTP codes, reset links,
magic-login links, email-verification links, invite links, JWT access tokens, refresh tokens,
session cookies, OAuth `code`/`state`/`nonce`, SAML responses, pre-signed storage URLs, download
links, webhook/callback signatures, payment return parameters, idempotency keys, CSRF tokens,
API keys, "remember this device" tokens.

## 2. Replay types

| Type | Question | Web tests |
|---|---|---|
| **Same-context replay** (missing nonce) | Can the artifact be used twice? | Use the reset link / OTP / invite / OAuth code / magic link a second time; resend a payment callback; resend a request with the same idempotency key but changed body |
| **Cross-context replay** (missing domain binding) | Is it bound to *who* and *what*? | OTP issued for action A (login) accepted for action B (withdraw, change email); token for user A accepted with user B's id in the body; invite for email A accepted by account B; JWT from staging/other app accepted (`aud`/`iss` not checked); token of tenant A on tenant B |
| **Cross-service replay** (missing verifier binding) | Does another service accept it? | Mobile-app token on web admin API, SSO token of one client on another client, webhook signed for one endpoint replayed to another |
| **Sequence / attempt skip** (nonce skip) | Can counters be bypassed? | OTP attempt limit reset by requesting a new OTP, by parallel guesses (`race-conditions`), by changing case/format of the identifier; older OTPs still valid after a new one is issued |
| **Expiry not enforced** | Does it die when it should? | Reset link after 24h / after use / after password change; JWT after logout or password change (no revocation); refresh token after rotation; pre-signed URL long expiry; old session after 2FA enable; magic link after email change |
| **Signature not checked / weak** | Is the signature real? | Strip the signature, change `alg` to `none`/HS256-with-public-key, change a signed field (amount, order id) and keep the old signature, webhook without timestamp → replay old events |

## 3. Binding checklist (what a correct artifact carries)

| Protection | Stops |
|---|---|
| single use / server-side state (consumed flag, rotation) | same-context replay |
| bound to user id + purpose/action + target (email, order id) | cross-context replay |
| audience / issuer / client id checked | cross-service replay |
| attempt counter bound to the user, not to the OTP instance | attempt skip |
| short expiry + revocation on logout / password / email / role change | expired replay |
| signature over all security-relevant fields + timestamp tolerance | tampering and old webhook replay |

Missing any row is a hypothesis to test.

## 4. Proving it

- Use only your own accounts; for cross-user tests the victim is your second test account.
- Show the first use (success), the replay (success when it should fail), and a control where the
  application correctly rejects (e.g. a garbage token → 400). Record times for expiry tests.
- Impact: what the replay grants — account takeover, re-used discount/credit, unauthorised payment
  state, persisted access after logout/password change.
- Validate with `finding-validation`. "Token valid for 7 days" alone is not a finding; "token still
  works after password change, so a stolen token survives the victim's recovery" is.

---
*Replay taxonomy adapted from QuillShield signature-replay-analysis (MIT licence).*
