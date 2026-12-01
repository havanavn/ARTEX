---
name: scopesentry
description: "Manage the ScopeSentry ASM / security scanning platform (projects, scan tasks, templates, assets, nodes) through its MCP tools. Use when the user mentions ScopeSentry, scan tasks, scan templates, or querying/collecting assets (subdomains, ports, URLs) for a project or root domain."
mcps: ScopeSentry
---

# ScopeSentry MCP Usage Guide

For users with an **already-deployed ScopeSentry instance**. Connect to the platform through Cursor (or another MCP client); no local source code is needed.

## 1. Preparation

### 1.1 Confirm the service is reachable

- Default web interface: http://<host>
- MCP endpoint: http://<host>/mcp (if a reverse proxy or frontend proxy sits in front, the actual /mcp address takes precedence)

### 1.2 Create an API Key

1. Log in to the ScopeSentry web UI in a browser
2. Go to the **API Key** management page and create a key (or create one through an endpoint provided by the administrator)
3. Save the returned ssk_... string (**shown only once**)

### 1.3 Configure Cursor MCP

Cursor → Settings → MCP → Add server:

```json
{
  "mcpServers": {
    "scopesentry": {
      "url": "http://<your host>:8082/mcp",
      "headers": {
        "X-API-Key": "ssk_your_key"
      }
    }
  }
}
```

You can also use: `Authorization: Bearer ssk_your_key`

After configuration is complete, restart the MCP or reload Cursor, and confirm that `list_projects`, `list_assets`, etc. appear in the tool list.

---

## 2. Tool overview


| Tool                   | Purpose           |
| ---------------------- | ----------------- |
| `list_projects`        | Project tree grouped by tag (includes project ID) |
| `list_projects_data`   | Paginated project list, searchable by name |
| `get_project`          | Project details |
| `create_project`       | Create a project |
| `list_tasks`           | Scan task list |
| `get_task`             | Task details |
| `list_scan_templates`  | Scan template list |
| `get_scan_template`    | Template details |
| `list_plugin_modules`  | Scan pipeline module names |
| `list_plugins`         | Available plugins (includes hash, default arguments) |
| `create_scan_template` | Create a scan template |
| `create_scan_task`     | Create a scan task |
| `list_assets`          | Query assets of every kind (paginated list) |
| `count_assets`         | Count assets (`/api/assets/common/total`) |
| `get_asset_detail`     | Asset or vulnerability details |
| `add_asset_tag`        | Add a tag to an asset |
| `list_nodes`           | Scan node list |


The MCP tool descriptions (schema) are authoritative for each tool's parameters; `list_assets` / `count_assets` use the same search and filter syntax, so read the `list_assets` description before querying assets.

When you need to know [how many entries there are in total], use `count_assets` (which corresponds to the web pagination-total endpoint); there is no need to page through `list_assets` repeatedly just to count the total.

---

## 3. Common workflows

### 3.1 Query assets by project

When the user or the context **already provides a project condition**, prefer passing `filter.project` to narrow the scope, so that excessive cross-project data does not slow down the response. If there is no explicit project, the project filter does not have to be added.

1. list_projects or list_projects_data to get the target project's **ObjectID** (id / children[].value)
2. list_assets passing filter.project (**must be the ID; do not write the project's Chinese name**)

```json
{
  "asset_type": "asset",
  "pageIndex": 1,
  "pageSize": 20,
  "search": "domain=^example.com",
  "filter": {
    "project": ["<project ObjectID>"]
  }
}
```

### 3.2 Create a scan task

1. list_nodes to get the names of the online nodes
2. list_scan_templates or create_scan_template to get the template **ObjectID**
3. create_scan_task: name and node are required; template takes the template ID (the template name is not allowed)

**Target source targetSource (same as the Web UI):**

| targetSource | Description | Required parameters |
| --- | --- | --- |
| `general` | Enter targets directly | `target` |
| `project` | Read targets from projects | `project` (array of project ObjectIDs) |
| `asset` | Search the Web asset store | `search`; optional `project`, `filter`, `targetNumber` |
| `RootDomain` | Search the root domain store | `search`; optional `project`, `filter`, `targetNumber` |
| `subdomain` | Search the subdomain store | `search`; optional `project`, `filter`, `targetNumber` |
| `UrlScan` | Search URL scan results | `search`; optional `project`, `filter`, `targetNumber` |
| `*Source` (e.g. `subdomainSource`) | Created from [select/search] on the asset page | use `search` when `targetTp=search`; use `targetIds` when `targetTp=select` |

**Example — scan the root domain directly:**

```json
{
  "name": "example-subdomain-collection",
  "node": ["node-1"],
  "template": "<template ObjectID>",
  "targetSource": "general",
  "target": "example.com\nfoo.com",
  "project": ["<project ObjectID>"]
}
```

**Example — continue scanning from the subdomain database (filtered by the previous task name):**

```json
{
  "name": "example-ports-and-vulnerabilities",
  "node": ["node-1"],
  "template": "<follow-up module template ObjectID>",
  "targetSource": "subdomain",
  "search": "task==\"example-subdomain-collection\"",
  "project": ["<project ObjectID>"]
}
```

### 3.3 Full information gathering on a root domain (two-stage approach recommended)

When the input is a **root domain** and **full information gathering** is required, run two separate scans instead of running the whole pipeline at once.

**Reason:** distributed tasks are dispatched in units of **a single target**. When a root domain is used as the target, once a node is assigned that root domain, the subdomains discovered on that node will also keep running the subsequent modules on that same node, which easily causes uneven load, slow speed and errors.

**Best practices:**

1. **Stage 1 — subdomain collection only**
   - targetSource: general
   - target: all root domains (multiple lines)
   - Template: enable only SubdomainScan and SubdomainSecurity (subdomain scanning + subdomain takeover)
   - Use get_task to wait for the task to finish

2. **Stage 2 — follow-up modules**
   - targetSource: subdomain
   - search: task==<Stage 1 task name> (exact match on the task name)
   - Optional project to narrow the range
   - Templates: port scanning, asset mapping, vulnerability scanning and so on (SubdomainScan may be omitted)
   - Subdomains are distributed to each node as independent targets, which gives higher parallel efficiency

You can also filter by task name on the [Subdomains] asset page in the web UI and then use [Create Task from Subdomains]; the effect is the same.

```mermaid
flowchart LR
  A[Root domain list] --> B[Stage 1: general + SubdomainScan]
  B --> C[Subdomains stored]
  C --> D[Stage 2: subdomain + task==stage 1 task name]
  D --> E[Port/asset/vulnerability and other modules]
```

### 3.4 Create a scan template

1. list_plugin_modules → list of module names
2. list_plugins (can be filtered by module) → each plugin's hash and default parameter
3. create_scan_template: use modules to specify [module → array of plugin hashes]

---

## 4. Asset queries (list_assets / count_assets)

`count_assets` uses the same `asset_type`, `search`, and `filter` as `list_assets`, and returns `{ "total": N }`, corresponding to the web-side `/api/assets/common/total`.

```json
{
  "asset_type": "subdomain",
  "search": "task==\"<task name>\"",
  "filter": {"project": ["<project ObjectID>"]}
}
```

**Performance advice (applies to both list_assets and count_assets):** when there is a project condition, prefer filter.project to narrow the range; in search, use == exact match or ^ prefix match on indexed fields whenever possible (see [4.3](#43-search-expressions)), and avoid large-scale = fuzzy queries that slow down the response. When there is no project context, do not force a project filter.

For the types that support `filter.project`, see the table in [4.4](#44-filter-exact-filtering).

### 4.1 Asset type asset_type

`asset`、`RootDomain`、`subdomain`、`app`、`mp`、`UrlScan`、`SensitiveResult`、`DirScanResult`、`crawler`、`vulnerability`、`PageMonitoring`、`IPAsset`、`SubdomainTakerResult`

Alias examples: `web`→asset, `vuln`→vulnerability, `ip`→IPAsset, `url`→UrlScan

### 4.2 Parameter reference


| Parameter                | Description                             |
| ------------------------ | --------------------------------------- |
| `pageIndex` / `pageSize` | Pagination, defaults 1 / 20 |
| `search`                 | Search expression (see the next section) |
| `filter`                 | Exact-match filter JSON (see the next section) |
| `sort`                   | Only UrlScan and DirScanResult support sorting by `length` |
| `sid`                    | SensitiveResult only: sensitive rule name |


search and filter **can be used at the same time**.

### 4.3 search expressions

Custom DSL (**not SQL**):


| Operator  | Meaning   | Index | Example                          |
| ---- | ---- | ---- | --------------------------- |
| `=`  | Fuzzy match (regex) | No index | `domain=example`            |
| `==` | Exact match (equality) | **Uses index** | `port==443`                 |
| `!=` | Exclude   | — | `port!="80"`                |
| `&&` | AND    | — | `domain==example.com && port==443` |
| `||` | OR    | — | `title=admin || body=login` |


**Indexes and operators:** Fields such as domain, ip, port and title are indexed, but only **== exact equality** or **prefix matching where the value starts with ^** (for example domain=^example.com) can use the index; **= is converted into a regex fuzzy match and cannot use the index**, which easily becomes slow when the data volume is large.

**Search fields common to all types:** tag, task (task name), rootDomain

**project cannot be written inside search** (invalid, or raises an error when combined with &&). To filter by project, use filter.project.

**Commonly used search fields for each type:**


| asset_type           | Fields                                                                                |
| -------------------- | ----------------------------------------------------------------------------------- |
| asset                | domain, ip, port, service, app, title, statuscode, icon, banner, type, body, header |
| RootDomain           | domain, icp, company                                                                |
| subdomain            | domain, ip, type, value                                                             |
| app                  | name, icp, company, category, description, url, apk                                 |
| mp                   | name, icp, company, category, description, url                                      |
| UrlScan              | url, input, source, resultId, type                                                  |
| SensitiveResult      | url, sname, body, info, md5                                                         |
| DirScanResult        | url, statuscode, redirect, length                                                   |
| vulnerability        | url, vulname, matched, request, response, level                                     |
| crawler              | url, method, body, resultId                                                         |
| PageMonitoring       | url, hash, diff, response                                                           |
| IPAsset              | ip, domain, port, service, webServer, app                                           |
| SubdomainTakerResult | domain, value, type, response                                                       |


**search example:**

- domain==www.example.com && port==443 (exact match, uses index)
- domain=^example.com (prefix match, uses index)
- ip==192.168.1.1
- task==some task name
- level==high (vulnerability)
- statuscode==200 (DirScanResult)

Only use `=` when you need a fuzzy contains match, for example `title=admin` (it does not use the index, so it is best combined with conditions such as project to narrow the range).

### 4.4 filter for exact filtering

JSON object: multiple values under the same key are **OR**, different keys are **AND**.

**Prefer project when a project condition is available:** If the user or the context has already specified a project and asset_type supports project, include it to narrow the scope; when there is no project information, it is not mandatory.


| filter key   | Meaning | Value notes |
| ------------ | -------- | -------------------------------------------------------- |
| `project`    | Owning project | **ObjectID**, obtained with `list_projects` / `list_projects_data` |
| `task`       | Source task | **Task name**, use the `name` from `list_tasks` |
| `port`       | Port | e.g. `"443"` |
| `service`    | Service/protocol | e.g. `"https"` |
| `app`        | Application fingerprint | e.g. `"Nginx"` |
| `icon`       | Icon hash |  |
| `statuscode` | HTTP status code | Mainly used for asset |
| `status`     | Status | UrlScan/DirScan HTTP code; handling status for vulnerabilities/sensitive info |
| `level`      | Vulnerability severity | critical / high / medium / low / info |
| `type`       | Type | e.g. subdomain record type A, CNAME |
| `color`      | Sensitive rule color | SensitiveResult |
| `sname`      | Sensitive rule name | SensitiveResult |
| `tags`       | Tags |  |


**Available filter keys for each type:**


| asset_type                            | filter key                                                      |
| ------------------------------------- | --------------------------------------------------------------- |
| asset                                 | project, port, service, app, icon, statuscode, type, task, tags |
| RootDomain                            | project, tags                                                   |
| subdomain                             | project, type, task, tags                                       |
| app / mp                              | project, tags                                                   |
| UrlScan                               | status, tags                                                    |
| DirScanResult                         | status, tags                                                    |
| SensitiveResult                       | status, color, sname, tags                                      |
| crawler                               | project, task, tags                                             |
| vulnerability                         | project, level, status, task, tags                              |
| PageMonitoring / SubdomainTakerResult | tags                                                            |
| IPAsset                               | project, port, service, app                                     |


**filter example:**

```json
{"project": ["<project ObjectID>"], "port": ["443"]}
```

**Combined query example:**

```json
{
  "asset_type": "asset",
  "search": "domain=^baidu && port==443",
  "filter": {"project": ["<project ObjectID>"]},
  "pageIndex": 1,
  "pageSize": 10
}
```

**Note:**

- When there is a project condition, prefer passing filter.project (where supported); without project context it is not mandatory
- Do not put the project display name in filter.project
- Use == for known values and ^ for prefixes; avoid overusing the = fuzzy match on large tables
- For UrlScan HTTP status use filter.status; for DirScanResult you may use statuscode==200 in search
- For SensitiveResult by rule name: in search use sname=rule name, or use filter.sname

### 4.5 Sorting with sort

Supported only by **UrlScan** and **DirScanResult**:

```json
{"length": "ascending"}
```

Other types ignore `sort` and use the default ordering by time.

---

## 5. Scan template module names

`TargetHandler`、`SubdomainScan`、`SubdomainSecurity`、`PortScanPreparation`、`PortScan`、`PortFingerprint`、`AssetMapping`、`AssetHandle`、`URLScan`、`WebCrawler`、`URLSecurity`、`DirScan`、`VulnerabilityScan`、`PassiveScan`

---

## 6. Troubleshooting


| Symptom   | Handling                                           |
| --------- | -------------------------------------------------- |
| MCP has no tools | Check the URL, the API Key, and whether ScopeSentry is running |
| 401 / 403 | Re-create or replace the API Key |
| Assets cannot be found | Confirm `filter.project` is an ObjectID; do not write project in search |
| Template/task creation fails | `template` must be a template ObjectID; `node` must be the name of an online node |
| Query is very slow / hangs | When a project exists, add `filter.project`; in search, use `==` or the `^` prefix for indexed fields and avoid `=`; reduce `pageSize` |


---

