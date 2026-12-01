# Application threat profiles

Each profile lists the assets attackers want, the highest-yield hypotheses, and the
`hunting-lenses` lens that tests them. Start with the hypotheses marked ★.

## Fintech / wallet / payments
- Assets: balances, payouts, linked cards/banks, KYC documents, transaction history.
- ★ Race on withdraw/transfer/redeem (parallel requests on one balance) — invariant.
- ★ Amount/currency tampering between quote and execution; negative or fractional amounts;
  rounding in currency conversion repeated many times — boundary, invariant.
- ★ Transfer/receipt/statement IDOR (`/transactions/{id}`, PDF statements) — trust-gap, asymmetry.
- OTP/PIN for payment: reuse, no attempt limit, bound to the wrong transaction, skipped on the
  mobile API — flow-gap, asymmetry.
- KYC state: unverified/pending accounts that can already transact; KYC docs readable by others.
- Payment-gateway callbacks forgeable or replayable — flow-gap.

## E-commerce / marketplace
- Assets: orders, payments, refunds, vouchers, seller payouts, customer PII/addresses.
- ★ Price/quantity/discount tampering in cart vs checkout re-pricing — asymmetry, boundary.
- ★ Coupon/voucher/gift-card reuse, stacking, race, applying to excluded items — invariant.
- ★ Refund > paid (partial cancel, coupon in refund base, refund to a different method) — invariant.
- Order/invoice/address IDOR; seller accessing other sellers' orders or buyers' PII — trust-gap.
- Checkout step skipping; paid status from client redirect — flow-gap.
- Seller self-dealing: buy own items for points/rewards, manipulate reviews — trust-gap.

## Multi-tenant SaaS
- Assets: other tenants' data, admin of other orgs, billing, API keys, SSO configuration.
- ★ Cross-tenant IDOR via ids, `X-Tenant`/subdomain swap, exports, search, webhooks — trust-gap.
- ★ Invite flow: accept an invite for another email, escalate the role in the accept request,
  reuse a revoked invite, join via domain-claim without verification — flow-gap, trust-gap.
- ★ Removed/demoted members keep access (API keys, sessions, shared links, OAuth apps) — asymmetry.
- Plan/seat limits bypass via import, API, or race; downgrade keeps paid features — invariant.
- SSO/SCIM misbinding: link an IdP to another org, JIT provisioning into the wrong tenant.
- Mass assignment of `role`, `org_id`, `is_admin`, `plan` on update/register — boundary.

## Chat support / AI assistant
- Assets: other users' conversations and tickets, attachments, internal KB, tool actions, staff
  identity, system prompt and secrets.
- ★ Conversation/ticket/attachment IDOR (`/conversations/{id}`, upload URLs) — trust-gap.
- ★ Prompt injection → tool misuse (the bot fetches URLs → SSRF; reads files/DB → data leak;
  acts as the user or staff → confused deputy); indirect injection through documents, web pages,
  emails or tickets the bot later reads — flow-gap, first-principles.
- ★ Stored XSS in chat messages, names, file names, markdown/HTML rendering in the agent console
  (an attack on staff) — boundary.
- Bot leaking other users' data from shared context/memory/RAG index; unauthenticated widget APIs
  that return session or user data.
- Handover to a human agent: impersonate staff, inject into the staff view, read the queue.

## Identity / auth provider
- Assets: sessions, refresh tokens, MFA factors, password reset, account linking.
- ★ Password reset: token leakage (Referer, response, host header injection), reuse, no expiry,
  token for user A applied to user B — flow-gap, boundary.
- ★ OAuth/OIDC: `redirect_uri` validation, `state` missing (login CSRF), code reuse, account
  linking by unverified email, `id_token` audience not checked — flow-gap.
- ★ MFA bypass: skip the MFA step by calling the post-login API directly, MFA not enforced on the
  mobile/legacy API, remember-device token reusable, OTP brute force without lockout — asymmetry.
- JWT: `alg` confusion, weak secret, `kid` injection, claims trusted without verification, no
  revocation after logout/password change.
- Email/phone change without re-verification → takeover via reset; case/Unicode duplicates.

## Content / file platform
- Assets: private files, share links, preview/convert pipeline, storage buckets.
- ★ Share-link guessing/enumeration, links valid after revoke or after the owner left — invariant.
- ★ Upload → stored XSS (SVG/HTML), XXE (DOCX/XLSX/SVG), SSRF/LFI in converters/thumbnailers,
  zip-slip — boundary.
- Direct object storage URLs (S3/GCS) that are public or signed for too long.

## Booking / loyalty / promotions
- Assets: points, vouchers, referral rewards, limited inventory.
- ★ Referral/sign-up bonus farming (self-referral, email aliases, race) — trust-gap, invariant.
- ★ Points earn/redeem round-trips (earn on order, keep after refund) — invariant.
- Holding inventory without paying (hold → cancel loop as DoS); price lock abuse.

## Admin / back-office surface
- ★ Admin routes reachable with a user session or with no auth (`/admin/api/*` behind only a UI
  guard) — asymmetry.
- ★ Stored input from users rendered in admin views (blind XSS) — boundary.
- Debug/actuator/metrics/swagger endpoints, default credentials, verbose errors with secrets.

---

# Lifecycle (temporal) analysis

Bugs cluster at **transitions**. For each key object, test what happens at each phase:

1. **Creation / onboarding** — registration with an existing email in a different case/Unicode;
   pre-account takeover (attacker registers victim's email unverified, victim later signs up via
   SSO and merges); default roles/plans; first user of a new org gets admin over existing data.
2. **Steady state** — normal CRUD with horizontal/vertical authorization checks.
3. **Change** — email/phone change (re-verify? old reset tokens revoked?), role change (sessions
   and keys revoked?), plan change (features and limits updated?), ownership transfer (old owner
   loses access?), price change mid-checkout.
4. **Recovery** — password reset, MFA reset, account recovery by support (social engineering via
   the support chat), unlock after lockout.
5. **Deletion / offboarding** — deleted user's sessions, API keys, shared links, files still
   reachable; re-registering the same email inherits old data; deleted org's data still in exports.

# Integrations (composability)

| Integration | Questions |
|---|---|
| Payment gateway | Is "paid" decided server-side from a verified callback? Signature, amount, currency and order id all checked? Replay protected? |
| Webhooks (in) | Authenticated? Bound to this tenant/order? Idempotent? |
| Webhooks / URL fetch (out) | SSRF to internal IPs/metadata? Redirect following? |
| OAuth / SSO / SAML | redirect_uri, state, nonce, audience, verified email, account-linking rules |
| Email / SMS OTP | Single use? Bound to the action and user? Expiry? Attempt limit? Sent to an attacker-changed address? |
| Object storage / CDN | Public buckets, long signed URLs, cache keys that mix users (web cache deception) |
| LLM / AI tools | Which tools can the model call, with whose authority? Can user-controlled content reach the prompt? |
| Analytics / third-party JS | Tokens or PII in URLs sent to third parties (Referer, query strings) |
