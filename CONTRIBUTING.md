# Contributing

Thanks for your interest in contributing to `datamasque-cli`!
Contributions, bug reports, and feature requests are all welcome.

## Reporting bugs

File an issue on the
[GitHub issue tracker](https://github.com/datamasque/datamasque-cli/issues).
Please include:

- the version of `datamasque-cli` you're using (`dm --version` or `pip show datamasque-cli`);
- the Python version and operating system;
- the command you ran (with credentials and other sensitive arguments redacted);
- the full output, including any traceback.

If the bug concerns a specific DataMasque server API response,
include the status code and (with any sensitive fields redacted) the response body.

## Feature requests

Open an issue describing what you'd like to do and why.
We're particularly interested in feedback on:

- command and flag naming;
- output formats (human-readable tables vs. `--json`);
- coverage gaps where you've had to fall back to `curl` or the Python client;
- ergonomics for CI / scripted use.

## Development setup

The project uses [uv](https://docs.astral.sh/uv/) for dependency management.
Install dependencies and set up a virtual environment:

```console
git clone https://github.com/datamasque/datamasque-cli.git
cd datamasque-cli
uv sync
```

Then either activate the venv (`source .venv/bin/activate`)
or prefix commands with `uv run`.

## Running `dm` locally

`uv sync` installs the CLI in editable mode,
so the `dm` entry point on the venv reflects your working tree —
no reinstall after each edit.

```console
uv run dm --version              # one-shot, no venv activation needed
source .venv/bin/activate && dm --version   # or activate once per shell
```

Point it at a DataMasque instance.
For ad-hoc development, env vars are the lowest-friction path
(no `~/.config/datamasque-cli/config.toml` to clean up afterwards):

```console
export DATAMASQUE_URL=http://127.0.0.1:8000
export DATAMASQUE_USERNAME=admin
export DATAMASQUE_PASSWORD='P@ssword12'
export DATAMASQUE_VERIFY_SSL=false   # for self-signed local builds
dm system health
dm connections list
```

For longer-lived work, save a profile with `dm auth login`
(stored at `~/.config/datamasque-cli/config.toml`, mode 600).

### Changes that span `datamasque-python`

`datamasque-cli` depends on the `datamasque-python` package
for its actual API client.
`uv sync` installs the client that `uv.lock` names, which is a release on PyPI.
Between releases, `dm` often needs a client change that is not on PyPI yet
(for example, a new endpoint that needs a CLI surface).

Give the branch the same name in both repositories.
CI then installs `datamasque-python` from a branch of its repository, after `uv sync --frozen`.
For a pull request, it takes the first of these that exists:

1. the branch with the same name as the pull request's head branch;
2. the branch with the same name as the pull request's base branch, such as an epic branch;
3. `main`.

CI looks for these branches in `datamasque/datamasque-python` itself, not in a fork of it.
A pull request from a fork whose client change is not merged is tested against client `main`.

A push to `main` uses client `main`.
Each job log names the branch and the commit it installed.
`pyproject.toml` and `uv.lock` do not change for this:
do not add a `[tool.uv.sources]` entry for the client.

To install the client the same way locally:

```console
make install-client
make install-client CLIENT_BASE_REF=epic/DM-1234-a-b-c   # also try an epic branch
```

Or, to work on both repositories at once,
install the sibling checkout in editable mode against the CLI's venv:

```console
uv pip install -e ../datamasque-python
```

Either way, a later `uv sync` or `uv run` puts the locked version back,
and the `make` targets use `uv run`.
Set `UV_NO_SYNC=1` (or pass `--no-sync` to `uv run`) to keep the client you installed:

```console
make install-client
UV_NO_SYNC=1 make check
```

Without it, `make check` runs the tests and `ty` against the locked client;
only its smoke test installs the client from the branch.

Merge the `datamasque-python` pull request first, then the `datamasque-cli` one.
When the client branch is merged and deleted, CI of the CLI finds the change on client `main`.
In the other order, `main` of the CLI fails until the client pull request merges.

Some limits:

- CI knows one level of base branch.
  A pull request stacked on a pull request that targets an epic
  tries its head, its direct base, then `main`, and never the epic's client branch.
- The client branch found by name can be older than client `main`.
  Update it when the CLI branch needs something newer.
- A merge to client `main` can make CI of the CLI fail with no CLI change.
  Run CI of the CLI again after a client merge that changes behaviour.

## Running the tests

```console
make test
```

Unit tests run entirely against mocked clients,
so no DataMasque server is required.

### Integration tests

`tests/integration/` hits a real DataMasque instance to catch the bugs unit tests can't —
a database and a file ruleset sharing a name,
delete targeting,
server-state resolution,
and the full `run start → retry → logs --follow` lifecycle.
They're excluded from `make test` and run only when you opt in.

Point them at a DataMasque you own
(your local dev instance, a throwaway VM — never a shared/prod instance)
via env vars:

```console
export DM_TEST_URL=https://localhost
export DM_TEST_USERNAME=admin
export DM_TEST_PASSWORD=secret
make test-integration
```

Or skip the typing and source credentials from your active `dm` profile:

```console
make test-integration-local
```

Tests create rulesets and connections with uuid-suffixed names (`dm_int_<hex>`)
and delete them in teardown;
a crashed run may leave stragglers,
which `dm rulesets list | grep dm_int_` and `dm connections list | grep dm_int_` will surface.

The run-lifecycle tests need a working file-source and file-destination connection on the instance.
By default they auto-detect the first `MountedShare` pair
(preferring it over S3/Azure for speed).
Override with `DM_TEST_SOURCE_CONN` / `DM_TEST_DESTINATION_CONN` env vars
if auto-detection picks the wrong ones.
Tests skip cleanly if no pair is available.

Run the integration suite before opening an MR that touches server interactions
(`commands/`, `client.py`).

## Linting and type-checking

```console
make lint     # ruff check
make format   # ruff format + import sorting
make ty       # ty on src/
make check    # all of the above plus tests
```

`ty` checks `src/`.

## Code style

- **Line length:**
  120 characters.
  Enforced by `ruff format`.
- **Comments and docstrings:**
  use [semantic line breaks](https://sembr.org/) —
  break at clause boundaries, not column widths.
  This applies to text files (such as this one) as well as Python source.
- **Comment content:**
  default to writing no comments;
  add one only when the *why* is non-obvious
  (a hidden constraint, a workaround, a subtle invariant).
  Don't restate what well-named code already says.
- **Spelling:**
  British English in docs and comments,
  matching the rest of the DataMasque codebase.
- **Typing:**
  new-style generics (`list[str]`, `dict[str, int]`),
  not `List` / `Dict`.
- **Imports:**

  - All imports at the top of the file; no inline imports.
  - Absolute imports only; relative imports are not used.

- **Formatting:**
  run `make format` before committing.

## DataMasque conventions

A few project-specific conventions on top of the generic style above:

- **Function naming:**
  verb-phrase form (`execute_ruleset`, `validate_username`),
  not `ruleset_executor()`.
- **Boolean naming:**
  prefix with a modal verb — `is_`, `has_`, `can_`, `will_`, `was_` —
  e.g. `is_expired`, `has_validation_errors`, `can_retry`.
- **Acronym casing:**
  follow normal casing rules; `HttpClient`, not `HTTPClient`.
  The brand `DataMasque` is always spelled out in full.
- **No `hasattr` / `getattr` / `setattr`:**
  these bypass type checking and hide bugs until runtime.
  If you reach for them, the typing probably needs reshaping —
  a protocol, a union, or a dataclass.
- **No conditional imports:**
  always import at module top.
  `TYPE_CHECKING` is the only exception, for typing-only imports.
- **Dataclasses over dicts:**
  use a `@dataclass` (or Pydantic model) when the shape is fixed.
  Reserve `dict` for genuinely dynamic key-value data.

## Pull requests

1. Fork the repository and create a feature branch.
2. Add tests for any behavioural change.
3. Run `make check` locally before opening the PR.
4. Keep commits focused; one logical change per commit is easier to review.
5. Add the change to `CHANGELOG.md` (see [Changelog](#changelog)).
   Do not change the version in `pyproject.toml`.
6. Open a PR against `main` and describe what the change does and why.
7. The maintainers will review and either merge, request changes, or close with an explanation.

## Changelog

Add one concise item for each change a user sees
to the "Unreleased" entry at the top of `CHANGELOG.md`,
under an "Added", "Changed" or "Fixed" heading.
Do not add a version heading, and do not change the version in `pyproject.toml`:
a pull request does not know which release it will be part of,
and the release sets both (see [Releasing](#releasing)).

A change that breaks existing use of `dm` goes under a "Breaking changes" heading,
which opens the "Unreleased" entry.
Each item says what to change in the user's commands or scripts, from the old form to the new one:

```markdown
## Unreleased

### Breaking changes
- `--namespace` is removed from `dm libraries`.
  Change `dm libraries list --namespace finance` to `dm libraries list --project finance`.

### Added
- `dm widgets list`.
```

A user who upgrades DataMasque upgrades `dm` too,
so the changelog must show every breaking change before they upgrade.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/) format where practical:
`feat: add dm run retry command`,
`fix: handle 401 retry for multipart uploads`,
`docs: clarify connections update semantics`,
and so on.

Mark a commit that breaks existing use of `dm` with `!` after the type, as in `feat!: remove --namespace`,
or with a `BREAKING CHANGE:` footer.
CI fails a pull request that has such a commit
unless the pull request adds an item under "Breaking changes" in the "Unreleased" entry of `CHANGELOG.md`.

## Releasing

For DataMasque staff / maintainers of this project.

### What the version number means

From `3.27.1.0`, a release of `datamasque-cli` has the version number of the DataMasque release it supports.

- `datamasque-cli` `A.B.C.D` supports DataMasque `A.B.C.D` only.
  CLI `3.27.1.0` does not support DataMasque `3.27.1.1` or `3.27.2.0`.
- The version has the four parts of a DataMasque release tag.
- Every DataMasque release gets a release of `datamasque-cli`, patches included, even when the CLI has not changed.
  So the rule for a user is always "install the version of your DataMasque".
- A fix to the CLI between DataMasque releases adds a fifth part: `3.27.1.0.1`.
  The fourth part is never used for this, because DataMasque's own patch needs that number.
  The versions sort in order: `3.27.1.0` < `3.27.1.0.1` < `3.27.1.1`.
- Each release pins the `datamasque-python` of its own DataMasque version and the fixes to that client:
  CLI `3.27.1.0` and `3.27.1.0.1` both depend on `datamasque-python==3.27.1.0.*`.
  So a fix to the client reaches CLI users without a CLI release.

Versions `1.x` and earlier had their own numbers.
`1.7.0` is for DataMasque 3.26.22.0 and later, and `1.5.1` for earlier versions.

### Releasing to PyPI

`datamasque-cli` is released as part of each DataMasque release, with the same version number,
after `datamasque-python`.
The DataMasque release cycle starts the first step at the final build.
After sign-off, when `datamasque-python` is on PyPI, it does the third step, and the fifth once a person has done the fourth.
The same steps release a fix to the CLI between DataMasque releases; give a five-part version.

1. Go to *Actions* → *Prepare release* → **Run workflow**, and fill in the inputs:

   - **version**: the DataMasque version, for example `3.27.1.0`,
     or a five-part version such as `3.27.1.0.1` for a fix to the CLI.
   - **base**: the branch to release from.
     Leave it as `main`, except for [a patch to an older DataMasque release](#a-patch-to-an-older-datamasque-release).

   The workflow pushes a `release/<version>` branch with one commit, and opens a pull request against **base**.
   The commit sets the version and the `datamasque-python` pin in `pyproject.toml`,
   names the "Unreleased" entry of `CHANGELOG.md` with the version,
   and adds a new, empty "Unreleased" entry above it.

   The pull request is a **draft**, and the commit does not change `uv.lock`,
   when the `datamasque-python` that the release pins is not on PyPI:
   the new pin cannot be locked before then.
   This is the usual case for a DataMasque release, whose client is published after sign-off.
   When that client is on PyPI already, as for a fix to the CLI, the commit has `uv.lock` too
   and the pull request is ready for review at once.
   A "Breaking changes" heading becomes "Breaking changes in v3.27.1.0",
   so that the DataMasque release notes can link to it.
   If "Unreleased" has no text at all, not even a heading,
   the named entry says that the release has no changes.
   A five-part version must have changes, so the workflow fails for it instead.

   The version must be newer than the one in `pyproject.toml`.
   Run the workflow again for the same version to take in a later change to **base**:
   it replaces the commit of the `release/<version>` branch, and the open pull request shows the new one.
   The new commit needs its own CI run and approval.

   For a four-part version, the workflow first waits for the `release/<version>` branch of `datamasque-python`,
   or its `v<version>` tag, and fails after five minutes without one.
   Run *Prepare release* of `datamasque-python` for the version first.

2. Get CI green on the draft.
   The release branch of `datamasque-python` has the same name,
   so CI installs the client of the same version from that branch.
   Nothing is published yet, and the draft needs no approval:
   the DataMasque release cycle waits for its CI only before it signs off.

   A change that merges to the base branch after the release pull request was opened is not in the release branch,
   so its CI run does not cover that change.
   The release cycle fails the check of such a pull request.
   Run the workflow again for the same version, as step 1 says, to take the change in.
3. When `datamasque-python` of the same DataMasque version is on PyPI, run *Prepare release* again for the same version.
   The commit now has `uv.lock`, and the workflow marks the pull request ready for review.
4. Approve the pull request, with green CI on its new commit.
   Do not merge before the DataMasque release is signed off, because a PyPI version number cannot be reused.
5. Merge the pull request, with a merge commit.
   `tag-release.yml` tags the merge commit `v<version>`, and the tag starts `release.yml`.
   It refuses to tag when `uv.lock` is not that of the release, as for a draft that was marked ready by hand.
   It refuses to tag when the merge commit differs from the release branch,
   which means that the base branch had a change that the release branch did not.
   Nothing is published in that case.
   Put the base branch right by a pull request:
   revert the change if it is not for this release, or move its `CHANGELOG.md` items into the entry of the version.
   When that pull request has merged with green CI,
   tag its merge commit by hand to release it: `git push origin <merge commit>:refs/tags/v<version>`.
   The release build installs every package from PyPI, `datamasque-python` included.
6. CI publishes the build to [PyPI](https://pypi.org/p/datamasque-cli).

Do not push a `v*` tag by hand, except as step 5 says.
`release.yml` fails the build if the tag and the `pyproject.toml` version disagree.

If the pull request was marked ready by hand and merged without the `uv.lock` of the release,
the *Tag release* run fails and nothing is published.
Bring `uv.lock` up to date on the base branch by a pull request, once the pinned client is on PyPI,
and tag its merge commit by hand as step 5 says.

#### A patch to an older DataMasque release

No maintenance branch is kept for a release.
If DataMasque patches a release after the next one has shipped, for example `3.27.1.1` after `3.27.2.0`,
`main` already holds the next release's changes.
Make a branch from the older release's tag (`git push origin v3.27.1.0:refs/heads/maintenance/3.27.1`),
and run *Prepare release* with that branch as **base**.
Do the same in `datamasque-python` first, with the same branch name,
so that CI of the CLI's pull request finds the client by the name of its base branch.
Name it `maintenance/<something>`, because CI of `datamasque-python` runs for pull requests against `main` and `maintenance/**` only.
When the patch is part of a DataMasque release cycle,
start each workflow with "Open pull request" on the cycle's page in the release dashboard, and give the maintenance branch there.
The cycle then follows the pull requests and merges them at sign-off.

A fix for that release goes to the maintenance branch as a pull request against it,
usually a cherry-pick of the fix from `main`, with its item in the "Unreleased" entry there.
After the release, copy the named entry (`## v3.27.1.1`) into `CHANGELOG.md` on `main`,
below the entries of newer versions, in a pull request against `main`.
Users read the changelog on `main`.

#### The release app

`prepare-release.yml` and `tag-release.yml` act as a GitHub App,
because a pull request or a tag made with the default `GITHUB_TOKEN` starts no workflow:
CI would not run on the release pull request, and `release.yml` would not run for the tag.
The app needs read and write access to **Contents** and **Pull requests** in this repository.
Its ID is in the repository variable `RELEASE_APP_ID`,
and its private key is in the repository secret `RELEASE_APP_PRIVATE_KEY`.

### Releasing a dev build to TestPyPI

A change that merges ahead of the DataMasque release is not on PyPI until that release.
To try a build earlier, or to smoke-test the release process,
run the `Release (TestPyPI)` workflow from the GitHub Actions tab:

- **ref**: the branch, tag or commit to build from.
  The smoke test of the build installs `datamasque-python` from the client branch with the name of **ref**,
  and from client `main` when there is none, as for a tag or a commit.
- **dev_version**: a pre-release or dev version of the DataMasque release that the change will be part of,
  such as `3.27.2.0.dev1` or `3.27.2.0rc1`.
  The workflow rejects a plain release version, because a release goes through the release pull request.
  A version number cannot be reused, so increment the suffix each time.

To install the build, name TestPyPI as the index, and PyPI as the index for the dependencies:

```console
uv tool install \
    --index-url https://test.pypi.org/simple/ \
    --extra-index-url https://pypi.org/simple/ \
    --index-strategy unsafe-best-match \
    "datamasque-cli==3.27.2.0.dev1"
```

A dev build keeps the client pin of its branch, which is the client of the last release,
so this installs that client from PyPI.
When the change needs a client change that is not released,
add the client branch to the install with
`--with "datamasque-python @ git+https://github.com/datamasque/datamasque-python@<branch>"`.

### Pinning `datamasque-cli` in another project

Pin the version of the DataMasque that the project runs against, as `datamasque-cli==3.27.1.0.*`.
This accepts `3.27.1.0` and the fixes to that CLI (`3.27.1.0.1`),
and does not accept the CLI of another DataMasque release (`3.27.1.1`, `3.27.2.0`).
Do not use a range across DataMasque versions, such as `>=3.27.1.0` or `<4`:
a release supports its own DataMasque version only,
and the first part of the version does not mark a breaking change.
A project that still has a `1.x` pin, such as `<2` or `~=1.7`, stays on `1.x` and gets no error.

## Toolchain

| Tool                                        | Purpose                          |
|---------------------------------------------|----------------------------------|
| [uv](https://docs.astral.sh/uv/)            | Package manager                  |
| [ruff](https://docs.astral.sh/ruff/)        | Linting + formatting             |
| [ty](https://docs.astral.sh/ty/)              | Type checking                    |
| [pytest](https://pytest.org/)               | Testing                          |
| [Typer](https://typer.tiangolo.com/)        | CLI framework                    |

## Project structure

```
src/datamasque_cli/
    main.py             # Typer app entry point
    client.py           # Authenticated client factory
    config.py           # Profile management (~/.config/datamasque-cli/)
    output.py           # JSON / rich table output formatting
    commands/
        auth.py         # login, logout, status, profiles
        connections.py  # list, get, create, delete
        rulesets.py     # list, get, create, delete, generate, validate
        ruleset_libraries.py  # list, get, create, delete, usage
        runs.py         # start, status, list, logs, cancel, wait
        users.py        # list, create, reset-password
        discovery.py    # schema, sdd-report, db-report, file-report
        seeds.py        # list, upload, delete
        files.py        # list, upload (Snowflake keys, Oracle wallets)
        system.py       # health, licence, logs, admin-install
```

## License

By contributing,
you agree that your contributions will be licensed under the Apache License 2.0,
the same license as the rest of the project.
