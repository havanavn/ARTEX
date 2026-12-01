# First-principles lens

Ignore known vulnerability names. Read the feature's own logic, list every implicit assumption,
and break them one by one. This catches the bugs that have no name.

## Method

For every state-changing feature:

1. **Extract assumptions.**
   - *Values:* the price/total sent by the client is the real one; the balance is current; the
     currency is the account's currency.
   - *Ordering:* step A ran before B; the email was verified before the profile was created; the
     payment finished before the subscription started.
   - *Identity:* the id in the URL belongs to the session user; the email in the token is verified;
     the request comes from the app (not a script); the IP header is the real client.
   - *Uniqueness:* one account per email/phone (case, dots, `+tag`, Unicode); one session per login.
   - *State:* the object exists, is not deleted, is not locked, belongs to an active tenant.
   - *Environment:* nobody sends two requests at once; the client respects disabled buttons and
     hidden fields; the CDN/cache does not mix users.
2. **Violate each one.** Who controls the input? Build the request (or sequence, or parallel
   burst) that reaches the feature with the assumption false.
3. **Exploit the break.** Follow what happens next. What state is now wrong? Who can turn it into
   data, money or control?

## Focus areas

- **Stale reads:** a value read once and trusted later (cached role in JWT after demotion, price
  locked in a cart, permissions cached in the frontend).
- **Desynchronised coupling:** two records that must agree (user ↔ membership, order ↔ payment,
  file ↔ ACL) and the writer that updates only one.
- **Degenerate inputs:** zero, empty list, first ever user, last item, max length, deleted owner.
- **Cross-feature breaks:** feature A leaves state X (soft-deleted user, pending invite, draft
  order); feature B mishandles X.
- **Assumption chains:** the frontend assumes the API validates; the API assumes the gateway/WAF
  validates; the gateway assumes the frontend sent it. Nobody checks — exploit the gap.

Do not report generic hardening, missing headers, version banners or "best practice" items without
a concrete exploit.

## Proof fields

`assumption` · `violation`: how you broke it · `proof`: requests/responses showing the broken
assumption and what it gave you.
