# api-recon — Reference Manual

Grep recipes, the config.json template, and troubleshooting. Run all greps against the js/ directory. When the bundle is on a single line, first run js-beautify or sed 's/}/}\n/g'; usually a raw grep with a context window is enough.

## Script Notes

Every file under scripts/ is a **reference template**; you must adjust it for the target site before running it. Typical points to change:

| Script | Items commonly needing adjustment |
|---|---|
| `harvest_static.py` | endpoint regexes, webpack/Vite manifest parsing, micro-frontend publicPath, retries/concurrency |
| `runtime_harvest.js` | neutralize field names and success values, stub matching rules and body structure, routes source, WS recording, `waitUntil`/`routeTimeout`/`proxy` |
| `preload.js` | `loginPathRe`, L1 stubs, `neutralize.fields`, `apiPattern`, whether to enable L3, `recordDetail`, `observe.*`, `neutralizeVueRouter` |
| `spider_mpa.py` | `--exclude` for destructive links, cookies, depth/max, same-domain filtering |
| `extract_route_map.py` | `routeMap` / `routeLink` regexes, KEY naming patterns |
| `build_perm_tree.py` | `userRouteAuth` parsing, `ROOTS`/`PREFIX_PARENT` hierarchy heuristics, stub outer field names |
| `config.json` | The single entry point for all of the site-specific parameters above |

Put the adjusted files in the task working directory (e.g. `recon/`), and note in the report the specific changes made relative to the reference script.

---

## A. Reverse engineering: the three gates

### A1. Render gate — [How do we determine that the user is logged in?]

```bash
grep -rhoaE '.{0,40}(isLogin|isAuthenticated|loggedIn|hasLogin|requireAuth)\b.{0,80}' js | head
grep -rhoaE 'function (getUser|getToken|getAuth)[0-9]?\([^)]*\)\{.{0,200}' js | head
grep -rhoaE '(localStorage|sessionStorage)\.getItem\("[^"]+"\)' js | sort -u
grep -rhoaE '(Cookies?|cookie)\.(get|load)\("[^"]+"\)' js | sort -u
grep -rhoaE '\batob\(|JSON\.parse\(|jwt|decode' js | head
```

Trace the chain `isLogin = f(getUser())` → `getUser = decode(storage.read(KEY))`, and determine the **storage key**, the **container** (Cookie vs localStorage), and the **encoding**:

| Encoding | How to forge it in config |
|---|---|
| Plaintext string / `"1"` / token | `"value": "anything-truthy"` |
| `JSON.parse(x)` | `"value": "json:{\"id\":1,\"username\":\"admin\"}"` |
| `JSON.parse(atob(x))` | `"value": "b64json:{\"id\":1,\"username\":\"admin\"}"` |
| JWT | An unsigned/`alg:none` JWT, or sign with a key found in the bundle |
| Encrypted (SM2/AES/RSA) | Look for hardcoded keys; forge when the render gate only needs a decodable blob; otherwise fall back to static |

→ Write into `cookies` / `localStorage`.

### A2. Interceptor gate — [What triggers the redirect to /login?]

```bash
grep -rhoaE '.{0,60}(interceptors\.response|axios|request\.use).{0,120}' js | head
grep -rhoaE '.{0,40}(response_code|errcode|errno|\bcode\b|\bret\b|\bstatus\b)\s*[=!]==?\s*[\-0-9]{1,4}.{0,60}' js | head -20
grep -rhoaE '.{0,40}(not logged in|please log in again|login has expired|unauthorized|login invalid|authorization|token.{0,10}invalid).{0,40}' js | head
grep -rhoaE '.{0,30}(location\.href|router\.(push|replace)|navigate)\([^)]*login[^)]*\)' js | head
```

Determine: **the field name**, **the success value** (usually `0` or `200`), **the failure value that triggers the redirect**. Verify with a junk session:

```bash
curl -sk -X POST -H 'Cookie: <fakekey>=junk' https://target/api/<protected> -d '{}' -H 'Content-Type: application/json'
```

→ Write into `neutralize.fields` + `neutralize.success`.

### A3. Content gate — [Where do the menu/permissions come from?]

```bash
grep -rhoaE '"/api[^"]*(permission|perm|role|menu|acl|resource|nav)[^"]*"' js | sort -u
grep -rhoaE '.{0,30}(menus|permissions|menuList|routeList|authList|role_permissions)\b.{0,120}' js | head
grep -rhoaE 'userRouteAuth|getResultTree|routeMap|routeLink|hasPermission|checkAuth' js | head
grep -rhoaE '([A-Z_][A-Z0-9_]*):\{name:"[^"]*",link:"/[^"]+"\}' js | head
```

**Two layers of data** (common in enterprise back-office systems):

| API | Typical payload | Consumer |
|---|---|---|
| `.../role_permissions` | `{ permissions: string[], role_type }` | Route guards, button-level ACL |
| `.../permissions/all` | `tree[{ code, position, children }]` | Sidebar menu rendering |
| `userRouteAuth` inside the bundle | `{ CODE: { url, name? } }` | code → frontend path |
| `routeMap` inside the bundle | `{ KEY: { name, link } }` | Alias resolution (webpack `o.DASHBOARD`) |

Read the consumer-side code to confirm: how `getResultTree(tree, permissions)` filters, and which field `v-if` / `hasAuth(code)` checks.

**Manual forge** (small sites): build a permissive payload -> stubs.

**Full permission tree reconstruction** (large sites, where the sidebar/sub-modules are still blank): see **section I**.

---

## B. config.json template

```json
{
  "baseUrl": "https://target/",
  "runtimeMode": "both",
  "chromium": "/usr/bin/chromium",

  "cookies": [
    { "name": "auth", "value": "b64json:{\"id\":1,\"username\":\"admin\",\"role\":\"admin\",\"func\":{},\"permissions\":[\"*\"]}" }
  ],
  "localStorage": { "token": "faketoken", "isLogin": "1" },

  "neutralize": {
    "fields": ["response_code", "code", "errno", "ret", "status"],
    "success": 0,
    "flags": { "success": true, "message": "ok" }
  },
  "forward": true,
  "loginUrlPattern": "/login",
  "apiPattern": "/api/|/rest/|/graphql",

  "mockTier": "L1+L2",
  "recordDetail": true,
  "observe": {
    "storageReads": false,
    "cookieReads": false,
    "xhrHeaders": true
  },
  "neutralizeVueRouter": true,
  "stubs": [
    {
      "match": "permissions/all|/menu|role_permissions",
      "body": {
        "response_code": 0, "code": 0,
        "data": {
          "permissions": ["*"],
          "menus": [
            { "name": "dashboard", "path": "/dashboard", "show": true, "children": [] },
            { "name": "alert", "path": "/alert", "show": true, "children": [] }
          ]
        }
      }
    }
  ],

  "explore": {
    "clickTabs": true,
    "clickTables": true,
    "pushStateFallback": true,
    "maxMenuItems": 50
  },

  "routes": ["/dashboard", "/alert", "/asset", "/device", "/report", "/config", "/system"],
  "waitMs": 1500, "perRouteMs": 900, "headless": true,
  "waitUntil": "domcontentloaded",
  "routeTimeout": 12000,
  "proxy": "",

  "captureResponses": true, "recordWs": true, "respMax": 600
}
```

Field descriptions:
- `runtimeMode`: `depth` (Puppeteer), `coverage` (browser MCP), `both`
- `cookies[].value` prefix: `b64json:` → base64(JSON); `json:` → raw JSON; no prefix → literal
- `forward: true` forwards the real request and rewrites the code field; `false` is a fully offline stub
- `mockTier`: the tiers preload enables in coverage mode, such as `L1+L2`, `L1+L2+L3`
- `routes` comes from `routes.txt`; after forging the menu the harness automatically appends `<a href>`
- `captureResponses` / `recordWs` take effect only in depth mode
- `waitUntil`: use `domcontentloaded` for large SPAs to avoid `networkidle2` hanging
- `routeTimeout`: `page.goto` timeout for a single route (milliseconds)
- `proxy`: Puppeteer `--proxy-server`; you can also set `HTTP_PROXY` / `HTTPS_PROXY`

### B1. Dual stub template (role_permissions + permissions/all)

```json
"stubs": [
  {
    "match": "role_permissions",
    "body": {
      "response_code": 0,
      "data": {
        "permissions": ["MONITOR", "MONITOR_ALERT", "THREAT", "ASSETS_RISK"],
        "role_type": "SUPER_ADMIN"
      }
    }
  },
  {
    "match": "permissions/all",
    "body": {
      "response_code": 0,
      "data": [
        {
          "code": "MONITOR",
          "position": 1,
          "children": [
            { "code": "MONITOR_ALERT", "position": 1, "children": [] }
          ]
        }
      ]
    }
  }
]
```

The outer field names (`response_code` / `code` / `data`) must be consistent with the A2 interceptor gate; `permissions` must cover every leaf code in the tree.

---

## C. coverage mode: preload configuration

Edit the `CONFIG` object at the top of `scripts/preload.js`, or replace it before injecting via CDP:

```javascript
const CONFIG = {
  loginPathRe: /\/(login|signin)(\/|$|\?)/i,
  mockTier: 'L1+L2',
  forward: true,
  recordDetail: true,
  extractUrlsFromResponse: true,
  neutralizeVueRouter: true,
  observe: { storageReads: false, cookieReads: false, xhrHeaders: true },
  neutralize: { fields: ['response_code', 'code'], success: 0 },
  stubs: [ /* same as config.json stubs */ ],
  apiPattern: /\/(api|apis|v\d+|dev|internal|graphql)\//i,
};
```

Verify: `window.__API_RECON_PRELOAD__ === true` and the pathname is stable.

Export the recording results:

```javascript
JSON.stringify({
  apis: [...window.__API_RECON_LOG__],
  detail: window.__API_RECON_DETAIL__,
  routes: [...(window.__API_RECON_ROUTES__ || [])],
  observe: window.__API_RECON_OBSERVE__,
}, null, 2)
```

---

## D. preload / runtime Hook capabilities

Browser Hook capabilities and coverage built into preload (coverage) and runtime_harvest (depth):

| Hook capability | Value for API discovery | Coverage |
|---|---|---|
| Hook fetch / XHR.open | Record request URL/method | ✅ `recordDetail` + `__API_RECON_LOG__` |
| Hook XHR.setRequestHeader | Discover headers such as Authorization | ✅ `observe.xhrHeaders` |
| Hook localStorage/cookie reads | Confirm session key names | ⚠️ Optional `observe.storageReads/cookieReads` |
| Get routes from Vue | Complete frontendRoutes | ✅ `__API_RECON_ROUTES__` (already-loaded routes) |
| Neutralize Vue route guards / block login redirects | Open up modules to trigger APIs | ✅ `neutralizeVueRouter` + native redirect neutralization |
| Get routes from React | Fill in routes | ⚠️ Static + clicking; no dedicated hook |
| Block page redirects (login path) | Stay on the page to analyze | ⚠️ Blocks only the login path, to avoid blocking business navigation |
| Hook crypto libraries (CryptoJS/SM, etc.) | Encrypted params → plaintext API body | ❌ Must manually hook the crypto function arguments; write the conclusions into config |
| Anti-debugging bypass | Otherwise runtime cannot record APIs | ❌ Must be handled manually; static analysis still works |

---

## E. Endpoint extraction regexes (when static extraction yields too little)

Loosen `extract_endpoints` in `harvest_static.py`, or do it manually:

```bash
grep -rhoaE '"/[a-z][A-Za-z0-9_/\-]{3,}"' js | sort -u
grep -rhoaE '/api/[a-zA-Z0-9_./-]+' js | sort -u
```

---

## F. Troubleshooting

| Symptom | Cause → Handling |
|---|---|
| Very few static APIs | endpoint dialect mismatch → loosen the regexes (section D) |
| chunk count ≪ manifest | CSS-only or undeployed chunks; 404s have already been retried |
| runtime still shows the login page | Render gate is wrong → re-check A1: key names, container, encoding, domain |
| Shell loads but modules are blank | Content gate → forge the menu (A3); the `routes` path may be wrong |
| Only bootstrap/locale on every route | Permission codes incomplete → restore the permission tree per section I; check both the `role_permissions` and `permissions/all` stubs |
| Sidebar has items but sub-pages are blank | tree is missing intermediate nodes, or code does not match `userRouteAuth` |
| Every API redirects to login | Interceptor gate → confirm `neutralize`; nested fields require extending the walk logic |
| 0 WS frames | subscribe only happens after user interaction; increase `perRouteMs` |
| Empty response body | Real responses exist only when `forward: true` |
| Chromium missing | Install chromium or set `config.chromium` / `CHROMIUM` |
| Many mocks but still returns to login | Hook is too late or the `location.href` setter is missing → document-start + preload |
| Lists are all empty | An empty L3 array is normal; keep clicking Tab/Settings/Detail |
| Redux actions mistaken for routes | Filter out internal paths containing get/set/change/clear/toggle/upload |
| Vue still redirects to login | preload is not document-start → change the injection timing; or clear the guards manually when `neutralizeVueRouter: false` |
| URLs appear in responses but not in the log | Enable `extractUrlsFromResponse`; or extract manually from `__API_RECON_DETAIL__` |
| Authorization header name unknown | Enable `observe.xhrHeaders` or inspect the request headers in DevTools |
| runtime extremely slow / timing out | Switch to `waitUntil: domcontentloaded`; lower `routeTimeout`; do not use `networkidle2` |
| Proxy connection fails | Check `proxy` / environment variables; Puppeteer and curl must use the same proxy port |

---

## G. Hardened targets

When the server validates the session step by step (signed cookies that cannot be forged, server-rendered menus that cannot be stubbed), the runtime will get stuck at the shell. Expected behavior:

- **Static alone is enough for endpoint enumeration** — module paths are in the code
- If authorization allows, run the same harness with a **real session**: forward: true, no neutralize needed, capture real methods/params/responses

---

## H. Single-run task checklist

1. Confirm the authorized scope
2. **Read** scripts/harvest_static.py → adjust it for the target → run it → review api_static.txt and routes.txt
3. **Phase 1b**: path anchor window expansion + binding layer → param_candidates.json (Section J)
4. Reverse A1/A2/A3 → write a site-specific config.json
5. **Read and adjust** runtime_harvest.js / preload.js before executing them
6. runtimeMode=depth: npm install → run the adjusted harvest script
7. runtimeMode=coverage/both: inject the adjusted preload at document-start → browser MCP dynamic enumeration + **parameter trigger matrix**
8. Module does not render → **Section I permission tree reconstruction** → patch stubs → rerun
9. Multi-sample parameter diff + inference from errors → params_merged.json
10. Merge → site_map.json + api_merged.txt, honestly annotating coverage, gaps and the points where scripts were changed

---

## I. Permission tree reconstruction (Phase 4 deepening)

Use when a simple forge `menus: [{ path, show: true }]` has no effect and the submodule still does not mount.

### I1. Locate the auth module

```bash
grep -l 'userRouteAuth' js/*.js
grep -l 'routeMap\|routeLink' js/*.js
grep -rhoaE 'getResultTree|role_permissions|permissions/all' js | head
```

Record: **the permission API path**, **the response field names**, **the consuming chunk filename**.

### I2. Extract routeMap

```bash
python3 scripts/extract_route_map.py recon/js recon/
# Produces recon/route_map.json
```

If `[!] no routeMap pattern found`: loosen the regex in `extract_route_map.py`, or grep manually:

```bash
grep -rhoaE '([A-Z_][A-Z0-9_]*):\{name:"[^"]*",link:"/[^"]+"\}' js | head -20
```

### I3. Build the permission tree + stub

```bash
python3 scripts/build_perm_tree.py recon/js recon/ --config recon/config.json
```

Script logic:
1. Parse `userRouteAuth={MONITOR:{url:...},...}` (including webpack aliases such as `He=o.DASHBOARD`)
2. Use `route_map.json` to resolve alias → real path
3. Infer parent from the code prefix (`MONITOR_ALERT` → `MONITOR`)
4. Output `permissions_tree.json`, `permissions_all_stub.json`, `role_permissions_stub.json`
5. With `--config`, automatically write the `stubs` and extended `routes` of `config.json`

**Adjust per target** (at the top of the script):
- DEFAULT_ROOTS: list of top-level module codes
- DEFAULT_PREFIX_PARENT: PREFIX_ → parent mapping
- DEFAULT_EXTRA_PARENT: orphan nodes that have no prefix relationship

### I4. Verify stub consistency

```bash
# The permissions count should be ≈ the number of userRouteAuth entries
wc -l recon/perm_codes_all.txt
# routes should cover every link in route_map
python3 -c "import json; m=json.load(open('recon/route_map.json')); r=set(json.load(open('recon/config.json'))['routes']); print('missing', [v['link'] for v in m.values() if v['link'] not in r])"
```

### I5. Re-run runtime and compare

```bash
node recon/runtime_harvest.js recon/config.json
# Compare the number of runtime_api.json entries before and after forge; check whether module APIs such as /attack and /asset appear
```

| Before forge | After forge (success) |
|---|---|
| The same 3–5 bootstrap requests on every route | Different routes trigger different module APIs |
| Only `/api/locale/language` | `/api/web/...` module endpoints appear |
| `routes.txt` with a single-digit number of routes | `routes` 80–110+ coming from route_map |

### I6. When it still fails

- **coverage mode**: click the sidebar + Tab; permission gating may only issue requests after interaction
- **stub fields**: compare the nesting of the real API (curl + a real session) against the stub
- **extra guards**: grep hasPermission|checkRole|func. and other button-level checks, and extend role_permissions.permissions
- **static fallback**: module API paths still live in api_static.txt, runtime only fills in METHOD/body; parameters stay in param_candidates.json + the already recorded samples

---

## J. Parameter reverse engineering (Phase 1b / 5b / 5c)

**A methodology, not a generic script.** Find paths with regex; find parameters with anchor window expansion + UI binding chains + multi-sample diff + error-based reverse inference.

### J1. Anchor window expansion — find the packet-assembly object from the path

```bash
# Anchor on the paths already known from Phase 1
grep -n '"/api/user/list"' js/*.js
grep -rhoaE '.{0,120}("/api[^"]+").{0,200}' js | head
grep -rhoaE '(params|data|body|payload)\s*:\s*\{' js | head
grep -rhoaE '(get|post|put|delete|patch)\([^,]+,\s*\{' js | head
```

### J2. Wrapper Layer and Transport Form

```bash
# axios / unified request
grep -rhoaE '(axios|request)\.(get|post|put|delete|patch)\(' js | head
grep -rhoaE 'interceptors\.(request|response)' js | head

# GraphQL
grep -rhoaE '(query|mutation)\s+\w+|gql`|graphql\(' js | head
grep -rhoaE '\$[a-zA-Z_]+\s*:\s*(Int|String|Boolean|\[)' js | head

# FormData / multipart
grep -rhoaE 'FormData|\.append\(' js | head

# Path parameters
grep -rhoaE 'path:\s*"/[^"]*:[^"]+"' js | head
grep -rhoaE 'useParams|route\.params|\$route\.params' js | head
```

### J3. Validation Gate — Required / Format / Enum

```bash
grep -rhoaE '(required|message|pattern|enum|validator)\s*:' js | head
grep -rhoaE 'yup\.|zod\.|async-validator|Form\.Item|a-form-item|el-form-item' js | head
grep -rhoaE 'rules\s*:\s*\[|name:\s*["\'][a-zA-Z_]+["\']' js | head
grep -rhoaE 'label.*value|options\s*:\s*\[' js | head
```

### J4. Binding Layer — Form → API

```bash
grep -rhoaE 'onFinish|handleSubmit|getFieldsValue|validateFields' js | head
grep -rhoaE '(pick|omit|transform|dayjs|moment)\(' js | head
```

runtime fallback: DevTools → Network → request → **Initiator** (call stack), trace upward from fetch/send to the packet-assembly function.

### J5. Encrypted Parameters

```bash
grep -rhoaE 'encrypt|decrypt|sign|CryptoJS|sm2|sm3|sm4|RSA|AES' js | head
```

**Never guess fields from ciphertext** — Hook the **input parameters** of the encryption function and record the plaintext payload before encryption; write the conclusions into config.json / param_candidates.json.

### J6. Parameter Trigger Matrix (Mandatory in Phase 3)

For each module, record once per action, then diff the request body/query:

| Action | Focus |
|---|---|
| List first screen | Pagination default values |
| Search | keyword, filters |
| Advanced filtering | optional fields |
| Create/edit | Full entity |
| Bulk/export | `ids[]`, `exportType` |
| Sort/page through | `sortField`, `order` |

Output `param_samples.json`: `[{ "path", "method", "action": "search", "body", "query", "headers" }]`

### J7. Confidence Rules

| Confidence | Condition |
|---|---|
| **High** | Static callsite + ≥2 runtime samples that agree |
| **Medium** | Static only, or only 1 runtime sample |
| **Low** | Inferred backwards from responses/errors, not re-verified |
| **Pending trigger** | Field known from static analysis, but UI/permissions never reached |

### J8. Scenario Quick Configuration

| Scenario | Order |
|---|---|
| REST list page | J1 request-assembly object → J6 four diffs → J3 rules |
| Create/edit form | J3 Form name → J4 submit chain → runtime submission + deliberately leave fields empty to see the 400 |
| GraphQL | J2 variables declaration → runtime record variables for each operation |
| Encrypted body | J5 Hook arguments → the fields before encryption are the real params |

### J9. Mapping to api-recon Phases

| api-recon | Parameter recon |
|---|---|
| Phase 1 static | J1 anchor window expansion |
| Phase 2 A2 interceptors | Globally injected fields (tenantId, sign) |
| Phase 3 runtime | J6 trigger matrix + `param_samples.json` |
| Phase 4 permission tree | Different modules have different forms → only with sufficient permissions are all fields triggered |
| Phase 5 merge | `params_merged.json` + confidence; do not decide required fields from a single sample |

### J10. Troubleshooting

| Symptom | Handling |
|---|---|
| Field name present in static but never appears at runtime | Mark it [pending trigger]; complete the permission tree / click advanced filters / cycle through every option of the linked selects |
| Same path, different body shapes | Normal — record them as separate entries by `action`, do not force-merge the schema |
| stub response is fake but you want to see the params | **Look at the outbound request** body/headers, do not infer backwards from the stub response |
| 400 reports a nested field | Watch for the outer wrapper `data`/`bizData`/`variables` |
| GraphQL shows only the operation name | Expand the `variables` JSON; look for `$var: Type` in the static files |

---
