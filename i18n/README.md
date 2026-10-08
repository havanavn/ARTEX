# ARTEX → English

Translates the ARTEX UI and backend messages from Chinese to English **without
committing anything**, so pulling a new upstream release costs minutes instead
of a merge war.

## Why it is built this way

The obvious approach — translate the files and keep the result on a branch —
turns every upstream edit to a translated line into a merge conflict, forever.
There are ~4,800 translatable segments across 209 files and the project is
active.

So nothing is committed. `main` stays byte-identical to upstream. The
translation lives in `dict.json`, keyed by the **original Chinese string**, and
is re-applied to the working tree on demand. Upstream can rename files, move
functions or reformat freely: as long as a Chinese string itself is unchanged,
its translation still lands. Only genuinely new text needs work.

`i18n/` is listed in `.git/info/exclude`, so it never appears in `git status`
and survives every pull.

## Daily use

```bash
./i18n/update.sh      # restore → git pull → translate what is new → apply → verify
```

or, without pulling:

```bash
./i18n/sync.sh                 # re-translate and re-apply
./i18n/sync.sh --no-translate  # apply the dictionary only, no LLM calls
./i18n/restore.sh              # back to pristine Chinese
```

`sync.sh` always reverts first and re-applies from a pristine tree, so it is
deterministic and safe to run repeatedly. It reverts **only the files it
translated** (tracked in `applied.json`) — never `git checkout -- .` — so your
own edits to other tracked files, such as the port bindings in
`docker-compose.yml`, are left alone.

## Making the translation actually run

`docker-compose.yml` pulls a prebuilt image from Docker Hub, so editing the
source changes nothing by itself. Build your own image:

```bash
./i18n/sync.sh        # apply translations to the source
./i18n/deploy.sh      # build binary + overlay image + restart the stack
```

`deploy.sh` overlays the new binary onto the prebuilt upstream image
(`i18n/Dockerfile.local`), so it needs no network and takes seconds.
`docker-compose.override.yml` (untracked) points the `artex` service at
`artex:local`, leaving the tracked `docker-compose.yml` and your port edits
alone.

**Existing vs fresh database.** Tool descriptions, tool schemas and agent
prompts are seeded first-insert-only, so a database seeded by the Chinese image
keeps that Chinese even after you deploy the English binary. Simplest fix on a
throwaway/local DB is to reseed from scratch:

```bash
docker compose down && docker volume rm artex_pgdata && docker compose up -d
```

The English binary then seeds every prompt, tool description and schema in
English on first boot; open the UI and set a new password on the first-run
screen. To keep an existing database instead, use `i18n/dbsync.sql` for tool
descriptions and the UI's reset-to-default for agent prompts.

## Two passes

**Pass 1 — UI and messages** (`dict.json`). Unit: a short segment. Covers
`.go`/`.ts`/`.tsx` under the scope in `config.json`.

**Pass 2 — LLM prompts** (`dict.prompts.json`, `prompts.py`). Unit: a whole
string literal or a whole Markdown paragraph, because an instruction block
translated line by line turns into disconnected fragments. Covers `agent/`,
`skills/*.md`, `intercept/prompt.go` and the tool descriptions pass 1 holds back.

`sync.sh` runs both. `sync.sh --ui-only` runs just the first, leaving every
prompt in Chinese.

## What is translated

In scope: `.go`, `.ts` and `.tsx`, selected **by extension** so a package added
by a future release is picked up with no config change.

Deliberately left in Chinese:

| Held back | Why |
| --- | --- |
| Code comments | Not user-visible. `translate_comments` in `config.json` flips this |
| Comments inside `agent/` | Developer notes; the model never sees them |
| `never_translate_in` entries | Literals matched against data the program did not write |
| `chat_mentions.go` + `chat-mentions.ts` | See *Known limits* |
| Tests, mock data, `README.md`, `CHANGELOG.md`, `.sql` | Not user-facing, or data-matching |

Everything else reaches English through one pass or the other. The
`llm_facing_*` rules in `config.json` do not silence text — they route it from
pass 1 to pass 2, where a tool description is translated as a whole instead of
as loose fragments.

`report.json` lists what every file contributed and exactly what was held back
and why, so the boundary stays auditable as upstream changes.

## Safety

A translation is spliced into a Go or TypeScript string literal verbatim, so
`validate_translation` rejects any that

- contains `"`, `'`, `` ` ``, `\`, `<` or `>` — each would end the literal early
  or open a JSX tag. Pass 2 relaxes this per format, since a backtick is fatal
  in a Go raw string and ordinary in Markdown;
- drops, invents or alters a placeholder — `%d`, `%s`, `${name}`, and bare
  `{expr}`, which in JSX text is a live JavaScript expression;
- still contains Chinese.

Rejected entries go to `rejected.json` and are simply left untranslated; they
never reach the source tree. `apply.py` refuses to run at all if `dict.json`
holds an unsafe entry.

Segmentation is the other half of that guarantee. A segment is a run of CJK text
that may absorb inner ASCII glue — `删除资产 ${n} 条` stays one unit, so it
translates as a sentence rather than two dangling fragments — but the glue may
never contain a quote, backslash or angle bracket. A segment therefore cannot
span a string boundary or a JSX element boundary.

## Carrying prompts into an existing database

Translating the source is not enough for a database that has already run. Both
seed paths skip rows that exist — deliberately, so a restart cannot wipe edits
made in the UI:

- `SeedTool` inserts tool rows `ON CONFLICT DO NOTHING`;
- `SeedPromptIfEmpty` leaves an agent that already has a prompt alone, and
  `reseedWorkerPrompt` is guarded by a one-shot settings flag.

A **fresh database** therefore comes up fully English with no extra step. For an
**existing** one:

```bash
python3 i18n/dbsync.py     # writes i18n/dbsync.sql
docker compose exec -T postgres psql -U artex -d artex < i18n/dbsync.sql
```

That updates only `tools.description`, so per-tool `agents` bindings and
`enabled` flags survive. Each statement is a no-op unless a row still holds that
exact Chinese text, so it is safe to re-run.

Agent prompts are versioned, so reset them from the UI instead: **System →
Agent → each agent → reset to default**. That appends the new English default as
a fresh version and keeps the previous one in history.

## Known limits

- **Chat `@` mentions stay Chinese.** The mention token `@[漏洞#12 …]` is written
  by the frontend and parsed by both `web/src/lib/chat-mentions.ts` and
  `server/chat_mentions.go`, each with its own copy of the type list. Translating
  the two copies in lockstep is fragile across upstream edits, so both files are
  excluded and the wire format stays Chinese end-to-end.
- **Pre-existing approval rows.** Intercept reasons are stored with a `[模型]`
  prefix. New rows get the translated prefix and every Go reader is translated
  with them, but `db/schema.sql` is out of scope, so rows written *before* the
  translation can show their decision source as `unknown` in the approvals
  filter. Cosmetic, and only on a database that predates the switch.
- **`go test` fails.** Tests assert against Chinese literals and are deliberately
  not translated. Run tests on a pristine tree (`./i18n/restore.sh`).

## Files

| File | Role |
| --- | --- |
| `dict.json` | The translation memory. The only file worth backing up |
| `config.json` | Scope, glossary, LLM-facing rules, protected literals |
| `core.py` | Scanner: comments, call arguments, declarations, segments, validation |
| `extract.py` | → `missing.json` (todo) and `report.json` (audit) |
| `translate.py` | Fills `missing.json` via `claude -p`, validates, merges. Resumable |
| `prompts.py` | Pass 2: `extract` / `translate` / `apply` / `restore` for LLM prompts |
| `dbsync.py` | Generates `dbsync.sql` for an already-seeded database |
| `apply.py` | Writes the dictionary into the working tree, records `applied.json` |
| `restore.sh` / `sync.sh` / `update.sh` | Revert / re-apply / pull-and-re-apply |

## Editing a translation

Edit `dict.json`, then `./i18n/sync.sh --no-translate`. Values are keyed by the
Chinese source, so one edit fixes every occurrence in the codebase at once.
