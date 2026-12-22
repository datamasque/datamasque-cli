import subprocess
from pathlib import Path

import pytest

from tests.git_repository import git

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "client_requirement.sh"


@pytest.fixture
def client_repository(tmp_path: Path) -> Path:
    """A stand-in for the `datamasque-python` repository, with a `main` branch."""
    repository = tmp_path / "client"
    repository.mkdir()
    git(repository, "init", "--initial-branch=main")
    git(repository, "commit", "--allow-empty", "--message=main")
    return repository


def _add_branch(repository: Path, branch: str) -> str:
    """Make `branch` with a commit of its own, and return that commit."""
    git(repository, "switch", "--create", branch, "main")
    git(repository, "commit", "--allow-empty", f"--message={branch}")
    return git(repository, "rev-parse", "HEAD")


def _run(
    repository: Path, head_ref: str | None, base_ref: str, checkout: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the script, in `checkout` when given. With no `head_ref`, the script reads the branch of the checkout."""
    env = {"PATH": "/usr/bin:/bin", "CLIENT_REPOSITORY": str(repository), "CLIENT_BASE_REF": base_ref}
    if head_ref is not None:
        env["CLIENT_HEAD_REF"] = head_ref
    return subprocess.run([str(SCRIPT)], cwd=checkout, env=env, check=False, capture_output=True, text=True)


@pytest.fixture
def cli_checkout(tmp_path: Path) -> Path:
    """A stand-in for a checkout of this repository, on the branch `DM-1-a-change`."""
    checkout = tmp_path / "cli"
    checkout.mkdir()
    git(checkout, "init", "--initial-branch=DM-1-a-change")
    git(checkout, "commit", "--allow-empty", "--message=start")
    return checkout


def test_takes_the_branch_of_the_checkout_when_no_head_branch_is_given(
    client_repository: Path, cli_checkout: Path
) -> None:
    head_commit = _add_branch(client_repository, "DM-1-a-change")

    result = _run(client_repository, None, "", cli_checkout)

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{head_commit}\n"


def test_takes_main_for_a_checkout_with_a_detached_head(client_repository: Path, cli_checkout: Path) -> None:
    _add_branch(client_repository, "DM-1-a-change")
    main_commit = git(client_repository, "rev-parse", "main")
    git(cli_checkout, "switch", "--detach")

    result = _run(client_repository, None, "", cli_checkout)

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{main_commit}\n"


def test_takes_the_branch_with_the_name_of_the_head_branch(client_repository: Path) -> None:
    head_commit = _add_branch(client_repository, "DM-1-a-change")
    _add_branch(client_repository, "epic/DM-2-an-epic")

    result = _run(client_repository, "DM-1-a-change", "epic/DM-2-an-epic")

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{head_commit}\n"
    assert result.stderr == f"datamasque-python: branch DM-1-a-change, commit {head_commit}\n"


def test_takes_the_branch_with_the_name_of_the_base_branch_when_the_head_has_none(client_repository: Path) -> None:
    base_commit = _add_branch(client_repository, "epic/DM-2-an-epic")

    result = _run(client_repository, "DM-1-a-change", "epic/DM-2-an-epic")

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{base_commit}\n"
    assert "branch epic/DM-2-an-epic," in result.stderr


@pytest.mark.parametrize("base_ref", ["epic/DM-2-an-epic", ""])
def test_takes_main_when_neither_branch_exists(client_repository: Path, base_ref: str) -> None:
    main_commit = git(client_repository, "rev-parse", "main")

    result = _run(client_repository, "DM-1-a-change", base_ref)

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{main_commit}\n"
    assert "branch main," in result.stderr


def test_does_not_take_a_branch_whose_name_only_ends_with_the_head_branch(client_repository: Path) -> None:
    # `git ls-remote` matches its pattern against the end of each ref, so `refs/heads/fix` also finds this branch.
    _add_branch(client_repository, "epic/refs/heads/fix")
    main_commit = git(client_repository, "rev-parse", "main")

    result = _run(client_repository, "fix", "")

    assert result.stdout == f"datamasque-python @ git+{client_repository}@{main_commit}\n"


def test_fails_when_the_repository_has_no_branch(tmp_path: Path) -> None:
    empty_repository = tmp_path / "empty"
    empty_repository.mkdir()
    git(empty_repository, "init", "--initial-branch=main")

    result = _run(empty_repository, "DM-1-a-change", "")

    assert result.returncode == 1
    assert result.stdout == ""
