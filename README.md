# DataMasque CLI

Official command-line interface for the
[DataMasque](https://datamasque.com/) platform.

DataMasque is a data masking platform that replaces sensitive data with realistic but non-production values,
so teams can use production-shaped data in non-production environments without exposing PII.

DataMasque CLI `dm` covers:

- connections, rulesets, ruleset libraries, and masking runs
- in-flight masking (IFM) ruleset plans and on-demand mask requests
- schema discovery and sensitive-data discovery
- users, files, and DataMasque instance administration

<p align="center">
  <img src="assets/demo.gif" width="820" alt="DataMasque CLI demo — running dm version, listing connections, and checking a masking run">
</p>

## Installation

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```console
uv tool install datamasque-cli
```

This installs `dm` as a command in your terminal.

To run without installing:

```console
uvx --from datamasque-cli dm
```

## Quickstart

> [!NOTE]
> `dm auth login` writes credentials in plain text (mode 600).
> For shared hosts or any machine you'd rather not leave credentials on disk, [set environmental variables](#configuration) instead.
>
> Either way, prefer a `mask_builder` or `mask_runner` role over admin.

```console
# Save credentials
dm auth login

# Browse configurations
dm connections list
dm rulesets list

# Start a masking run
dm run start --connection mydb --ruleset myruleset

# Check progress on masking runs
dm run list --status running
dm run logs 42 --follow
```

`dm run start` and `dm run wait` block until the run finishes.
Pass `--background` to `start` to skip the wait.

## Claude Code skills

The [`claude-skills/`](claude-skills/) directory ships three
[Claude Code](https://claude.com/claude-code) plugins that drive `dm` on your behalf:

- **`datamasque-cli`** — operate a DataMasque instance (start runs, list connections, fetch discovery reports).
- **`ruleset-builder`** — turn auto-generated rulesets into production-ready ones.
- **`ruleset-splitter`** — join many-file rulesets into one file for editing, then re-split.

Install via the Claude Code plugin marketplace:

```
/plugin marketplace add datamasque/datamasque-cli
/plugin install datamasque-cli@datamasque-tools
/plugin install ruleset-builder@datamasque-tools
/plugin install ruleset-splitter@datamasque-tools
```

See [`claude-skills/README.md`](claude-skills/README.md) for more.

## Shell completion

`dm` provides built-in completion for bash, zsh, and fish:

```console
dm --install-completion
```

Restart your shell, then `dm run <TAB>` and friends will complete subcommands.
`dm --show-completion` prints the script without installing it.

## Configuration

To use environmental variables for DataMasque Authentication,
set `DATAMASQUE_URL`, `DATAMASQUE_USERNAME`, and `DATAMASQUE_PASSWORD`.
These take precedence over any saved profile for that call.

Otherwise, `dm auth` credentials live in `~/.config/datamasque-cli/config.toml` (mode `0600`).

Manage multiple instances by passing `--profile` to `dm auth login`,
then `dm auth use <profile>` to switch the default,
or `--profile <name>` on any command to override per-call.

For instances with self-signed or expired TLS certificates
(typically a local dev box),
pass `--insecure` to `dm auth login` to persist the toggle on the profile,
or set `DATAMASQUE_VERIFY_SSL=false` to skip verification per call.

## Projects

Every connection, ruleset, library, discovery config, seed, file and table reference belongs to one project.
This CLI needs DataMasque v3.26.23.0 or later; use an earlier CLI release with older versions.

- `--project` takes a project name (any case) or its numeric ID.
- List commands show each resource's project, and `--project` lists only that project's resources
  (plus the built-in seeds, for `dm seeds list`).
- Create, upload and validate commands put the resource in the `--project` project.
  Without `--project`, a create updates the resource of that name in the one project that has it
  (for rulesets and discovery configs, the one of the same type).
  Otherwise they use the instance's only project, and fail asking for one when there are several.
- Get, update and delete commands find a resource by name in any project.
  When the name exists in more than one project they fail asking for `--project`.

```console
dm rulesets list --project Finance
dm rulesets create --name customers --file rules.yaml --type database --project Finance
dm seeds upload names.csv --project Finance
dm run start -c finance_db -r customers --project Finance
```

## Commands

### Authentication

```console
dm auth login                                   # Interactive — prompts for URL, username, password
dm auth login --profile staging                 # Save credentials under a named profile
dm auth login --insecure                        # Skip TLS verification (self-signed / expired cert)
dm auth status                                  # Show current auth + licence
dm auth list                                    # List configured profiles
dm auth use <profile>                           # Switch active profile
dm auth logout                                  # Remove stored credentials
```

### Connections

```console
dm connections list                             # List all connections (includes source/destination role)
dm connections get <name>                       # Show connection details
dm connections create --file conn.json          # Create from JSON
dm connections create --name <n> --type database --db-type postgres \
    --host <h> --port 5432 --database <d> --user <u> --password <p>
dm connections test <name>                      # Verify reachability (DB handshake / filesystem / bucket)
dm connections update <name> --password <new>   # Rotate a field in place, preserving the UUID
dm connections delete <name>                    # Delete a connection
```

### Rulesets

```console
dm rulesets list [--type database|file]           # List all rulesets, or filter by type
dm rulesets get <name> [--type database|file]     # Show details; --type disambiguates same-name rulesets
dm rulesets get <name> --yaml                     # Print raw YAML only
dm rulesets create --name <n> --file rules.yaml   # Create/update (type read from the existing ruleset)
dm rulesets create --name <n> --file rules.yaml [--type database|file]  # Force a type
dm rulesets delete <name> [--type database|file]  # Delete a ruleset
dm rulesets generate --file request.json          # Generate from schema
dm rulesets generate --file req.json -o out.yaml  # Generate to file
dm rulesets validate --file rules.yaml --type database|file  # Validate against server (YAML under 60 KiB)
dm rulesets status <name>                         # Validation status; poll after creating YAML of 60 KiB+
dm rulesets export-bundle -o bundle.zip           # Export rulesets + libraries, by project
dm rulesets export-bundle -o bundle.zip --include-seed-files  # Also bundle the custom seed files they use
dm rulesets import-bundle --file bundle.zip       # Import a previously exported bundle
dm rulesets import-bundle -f bundle.zip --overwrite-rulesets --overwrite-libraries  # Replace existing entries
dm rulesets import-bundle -f bundle.zip --fallback-project <project>  # Project for items filed under none
```

### Ruleset libraries

```console
dm libraries list                                 # List all libraries
dm libraries get <name>                           # Show library details
dm libraries get <name> --yaml                    # Print raw YAML only
dm libraries create --name <n> --file lib.yaml    # Create/update from file
dm libraries create --name <n> --file lib.yaml --project pii   # In a given project
dm libraries delete <name>                        # Delete a library
dm libraries validate <name>                      # Re-validate against current server schema
dm libraries status <name>                        # Validation status; poll after creating YAML of 60 KiB+
dm libraries usage <name>                         # Show rulesets using it, with their projects
```

### Table references

```console
dm table-references list                                                # id, name, connection (ID), source
dm table-references get <name>                                          # Show full details
dm table-references create --file reference.json                       # Create/update from JSON — connection must be an ID, not a name
dm table-references create --name <name> --connection <name-or-id> --source <path-or-schema.table>
dm table-references create --name <name> --connection <name-or-id> --source data.csv --format parquet  # Format is explicit, never inferred from --source
dm table-references update <name> --source <new-path>                   # Change selected fields, preserving the id
dm table-references update <name> --delimiter ';' --null-string NULL    # Any CSV/format flag replaces options wholesale, not a merge
dm table-references delete <name>                                       # Delete a table reference
```

### Projects

```console
dm projects list                                    # id, name, description, created
dm projects list --include-deleted                  # Adds deleted projects, with a deleted column
dm projects get <name-or-id>                        # Show a project's details
dm projects create --name <name> --description "<text>"
dm projects update <name-or-id> --name <new-name>   # Rename; --description changes the description
dm projects delete <name-or-id> --to <name-or-id>   # Move every resource to the --to project, then delete
dm projects delete <name-or-id> --to <name-or-id> --check  # Only list what would stop the delete
```

Creating, renaming and deleting projects needs an admin user.
Renaming makes rulesets and configurations that import one of the project's libraries by the old project name invalid.

### Moving resources

```console
dm resources move --project Finance --to Archive                # Every resource in Finance
dm resources move customers orders --type rulesets --to Archive # Rulesets with these exact names, from any project
dm resources move --search payroll --to HR --check              # Only list the matches and what would stop them moving
```

Resources move with their files and runs. `--project`, `--type`, `--search` and names combine; pass at least one.
All of the resources move, or none do. A resource that clashes with the destination (same name, or a file in the way)
stops the move, and the command exits with the `conflict` code, listing each one. A resource already in the
destination stays there, and the others move.

### In-flight masking

The IFM service runs alongside the admin server,
reached at `<DataMasque URL>/ifm`.

```console
dm ifm list                                            # List ruleset plans
dm ifm get <name>                                      # Show plan metadata
dm ifm get <name> --yaml                               # Print the ruleset YAML
dm ifm create --name myplan --file rules.yaml          # Create (server suffixes a random string to the name)
dm ifm create --name myplan --file rules.yaml --disabled --log-level DEBUG
dm ifm update <name> --file rules.yaml                 # Replace the ruleset YAML
dm ifm update <name> --enabled                         # Toggle without re-sending the YAML
dm ifm update <name> --log-level INFO
dm ifm delete <name> --yes                             # Delete a plan
dm ifm mask <name> --data input.json                   # Mask a JSON list of records
dm ifm mask <name> --data -                            # Read records from stdin
dm ifm verify-token                                    # Show scopes granted to the current IFM token
```

### Masking runs

```console
dm run start -c <conn> -r <ruleset>                          # Start a run and block until done
dm run start -c <conn> -r <ruleset> --background             # Start and return immediately
dm run start -c <conn> -r <ruleset> --options batch_size=1000 --options dry_run=true
dm run retry <id>                                             # Re-run with the same config as an existing run
dm run status <id>                                            # Get run status
dm run list                                                   # List recent runs
dm run list --status running                                  # Filter by status
dm run logs <id>                                              # Show execution logs
dm run logs <id> --follow                                     # Stream logs until terminal state
dm run cancel <id>                                            # Cancel a running job
dm run wait <id>                                              # Block until complete
dm run report <id>                                            # Download the masking run CSV report
```

### Users

```console
dm users list                                   # List all users
dm users create --username <u> --email <e> --role mask_builder
dm users reset-password <username>              # Reset to temp password
dm users delete <username>                      # Delete a user
```

### Discovery

```console
dm discover schema <connection>                      # Schema discovery (built-in keyword-driven)
dm discover schema <connection> --config <name>      # Schema discovery from a saved database config
dm discover schema <connection> --json               # {"id": <run-id>}
dm discover schema-results <run-id>                  # List schema-discovery results once the run finishes
dm discover file <connection>                        # File data discovery (built-in keyword-driven)
dm discover file <connection> --config <name>        # File data discovery from a saved file config
dm discover file <connection> --json                 # {"id": <run-id>}
dm discover sdd-report <run-id>                      # Sensitive data discovery report
dm discover db-report <run-id>                       # Database discovery CSV
dm discover file-report <run-id>                     # File discovery report
dm discover config-snapshot <run-id> -o used.yaml    # Download the discovery config a run actually used
```

#### Discovery configs

```console
dm discover configs list [--type database|file]                       # List configs
dm discover configs get <name> [--type database|file] [--yaml]        # Show details or raw YAML
dm discover configs defaults [--type database|file] -o cfg.yaml       # Built-in default as a starting point
dm discover configs create --name <n> -f cfg.yaml [--type database|file]  # Create/update from YAML
dm discover configs delete <name> [--type database|file]              # Delete a config
dm discover configs validate -f cfg.yaml --type database|file         # Validate against server (YAML under 60 KiB)
dm discover configs status <name> [--type database|file]              # Validation status; poll after creating YAML of 60 KiB+
```

#### Discovery config libraries

The same library can be imported by both database and file discovery configs.

```console
dm discover libraries list
dm discover libraries get <name> [--project org] [--yaml]
dm discover libraries create --name <n> --project org -f lib.yaml
dm discover libraries delete <name> [--project org] [--force]      # --force if imported by configs
dm discover libraries validate -f lib.yaml [--project org]
dm discover libraries status <name> [--project org]
```

### Seeds

```console
dm seeds list                                   # List all seed files
dm seeds upload ./my_seeds.csv                  # Upload a seed file
dm seeds delete my_seeds.csv                    # Delete a seed file
```

### Files

```console
dm files list snowflake-key                     # List Snowflake keys
dm files upload snowflake-key --name mykey -f key.p8  # Upload a file
dm files delete snowflake-key mykey             # Delete an uploaded file
```

### System

```console
dm system health                                # Instance health check
dm system licence                               # Licence information
dm system upload-licence ./licence.lic          # Upload a licence file
dm system licence-activation-request            # Show the activation request code for the pending licence
dm system activate-licence <RESPONSE-CODE>      # Activate the pending licence with the Portal's response code
dm system abandon-pending-licence               # Remove the pending licence
dm system logs -o logs.tar.gz                   # Download application logs
dm system admin-install --email admin@co.com    # Initial admin setup
dm system set-locality AU                       # Set system locality
dm system ai-engine show                        # Show the configured AI Engine URL
dm system ai-engine set <URL>                   # Point DataMasque at an AI Engine
```

#### Licences that require activation

A licence that requires activation does not replace a licence that is already installed.
DataMasque keeps it pending, and any licence already installed stays in effect.
With no licence installed, DataMasque cannot mask until the pending licence is activated.

A licence is bought for a number of deployments.
Each environment fingerprint that activates the licence uses one deployment.
The environment fingerprint is the identity of the platform DataMasque runs on,
such as `ec2:i-0123456789abcdef0`.

1. Upload the licence with `dm system upload-licence`, which reports it as pending.
2. Run `dm system licence-activation-request` to get the activation request code.
   It also shows the environment fingerprint, for information only.
   The activation is for that environment fingerprint.
   A platform with no environment fingerprint, such as a VM outside a cloud platform,
   shows `none on this platform`. This is not an error.
   The code changes when the pending licence is abandoned or replaced,
   DataMasque moves to another platform, or DataMasque restarts.
   Run the command again after any of these.
3. Paste the code into the activation page of the
   [DataMasque Portal](https://portal.datamasque.com), which gives you a response code.
4. Run `dm system activate-licence <RESPONSE-CODE>`.
   DataMasque installs the pending licence in place of any licence already installed.
   Pass `-` in place of the code to read it from stdin:

   ```console
   dm system activate-licence - < response-code.txt
   ```

   If DataMasque refuses the code, the error says why,
   and a hint says what to do next when there is something you can do.
   A response code issued for another environment fingerprint, or for an earlier request code,
   needs a new request code.

Activating DataMasque again on the same environment fingerprint,
for example with a new request code after a restart, uses no further deployment.

When every deployment is in use, the Portal refuses to activate another.
Contact DataMasque support at support@datamasque.com to release a deployment that you no longer use.

An activated DataMasque that moves to a platform with another environment fingerprint,
such as a volume snapshot started on a new EC2 instance, refuses to mask.
To activate it on the new platform:

1. Upload the same licence file again with `dm system upload-licence`, which makes it pending again.
2. Follow steps 2 to 4 above with the new request code.
   The new environment fingerprint uses another deployment.
3. Contact DataMasque support to release the deployment of the old environment fingerprint.
   Do this first when every deployment is in use, because the Portal then refuses the new one.

To discard the pending licence and keep the installed licence,
run `dm system abandon-pending-licence`, with `--yes` to skip the confirmation.

`dm system upload-licence --json` gives the uploaded licence with a `status`
of `installed` or `pending`, so a script can tell whether the licence is in effect:

```console
dm system upload-licence ./licence.lic --json | jq -r .status   # installed | pending
```

`dm system activate-licence --json` gives the activated licence in the same form,
with a `status` of `installed`:

```console
dm system activate-licence - --json < response-code.txt | jq -r .status   # installed
```

`dm system licence` shows `requires_activation` and `is_activated`.
DataMasque cannot mask when `requires_activation` is `true` and `is_activated` is `false`,
and `dm auth status` then warns that the licence is not activated.
The exception is a DataMasque instance that was switched from its licence file
to an AWS Contract License, has licence checkout enabled,
and whose licence file is not a Dynamic licence.
It masks under the contract, so the licence file does not need activating
and `dm auth status` does not warn.
With checkout disabled, DataMasque falls back to the licence file,
so the licence must be activated and `dm auth status` warns.
Both fields are `null` in `--json` output, and blank in the table,
on a DataMasque version without licence activation.

## JSON output

Every list / get command supports `--json` for machine-parseable output:

```console
dm connections list --json | jq '.[].name'
STATUS=$(dm run status 42 --json | jq -r '.status')
dm rulesets get myruleset --json | jq -r '.yaml' > ruleset.yaml
```

JSON is also emitted automatically when:

- `stdout` is not a TTY (piped or captured),
- `DM_OUTPUT=json` is set in the environment, or
- a vendor-neutral `AI_AGENT` env var is set (e.g. by Claude Code).

Set `DM_OUTPUT=table` to force human-readable output regardless of context.

## Agent / scripting interface

For programmatic use (CI, AI coding agents, shell scripts), the CLI exposes
a discovery command and a stable error contract.

### Command catalog

`dm catalog` dumps every visible subcommand as JSON so an agent can introspect
the surface without paging through `--help` screens:

```console
dm catalog --compact   # ~1.4kB — {path, help} per command
dm catalog             # full — also includes options and arguments
```

### Structured errors

In agent mode, errors are emitted as a JSON envelope on stderr (stdout stays
empty on failure):

```json
{"error": {"code": "not_found", "message": "Connection 'foo' not found.", "hint": "Run dm connections list."}}
```

### Exit codes

| Code | Meaning           | When                                           |
| ---: | ----------------- | ---------------------------------------------- |
|    0 | success           | command completed                              |
|    1 | error             | unclassified failure                           |
|    2 | usage error       | unknown flag or missing argument (typer/click) |
|    3 | not_found         | resource lookup failed                         |
|    4 | invalid_input     | argument values rejected                       |
|    5 | ambiguous         | name matched multiple resources                |
|    6 | auth_required     | no credentials configured                      |
|    7 | auth_failed       | credentials rejected by server                 |
|    8 | conflict          | operation rejected by server state             |
|    9 | transport_error   | network or TLS failure                         |
|   10 | cancelled         | you answered no to a confirmation prompt       |
|   11 | forbidden         | user lacks permission for the operation        |

Exit codes are stable across minor versions. The `error.code` string in the
JSON envelope mirrors these names.

## Documentation

Documentation for the DataMasque product,
including a full API reference,
can be found on the
[DataMasque portal](https://portal.datamasque.com/portal/documentation/).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup,
running tests,
the release flow,
and code-style conventions.

## License

Apache License 2.0.
See [LICENSE](LICENSE).
