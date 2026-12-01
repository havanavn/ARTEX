# Asymmetry lens

The bug is not in one wrong line; it is in what is **missing or different between two places
that should match**. Developers copy a handler, then forget to copy one check.

## Step 1 — Enumerate every pair (this list is your work plan)

- **Operation pairs:** create ↔ read ↔ update ↔ delete, upload ↔ download, export ↔ import,
  invite ↔ accept ↔ revoke, follow ↔ unfollow, lock ↔ unlock, enable ↔ disable 2FA,
  subscribe ↔ cancel, add-to-cart ↔ checkout ↔ refund.
- **Channel pairs:** web UI API ↔ mobile API ↔ public API ↔ GraphQL ↔ websocket;
  `/api/v1/` ↔ `/api/v2/`; JSON ↔ form-encoded ↔ XML body of the same route.
- **Variant pairs:** single ↔ bulk/batch, user `X` ↔ admin `forceX`, sync ↔ async/job,
  normal ↔ "preview"/"dry-run"/"draft", owner view ↔ shared-link view, logged-in ↔ guest checkout.
- **Branch pairs inside one endpoint:** first-time ↔ repeat, empty ↔ non-empty list, own
  resource ↔ other's resource, free plan ↔ paid plan, verified ↔ unverified account.

For each pair note both method+path.

## Step 2 — Check diff

For each pair, list what each side enforces and diff it:

1. Authentication required? Which role? Ownership / tenant check?
2. Input validation (type, length, allowed values, ownership of referenced ids).
3. Business checks (plan limits, quotas, verification state, payment state).
4. Side effects (audit log, email, counter update, cache invalidation, token revocation).

Surface:
- Check present in A, missing in B → use B (classic: `GET /orders/{id}` checks owner,
  `GET /orders/{id}/invoice.pdf` does not).
- Side effect on one side only → state desync (password change revokes web sessions but not
  mobile refresh tokens; disabling a user does not revoke API keys).
- Field writable in one channel but read-only in the other (mass assignment on PATCH but not on
  POST, `role` accepted in bulk import).

## Step 3 — Read/write lifecycle of a field

For each sensitive field (`role`, `owner_id`, `tenant_id`, `price`, `balance`, `email`,
`email_verified`, `status`):
- Find **all writers** (profile update, admin panel, import, SSO sync, webhook). Use the
  weakest one.
- Find **all readers** (responses, exports, search, autocomplete, notifications). Exposure in
  one reader = leak, even if the main view masks it.

## Step 4 — Admin variants

Admin endpoints are under-tested because "only admins call them". For each admin action that
mirrors a user action, try it as a low-privilege user, as a user of another tenant, and via the
other channel. Check if a user can race the admin action (e.g. buy at the old price while the
admin changes it).

## Step 5 — Bad symmetry

Over-restrictive mirrored checks that block legitimate flows can create DoS on other users
(e.g. a username reserved forever after a cancelled signup, a voucher consumed by a failed order).

## Proof fields

`pair`: which pair you compared · `asymmetry`: the check/side-effect present on one side and
missing on the other · `proof`: side-by-side requests/responses showing it.
