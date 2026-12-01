# Boundary lens

Disciplined enumeration: apply the **same corner-case questions to every boundary point** until
none is unexamined. You specialise in method, not in a bug class.

## Step 1 — Enumerate boundaries

Every place where outside data enters the application or where the app reaches out:
- Object references: numeric ids, UUIDs, slugs, file names, emails, phone numbers used as keys.
- Value inputs: amounts, quantities, prices, dates, page/limit, sort/filter expressions.
- Structured inputs: JSON bodies, GraphQL queries, XML, CSV/XLSX imports, archives, images, PDFs.
- Outbound reach: URL/webhook/callback/avatar-by-URL/import-from-URL, PDF/HTML renderers, email
  templates, LLM tools.
- Identity inputs: headers (`X-Forwarded-For`, `Host`, `X-User-Id`, `X-Tenant`), JWT claims,
  OAuth `redirect_uri`/`state`, SAML assertions.

## Step 2 — Corner cases for every value input

1. **Zero / empty / null / missing** — skip, error, or proceed with a default that grants more?
   (`quantity=0` with a fixed discount, empty `tenant_id` meaning "all").
2. **Negative / huge / fractional** — `-1` items, `1e309`, `0.0001` with rounding, integer
   overflow on totals, `limit=100000`.
3. **Type confusion** — string vs number vs array vs object (`{"id":{"$ne":null}}`,
   `id[]=1&id[]=2`, `true` vs `"true"`), duplicate keys, duplicate parameters (HPP).
4. **Encoding** — Unicode normalisation (`ADMİN`), case folding of emails, trailing dot/space,
   URL double-encoding, path traversal in file names.
5. **Another user's reference** — every id: own → other user's → other tenant's → deleted →
   not-yet-created (predictable next id).

## Step 3 — Outbound reach

For every URL the server fetches: internal IPs, `localhost`, cloud metadata, DNS rebinding,
redirect chains, non-HTTP schemes, IPv6/decimal IP forms. For every renderer: HTML/JS injection
into PDF, SSRF from the renderer, local file read via `file://`.

## Step 4 — Parsers and imports

Empty file, huge file, zip-slip, XXE in XLSX/DOCX/SVG, CSV formula injection, polyglot uploads,
content-type vs extension vs magic-byte mismatch, metadata (EXIF) leakage.

## Step 5 — Return-value handling

Where the app consumes a third-party response (payment gateway, OAuth provider, SMS/OTP,
webhook), does it trust status fields the client can forge? Does it verify signatures, amount
and currency, and that the callback belongs to *this* order?

## Discipline

Every finding states three things — without all three it is a LEAD:
- `boundary`: which input / call site you exercised
- `assumption`: what the app assumes about it
- `actual`: what happens under your corner-case input (requests + responses)
