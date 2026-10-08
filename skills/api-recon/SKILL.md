---
name: api-recon
description: Invoke this skill when collecting the API endpoints of a website.
---

# API Recon (Frontend API Reconnaissance)

On the premise that it is **already authorized**, discover as completely as possible: **backend APIs** (paths, methods, parameters, response bodies), **frontend routes**, **UI feature trigger points** (tabs, modals, table actions, etc.).

---

## Boundaries and Prohibitions (required reading for the Agent · any violation is out of bounds)

This skill **only does API / parameter-surface recon**; it is not the vulnerability-hunting or exploitation stage.

### Task Boundaries

| Scope | Allowed | Prohibited |
|---|---|---|
| **Goal** | Enumerate paths, methods, parameters, routes, UI trigger points | SQLi/XSS/privilege-escalation/brute-force/fuzz vulnerabilities, packet-tampering attacks, destructive operations |
| **Authentication** | Hook + stub/mock to bypass the **client-side** login gate | Asking the user for or guessing account credentials; attempting a real login form submission |
| **Runtime** | Hook endpoints without credentials, using mock responses to get the SPA into the post-login shell | Flows that require a real backend session to proceed |

### Credential-Free Dynamic Analysis (Phase 3 Default)

1. Use preload.js / runtime_harvest.js to **intercept and stub** bootstrap endpoints such as login, permissions and menus;
2. Return mock bodies for business query endpoints that are **structurally correct, carry a success business code, and may have empty data**;
3. Make the frontend still render post-login pages with no backend or in a 401 environment, so that more XHR/fetch/WebSocket calls are triggered;
4. **Empty data, blank tables and placeholder UI are all expected** — do not switch to real login or vulnerability testing because of them.

**In one sentence**: use mock to prop open the frontend routes and component mounting, **record only outbound requests**; what the backend returns does not matter, what matters is **which further APIs the frontend will call**.

### Hard Process Prohibitions

| Prohibited | Do this instead |
|---|---|
| grep/curl/Read the main entry `index-*.js` to extract API paths before Phase 1 is complete | Run `OUTDIR/harvest_static.py` |
| Hand-writing scripts such as `extract_apis.py` to replace harvest | Edit `OUTDIR/harvest_static.py` and re-run |
| Repeating the same grep/command after it has already failed ≥2 times | Switch strategy: read tool_logs, edit harvest, check reference |
| Skipping gates A/B and running the originals in `scripts/` directly | Copy them to OUTDIR and adapt them to the target |
| Real usernames/passwords, OTP, OAuth or other authentication | stub/mock (see above) |
| Skipping stubs on the grounds of [getting real data] and doing privilege-escalation/injection testing | Record outbound only; that is the recon boundary |
| Deletion, exporting sensitive data, bulk writes and other irreversible operations | The same applies to coverage clicks |
| Claiming all pages and endpoints have been obtained without completing runtime + dynamic enumeration | See [Definition of Done] or note the limitation |
| Claiming all parameters are known without completing the parameter trigger matrix + diff | Phase 3b matrix + Phase 5 diff |
| Inferring required/optional from a single runtime sample | Multi-sample diff, or infer backwards from validation rules/errors |

---

## Two-Layer Model + Run Modes

| Layer | Output | Ceiling |
|---|---|---|
| **Static** (JS bundle) | All endpoint paths, route draft, field candidates at request-assembly points | No HTTP method; parameters require Phase 1b; misses URLs concatenated at runtime |
| **Runtime** (live session) | Method + body + response + dynamic URL + WS/SSE; multi-sample diff to complete the parameters | The page must actually render before a request is sent; a single sample is not enough to decide required/optional |

| Run mode | Engine | Use for |
|---|---|---|
| **depth** | `runtime_harvest.js` (Puppeteer) | API inventory, METHOD/params/response body, WS/SSE, reproducible batch runs |
| **coverage** | browser + `preload.js` | Click tabs/modals/tables, deeper coverage of feature points |
| **both** | depth first, then coverage | Most complete, takes the longest |

**Parameter methodology** (no general-purpose script): for path, use harvest/regex; for parameters, use **anchor window expansion + UI binding chain + multi-sample diff + error back-inference** (for grep recipes see section J of [reference.md](reference.md)).

---

## Definition of Done

Only when all of them are satisfied may you claim recon is complete:

- [ ] **Static**: Phase 1 harvest produces api_static.txt, routes.txt, js/
- [ ] **Runtime**: at least one of depth or coverage; coverage/both require **Hook in effect + dynamic enumeration loop**
- [ ] **Shell entry**: when visiting a business path it is not /login (watch out for hash routing)
- [ ] **Parameters**: coverage/both complete the parameter trigger matrix + param_samples.json; Phase 5 merges params_merged.json
- [ ] **Depth** (if module pages are blank): Phase 4 restores the permission tree and re-runs, until **module-level APIs** appear (not only locale/bootstrap)
- [ ] **Delivery**: Phase 5 outputs are complete (see the Phase 5 output table); insert_assets writes service and endpoint assets

---

## Scripts and Gates

scripts/ is only a reference template; it is **forbidden** to run the original version directly and treat it as the final result.

**Rule**: read first → modify toward the goal → write into OUTDIR (such as recon/) → record in CHANGES.md; if it does not match, rewrite per the methodology and borrow only the structure.

| Gate | When | Reference script → OUTDIR copy | Items that commonly must be changed |
|---|---|---|---|
| **A (static)** | After Phase 0, before the **first** harvest/spider run | `harvest_static.py` / `spider_mpa.py` | **On most sites the default regexes run as-is**; only when the manifest/dialect does not match, change the endpoint regex, webpack/Vite `publicPath`, MPA exclude/cookie |
| **B (runtime)** | After Phase 2, before running depth/coverage | `runtime_harvest.js` / `preload.js` + `config.json` | Cookie/localStorage keys, neutralize success values, stubs, login regex, api prefix, hash/history |

**SPA mandatory order** (not interchangeable; Phase numbering takes precedence over [explore first, then script]):

| Step | Must | Forbidden |
|---|---|---|
| After Phase 0 completes | Next Bash = `python3 OUTDIR/harvest_static.py <URL> OUTDIR` | curl/grep/Read the main entry `index-*.js` (usually >500KB) |
| Gate A | Copy the script → make small edits as needed → **run it immediately** | Manually extracting APIs first and only then deciding whether to harvest |
| Before Phase 1 completes | `wc -l` to verify the output; on 404, adjust harvest and retry | Hand-writing an extract script; repeatedly grepping URLs that were never downloaded |
| From Phase 1b on | grep only `OUTDIR/js/*.js` | Using the main bundle instead of harvest |

- ✅ Copy harvest_static.py → (optional) change the regex → **run it immediately**
- ❌ curl the main bundle → grep many times → write a temporary extract → harvest only at the end
- **MPA**: after Phase 0 the next Bash command = python3 OUTDIR/spider_mpa.py ...

---

## Tool and Output Constraints

| Constraint | Detail |
|---|---|
| Large files | `index-*.js` over 100KB **must not** be Read/grepped into context; batch-process them with OUTDIR scripts |
| grep output | Must use `\| head -20` or `-m 5`; keep only path summaries in the conversation, do not paste bundle fragments |
| Verification | Use `wc -l`, `ls \| wc -l`; do not Read whole directories |
| regex probe | Optional, ≤1 time, only on ≤50KB small chunks or HTML; harvest is authoritative for the formal static pass |
| reference | Recipes/templates/troubleshooting are in [reference.md](reference.md); do not repeat the full text inline |

---

## Execution Roadmap

```
Phase 0 classification + OUTDIR
  → Gate A → Phase 1 harvest (★ run immediately ★)
  → Phase 1b parameter reverse-engineering
  → Phase 2 three authentication gates → config.json
  → Gate B → Phase 3 runtime + parameter matrix
  → Phase 4 permission tree (when necessary) → rerun Phase 3
  → Phase 5 merged report + insert_assets bulk-inserts all discovered service and endpoint/API assets; under no circumstances may any already-discovered asset be omitted when inserting
```

Check off in order; **do not enter the next Phase until the previous item is complete**.

1. [ ] **Phase 0**: first probe of SPA/MPA; create OUTDIR → [Phase 0](#phase-0--classification)
2. [ ] **Gate A + Phase 1**: copy the script → **immediately** harvest → verify with wc -l → [Phase 1](#phase-1--static)
3. [ ] **Phase 1b**: anchor window expansion + binding layer → param_candidates.json → [Phase 1b](#phase-1b--parameter-reversing)
4. [ ] **Phase 2**: the three authentication gates → config.json → [Phase 2](#phase-2--three-authentication-gates)
5. [ ] **Gate B**: adjust the runtime script → [Phase 3](#phase-3--runtime)
6. [ ] **Phase 3**: depth / coverage / both; confirm you are inside the shell; parameter trigger matrix → param_samples.json
7. [ ] **Phase 4** (if needed): permission tree → patch stubs → rerun Phase 3 → [Phase 4](#phase-4--permission-tree-reconstruction)
8. [ ] **Phase 5**: merge outputs + report + insert_assets → [Phase 5](#phase-5--merge-and-report)

---

## Phase 0 — Classification

Fetch the entry HTML, **create `OUTDIR`** (do not modify `scripts/` inside the skill):

- **SPA**: empty shell + <div id=app> + chunk → Phase 1–5
- **MPA**: SSR + <form>, no endpoint bundle → after gate A:

```bash
python3 recon/spider_mpa.py <BASE_URL> <OUTDIR> [--cookie "session=..."] [--max 300] [--depth 5] [--exclude "logout|delete|destroy"]
```

Output `forms.txt`, `links.txt`, `api_inline.txt`. For an SPA, if forms ≈ 0 → switch to Phase 1.

---

## Phase 1 — Static

Follow [Scripts and Gates](#scripts-and-gates) · [Tool and Output Constraints](#tool-and-output-constraints).

```bash
python3 recon/harvest_static.py <BASE_URL> <OUTDIR>
```

harvest: parse HTML script → webpack/Vite manifest → download all lazy chunks → produce js/, api_static.txt, routes.txt, chunkmap.txt.

```bash
wc -l OUTDIR/api_static.txt OUTDIR/routes.txt
ls OUTDIR/js | wc -l
```

- chunk count vs manifest: on 404 you must fix harvest and retry; do not curl the chunks one by one by hand
- api_static.txt too few → loosen the endpoint regex inside OUTDIR and rerun (see reference)

### Phase 1b — Parameter Reverse Engineering

path comes from Phase 1; parameter fields must be reconned separately. For grep rules see [Tool and Output Constraints](#tool-and-output-constraints).

**Completion criteria**: for important endpoints you can answer — field name, transmission location, inferred type, whether it is required, sample value, confidence.

#### 1b.0 — Transport Form

| Form | Where the parameters are | Look at first in static analysis |
|---|---|---|
| REST JSON | body + query | `(params\|data\|body)\s*:\s*\{` next to the path anchor |
| GraphQL | `variables` | gql templates, `$page: Int` |
| Traditional form | urlencoded | `<form>`, `FormData` |
| File upload | multipart | `FormData.append` |
| Path parameter | `/user/:id` | Route table + `useParams` / `$route.params` |
| Encryption/signing | wrapped into `sign`/`data` | Arguments of the hooked encryption function (reference section D) |

Output: tag every endpoint with `transport: query|json|form|graphql|encrypted`.

#### 1b.1 — Anchor Window Expansion

Anchor on a known path and widen the window to find the request-assembly object:

```bash
grep -n '"/api/user/list"' OUTDIR/js/*.js | head -20
grep -rhoaE '.{0,120}("/api[^"]+").{0,200}' OUTDIR/js/*.js | head -20
grep -rhoaE '(params|data|body|payload)\s*:\s*\{' OUTDIR/js/*.js | head -20
```

| Wrapper layer | Parameter clues |
|---|---|
| axios instance | `data` / `params` |
| Unified request wrapper | Interceptor injects global fields |
| OpenAPI client | Generated method signature |
| React Query / SWR | Second argument of the hook |
| Vue composable | Composable input parameters |

Type remnants: `yup`/`zod`/rules, `Form.Item name=`, embedded Swagger.

→ `param_candidates.json`：`{ path, fields[], source: "static-callsite", confidence }`

#### 1b.2 — Binding Layer

```
Form field → onFinish/handleSubmit → transform → API payload
```

| Binding source | Technique |
|---|---|
| Form submit | Follow submit → transform → API |
| Table search | `getFieldsValue()` → `params` |
| Route | `:id` / `?tab=` |
| Interceptor | Global `tenantId`, pagination, sign |
| Enum select | `options` → API enum values |

In the DevTools call stack, trace upward from fetch/XHR.send to the request-packing function.

#### 1b.3 — The Three Packet-Assembly Questions (≠ the Phase 2 Three Auth Gates)

| Question | What it must answer |
|---|---|
| **Assembly** | Where the payload is built, traces of transforms |
| **Validation** | required, pattern, enum |
| **Transport** | path / query / body / multipart / headers |

The interceptor gate (Phase 2) also reads the globally injected fields (Authorization, `X-Tenant-Id`, sign).

#### 1b.4 — Handoff to Phase 3

Candidate fields come from the static/binding layer; **required/optional/conditional dependency** must come from the Phase 3 parameter matrix + diff + Phase 5 error back-inference.

---

## Phase 2 — The three authentication gates

Grep in `OUTDIR/js/` (with `head`), then write `config.json` (recipe in reference):

| Gate | Question | Keywords |
|---|---|---|
| **Render gate** | How does it decide you are logged in? | `isLogin`, `getToken`, Cookie/localStorage |
| **Interceptor gate** | What triggers the redirect to `/login`? | `response_code`, `errno`, axios interceptor |
| **Content gate** | Where do the menus/permissions come from? | `menu`, `permission`, `role`, `acl`, `routes` |

Never treat a localStorage key name as a credential — it must be confirmed from the chunk/request chain.

**Exit = gate B**: land the conclusions in config.json, and modify OUTDIR/runtime_harvest.js / preload.js.

### Phase 2b — API Observation (Optional)

Use `preload.js` inside OUTDIR to confirm the session key name, Authorization, and nested API URL:

| Setting | Output |
|---|---|
| `recordDetail: true` | `__API_RECON_DETAIL__` |
| `observe.xhrHeaders: true` | headers observation |
| `extractUrlsFromResponse: true` | sub-APIs found inside responses |
| `observe.storageReads/cookieReads: true` | backfill config |
| `neutralizeVueRouter: true` | `__API_RECON_ROUTES__` |

coverage exports on every round: __API_RECON_LOG__, __API_RECON_DETAIL__, __API_RECON_ROUTES__, __API_RECON_OBSERVE__.

---

## Phase 3 — Runtime

Gate B must already have been passed; follow [Boundaries and Prohibitions](#boundaries-and-prohibitions-required-reading-for-the-agent--any-violation-is-out-of-bounds) · the credential-free mock policy.

In config.json set runtimeMode: depth | coverage | both (see reference for the template).

### Hook and stub (shared by depth + coverage)

| Layer | Scope | Purpose |
|---|---|---|
| L1 exact | auth/permission/bootstrap stub | Get past first-screen authentication |
| L2 negative rewrite | All JSON responses | Not-logged-in code → success |
| L3 fallback | `/api` and the like not matched by L1 | Empty success body, to force the UI open |

- **depth**: fake auth + forward with modified business codes + stubs; traverse routes (hash/history); produce runtime_api.json
- **coverage**: **document-start** injection of preload.js (CDP addScriptToEvaluateOnNewDocument or Userscript)

Verify: `window.__API_RECON_PRELOAD__` exists; the business path does not redirect back to `/login`.

```bash
cd recon && npm install
node runtime_harvest.js config.json
```

### 3b — coverage dynamic enumeration (mandatory)

1. Main navigation / sidebar — click every item, wait 1–3s for the network
2. Tab — role=tab, .ant-tabs-tab
3. Table — first row view / edit / details
4. Toolbar — export, filter, create (**avoid irreversible deletions**)
5. On entering each module — merge APIs / routes
6. SPA — controlled pushState for paths not covered by routes.txt (forbidden for MPA)

**Parameter trigger matrix** (mandatory): for each module, record once per operation type, and **diff multiple samples**:

| Action | Parameters usually added |
|---|---|
| List first screen | Pagination + default filters |
| Click search | keyword, filter |
| Advanced filtering | More optional ones |
| Create/edit | Full entity |
| Bulk/export/sort | `ids[]`, `exportType`, `sortField` |

**Under stub, the outbound body/headers are still real** — the request is authoritative. Record → scan_raw.json, param_samples.json, api_detail.json.

- **Vue**: neutralizeVueRouter: true + document-start preload
- **React**: routes.txt + sidebar clicks + pushState
- **both**: 3a depth first, then 3b coverage

---

## Phase 4 — Permission tree reconstruction

**Trigger**: blank module page / only bootstrap requests per route (such as locale) → the content gate has not passed.

| Symptom | Meaning |
|---|---|
| Shell loaded successfully | Render gate + interceptor gate have both been passed |
| Sidebar items missing / clicks blank | stub shape or permission codes incomplete |
| APIs identical and extremely few on every route | `v-if permission` did not pass |
| `routes.txt` far smaller than the bundle | Must be completed from the auth module |

```bash
grep -rhoaE '"/api[^"]*(permission|perm|role|menu|acl)[^"]*"' OUTDIR/js/*.js | sort -u | head -30
grep -rhoaE 'userRouteAuth|getResultTree|routeMap|routeLink|menuList|authList' OUTDIR/js/*.js | head -20
```

Typical chain: `role_permissions` (flat codes) + `permissions/all` (tree) → `getResultTree` → `userRouteAuth[CODE].url`.

```bash
python3 recon/extract_route_map.py recon/js recon/
python3 recon/build_perm_tree.py recon/js recon/ --config recon/config.json
```

Intermediate outputs: `route_map.json`, `userRouteAuth.json`, `permissions_tree.json`, `*_stub.json`, `perm_codes_all.txt`.

stub check: the outer response_code matches the interceptor gate; flat codes align with the tree; routes covers every link in route_map.

After updating `config.json`, **re-run Phase 3**. For large SPAs, tune `waitUntil`, `routeTimeout`, `perRouteMs` (see reference sections A3/I).

---

## Phase 5 — Merge and report

### Output Table

| File | Phase | Content |
|---|---|---|
| `js/`, `api_static.txt`, `routes.txt`, `chunkmap.txt` | 1 | Static bundle and paths |
| `param_candidates.json` | 1b | Static parameter field candidates |
| `config.json` | 2 | Three gates + runtime config |
| `runtime_api.json` | 3a | Detailed depth recording (includes WS/SSE) |
| `param_samples.json`, `scan_raw.json`, `api_detail.json` | 3b | Multi-sample, click log, detail |
| `route_map.json` and the like | 4 | Permission-tree intermediate files (if executed) |
| `params_merged.json` | 5 | Merged parameter fields + confidence |
| `api_merged.txt` | 5 | `METHOD /path [params] [static\|runtime\|both]` |
| `site_map.json` | 5 | Routes, APIs, params, feature points, limitations |
| **insert_assets** | 5 | Write all service and endpoint assets into the asset store |

### 5b — Parameter merging

Diff from `param_samples.json`; **there is no generic merge script**. For confidence rules see reference J7 (high/medium/low/pending-trigger).

### 5c — Inference from error messages

Within the authorized scope you may send incomplete requests to read the 400s (**this is parameter recon, not vulnerability testing**): `field 'x' is required`, enum errors, etc. Watch for the `data` wrapper, `variables`, and `bizData` before encryption.

The report must state: runtimeMode, static/runtime API counts, parameter confidence, uncovered modules, and the `CHANGES.md` summary relative to the reference scripts.

Suggested structure for site_map.json:

```json
{
  "site": "https://example.com",
  "runtimeMode": "both",
  "appType": "vue-spa",
  "routeGuardStrategy": ["nav-neutralize", "L1-auth", "L2-patch", "forward"],
  "apisFromStatic": [],
  "apisFromRuntime": [],
  "apis": [],
  "params": [{ "method": "POST", "path": "/api/user/list", "transport": "json", "fields": [] }],
  "frontendRoutes": [],
  "routesVerifiedByClick": [],
  "featuresTriggered": [],
  "limitations": ""
}
```

See [reference.md](reference.md) for more fields and grep recipes.

---

## General Notes

- **Framework-agnostic**: webpack/Vite/Angular lazy load use the same method
- **Transports**: REST/JSON, GraphQL, WebSocket, SSE; gRPC-web is out of scope
- **SSR**: client-side fetch can be recorded; RSC/Server Actions are not fully enumerable
- **Blind spots**: JSVMP, WASM, strict HMAC/mTLS validation → static + note the limitation
- **Parameter blind spots**: conditional linkage, hidden params, WASM packing → [pending trigger] / [unreachable]
- **Static is the safety net**: when runtime is blocked, static can still enumerate endpoints

---

## Additional Resources

- Grep recipes, config.json template, troubleshooting, Hook, parameter reverse-engineering section J, site_map template: **[reference.md](reference.md)**
- For reference script paths see the [Scripts and Gates](#scripts-and-gates) table
