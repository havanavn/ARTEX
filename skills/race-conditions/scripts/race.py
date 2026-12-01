#!/usr/bin/env python3
"""race.py - last-byte-sync race tester (HTTP/1.1, stdlib only).

Opens one connection per request, sends every request except its final byte,
waits until all are staged, then releases the final bytes back to back so the
server receives the requests within a very small window.

Honours HTTPS_PROXY / HTTP_PROXY (CONNECT tunnel for https, absolute-form for
http) and SSL_CERT_FILE, so traffic goes through the recording proxy and can be
cited as evidence.

Single request repeated N times:
  race.py -X POST -u https://t/api/redeem -H 'Cookie: s=..' \
          -H 'Content-Type: application/json' -d '{"code":"X"}' -n 10

Different requests at the same time (cross-endpoint race) from a JSON spec:
  race.py --spec spec.json
  spec.json = [{"method":"POST","url":"...","headers":{"Cookie":"..."},
                "body":"...","count":5}, {...}]

Placeholders {i} in url/body/header values are replaced with the request index.
"""
import argparse
import json
import os
import socket
import ssl
import sys
import time
from urllib.parse import urlsplit


def proxy_for(scheme):
    for k in ((scheme + "_proxy"), (scheme + "_proxy").upper(), "all_proxy", "ALL_PROXY"):
        v = os.environ.get(k)
        if v:
            return v
    return ""


def no_proxy(host):
    np = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    for p in [x.strip() for x in np.split(",") if x.strip()]:
        if p == "*" or host == p or host.endswith("." + p.lstrip(".")):
            return True
    return False


def ssl_ctx(insecure):
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    ctx = ssl.create_default_context(cafile=ca) if ca and os.path.exists(ca) else ssl.create_default_context()
    return ctx


def open_conn(url, timeout, insecure, use_proxy):
    u = urlsplit(url)
    host = u.hostname
    port = u.port or (443 if u.scheme == "https" else 80)
    px = proxy_for(u.scheme) if use_proxy and not no_proxy(host) else ""
    absolute = False
    if px:
        p = urlsplit(px if "://" in px else "http://" + px)
        if p.scheme not in ("http", ""):
            sys.exit("only http:// proxies are supported (got %s); use --no-proxy" % px)
        s = socket.create_connection((p.hostname, p.port or 8080), timeout=timeout)
        if u.scheme == "https":
            s.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (host, port, host, port)).encode())
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = s.recv(4096)
                if not chunk:
                    break
                resp += chunk
            if b" 200" not in resp.split(b"\r\n", 1)[0]:
                raise RuntimeError("proxy CONNECT failed: %r" % resp[:200])
        else:
            absolute = True
    else:
        s = socket.create_connection((host, port), timeout=timeout)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    if u.scheme == "https":
        s = ssl_ctx(insecure).wrap_socket(s, server_hostname=host)
    return s, absolute


def build(req, absolute):
    u = urlsplit(req["url"])
    target = req["url"] if absolute else ((u.path or "/") + ("?" + u.query if u.query else ""))
    body = req.get("body") or ""
    body_b = body.encode() if isinstance(body, str) else body
    hdrs = {k: v for k, v in (req.get("headers") or {}).items()}
    lower = {k.lower() for k in hdrs}
    if "host" not in lower:
        hdrs["Host"] = u.netloc
    if "user-agent" not in lower:
        hdrs["User-Agent"] = "Mozilla/5.0"
    if body_b or req["method"] in ("POST", "PUT", "PATCH"):
        hdrs["Content-Length"] = str(len(body_b))
    hdrs["Connection"] = "close"
    head = "%s %s HTTP/1.1\r\n" % (req["method"], target)
    head += "".join("%s: %s\r\n" % (k, v) for k, v in hdrs.items()) + "\r\n"
    return head.encode() + body_b


def read_resp(s, limit):
    data = b""
    try:
        while len(data) < limit:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    except (socket.timeout, ssl.SSLError, OSError):
        pass
    return data


def expand(spec):
    out = []
    for item in spec:
        for _ in range(int(item.get("count", 1))):
            out.append(item)
    reqs = []
    for i, it in enumerate(out):
        sub = lambda v: v.replace("{i}", str(i)) if isinstance(v, str) else v
        reqs.append({
            "method": (it.get("method") or "GET").upper(),
            "url": sub(it["url"]),
            "headers": {k: sub(v) for k, v in (it.get("headers") or {}).items()},
            "body": sub(it.get("body") or ""),
        })
    return reqs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-u", "--url")
    ap.add_argument("-X", "--method", default="GET")
    ap.add_argument("-H", "--header", action="append", default=[])
    ap.add_argument("-d", "--data", default="")
    ap.add_argument("-n", "--count", type=int, default=10)
    ap.add_argument("--spec", help="JSON file with a list of requests (see docstring)")
    ap.add_argument("--timeout", type=float, default=15)
    ap.add_argument("--stage-wait", type=float, default=0.3, help="seconds to wait after staging before release")
    ap.add_argument("--no-proxy", action="store_true", help="ignore HTTP(S)_PROXY (traffic will NOT be recorded)")
    ap.add_argument("-k", "--insecure", action="store_true")
    ap.add_argument("--show", type=int, default=160, help="body bytes to print per response")
    ap.add_argument("--max", type=int, default=30, help="hard cap on parallel requests")
    a = ap.parse_args()

    if a.spec:
        with open(a.spec) as f:
            reqs = expand(json.load(f))
    elif a.url:
        hdrs = {}
        for h in a.header:
            k, _, v = h.partition(":")
            hdrs[k.strip()] = v.strip()
        reqs = expand([{"method": a.method, "url": a.url, "headers": hdrs, "body": a.data, "count": a.count}])
    else:
        ap.error("need --url or --spec")
    if len(reqs) > a.max:
        sys.exit("refusing %d parallel requests (> --max %d); races rarely need more" % (len(reqs), a.max))

    conns = []
    for r in reqs:
        s, absolute = open_conn(r["url"], a.timeout, a.insecure, not a.no_proxy)
        raw = build(r, absolute)
        s.sendall(raw[:-1])
        conns.append((s, raw[-1:], r))
    time.sleep(a.stage_wait)
    t0 = time.perf_counter()
    for s, last, _ in conns:
        s.sendall(last)
    spread_ms = (time.perf_counter() - t0) * 1000

    results = []
    for idx, (s, _, r) in enumerate(conns):
        data = read_resp(s, 1 << 20)
        s.close()
        head, _, body = data.partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        results.append((idx, r["method"], r["url"], status, len(body), body[: a.show].decode(errors="replace")))

    print("released %d requests in %.2f ms" % (len(conns), spread_ms))
    summary = {}
    for idx, m, url, st, ln, snippet in results:
        summary[st] = summary.get(st, 0) + 1
        print("#%-2d %s %s -> %s (%d bytes) %s" % (idx, m, url, st, ln, snippet.replace("\n", " ")))
    print("status summary:", json.dumps(summary))


if __name__ == "__main__":
    main()
