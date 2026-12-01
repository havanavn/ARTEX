"""Per-domain test accounts read from the spreadsheet.

These are real secrets, so they are kept out of inventory.json (which stays
shareable) and written to credentials.json with 0600. Nothing here ever prints a
value — only which fields are present.

They do end up in the task goal, and therefore in the ARTEX database and in every
prompt sent to the LLM endpoint. That is unavoidable: the agent cannot test an
authenticated surface without them. It is the reason the goal also carries an
explicit instruction never to send them to any other host.
"""

import os
import stat

FIELDS = ("user", "password", "mfa", "token")

# Verified against the RFC 6238 SHA-1 vectors (T=59, 1111111109, 1234567890).
# The container has neither oathtool nor pyotp, so the agent gets a snippet that
# runs on the standard library alone.
TOTP_SNIPPET = """python3 - <<'PYEOF'
import base64, hmac, hashlib, struct, time
s = "{secret}".replace(" ", "").upper()
k = base64.b32decode(s + "=" * ((8 - len(s) % 8) % 8))
h = hmac.new(k, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
o = h[19] & 15
print(str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000).zfill(6))
PYEOF"""


def account_specs(cfg):
    """Column names per account, from config.json."""
    spec = (cfg.get("credentials") or {}).get("accounts")
    if spec:
        return spec
    return [
        {"user": "user1", "password": "password1", "mfa": "mfa1", "token": "token1"},
        {"user": "user2", "password": "password2", "mfa": "mfa2", "token": "token2"},
    ]


def column_index(header, name):
    name = (name or "").strip().lower()
    return header.index(name) if name in header else -1


def read_row(header, row, specs):
    """Pull every configured credential field out of one spreadsheet row."""
    out = []
    for spec in specs:
        acct = {}
        for f in FIELDS:
            i = column_index(header, spec.get(f))
            if 0 <= i < len(row):
                v = (row[i] or "").strip()
                if v:
                    acct[f] = v
        out.append(acct)
    return out


def merge_into(store, domain, accounts):
    """First non-empty value per field wins; later rows only fill blanks.

    A domain spans many rows and the sheet usually repeats the same account on
    each one, so this keeps the first complete value instead of the last row's.
    """
    cur = store.setdefault(domain, [])
    while len(cur) < len(accounts):
        cur.append({})
    for i, acct in enumerate(accounts):
        for f, v in acct.items():
            cur[i].setdefault(f, v)


def prune(store):
    """Drop empty accounts and domains so the file only holds real data."""
    out = {}
    for d, accts in store.items():
        kept = [a for a in accts if a]
        if kept:
            out[d] = kept
    return out


def summary(accounts):
    """Non-sensitive description, safe to print."""
    parts = []
    for i, a in enumerate(accounts, 1):
        have = [f for f in FIELDS if a.get(f)]
        if have:
            parts.append(f"#{i}:{'+'.join(have)}")
    return " ".join(parts) or "none"


def save(path, store):
    with open(path, "w", encoding="utf-8") as fh:
        import json
        json.dump(store, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)  # 0600


def block(domain, accounts):
    """The credential section appended to a task goal."""
    if not accounts:
        return ""
    lines = ["", "=== Authenticated testing ===",
             f"The accounts below belong to {domain}. Use them to reach "
             f"authenticated surface that is otherwise invisible."]
    for i, a in enumerate(accounts, 1):
        if not a:
            continue
        lines.append("")
        lines.append(f"-- Account {i} --")
        if a.get("user"):
            lines.append(f"username: {a['user']}")
        if a.get("password"):
            lines.append(f"password: {a['password']}")
        if a.get("token"):
            lines.append(f"session token / cookie header: {a['token']}")
        if a.get("mfa"):
            lines.append(f"TOTP secret (base32): {a['mfa']}")
            lines.append("generate the current 6-digit code by running:")
            lines.append(TOTP_SNIPPET.format(secret=a["mfa"]))
    lines += [
        "",
        "How to use them:",
        "1. If a session token or cookie is given, try it first — it is the "
        "fastest way into an authenticated session.",
        "2. If the token is missing, rejected or expired, log in with the "
        "username and password, answering the TOTP challenge with a freshly "
        "generated code if one is requested.",
        f"3. Send these credentials ONLY to {domain} and the subdomains listed "
        "in this task's scope. Never send them to any other host, and never "
        "include them in a finding, a report or any outbound request body that "
        "is not the authentication itself.",
        "4. Before testing, call one endpoint that requires authentication to "
        "confirm the session is live. If it fails, say so in the report and "
        "continue with unauthenticated testing rather than stopping.",
    ]
    return "\n".join(lines)
