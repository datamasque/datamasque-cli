from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from datamasque.client.exceptions import DataMasqueApiError, LicenseActivationError, LicenseActivationErrorCode
from datamasque.client.models.license import (
    LicenseActivationRequestCode,
    LicenseInfo,
    PendingLicense,
    SwitchableLicenseMetadata,
)
from typer.testing import CliRunner

from datamasque_cli.errors import ExitCode
from datamasque_cli.main import app
from tests.conftest import unwrap

MODULE = "datamasque_cli.commands.system"


@patch(f"{MODULE}.get_client")
def test_licence_projects_to_user_facing_fields(mock_get_client: MagicMock, runner: CliRunner) -> None:
    client = MagicMock()
    mock_get_client.return_value = client
    client.get_current_license_info.return_value = LicenseInfo(
        uuid="lic-123",
        name="Test Licence",
        type="standard",
        is_expired=False,
        uploadable=True,
        expiry_date=datetime(2027, 6, 1, tzinfo=UTC),
        days_until_expiry=400,
        platform_name="DataMasque",
        # Noisy nested field that should NOT appear in the projected output.
        switchable_license_metadata=SwitchableLicenseMetadata(license_source="aws"),
        requires_activation=True,
        is_activated=False,
    )

    result = runner.invoke(app, ["system", "licence", "--json"])

    assert result.exit_code == 0
    assert '"uuid": "lic-123"' in result.stdout
    assert '"days_until_expiry": 400' in result.stdout
    assert '"platform_name": "DataMasque"' in result.stdout
    assert '"requires_activation": true' in result.stdout
    assert '"is_activated": false' in result.stdout
    assert "switchable_license_metadata" not in result.stdout
    assert "license_source" not in result.stdout


@patch(f"{MODULE}.get_client")
def test_licence_activation_fields_are_null_without_licence_activation(
    mock_get_client: MagicMock, runner: CliRunner
) -> None:
    mock_get_client.return_value.get_current_license_info.return_value = INSTALLED_LICENCE

    result = runner.invoke(app, ["system", "licence", "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["requires_activation"] is None
    assert data["is_activated"] is None


INSTALLED_LICENCE = LicenseInfo(uuid="lic-123", name="Test Licence", type="standard", is_expired=False, uploadable=True)
PENDING_LICENCE = PendingLicense(
    uuid="lic-456",
    name="Pending Licence",
    type="foundation",
    raw_type="FOUNDATION",
    platform_name="Docker",
    start_date=date(2026, 12, 1),
)


@pytest.fixture()
def licence_file(tmp_path: Path) -> Path:
    path = tmp_path / "datamasque.dmlicense"
    path.write_text("licence")
    return path


@patch(f"{MODULE}.get_client")
def test_upload_licence_reports_an_installed_licence(
    mock_get_client: MagicMock, runner: CliRunner, licence_file: Path
) -> None:
    client = mock_get_client.return_value
    client.upload_license_file.return_value = INSTALLED_LICENCE

    result = runner.invoke(app, ["system", "upload-licence", str(licence_file)])

    assert result.exit_code == 0, result.output
    client.upload_license_file.assert_called_once_with(str(licence_file))
    assert unwrap(result.stderr) == "Licence file 'datamasque.dmlicense' uploaded."


@patch(f"{MODULE}.get_client")
def test_upload_licence_says_a_pending_licence_is_not_in_effect(
    mock_get_client: MagicMock, runner: CliRunner, licence_file: Path
) -> None:
    mock_get_client.return_value.upload_license_file.return_value = PENDING_LICENCE

    result = runner.invoke(app, ["system", "upload-licence", str(licence_file)])

    assert result.exit_code == 0, result.output
    assert unwrap(result.stderr) == (
        "Warning: Licence 'Pending Licence' is uploaded but pending activation. "
        "Any licence already installed stays in effect. "
        "Run `dm system licence-activation-request` for the code to paste into the DataMasque Portal. "
        "Run `dm system activate-licence` with the response code that the Portal gives you. "
        "Run `dm system abandon-pending-licence` to remove the pending licence."
    )


@pytest.mark.parametrize(
    ("uploaded_licence", "expected_output"),
    [
        (INSTALLED_LICENCE, {"status": "installed", "uuid": "lic-123", "name": "Test Licence", "type": "standard"}),
        (PENDING_LICENCE, {"status": "pending", "uuid": "lic-456", "name": "Pending Licence", "type": "foundation"}),
    ],
)
@patch(f"{MODULE}.get_client")
def test_upload_licence_json_gives_the_status(
    mock_get_client: MagicMock,
    runner: CliRunner,
    licence_file: Path,
    uploaded_licence: LicenseInfo | PendingLicense,
    expected_output: dict[str, str],
) -> None:
    mock_get_client.return_value.upload_license_file.return_value = uploaded_licence

    result = runner.invoke(app, ["system", "upload-licence", str(licence_file), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == expected_output


def make_activation_request(environment_fingerprint: str | None) -> LicenseActivationRequestCode:
    return LicenseActivationRequestCode(
        request_code="DMACT1.REQ.abc123",
        environment_fingerprint=environment_fingerprint,
        created_at=datetime(2026, 12, 17, 1, 2, 3, tzinfo=UTC),
    )


@patch(f"{MODULE}.get_client")
def test_licence_activation_request_json_gives_the_code_fingerprint_and_creation_time(
    mock_get_client: MagicMock, runner: CliRunner
) -> None:
    mock_get_client.return_value.get_license_activation_request.return_value = make_activation_request(
        "ec2:i-0123456789abcdef0"
    )

    result = runner.invoke(app, ["system", "licence-activation-request", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "request_code": "DMACT1.REQ.abc123",
        "environment_fingerprint": "ec2:i-0123456789abcdef0",
        "created_at": "2026-12-17T01:02:03+00:00",
    }


@pytest.mark.parametrize(
    ("environment_fingerprint", "expected_fingerprint"),
    [
        ("ec2:i-0123456789abcdef0", "ec2:i-0123456789abcdef0"),
        (None, "none on this platform"),
    ],
)
@patch(f"{MODULE}.get_client")
def test_licence_activation_request_prints_only_the_code_on_stdout(
    mock_get_client: MagicMock,
    runner: CliRunner,
    environment_fingerprint: str | None,
    expected_fingerprint: str,
) -> None:
    mock_get_client.return_value.get_license_activation_request.return_value = make_activation_request(
        environment_fingerprint
    )

    result = runner.invoke(app, ["system", "licence-activation-request"])

    assert result.exit_code == 0, result.output
    assert result.stdout == "DMACT1.REQ.abc123\n"
    assert unwrap(result.stderr) == (
        f"Environment fingerprint: {expected_fingerprint} "
        "Paste the code into the activation page of the DataMasque Portal. "
        "Then pass the response code it gives you to `dm system activate-licence`."
    )


@pytest.mark.parametrize(
    ("activation_error_code", "expected_exit_code", "expected_error"),
    [
        (
            LicenseActivationErrorCode.no_pending_license,
            ExitCode.NOT_FOUND,
            {
                "code": "not_found",
                "message": "The server said why.",
                "hint": "Upload a licence that requires activation with `dm system upload-licence`.",
            },
        ),
        (
            LicenseActivationErrorCode.invalid_pending_license,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Run `dm system abandon-pending-licence`, then upload a valid licence.",
            },
        ),
        (
            LicenseActivationErrorCode.host_header_too_long,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Point the profile at a DataMasque hostname of at most 253 characters.",
            },
        ),
        (
            LicenseActivationErrorCode.environment_unreadable,
            ExitCode.ERROR,
            {"code": "error", "message": "The server said why."},
        ),
    ],
)
@patch(f"{MODULE}.get_client")
def test_licence_activation_request_aborts_with_the_server_reason(
    mock_get_client: MagicMock,
    runner: CliRunner,
    monkeypatch: pytest.MonkeyPatch,
    activation_error_code: LicenseActivationErrorCode,
    expected_exit_code: ExitCode,
    expected_error: dict[str, str],
) -> None:
    monkeypatch.setenv("DM_OUTPUT", "json")
    mock_get_client.return_value.get_license_activation_request.side_effect = LicenseActivationError(
        "The server said why.", code=activation_error_code, response=MagicMock(status_code=400)
    )

    result = runner.invoke(app, ["system", "licence-activation-request"])

    assert result.exit_code == expected_exit_code
    assert json.loads(result.stderr) == {"error": expected_error}


ACTIVATED_LICENCE = LicenseInfo(
    uuid="lic-456",
    name="Pending Licence",
    type="foundation",
    is_expired=False,
    uploadable=True,
    requires_activation=True,
    is_activated=True,
)


@patch(f"{MODULE}.get_client")
def test_activate_licence_reports_the_installed_licence(mock_get_client: MagicMock, runner: CliRunner) -> None:
    client = mock_get_client.return_value
    client.activate_license.return_value = ACTIVATED_LICENCE

    result = runner.invoke(app, ["system", "activate-licence", "DMACT1.RES.abc123"])

    assert result.exit_code == 0, result.output
    client.activate_license.assert_called_once_with("DMACT1.RES.abc123")
    assert result.stdout == ""
    assert unwrap(result.stderr) == "Licence 'Pending Licence' activated and installed."


@patch(f"{MODULE}.get_client")
def test_activate_licence_json(mock_get_client: MagicMock, runner: CliRunner) -> None:
    mock_get_client.return_value.activate_license.return_value = ACTIVATED_LICENCE

    result = runner.invoke(app, ["system", "activate-licence", "DMACT1.RES.abc123", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "status": "installed",
        "uuid": "lic-456",
        "name": "Pending Licence",
        "type": "foundation",
    }


@patch(f"{MODULE}.get_client")
def test_activate_licence_reads_the_code_from_stdin(mock_get_client: MagicMock, runner: CliRunner) -> None:
    client = mock_get_client.return_value
    client.activate_license.return_value = ACTIVATED_LICENCE

    result = runner.invoke(app, ["system", "activate-licence", "-"], input="DMACT1.RES.abc123\n")

    assert result.exit_code == 0, result.output
    client.activate_license.assert_called_once_with("DMACT1.RES.abc123")


@pytest.mark.parametrize(("args", "stdin"), [([" "], None), (["-"], "\n")])
@patch(f"{MODULE}.get_client")
def test_activate_licence_refuses_an_empty_code(
    mock_get_client: MagicMock, runner: CliRunner, args: list[str], stdin: str | None
) -> None:
    result = runner.invoke(app, ["system", "activate-licence", *args], input=stdin)

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert unwrap(result.stderr) == "Error: The response code is empty."
    mock_get_client.assert_not_called()


@pytest.mark.parametrize(
    ("activation_error_code", "expected_exit_code", "expected_error"),
    [
        (
            LicenseActivationErrorCode.no_pending_license,
            ExitCode.NOT_FOUND,
            {
                "code": "not_found",
                "message": "The server said why.",
                "hint": (
                    "Run `dm system licence` to check whether the licence is already activated. "
                    "Otherwise upload a licence that requires activation with `dm system upload-licence`."
                ),
            },
        ),
        (
            LicenseActivationErrorCode.invalid_pending_license,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Run `dm system abandon-pending-licence`, then upload a valid licence.",
            },
        ),
        (
            LicenseActivationErrorCode.malformed_code,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Copy the whole response code from the DataMasque Portal again.",
            },
        ),
        (
            LicenseActivationErrorCode.wrong_code_kind,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Pass the response code that the DataMasque Portal gives you, not the request code.",
            },
        ),
        (
            LicenseActivationErrorCode.wrong_deployment,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": (
                    "Run `dm system licence-activation-request` for a new request code, "
                    "activate it in the DataMasque Portal, then try again with the new response code."
                ),
            },
        ),
        (
            LicenseActivationErrorCode.bad_signature,
            ExitCode.INVALID_INPUT,
            {
                "code": "invalid_input",
                "message": "The server said why.",
                "hint": "Copy the whole response code from the DataMasque Portal again, without changes.",
            },
        ),
        (
            LicenseActivationErrorCode.newer_activation_format,
            ExitCode.ERROR,
            {
                "code": "error",
                "message": "The server said why.",
                "hint": "Upgrade DataMasque, then try again.",
            },
        ),
        (
            LicenseActivationErrorCode.usage_data_corrupted,
            ExitCode.ERROR,
            {
                "code": "error",
                "message": "The server said why.",
                "hint": "Contact support@datamasque.com.",
            },
        ),
        (
            LicenseActivationErrorCode.environment_unreadable,
            ExitCode.ERROR,
            {
                "code": "error",
                "message": "The server said why.",
            },
        ),
    ],
)
@patch(f"{MODULE}.get_client")
def test_activate_licence_aborts_with_the_server_reason(
    mock_get_client: MagicMock,
    runner: CliRunner,
    monkeypatch: pytest.MonkeyPatch,
    activation_error_code: LicenseActivationErrorCode,
    expected_exit_code: ExitCode,
    expected_error: dict[str, str],
) -> None:
    monkeypatch.setenv("DM_OUTPUT", "json")
    mock_get_client.return_value.activate_license.side_effect = LicenseActivationError(
        "The server said why.", code=activation_error_code, response=MagicMock(status_code=400)
    )

    result = runner.invoke(app, ["system", "activate-licence", "DMACT1.RES.abc123"])

    assert result.exit_code == expected_exit_code
    assert json.loads(result.stderr) == {"error": expected_error}


@patch(f"{MODULE}.get_client")
def test_abandon_pending_licence_with_yes_abandons_without_asking(
    mock_get_client: MagicMock, runner: CliRunner
) -> None:
    result = runner.invoke(app, ["system", "abandon-pending-licence", "--yes"])

    assert result.exit_code == 0, result.output
    mock_get_client.return_value.abandon_pending_license.assert_called_once_with()
    assert result.stdout == ""
    assert unwrap(result.stderr) == "No licence is pending activation."


@patch(f"{MODULE}.get_client")
def test_abandon_pending_licence_does_nothing_when_declined(mock_get_client: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["system", "abandon-pending-licence"], input="n\n")

    assert result.exit_code == ExitCode.CANCELLED
    mock_get_client.assert_not_called()


@pytest.mark.parametrize(
    ("extra_args", "settings_url", "expected_output"),
    [
        (["--json"], "http://engine.example.com:9021", '"dm_ai_engine_url": "http://engine.example.com:9021"'),
        ([], "http://engine.example.com:9021", "http://engine.example.com:9021"),
        ([], None, "<not configured>"),
        ([], "", "<not configured>"),
    ],
)
@patch(f"{MODULE}.get_client")
def test_ai_engine_show(
    mock_get_client: MagicMock,
    runner: CliRunner,
    extra_args: list[str],
    settings_url: str | None,
    expected_output: str,
) -> None:
    client = MagicMock()
    mock_get_client.return_value = client
    response = MagicMock()
    response.json.return_value = {"dm_ai_engine_url": settings_url}
    client.make_request.return_value = response

    result = runner.invoke(app, ["system", "ai-engine", "show", *extra_args])

    assert result.exit_code == 0
    client.make_request.assert_called_once_with("GET", "/api/settings/")
    assert expected_output in result.stdout


@patch(f"{MODULE}.get_client")
def test_ai_engine_set_patches_settings_with_url(mock_get_client: MagicMock, runner: CliRunner) -> None:
    client = MagicMock()
    mock_get_client.return_value = client

    result = runner.invoke(app, ["system", "ai-engine", "set", "http://engine.example.com:9021"])

    assert result.exit_code == 0
    client.make_request.assert_called_once_with(
        "PATCH", "/api/settings/", data={"dm_ai_engine_url": "http://engine.example.com:9021"}
    )


# Commands that hit anonymous endpoints must use `get_unauthenticated_client`, not `get_client`.
# Using `get_client` would call `authenticate()` first, which always fails on a fresh server
# (no admin user yet → 401 → SystemExit) and never reaches the actual endpoint.


@patch(f"{MODULE}.get_unauthenticated_client")
@patch(f"{MODULE}.get_client")
def test_admin_install_uses_unauthenticated_client(
    mock_get_client: MagicMock, mock_get_unauth: MagicMock, runner: CliRunner
) -> None:
    client = MagicMock()
    mock_get_unauth.return_value = client

    result = runner.invoke(
        app,
        [
            "system",
            "admin-install",
            "--email",
            "admin@example.com",
            "--username",
            "admin",
            "--password",
            "P@ssword12",
        ],
    )

    assert result.exit_code == 0, result.output
    mock_get_unauth.assert_called_once()
    mock_get_client.assert_not_called()
    client.admin_install.assert_called_once_with(email="admin@example.com", username="admin", password="P@ssword12")


@patch(f"{MODULE}.get_unauthenticated_client")
def test_admin_install_translates_401_into_conflict(mock_get_unauth: MagicMock, runner: CliRunner) -> None:
    """A 401 from /api/users/admin-install/ means the instance is already set up.

    Translate the raw API error into a user-facing conflict message instead of
    letting the misleading "Unable to login" traceback bubble up.
    """
    client = MagicMock()
    mock_get_unauth.return_value = client
    response = MagicMock()
    response.status_code = 401
    client.admin_install.side_effect = DataMasqueApiError("401 Unauthorized", response=response)

    result = runner.invoke(
        app,
        [
            "system",
            "admin-install",
            "--email",
            "admin@example.com",
            "--username",
            "admin",
            "--password",
            "P@ssword12",
        ],
    )

    assert result.exit_code == ExitCode.CONFLICT
    assert "already complete" in result.stderr
    assert "dm auth login" in result.stderr


@patch(f"{MODULE}.get_unauthenticated_client")
def test_admin_install_does_not_swallow_non_401_errors(mock_get_unauth: MagicMock, runner: CliRunner) -> None:
    """Only 401 is the "already installed" signal -- other errors must surface."""
    client = MagicMock()
    mock_get_unauth.return_value = client
    response = MagicMock()
    response.status_code = 400
    client.admin_install.side_effect = DataMasqueApiError("400 Bad Request", response=response)

    result = runner.invoke(
        app,
        [
            "system",
            "admin-install",
            "--email",
            "admin@example.com",
            "--username",
            "admin",
            "--password",
            "weak",
        ],
    )

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert "already complete" not in result.stderr
    assert "400 Bad Request" in result.stderr
    assert "Traceback" not in result.stderr


@patch(f"{MODULE}.get_unauthenticated_client")
@patch(f"{MODULE}.get_client")
def test_health_uses_unauthenticated_client(
    mock_get_client: MagicMock, mock_get_unauth: MagicMock, runner: CliRunner
) -> None:
    client = MagicMock()
    mock_get_unauth.return_value = client

    result = runner.invoke(app, ["system", "health", "--json"])

    assert result.exit_code == 0, result.output
    mock_get_unauth.assert_called_once()
    mock_get_client.assert_not_called()
    client.healthcheck.assert_called_once_with()
    assert '"status": "healthy"' in result.stdout
