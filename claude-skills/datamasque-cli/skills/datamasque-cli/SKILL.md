---
name: datamasque-cli
description: Use when the user wants to interact with a DataMasque instance — start masking runs, check run status, list connections or rulesets, manage seeds, manage ruleset libraries, manage table references, check system health, configure the AI Engine, or any task involving the DataMasque API. Triggers on "mask the data", "start a run", "check the run", "list connections", "list rulesets", "upload a seed", "check DataMasque health", "dm status", "ruleset library", "table reference", "cross-system consistent masking", "configure the AI Engine", "set the AI Engine URL", or any request to operate DataMasque programmatically.
argument-hint: e.g. "start a run with docx_masking on var_input_docx"
user-invocable: true
---

# DataMasque CLI

Operate a DataMasque instance via the `dm` command-line tool.

Run `dm catalog --compact` for a JSON list of every subcommand. The sections
below cover idioms the catalog can't show you.

## Output and errors

In agent mode — auto-detected when stdout is not a TTY, `AI_AGENT` is set, or
`DM_OUTPUT=json` — output is JSON on stdout, errors are JSON on stderr:

```json
{"error": {"code": "not_found", "message": "...", "hint": "..."}}
```

`error.code` is the stable identifier; branch on it rather than the message.
The set is `not_found`, `invalid_input`, `ambiguous`, `auth_required`,
`auth_failed`, `conflict`, `transport_error`, `cancelled`, `forbidden`,
`error`. Exit code is non-zero on any error; exit 2 specifically means a CLI
usage error (unknown flag, missing argument) from typer, exit 10 means the user
declined a confirmation prompt, and exit 11 means the logged-in user lacks
permission.

`DM_OUTPUT=table` forces human-readable output.

## Authentication

Set `DATAMASQUE_URL`, `DATAMASQUE_USERNAME`, `DATAMASQUE_PASSWORD` to auth
without saving anything (right choice for CI / one-offs). For interactive
use, `dm auth login --profile <name>` prompts and persists to
`~/.config/datamasque-cli/config.toml`. `--insecure` (on login) or
`DATAMASQUE_VERIFY_SSL=false` (per call) skip TLS verification.

## Quick start: a masking run

```bash
dm connections list                                   # find a source
dm rulesets list                                      # find a ruleset
dm run start -c <source> -r <ruleset> [-d <dest>]     # blocks until done
```

Add `--background` to return immediately with the run id, then poll with
`dm run wait <id>`, `dm run status <id>`, or `dm run logs <id> --follow`.
Pass repeated `--options key=value` for server-side knobs
(e.g. `--options batch_size=1000 --options dry_run=true`).

## Idioms and gotchas

- **Database and file rulesets.** A `database` and a `file` ruleset can
  share a name, so `customers` can exist as both. `dm run start` reads the
  source connection's type and picks the matching ruleset automatically.
  For `get` / `create` / `delete`, pass `--type database|file` only when
  two rows share the name and you need to disambiguate.

- **Projects.** Every resource belongs to one project, and names are unique
  per project (per project and type for rulesets and discovery configs). Lists show each resource's project, and `--project <name>`
  narrows a list to one project. A create with no `--project` updates the
  resource of that name in the one project that has it (same type, for
  rulesets and discovery configs). Otherwise a create or upload with no
  `--project` goes into the instance's only project, and fails with
  `ambiguous` when there are several. A get or delete fails with `ambiguous` when the name
  exists in two projects; pass `--project` to pick one.
  `dm projects` creates, renames and deletes projects (delete needs `--to`, the
  project that takes its resources, or `--delete-resources`, which deletes
  them with the project). Before `--delete-resources`, run the same command
  with `--check`: it reports how many resources the delete removes, or exits
  `conflict` and lists what stops the delete. The delete asks for confirmation;
  pass `--yes` only after the user agrees to lose the resources. With `--yes`
  it deletes every resource in the project when it runs, including one
  created after the `--check`.
  `dm resources move --to <project>` moves
  resources selected by `--project`, `--type`, `--search` or exact names; it
  moves nothing and exits `conflict` when any of them clashes with the
  destination. Add `--check` to only preview.

- **File masking needs a destination.** Database masking is in-place;
  file masking writes through to a destination connection and fails
  with `invalid_input` without `--destination`.

- **`dm run start` blocks by default.** No flag needed for "wait then
  return"; use `--background` only when you genuinely want fire-and-forget.

- **`dm run report` is file-masking-only.** The CSV is one row per file
  the worker considered, with `path`, `file_size`, `file_type`, and
  `skip_reason` (e.g. "File archived with Glacier", "File type unsupported
  by data discovery", "Matched a skip filter"). Database runs don't
  produce a report — `not_found` is expected for them, and for any run
  that hasn't reached a terminal state yet.

- **`dm libraries delete` refuses to delete libraries imported by a
  ruleset.** Run `dm libraries usage <name>` first to see what depends on
  it; pass `--force` only after you've made an informed decision.

- **`dm connections update` preserves the UUID.** Use it to rotate
  passwords or change hosts without invalidating the rulesets and runs
  that already reference the connection.

- **`dm rulesets create` is also "update"** — it reads the existing
  `mask_type` from the server, so you only need `--type` for brand-new
  rulesets or to disambiguate a same-name update.

- **Discovery is a kind of run.** `dm discover schema <connection>` kicks
  off a discovery run and returns a run id. Poll with `dm run status <id>`,
  then fetch results with `dm discover schema-results <id>` /
  `sdd-report` / `db-report` / `file-report`.

- **Configurable discovery and Safe Data Preview.** Save a discovery config
  with `dm discover configs create` (start from `dm discover configs defaults`),
  then run `dm discover schema <connection> --config <name>`. When the config
  enables in-data discovery with safe data preview, `dm discover schema-results
  <id> --json` carries a `safe_data_preview` per column — value distributions,
  patterns, and cardinality worth reading before choosing masks. It is JSON-only; 
  `file-report --json` exposes the same per locator.

- **`dm rulesets validate --file <file> --type <type>`** runs server-side
  validation without committing the ruleset. Use this before `create`
  when you want a clean failure mode for bad YAML.

- **"Build a ruleset" usually means the `ruleset-builder` skill, not
  `dm rulesets generate`.** `generate` is server-side scaffolding from a
  JSON generation request. The `ruleset-builder` skill (separate skill in
  this repo) handles the production-quality workflow — hash columns,
  library extraction, refinement — which is what users typically want.

- **Names or UUIDs, either works.** `dm connections get <x>`,
  `dm run start -c <x>`, `dm discover schema <x>`, etc. all try the name
  first and fall back to a UUID match. Prefer names for readability;
  reach for UUIDs only when names collide (rare).

- **Table references are the identity map behind cross-system consistent
  masking.** `dm table-references create --name <n> --connection <c>
  --source <path-or-schema.table>` registers one; a ruleset then addresses
  it by name via the `table_reference` hash source in `hash_columns`
  (`source_key`/`target_key`/`value`) — this CLI doesn't generate or
  validate that ruleset syntax. `create` is create-or-update like
  `dm connections create`; `--file`'s JSON needs a connection **ID**, not
  a name, unlike the `--connection` flag.
