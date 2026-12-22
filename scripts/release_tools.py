"""
Release tooling for `datamasque-cli`, used by the GitHub workflows.

`version` prints the package version, and `check-version` checks it against a tag or a release branch.
`prepare` sets the package version and the `datamasque-python` pin,
and names the "Unreleased" entry of `CHANGELOG.md`.
`set-dev-version` sets a pre-release or dev version, for a build that goes to TestPyPI.
`check-breaking` fails when a branch has a breaking commit
but adds no item under "Breaking changes" in `CHANGELOG.md`.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"

UNRELEASED_HEADING = "## Unreleased"
BREAKING_HEADING = "### Breaking changes"

# The four parts of a DataMasque version,
# and a fifth for a fix to the CLI between DataMasque releases.
# The fifth is never 0, because `3.27.1.0.0` and `3.27.1.0` are the same version to PyPI.
# No part has a leading zero, for the same reason.
RELEASE_VERSION_RE = re.compile(r"(0|[1-9]\d*)(\.(0|[1-9]\d*)){3}(\.[1-9]\d*)?")
# A version of three to five parts (`1.x` has three) that ends in `aN`, `bN`, `rcN` or `.devN`.
DEV_VERSION_RE = re.compile(r"\d+(\.\d+){2,4}(a|b|rc|\.dev)\d+")
DATAMASQUE_VERSION_PARTS = 4
PYPROJECT_VERSION_RE = re.compile(r'^version\s*=\s*"(.*)"', re.MULTILINE)
CLIENT_PIN_RE = re.compile(r'"datamasque-python\b[^"]*"')
# `feat!:` or `fix(scope)!:` at the start of the commit subject.
BREAKING_SUBJECT_RE = re.compile(r"^\w+(\([^)]*\))?!:")
BREAKING_FOOTER_RE = re.compile(r"^BREAKING[ -]CHANGE:", re.MULTILINE)


class ReleaseError(Exception):
    """A release step cannot continue."""


class Section(NamedTuple):
    """Where a section of the changelog is, as indexes into its lines."""

    heading: int
    # The index after the last line, which is the next heading of the same level.
    end: int


def _section(lines: list[str], heading: str, start: int = 0, end: int | None = None) -> Section | None:
    """Find the section called `heading` between `start` and `end`."""
    end = len(lines) if end is None else end
    level_prefix = heading.split(" ", maxsplit=1)[0] + " "
    for index in range(start, end):
        if lines[index].rstrip() == heading:
            following = [later for later in range(index + 1, end) if lines[later].startswith(level_prefix)]
            return Section(index, following[0] if following else end)
    return None


def _items(lines: list[str]) -> list[str]:
    """The top-level bullet items in `lines`, each joined into one line with its nested lines."""
    items: list[str] = []
    for line in lines:
        if line.startswith(("- ", "* ")):
            items.append(line[2:].strip())
        elif items and line.startswith("  ") and line.strip():
            items[-1] += " " + line.strip()
    return items


def unreleased_breaking_items(changelog: str) -> list[str]:
    """The items under "Breaking changes" in the "Unreleased" entry of `changelog`."""
    lines = changelog.splitlines()
    unreleased = _section(lines, UNRELEASED_HEADING)
    if unreleased is None:
        return []
    breaking = _section(lines, BREAKING_HEADING, unreleased.heading + 1, unreleased.end)
    if breaking is None:
        return []
    return _items(lines[breaking.heading + 1 : breaking.end])


def is_breaking_commit(message: str) -> bool:
    """Whether a commit message marks a breaking change, by `!` or a `BREAKING CHANGE:` footer."""
    return bool(BREAKING_SUBJECT_RE.match(message) or BREAKING_FOOTER_RE.search(message))


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _datamasque_version(version: str) -> str:
    """The DataMasque version that package `version` supports, which is its first four parts."""
    return ".".join(version.split(".")[:DATAMASQUE_VERSION_PARTS])


def _version_match(pyproject: str) -> re.Match[str]:
    match = PYPROJECT_VERSION_RE.search(pyproject)
    if match is None:
        raise ReleaseError("pyproject.toml has no version line.")
    return match


def package_version(pyproject: str) -> str:
    """The package version in `pyproject`."""
    return _version_match(pyproject).group(1)


def _replace_version(pyproject: str, version: str) -> str:
    match = _version_match(pyproject)
    return pyproject[: match.start(1)] + version + pyproject[match.end(1) :]


def set_version(pyproject: str, version: str) -> str:
    """Return `pyproject` with the package version set to `version`, which must be newer."""
    current = package_version(pyproject)
    if re.fullmatch(r"\d+(\.\d+)*", current) and _parts(version) <= _parts(current):
        raise ReleaseError(f'Version "{version}" is not newer than the current version, "{current}".')
    return _replace_version(pyproject, version)


def set_dev_version(pyproject: str, version: str) -> str:
    """Return `pyproject` with the package version set to `version`, which must be a pre-release or dev version."""
    if not DEV_VERSION_RE.fullmatch(version):
        raise ReleaseError(
            f'Version "{version}" is not a pre-release or dev version, such as 3.27.2.0.dev1: '
            "it must end in aN, bN, rcN or .devN. A release goes through the release pull request."
        )
    return _replace_version(pyproject, version)


def set_client_pin(pyproject: str, version: str) -> str:
    """
    Return `pyproject` with `datamasque-python` pinned to the client of the DataMasque version of `version`.

    The pin accepts that client and the fixes to it (`3.27.1.0` and `3.27.1.0.1`),
    and no client of another DataMasque version (`3.27.1.1`, `3.27.2.0`).
    """
    pin = f'"datamasque-python=={_datamasque_version(version)}.*"'
    pinned, count = CLIENT_PIN_RE.subn(pin, pyproject)
    if count != 1:
        raise ReleaseError(
            f"pyproject.toml must name datamasque-python as a dependency once, and names it {count} times."
        )
    return pinned


def name_unreleased(changelog: str, version: str) -> str:
    """
    Return `changelog` with the "Unreleased" entry named `version`, and a new, empty "Unreleased" entry above it.

    The "Breaking changes" heading of the entry gets the version too,
    so that it has a link of its own.
    """
    lines = changelog.splitlines()
    unreleased = _section(lines, UNRELEASED_HEADING)
    if unreleased is None:
        raise ReleaseError(f'CHANGELOG.md has no "{UNRELEASED_HEADING}" heading.')
    start, end = unreleased.heading, unreleased.end
    body = lines[start + 1 : end]

    if not any(line.strip() for line in body):
        if _datamasque_version(version) != version:
            raise ReleaseError(
                f'The "Unreleased" entry of CHANGELOG.md is empty, so "{version}" has no fix to release.'
            )
        body = ["", f"No changes. Released to match DataMasque {version}.", ""]
    elif body[0].strip():
        body = ["", *body]

    body = [f"{BREAKING_HEADING} in v{version}" if line.rstrip() == BREAKING_HEADING else line for line in body]
    named = [UNRELEASED_HEADING, "", f"## v{version}"]
    return "\n".join(lines[:start] + named + body + lines[end:]) + "\n"


def prepare(version: str) -> None:
    """Set the version and the client pin in `pyproject.toml`, and name the "Unreleased" entry of `CHANGELOG.md`."""
    if not RELEASE_VERSION_RE.fullmatch(version):
        raise ReleaseError(
            f'Version "{version}" must have the four parts of a DataMasque version, such as 3.27.1.0, '
            "or a fifth for a fix to the CLI, such as 3.27.1.0.1."
        )
    pyproject = set_client_pin(set_version(PYPROJECT.read_text(), version), version)
    changelog = name_unreleased(CHANGELOG.read_text(), version)
    PYPROJECT.write_text(pyproject)
    CHANGELOG.write_text(changelog)


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ReleaseError(f"`git {' '.join(args)}` failed: {result.stderr.strip()}")
    return result.stdout


def check_breaking(base: str) -> None:
    """Fail when a commit since `base` is breaking and `CHANGELOG.md` gained no "Breaking changes" item."""
    merge_base = _git("merge-base", base, "HEAD").strip()
    messages = [message.strip() for message in _git("log", "--format=%B%x00", f"{merge_base}..HEAD").split("\x00")]
    breaking = [message.splitlines()[0] for message in messages if message and is_breaking_commit(message)]
    if not breaking:
        print("No breaking commits.")
        return

    before = unreleased_breaking_items(_git("show", f"{merge_base}:{CHANGELOG.name}"))
    after = unreleased_breaking_items(CHANGELOG.read_text())
    # More items, and not only different ones: a change to the text of an existing item adds no item.
    if len(after) > len(before) and set(after) - set(before):
        print(f'Breaking commits found, and {CHANGELOG.name} has a new item under "Breaking changes".')
        return

    raise ReleaseError(
        f'These commits are breaking, but {CHANGELOG.name} has no new item under "Breaking changes" '
        'in its "Unreleased" entry: ' + "; ".join(f'"{subject}"' for subject in breaking)
    )


def _print_version(_args: argparse.Namespace) -> None:
    print(package_version(PYPROJECT.read_text()))


def check_version(expected: str) -> None:
    """Fail when the package version is not `expected`, which comes from a tag or a release branch."""
    version = package_version(PYPROJECT.read_text())
    if version != expected:
        raise ReleaseError(f'The tag or branch is for version "{expected}", but pyproject.toml has "{version}".')
    print(f"The package version is {version}.")


def _check_version(args: argparse.Namespace) -> None:
    check_version(args.expected)


def _prepare(args: argparse.Namespace) -> None:
    prepare(args.version)


def _set_dev_version(args: argparse.Namespace) -> None:
    PYPROJECT.write_text(set_dev_version(PYPROJECT.read_text(), args.version))


def _check_breaking(args: argparse.Namespace) -> None:
    check_breaking(args.base)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    version_parser = commands.add_parser("version", help="print the package version")
    version_parser.set_defaults(handler=_print_version)
    check_version_parser = commands.add_parser("check-version", help="check the package version against a tag")
    check_version_parser.add_argument("expected", help="the version that the tag or the release branch names")
    check_version_parser.set_defaults(handler=_check_version)
    prepare_parser = commands.add_parser("prepare", help="set the version and name the Unreleased changelog entry")
    prepare_parser.add_argument("version", help="the DataMasque version, such as 3.27.1.0")
    prepare_parser.set_defaults(handler=_prepare)
    dev_parser = commands.add_parser("set-dev-version", help="set a pre-release or dev version")
    dev_parser.add_argument("version", help="the version, such as 3.27.2.0.dev1")
    dev_parser.set_defaults(handler=_set_dev_version)
    check_parser = commands.add_parser("check-breaking", help="check that a breaking commit has a changelog item")
    check_parser.add_argument("base", help="the ref that the branch will merge into, such as origin/main")
    check_parser.set_defaults(handler=_check_breaking)
    args = parser.parse_args(argv)

    try:
        args.handler(args)
    except ReleaseError as error:
        prefix = "::error::" if os.environ.get("GITHUB_ACTIONS") else "error: "
        print(f"{prefix}{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
