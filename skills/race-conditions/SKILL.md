---
name: race-conditions
description: "Invoke for any limit or one-shot action — vouchers, gift cards, withdrawals/transfers, likes/votes, invites, trials, referral bonuses, OTP attempts, stock/seat limits — or any check-then-act flow. Web equivalent of reentrancy: TOCTOU, limit overrun, cross-endpoint and multi-step races, with a last-byte-sync script that goes through the recording proxy."
---

# Race conditions (the web's reentrancy)

Smart-contract reentrancy is "state is used after the check but before the update". On the web the
same bug is a **race window**: the server checks (balance ≥ x, voucher unused, attempts < 5) and
updates later; parallel requests all pass the check before any update lands.

## 1. Find candidates

Any action guarded by "only once" or "only up to N", and any flow with a check and a later write:
- redeem voucher / gift card / promo / referral bonus, claim reward, start trial
- withdraw, transfer, pay with balance/points, refund, cancel-and-refund
- vote / like / rate / follow counters, poll answers
- invite accept, seat assignment, team member limit, plan quota
- OTP / 2FA / password attempts (attempt counter), CAPTCHA tokens, rate limits
- email change / verification, password reset, account linking (two states at once)
- file upload + processing (use before scan), checkout with stock limit

## 2. Variants (map from the reentrancy taxonomy)

| Variant | Web form | Example |
|---|---|---|
| Single-endpoint (classic) | N identical requests overrun a limit | redeem the same coupon 10 times |
| Cross-endpoint (cross-function) | two endpoints share state; each checks, neither locks | `POST /withdraw` + `POST /transfer` on one balance; `apply-coupon` + `checkout` |
| Cross-service (cross-contract) | state split between services/queues/caches | payment service marks paid while order service still reads "unpaid"; async worker processes a job twice |
| Stale read (read-only) | a read path uses a value mid-update | balance shown/used by `GET` or by a second request between debit and credit |
| Callback (token hooks) | an external callback lands mid-flow | payment webhook + browser return processed together; OAuth callback twice with one code |
| Multi-step state | two transitions from one state at once | `confirm` + `cancel` together; change email to A and to B together; reset password while email changes |

Guard effectiveness: a per-endpoint lock does not stop cross-endpoint races; an idempotency key only
protects the endpoint that checks it; a DB unique constraint is the strongest protection. When one
endpoint is protected, try its siblings.

## 3. Test

Use your own test accounts and the smallest values. Keep N small (5–20) — a race is proven by one
extra success, not by volume.

1. **Baseline:** send the action once, then a second time sequentially. It must fail the second
   time (otherwise it is a plain logic bug, not a race). Note the balance/counter before.
2. **Race:** release N requests at once with the script (goes through the recording proxy, so the
   requests appear in `traffic_search`):
   ```bash
   python3 ${SKILL_DIR}/scripts/race.py -X POST -u https://target/api/coupon/redeem \
     -H 'Cookie: session=...' -H 'Content-Type: application/json' \
     -d '{"code":"WELCOME10"}' -n 10
   ```
   Cross-endpoint or mixed requests: write a JSON spec and use `--spec spec.json`
   (`[{"method":"POST","url":"...","headers":{...},"body":"...","count":5}, ...]`).
   `{i}` in url/body/headers becomes the request index (unique idempotency keys, nonces).
3. **Measure the state after**, not only the status codes: balance, voucher usage count, number of
   created objects, points. A race is proven when the state shows more than the limit allows
   (e.g. 3 redemptions of a single-use code, balance below zero, 2 trials).
4. If nothing happens: warm the connection first (one GET), try different N (2, 5, 10), add a
   slower parameter to widen the window (bigger body, more items), try the cross-endpoint pair,
   and try HTTP/2 multiplexing: `curl --parallel --parallel-immediate --http2 ...` with the same
   URL repeated.
5. Repeat once to show it is reproducible; record the before/after values.

## 4. Report

Evidence: baseline (sequential second attempt fails) → race run output (N released, K succeeded) →
the state after (balance/count) → negative control. Validate with `finding-validation`; impact is
the extra value obtained (money, credits, seats, bypassed attempt limit), not "a race exists".

Do not race destructive actions (delete, close account) or anything that sends money to third
parties. Do not use races to flood the service.

---
*Variant taxonomy adapted from QuillShield reentrancy-pattern-analysis (MIT licence).*
