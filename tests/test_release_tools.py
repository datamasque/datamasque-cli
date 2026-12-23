import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from scripts import release_tools
from scripts.release_tools import (
    ReleaseError,
    check_breaking,
    is_breaking_commit,
    main,
    name_unreleased,
    set_client_pin,
    set_dev_version,
    set_version,
    unreleased_breaking_items,
)
from tests.git_repository import git

CHANGELOG = """\
# Changelog

## Unreleased

### Breaking changes
- `--namespace` is removed from `dm libraries`.
  Use `--project`.
- `dm frobs list` is renamed.
  - Use `dm frobs list-all`.

### Added
- `dm widgets list`.

## v1.7.0

### Breaking changes
- An older breaking change.
"""

EMPTY_CHANGELOG = """\
# Changelog

## Unreleased

## v1.7.0

### Added
- An older change.
"""

PYPROJECT = """\
[project]
name = "datamasque-cli"
version = "1.7.0"
dependencies = [
    "typer>=0.16.0,<1",
    "datamasque-python>=1.6.0,<2",
]

[tool.ty.analysis]
allowed-unresolved-imports = ["datamasque.**"]
"""


def test_unreleased_breaking_items() -> None:
    assert unreleased_breaking_items(CHANGELOG) == [
        "`--namespace` is removed from `dm libraries`. Use `--project`.",
        "`dm frobs list` is renamed. - Use `dm frobs list-all`.",
    ]


@pytest.mark.parametrize(
    "changelog",
    [
        EMPTY_CHANGELOG,
        # Items of a released version do not count.
        CHANGELOG.replace("## Unreleased", "## v3.27.1.0"),
        # Nor do items outside the "Breaking changes" heading.
        CHANGELOG.replace("### Breaking changes\n", "### Changed\n", 1),
    ],
)
def test_unreleased_breaking_items_is_empty(changelog: str) -> None:
    assert unreleased_breaking_items(changelog) == []


@pytest.mark.parametrize(
    "message",
    [
        "feat!: DM-1: remove --namespace",
        "fix(runs)!: DM-1: rename the flag",
        "feat: DM-1: add --project\n\nBREAKING CHANGE: --namespace is removed.",
        "feat: DM-1: add --project\n\nBREAKING-CHANGE: --namespace is removed.",
    ],
)
def test_is_breaking_commit(message: str) -> None:
    assert is_breaking_commit(message)


@pytest.mark.parametrize(
    "message",
    [
        "feat: DM-1: add --project",
        "docs: DM-1: say what a BREAKING CHANGE: footer does",
        'Revert "feat!: DM-1: remove --namespace"',
    ],
)
def test_is_not_breaking_commit(message: str) -> None:
    assert not is_breaking_commit(message)


def test_name_unreleased() -> None:
    named = name_unreleased(CHANGELOG, "3.27.1.0")

    assert named.startswith(
        "# Changelog\n\n"
        "## Unreleased\n\n"
        "## v3.27.1.0\n\n"
        "### Breaking changes in v3.27.1.0\n"
        "- `--namespace` is removed from `dm libraries`.\n"
    )
    assert (
        "### Added\n- `dm widgets list`.\n\n## v1.7.0\n\n### Breaking changes\n- An older breaking change.\n" in named
    )
    assert unreleased_breaking_items(named) == []


def test_name_unreleased_with_no_changes() -> None:
    named = name_unreleased(EMPTY_CHANGELOG, "3.27.1.1")

    assert (
        "## Unreleased\n\n## v3.27.1.1\n\nNo changes. Released to match DataMasque 3.27.1.1.\n\n## v1.7.0\n"
    ) in named


def test_name_unreleased_refuses_a_cli_fix_with_no_changes() -> None:
    with pytest.raises(ReleaseError, match="has no fix to release"):
        name_unreleased(EMPTY_CHANGELOG, "3.27.1.0.1")


def test_name_unreleased_needs_the_heading() -> None:
    with pytest.raises(ReleaseError, match='no "## Unreleased" heading'):
        name_unreleased("# Changelog\n\n## v1.7.0\n", "3.27.1.0")


@pytest.mark.parametrize(
    ("current", "version"),
    [
        ("1.7.0", "3.27.1.0"),
        ("3.27.1.0", "3.27.1.0.1"),
        ("3.27.1.0.1", "3.27.1.1"),
    ],
)
def test_set_version(current: str, version: str) -> None:
    pyproject = f'[project]\nname = "datamasque-cli"\nversion = "{current}"\n\n[tool.x]\nversion = "9"\n'

    assert set_version(pyproject, version) == pyproject.replace(f'"{current}"', f'"{version}"')


@pytest.mark.parametrize("version", ["3.27.1.0", "3.27.0.5", "3.27.1.0.0"])
def test_set_version_refuses_a_version_that_is_not_newer(version: str) -> None:
    with pytest.raises(ReleaseError, match="is not newer"):
        set_version('version = "3.27.1.0.1"\n', version)


@pytest.mark.parametrize(
    ("version", "pin"),
    [
        ("3.27.1.0", "datamasque-python==3.27.1.0.*"),
        # A fix to the CLI keeps the client of its DataMasque version.
        ("3.27.1.0.1", "datamasque-python==3.27.1.0.*"),
        ("3.27.1.1", "datamasque-python==3.27.1.1.*"),
    ],
)
def test_set_client_pin(version: str, pin: str) -> None:
    assert set_client_pin(PYPROJECT, version) == PYPROJECT.replace("datamasque-python>=1.6.0,<2", pin)


def test_client_pin_accepts_only_the_client_of_its_datamasque_version() -> None:
    pinned = set_client_pin(PYPROJECT, "3.27.1.0")
    requirement = Requirement(tomllib.loads(pinned)["project"]["dependencies"][1])

    assert requirement.specifier.contains("3.27.1.0")
    assert requirement.specifier.contains("3.27.1.0.1")
    assert not requirement.specifier.contains("3.27.1.1")
    assert not requirement.specifier.contains("3.27.2.0")
    assert not requirement.specifier.contains("3.27.0.9")


def test_set_client_pin_needs_the_dependency() -> None:
    with pytest.raises(ReleaseError, match="names it 0 times"):
        set_client_pin('dependencies = [\n    "typer>=0.16.0,<1",\n]\n', "3.27.1.0")


@pytest.mark.parametrize("version", ["3.27.2.0.dev1", "3.27.2.0a2", "3.27.2.0rc1", "3.27.1.0.1b3", "1.8.0.dev1"])
def test_set_dev_version(version: str) -> None:
    assert set_dev_version('version = "3.27.1.0"\n', version) == f'version = "{version}"\n'


@pytest.mark.parametrize("version", ["3.27.2.0", "3.27.dev1", "3.27.2.0.dev", "3.27.2.0.dev1\nx", ""])
def test_set_dev_version_refuses_a_version_that_is_not_a_dev_version(version: str) -> None:
    with pytest.raises(ReleaseError, match="not a pre-release or dev version"):
        set_dev_version('version = "3.27.1.0"\n', version)


@pytest.fixture
def release_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A `pyproject.toml` and a `CHANGELOG.md` in a temporary directory, which the release tools then use."""
    pyproject = tmp_path / "pyproject.toml"
    changelog = tmp_path / "CHANGELOG.md"
    pyproject.write_text(PYPROJECT)
    changelog.write_text(CHANGELOG)
    monkeypatch.setattr(release_tools, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(release_tools, "PYPROJECT", pyproject)
    monkeypatch.setattr(release_tools, "CHANGELOG", changelog)
    return pyproject, changelog


def test_version_prints_the_package_version(
    release_files: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["version"]) == 0
    assert capsys.readouterr().out == "1.7.0\n"


@pytest.mark.parametrize("version", ["3.27.1.0", "3.27.1.0.1", "3.27.1.0.12"])
def test_prepare_writes_the_version_the_pin_and_the_changelog(release_files: tuple[Path, Path], version: str) -> None:
    pyproject, changelog = release_files

    assert main(["prepare", version]) == 0

    assert f'version = "{version}"' in pyproject.read_text()
    assert '"datamasque-python==3.27.1.0.*"' in pyproject.read_text()
    assert f"## Unreleased\n\n## v{version}\n" in changelog.read_text()


@pytest.mark.parametrize(
    "version",
    ["3.27.1", "3.27.1.0.1.2", "3.27.1.0a1", "3.27.1.0.0", "3.27.01.0", "3.27.1.0.01", "v3.27.1.0", ""],
)
def test_prepare_refuses_a_version_without_four_or_five_parts(
    release_files: tuple[Path, Path], capsys: pytest.CaptureFixture[str], version: str
) -> None:
    pyproject, changelog = release_files

    assert main(["prepare", version]) == 1

    assert "must have the four parts of a DataMasque version" in capsys.readouterr().out
    assert pyproject.read_text() == PYPROJECT
    assert changelog.read_text() == CHANGELOG


@pytest.fixture
def branch(release_files: tuple[Path, Path], tmp_path: Path) -> Path:
    """A repository on a `feature` branch made from `main`, which holds `CHANGELOG`."""
    git(tmp_path, "init", "--initial-branch=main")
    git(tmp_path, "add", "CHANGELOG.md")
    git(tmp_path, "commit", "--message=chore: DM-1: start")
    git(tmp_path, "switch", "--create=feature")
    return tmp_path


def _commit(repository: Path, message: str, changelog: str | None = None) -> None:
    if changelog is not None:
        (repository / "CHANGELOG.md").write_text(changelog)
    git(repository, "commit", "--all", "--allow-empty", f"--message={message}")


BREAKING_MESSAGE = "feat!: DM-1: remove a flag"
NEW_BREAKING_ITEM = CHANGELOG.replace("### Breaking changes\n", "### Breaking changes\n- `--flag` is removed.\n", 1)


def test_check_breaking_passes_with_no_breaking_commit(branch: Path) -> None:
    _commit(branch, "feat: DM-1: add a flag")

    check_breaking("main")


def test_check_breaking_passes_when_the_branch_adds_an_item(branch: Path) -> None:
    _commit(branch, "feat: DM-1: add a flag")
    _commit(branch, BREAKING_MESSAGE, NEW_BREAKING_ITEM)

    check_breaking("main")


def test_check_breaking_fails_with_no_new_item(branch: Path) -> None:
    # `main` already has items under "Breaking changes", and those do not count for this branch.
    _commit(branch, BREAKING_MESSAGE, CHANGELOG.replace("- `dm widgets list`.", "- `dm widgets list-all`."))

    with pytest.raises(ReleaseError, match="feat!: DM-1: remove a flag"):
        check_breaking("main")


def test_check_breaking_fails_when_the_new_item_is_in_a_released_entry(branch: Path) -> None:
    released = CHANGELOG.replace(
        "- An older breaking change.\n", "- An older breaking change.\n- `--flag` is removed.\n"
    )
    _commit(branch, "feat: DM-1: add --other\n\nBREAKING CHANGE: --flag is removed.", released)

    with pytest.raises(ReleaseError, match="no new item"):
        check_breaking("main")


def test_check_breaking_ignores_breaking_commits_that_the_base_already_has(branch: Path) -> None:
    git(branch, "switch", "main")
    _commit(branch, BREAKING_MESSAGE, NEW_BREAKING_ITEM)
    git(branch, "switch", "feature")
    git(branch, "merge", "main")
    _commit(branch, "feat: DM-1: add a flag")

    check_breaking("main")


def test_check_breaking_reports_a_failure_as_exit_code_1(branch: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _commit(branch, BREAKING_MESSAGE)

    assert main(["check-breaking", "main"]) == 1
    assert 'no new item under "Breaking changes"' in capsys.readouterr().out


def test_check_breaking_fails_when_the_branch_only_edits_an_item(branch: Path) -> None:
    edited = CHANGELOG.replace("  Use `--project`.\n", "  Use `--project` in its place.\n")
    _commit(branch, BREAKING_MESSAGE, edited)

    with pytest.raises(ReleaseError, match="no new item"):
        check_breaking("main")


def test_check_version(release_files: tuple[Path, Path], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check-version", "1.7.0"]) == 0
    assert main(["check-version", "3.27.1.0"]) == 1
    assert 'is for version "3.27.1.0", but pyproject.toml has "1.7.0"' in capsys.readouterr().out


def test_prepare_works_on_the_files_of_this_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pyproject = tmp_path / "pyproject.toml"
    changelog = tmp_path / "CHANGELOG.md"
    pyproject.write_text(release_tools.PYPROJECT.read_text())
    changelog.write_text(release_tools.CHANGELOG.read_text())
    monkeypatch.setattr(release_tools, "PYPROJECT", pyproject)
    monkeypatch.setattr(release_tools, "CHANGELOG", changelog)

    # No version of DataMasque is this high, so the version is newer than any that `pyproject.toml` has.
    assert main(["prepare", "999.0.0.0"]) == 0

    assert 'version = "999.0.0.0"' in pyproject.read_text()
    assert '"datamasque-python==999.0.0.0.*"' in pyproject.read_text()
    assert changelog.read_text().startswith("# Changelog\n\n## Unreleased\n\n## v999.0.0.0\n")
