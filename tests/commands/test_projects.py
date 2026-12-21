from __future__ import annotations

import json
from collections.abc import Iterator
from http import HTTPStatus
from unittest.mock import MagicMock, patch

import pytest
from datamasque.client import DataMasqueClient
from datamasque.client.exceptions import DataMasqueApiError, ProjectDeleteConflictError
from datamasque.client.models.project import (
    Project,
    ProjectCreateRequest,
    ProjectDeleteCheck,
    ProjectDeleteConflict,
    ProjectDeleteConflictReason,
    ProjectUpdateRequest,
)
from typer.testing import CliRunner

from datamasque_cli.errors import ExitCode
from datamasque_cli.main import app
from tests.conftest import make_api_response, make_project, with_projects

MODULE = "datamasque_cli.commands.projects"

DEFAULT = make_project(1, "Default")
FINANCE = make_project(2, "Finance")
OLD = make_project(3, "Old")

NAME_CLASH = ProjectDeleteConflict(
    reason=ProjectDeleteConflictReason.name_in_use,
    detail='Ruleset "customers" exists.',
)

CONFLICT_ERROR = (
    'Error: The project\'s resources cannot move to the destination project:\n  Ruleset "customers" exists.\n'
)


def _api_error(status: HTTPStatus, detail: str) -> DataMasqueApiError:
    response = make_api_response({"detail": detail}, is_ok=False)
    response.status_code = status
    return DataMasqueApiError(detail, response=response)


def _with_deleted_projects(client: MagicMock, *deleted: Project) -> None:
    """Make `list_projects` return `Default` and `Finance`, and the `deleted` projects first when they are included."""
    client.list_projects.side_effect = lambda include_archived=False: (
        [*deleted, DEFAULT, FINANCE] if include_archived else [DEFAULT, FINANCE]
    )


@pytest.fixture()
def client() -> Iterator[MagicMock]:
    client = with_projects(MagicMock(spec=DataMasqueClient), DEFAULT, FINANCE)
    with patch(f"{MODULE}.get_client", return_value=client):
        yield client


def test_list_shows_the_active_projects(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "list", "--json"])

    assert result.exit_code == 0
    assert [(p["id"], p["name"]) for p in json.loads(result.stdout)] == [(1, "Default"), (2, "Finance")]
    client.list_projects.assert_called_once_with()


def test_list_include_deleted_marks_the_deleted_projects(client: MagicMock, runner: CliRunner) -> None:
    _with_deleted_projects(client, OLD)

    result = runner.invoke(app, ["projects", "list", "--include-deleted", "--json"])

    assert result.exit_code == 0
    assert [(p["name"], p["deleted"]) for p in json.loads(result.stdout)] == [
        ("Old", True),
        ("Default", False),
        ("Finance", False),
    ]


@pytest.mark.parametrize("given", ["finance", "2"])
def test_get_finds_a_project_by_name_in_any_case_or_by_id(client: MagicMock, runner: CliRunner, given: str) -> None:
    result = runner.invoke(app, ["projects", "get", given, "--json"])

    assert result.exit_code == 0
    found = json.loads(result.stdout)
    assert (found["name"], found["deleted"]) == ("Finance", False)


def test_get_finds_a_deleted_project_by_id(client: MagicMock, runner: CliRunner) -> None:
    _with_deleted_projects(client, OLD)

    result = runner.invoke(app, ["projects", "get", "3", "--json"])

    assert result.exit_code == 0
    found = json.loads(result.stdout)
    assert (found["id"], found["name"], found["deleted"]) == (3, "Old", True)


def test_get_by_name_finds_the_active_project_not_a_deleted_one_of_that_name(
    client: MagicMock, runner: CliRunner
) -> None:
    _with_deleted_projects(client, make_project(4, "Finance"))

    result = runner.invoke(app, ["projects", "get", "finance", "--json"])

    assert result.exit_code == 0
    found = json.loads(result.stdout)
    assert (found["id"], found["deleted"]) == (2, False)


def test_get_of_an_unknown_id_is_not_found(client: MagicMock, runner: CliRunner) -> None:
    _with_deleted_projects(client, OLD)

    result = runner.invoke(app, ["projects", "get", "99"])

    assert result.exit_code == ExitCode.NOT_FOUND
    assert result.stderr == "Error: Project '99' not found.\n"


def test_get_of_an_unknown_project_is_not_found(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "get", "nope"])

    assert result.exit_code == ExitCode.NOT_FOUND
    assert result.stderr == "Error: Project 'nope' not found.\n"


def test_create_sends_the_name_and_description(client: MagicMock, runner: CliRunner) -> None:
    client.create_project.return_value = make_project(4, "Sales")

    result = runner.invoke(app, ["projects", "create", "--name", "Sales", "--description", "Sales team"])

    assert result.exit_code == 0
    client.create_project.assert_called_once_with(ProjectCreateRequest(name="Sales", description="Sales team"))


def test_create_rejected_by_the_server_shows_its_reason(client: MagicMock, runner: CliRunner) -> None:
    client.create_project.side_effect = _api_error(HTTPStatus.BAD_REQUEST, "Name in use.")

    result = runner.invoke(app, ["projects", "create", "--name", "finance"])

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert result.stderr == "Error: Failed to create project 'finance': Name in use.\n"


@pytest.mark.parametrize(
    ("options", "request_sent"),
    [
        (["--name", "Accounts"], ProjectUpdateRequest(name="Accounts")),
        (["--description", "Accounts team"], ProjectUpdateRequest(description="Accounts team")),
    ],
    ids=["name", "description"],
)
def test_update_sends_only_the_fields_given(
    client: MagicMock, runner: CliRunner, options: list[str], request_sent: ProjectUpdateRequest
) -> None:
    client.update_project.return_value = FINANCE

    result = runner.invoke(app, ["projects", "update", "finance", *options])

    assert result.exit_code == 0
    client.update_project.assert_called_once_with(FINANCE, request_sent)


def test_update_with_nothing_to_change_is_rejected_without_a_request(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "update", "finance"])

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert result.stderr == "Error: Nothing to update.\nHint: Pass --name, --description or both.\n"
    client.update_project.assert_not_called()


IN_USE = ProjectDeleteConflict(
    reason=ProjectDeleteConflictReason.in_use,
    detail='Connection "orders" of project "Retail" uses the connection fileset "exports".',
)

DELETE_CONFLICT_ERROR = (
    "Error: The project's resources cannot be deleted:\n"
    '  Connection "orders" of project "Retail" uses the connection fileset "exports".\n'
)


RESOURCES_CHANGED = (
    "The project's resources have changed since they were checked. Check the project again before you delete it."
)


def _conflict_error(*conflicts: ProjectDeleteConflict, detail: str = "conflict") -> ProjectDeleteConflictError:
    response = make_api_response({"detail": detail}, is_ok=False)
    response.status_code = HTTPStatus.CONFLICT
    return ProjectDeleteConflictError(detail, response=response, conflicts=list(conflicts))


def test_delete_moves_the_resources_to_the_destination(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "delete", "finance", "--to", "default", "--yes"])

    assert result.exit_code == 0
    assert result.stderr == "Project 'Finance' deleted; its resources moved to 'Default'.\n"
    client.delete_project.assert_called_once_with(FINANCE, DEFAULT, delete_resources=False, resources_token=None)
    client.get_project_delete_check.assert_not_called()
    client.list_projects.assert_called_once_with()


def test_delete_with_delete_resources_deletes_the_resources(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources", "--yes"])

    assert result.exit_code == 0
    assert result.stderr == "Project 'Finance' and its resources deleted.\n"
    client.delete_project.assert_called_once_with(FINANCE, None, delete_resources=True, resources_token=None)
    client.get_project_delete_check.assert_not_called()


@pytest.mark.parametrize(
    "options",
    [[], ["--to", "default", "--delete-resources"]],
    ids=["neither", "both"],
)
def test_delete_needs_exactly_one_of_to_and_delete_resources(
    client: MagicMock, runner: CliRunner, options: list[str]
) -> None:
    result = runner.invoke(app, ["projects", "delete", "finance", *options, "--yes"])

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert result.stderr.startswith("Error: Pass either --to or --delete-resources, and not both.\n")
    client.delete_project.assert_not_called()


@pytest.mark.parametrize(
    ("resource_counts", "prompt", "resources_token"),
    [
        ({"connections": 2, "seeds": 3}, "Delete project 'Finance' and its 5 resources?", "3b1f0c9d"),
        ({"connections": 1, "seeds": 0}, "Delete project 'Finance' and its 1 resource?", "7a2e4f6b"),
        (None, "Delete project 'Finance' and all of its resources?", None),
    ],
    ids=["several", "one", "no-counts"],
)
def test_delete_with_delete_resources_confirms_with_the_number_of_resources_and_deletes_only_those_resources(
    client: MagicMock,
    runner: CliRunner,
    resource_counts: dict[str, int] | None,
    prompt: str,
    resources_token: str | None,
) -> None:
    client.get_project_delete_check.return_value = ProjectDeleteCheck(
        conflicts=[], resource_counts=resource_counts, resources_token=resources_token
    )

    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources"], input="y\n")

    assert result.exit_code == 0
    assert prompt in result.output
    client.get_project_delete_check.assert_called_once_with(FINANCE, None, delete_resources=True)
    client.delete_project.assert_called_once_with(FINANCE, None, delete_resources=True, resources_token=resources_token)


def test_delete_with_delete_resources_declined_at_the_prompt_deletes_nothing(
    client: MagicMock, runner: CliRunner
) -> None:
    client.get_project_delete_check.return_value = ProjectDeleteCheck(conflicts=[], resource_counts={"seeds": 3})

    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources"], input="n\n")

    assert result.exit_code == ExitCode.CANCELLED
    client.delete_project.assert_not_called()


def test_delete_with_delete_resources_shows_why_the_check_failed_instead_of_confirming(
    client: MagicMock, runner: CliRunner
) -> None:
    with_projects(client, FINANCE)
    client.get_project_delete_check.side_effect = _api_error(
        HTTPStatus.BAD_REQUEST, "The only project cannot be deleted."
    )

    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources"])

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert result.stderr == "Error: Failed to check project 'Finance': The only project cannot be deleted.\n"
    client.delete_project.assert_not_called()


def test_delete_with_delete_resources_lists_a_conflict_instead_of_confirming(
    client: MagicMock, runner: CliRunner
) -> None:
    client.get_project_delete_check.return_value = ProjectDeleteCheck(conflicts=[IN_USE])

    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources"])

    assert result.exit_code == ExitCode.CONFLICT
    assert result.stderr == DELETE_CONFLICT_ERROR
    client.delete_project.assert_not_called()


@pytest.mark.parametrize(
    ("options", "conflict", "stderr"),
    [
        (["--to", "default"], NAME_CLASH, CONFLICT_ERROR),
        (["--delete-resources"], IN_USE, DELETE_CONFLICT_ERROR),
    ],
    ids=["move", "delete-resources"],
)
def test_delete_refused_by_a_conflict_lists_it(
    client: MagicMock, runner: CliRunner, options: list[str], conflict: ProjectDeleteConflict, stderr: str
) -> None:
    client.delete_project.side_effect = _conflict_error(conflict)

    result = runner.invoke(app, ["projects", "delete", "finance", *options, "--yes"])

    assert result.exit_code == ExitCode.CONFLICT
    assert result.stderr == stderr


def test_delete_refused_without_conflicts_shows_the_reason_the_server_gave(
    client: MagicMock, runner: CliRunner
) -> None:
    client.get_project_delete_check.return_value = ProjectDeleteCheck(
        conflicts=[], resource_counts={"seeds": 3}, resources_token="3b1f0c9d"
    )
    client.delete_project.side_effect = _conflict_error(detail=RESOURCES_CHANGED)

    result = runner.invoke(app, ["projects", "delete", "finance", "--delete-resources"], input="y\n")

    assert result.exit_code == ExitCode.CONFLICT
    # The console wraps a message of this length.
    assert " ".join(result.stderr.split()).endswith(f"Error: {RESOURCES_CHANGED}")


def test_delete_declined_at_the_prompt_deletes_nothing(client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["projects", "delete", "finance", "--to", "default"], input="n\n")

    assert result.exit_code == ExitCode.CANCELLED
    client.get_project_delete_check.assert_not_called()
    client.delete_project.assert_not_called()


@pytest.mark.parametrize(
    ("options", "check", "exit_code", "stderr"),
    [
        (
            ["--to", "default"],
            ProjectDeleteCheck(conflicts=[], resource_counts={"rulesets": 2}),
            0,
            "Project 'Finance' can be deleted, moving its 2 resources to 'Default'.\n",
        ),
        (
            ["--to", "default"],
            ProjectDeleteCheck(conflicts=[]),
            0,
            "Project 'Finance' can be deleted, moving all of its resources to 'Default'.\n",
        ),
        (["--to", "default"], ProjectDeleteCheck(conflicts=[NAME_CLASH]), ExitCode.CONFLICT, CONFLICT_ERROR),
        (
            ["--delete-resources"],
            ProjectDeleteCheck(conflicts=[], resource_counts={"rulesets": 2}),
            0,
            "Project 'Finance' can be deleted, deleting its 2 resources.\n",
        ),
        (["--delete-resources"], ProjectDeleteCheck(conflicts=[IN_USE]), ExitCode.CONFLICT, DELETE_CONFLICT_ERROR),
    ],
    ids=["move", "move-no-counts", "move-conflict", "delete-resources", "delete-resources-conflict"],
)
def test_delete_check_reports_the_conflicts_without_deleting(
    client: MagicMock,
    runner: CliRunner,
    options: list[str],
    check: ProjectDeleteCheck,
    exit_code: int,
    stderr: str,
) -> None:
    client.get_project_delete_check.return_value = check

    result = runner.invoke(app, ["projects", "delete", "finance", *options, "--check"])

    assert result.exit_code == exit_code
    assert result.stderr == stderr
    is_deleting_resources = options == ["--delete-resources"]
    client.get_project_delete_check.assert_called_once_with(
        FINANCE, None if is_deleting_resources else DEFAULT, delete_resources=is_deleting_resources
    )
    client.delete_project.assert_not_called()
