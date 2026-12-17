from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from datamasque.client.models.license import LicenseInfo, SwitchableLicenseMetadata
from typer.testing import CliRunner

from datamasque_cli.config import Config, Profile
from datamasque_cli.errors import ExitCode
from datamasque_cli.main import app
from tests.conftest import make_config, unwrap

MODULE = "datamasque_cli.commands.auth"


# -- login -----------------------------------------------------------------


@patch(f"{MODULE}.get_client")
@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_login_saves_credentials_from_prompts(
    _mock_load: MagicMock, mock_save: MagicMock, _mock_client: MagicMock, runner: CliRunner
) -> None:
    runner.invoke(app, ["auth", "login"], input="https://dm.example.com/\nadmin\nsecret\n")

    profile = mock_save.call_args[0][0].get_profile("default")
    assert profile.url == "https://dm.example.com"
    assert profile.username == "admin"
    assert profile.password == "secret"


@patch(f"{MODULE}.get_client", side_effect=SystemExit(1))
@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_login_saves_even_when_connection_fails(
    _mock_load: MagicMock, mock_save: MagicMock, _mock_client: MagicMock, runner: CliRunner
) -> None:
    runner.invoke(app, ["auth", "login"], input="https://bad.host\nadmin\nsecret\n")
    mock_save.assert_called_once()


@patch(f"{MODULE}.get_client")
@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_login_strips_trailing_slash(
    _mock_load: MagicMock, mock_save: MagicMock, _mock_client: MagicMock, runner: CliRunner
) -> None:
    runner.invoke(app, ["auth", "login"], input="https://dm.example.com///\nadmin\nsecret\n")
    assert mock_save.call_args[0][0].get_profile("default").url == "https://dm.example.com"


@patch(f"{MODULE}.get_client")
@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_login_writes_to_named_profile(
    _mock_load: MagicMock, mock_save: MagicMock, _mock_client: MagicMock, runner: CliRunner
) -> None:
    runner.invoke(app, ["auth", "login", "--profile", "staging"], input="https://dm.example.com\nadmin\nsecret\n")
    saved_config = mock_save.call_args[0][0]
    assert saved_config.active_profile == "staging"
    assert saved_config.get_profile("staging").username == "admin"


@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_login_rejects_url_without_scheme(_mock_load: MagicMock, mock_save: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "login"], input="localhost\n")

    assert result.exit_code == ExitCode.INVALID_INPUT
    assert "http://" in result.stderr
    mock_save.assert_not_called()


def test_login_rejects_url_flag(runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "login", "--url", "https://x"])
    assert result.exit_code == ExitCode.USAGE_ERROR
    assert "no such option" in result.stderr.lower()


def test_login_rejects_username_flag(runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "login", "--username", "admin"])
    assert result.exit_code == ExitCode.USAGE_ERROR
    assert "no such option" in result.stderr.lower()


def test_login_rejects_password_flag(runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "login", "--password", "secret"])
    assert result.exit_code == ExitCode.USAGE_ERROR
    assert "no such option" in result.stderr.lower()


# -- logout ----------------------------------------------------------------


@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config")
def test_logout_falls_back_to_remaining_profile(mock_load: MagicMock, mock_save: MagicMock, runner: CliRunner) -> None:
    config = make_config("prod")
    config.set_profile("staging", Profile(url="https://staging", username="u", password="p"))
    mock_load.return_value = config

    runner.invoke(app, ["auth", "logout", "--profile", "prod"])
    assert mock_save.call_args[0][0].active_profile == "staging"


@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_logout_nonexistent_profile_aborts(_mock_load: MagicMock, _mock_save: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "logout", "--profile", "nope"])
    assert result.exit_code == ExitCode.NOT_FOUND


# -- use -------------------------------------------------------------------


@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config")
def test_use_profile_switches_active(mock_load: MagicMock, mock_save: MagicMock, runner: CliRunner) -> None:
    config = make_config()
    config.set_profile("prod", Profile(url="https://prod", username="u", password="p"))
    mock_load.return_value = config

    runner.invoke(app, ["auth", "use", "prod"])
    assert mock_save.call_args[0][0].active_profile == "prod"


@patch(f"{MODULE}.save_config")
@patch(f"{MODULE}.load_config", return_value=Config())
def test_use_profile_nonexistent_aborts(_mock_load: MagicMock, _mock_save: MagicMock, runner: CliRunner) -> None:
    result = runner.invoke(app, ["auth", "use", "nonexistent"])
    assert result.exit_code == ExitCode.NOT_FOUND


@pytest.mark.parametrize(
    (
        "requires_activation",
        "is_activated",
        "license_source",
        "checkout_mode",
        "is_dynamic_licence",
        "is_warning_expected",
    ),
    [
        (True, False, "file", "automatic", False, True),
        (True, True, "file", "automatic", False, False),
        (False, False, "file", "automatic", False, False),
        # A DataMasque version without licence activation.
        (None, None, None, None, None, False),
        # Under an AWS Contract License the contract lets DataMasque mask, not the licence file,
        # unless the file is a Dynamic licence, whose activation DataMasque still checks.
        (True, False, "cloud", "automatic", False, False),
        (True, False, "cloud", "specific", False, False),
        (True, False, "cloud", "automatic", None, False),
        (True, False, "cloud", "automatic", True, True),
        # With checkout disabled no contract is in effect, so DataMasque falls back to the licence file.
        (True, False, "cloud", "disabled", False, True),
    ],
)
@patch(f"{MODULE}.get_client")
@patch(f"{MODULE}.load_config", return_value=make_config())
def test_status_warns_when_the_licence_is_not_activated(
    _mock_load: MagicMock,
    mock_get_client: MagicMock,
    runner: CliRunner,
    monkeypatch: pytest.MonkeyPatch,
    requires_activation: bool | None,
    is_activated: bool | None,
    license_source: str | None,
    checkout_mode: str | None,
    is_dynamic_licence: bool | None,
    is_warning_expected: bool,
) -> None:
    for name in ("DATAMASQUE_URL", "DATAMASQUE_USERNAME", "DATAMASQUE_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    mock_get_client.return_value.get_current_license_info.return_value = LicenseInfo(
        uuid="lic-123",
        name="Test Licence",
        type="standard",
        is_expired=False,
        uploadable=True,
        requires_activation=requires_activation,
        is_activated=is_activated,
        is_contract_product=is_dynamic_licence,
        switchable_license_metadata=SwitchableLicenseMetadata(
            license_source=license_source, checkout_mode=checkout_mode
        ),
    )

    result = runner.invoke(app, ["auth", "status"])

    assert result.exit_code == 0, result.output
    expected_status = (
        "Profile: default URL: https://dm.example.com Username: admin Authenticated. Licence: lic-123 Expiry: unknown"
    )
    if is_warning_expected:
        expected_status += " Warning: Licence is not activated, so DataMasque cannot mask."
    assert unwrap(result.stderr) == expected_status
