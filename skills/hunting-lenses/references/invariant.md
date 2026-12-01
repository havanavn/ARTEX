# Invariant lens

Map what **must stay true**, find the path that violates it, then extract value from the broken
state.

## Step 1 — Map the invariants

- **Conservation:** wallet balance = deposits − withdrawals − spend; stock ≥ 0; credits issued =
  credits used + remaining; refund ≤ amount paid.
- **Uniqueness / one-shot:** one voucher use per user, one trial per account/card/device, one vote,
  one referral bonus per invitee, OTP/reset token single-use, invitation single-use.
- **Caps / quotas:** seats per plan, API rate limits, upload size, free-tier limits, max
  withdrawal per day, max items per cart.
- **Couplings:** when X changes Y must change (email change → re-verify; role removed → sessions
  and API keys revoked; plan downgraded → features disabled; order cancelled → voucher/stock
  restored *once*).
- **View vs write:** the price/total shown at preview equals the amount charged; the quota shown
  equals the quota enforced.

### Invariant types (use them as a checklist)

| Type | Shape | Web example |
|---|---|---|
| Sum | total = Σ parts | cart total = Σ line items − discounts; org seat count = Σ members |
| Conservation | A + B = constant across a move | transfer: sender −x, receiver +x; points earned − spent = balance |
| Ratio | A = k × B | price × qty = line total; currency conversion; tax rate |
| Monotonic | only goes one way | order status never returns from `refunded` to `paid`; version/nonce only grows; used-voucher count never drops |
| Synchronisation | when A changes, B changes | email change ↔ verified=false; role removal ↔ sessions/API keys revoked |

### Infer invariants from snapshots (when you cannot read the code)

1. Pick observable counters (balance, points, quota used, seat count, stock, voucher uses, list
   counts) and read them through the API.
2. Snapshot → perform one action → snapshot. Record the delta of every counter.
3. Repeat for each action that touches the same counters. If two counters always move together
   with the same ratio, that is an invariant; an action where they diverge is your suspect.
4. Only a violation that **persists after the request completes** counts; an error response that
   rolls everything back is not a break.

## Step 2 — Break each invariant

- **Round-trips:** buy → refund → is the refund larger than paid (discount applied to the refund
  base, currency conversion, partial refund repeated)? Add credit → cancel → keep both?
- **Race the one-shot:** fire N parallel requests (same voucher, same withdrawal, same OTP, same
  invite) — single-packet / last-byte sync. Count how many succeeded.
- **Path divergence:** two routes to the same outcome with different checks (apply voucher at cart
  vs at checkout, upgrade via UI vs via billing webhook) — take the cheaper one.
- **Order dependence:** A then B vs B then A (apply coupon then change quantity; change currency
  after price lock).
- **Cap bypass on secondary paths:** the limit is checked on `create` but not on `import`, `clone`,
  `restore`, `transfer`, `update quantity`.
- **Timer reset:** an action that resets a cooldown/lockout/expiry (resend OTP resets attempt
  counter, profile edit extends a trial).
- **Mid-flight config change:** price/plan/role changed while a checkout or job is in progress —
  which value is used at settlement?
- **Degenerate states:** zero balance, last seat, first user of a new tenant, deleted-then-recreated
  account with the same email (inherits old data/permissions?).

## Step 3 — Construct the exploit

State: initial state needed → requests that break the invariant → request that extracts value →
who loses (the business, another user, another tenant).

## Proof fields

`invariant`: the rule you broke · `violation_path`: minimal request sequence ·
`proof`: values before and after (balances, counts, statuses).

Never run destructive or high-volume actions against real third-party data; use your own test
accounts and the smallest amounts that prove the break.
