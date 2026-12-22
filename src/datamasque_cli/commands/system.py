"""System administration commands."""

from __future__ import annotations

from enum import StrEnum
from http import HTTPStatus
from pathlib import Path

import typer
from datamasque.client.exceptions import DataMasqueApiError, LicenseActivationError, LicenseActivationErrorCode
from datamasque.client.models.license import LicenseInfo, PendingLicense

from datamasque_cli.client import get_client, get_unauthenticated_client
from datamasque_cli.commands.rulesets import export_bundle, import_bundle
from datamasque_cli.errors import ErrorCode, abort, abort_api_error, confirm_or_abort
from datamasque_cli.fileio import STDIN_MARKER, read_value_or_stdin
from datamasque_cli.output import (
    print_info,
    print_json,
    print_success,
    print_warning,
    render_output,
    should_emit_json,
)

app = typer.Typer(help="System administration commands.", no_args_is_help=True)


class LicenceStatus(StrEnum):
    """Whether a licence is in effect, as `upload-licence --json` and `activate-licence --json` report it."""

    INSTALLED = "installed"
    PENDING = "pending"


# Each name is shared by its command and the hints that point at it.
LICENCE_NAME = "licence"
UPLOAD_LICENCE_NAME = "upload-licence"
ACTIVATION_REQUEST_NAME = "licence-activation-request"
ACTIVATE_LICENCE_NAME = "activate-licence"
ABANDON_PENDING_NAME = "abandon-pending-licence"
LICENCE_COMMAND = f"dm system {LICENCE_NAME}"
UPLOAD_LICENCE_COMMAND = f"dm system {UPLOAD_LICENCE_NAME}"
ACTIVATION_REQUEST_COMMAND = f"dm system {ACTIVATION_REQUEST_NAME}"
ACTIVATE_LICENCE_COMMAND = f"dm system {ACTIVATE_LICENCE_NAME}"
ABANDON_PENDING_COMMAND = f"dm system {ABANDON_PENDING_NAME}"

# The `ErrorCode` and hint for each reason the server cannot create an activation request code.
# A reason that is absent aborts with `ErrorCode.ERROR` and no hint, because the server's message says why.
ACTIVATION_ERROR_HANDLING: dict[LicenseActivationErrorCode, tuple[ErrorCode, str]] = {
    LicenseActivationErrorCode.no_pending_license: (
        ErrorCode.NOT_FOUND,
        f"Upload a licence that requires activation with `{UPLOAD_LICENCE_COMMAND}`.",
    ),
    LicenseActivationErrorCode.invalid_pending_license: (
        ErrorCode.INVALID_INPUT,
        f"Run `{ABANDON_PENDING_COMMAND}`, then upload a valid licence.",
    ),
    LicenseActivationErrorCode.host_header_too_long: (
        ErrorCode.INVALID_INPUT,
        "Point the profile at a DataMasque hostname of at most 253 characters.",
    ),
}

# The same for an activation response code: the reasons above, and those that only a response code has.
ACTIVATE_LICENCE_ERROR_HANDLING: dict[LicenseActivationErrorCode, tuple[ErrorCode, str]] = {
    **ACTIVATION_ERROR_HANDLING,
    # Here, no pending licence can also mean that an earlier call has already activated it.
    LicenseActivationErrorCode.no_pending_license: (
        ErrorCode.NOT_FOUND,
        f"Run `{LICENCE_COMMAND}` to check whether the licence is already activated. "
        f"Otherwise upload a licence that requires activation with `{UPLOAD_LICENCE_COMMAND}`.",
    ),
    LicenseActivationErrorCode.malformed_code: (
        ErrorCode.INVALID_INPUT,
        "Copy the whole response code from the DataMasque Portal again.",
    ),
    LicenseActivationErrorCode.wrong_code_kind: (
        ErrorCode.INVALID_INPUT,
        "Pass the response code that the DataMasque Portal gives you, not the request code.",
    ),
    LicenseActivationErrorCode.wrong_deployment: (
        ErrorCode.INVALID_INPUT,
        f"Run `{ACTIVATION_REQUEST_COMMAND}` for a new request code, activate it in the DataMasque Portal, "
        "then try again with the new response code.",
    ),
    LicenseActivationErrorCode.bad_signature: (
        ErrorCode.INVALID_INPUT,
        "Copy the whole response code from the DataMasque Portal again, without changes.",
    ),
    LicenseActivationErrorCode.newer_activation_format: (
        ErrorCode.ERROR,
        "Upgrade DataMasque, then try again.",
    ),
    LicenseActivationErrorCode.usage_data_corrupted: (
        ErrorCode.ERROR,
        "Contact support@datamasque.com.",
    ),
}


def _licence_status_json(licence: LicenseInfo | PendingLicense, status: LicenceStatus) -> dict[str, str]:
    """The `--json` output of the commands that install a licence or leave it pending."""
    return {"status": status, "uuid": licence.uuid, "name": licence.name, "type": licence.type}


@app.command()
def health(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Check DataMasque instance health.

    Uses an unauthenticated client because `/api/healthcheck/` does not require a
    token and should answer even when no admin user has been created yet --
    the whole point of a health probe is to be the lowest-friction signal of
    "is the server up?"
    """
    client = get_unauthenticated_client(profile)
    client.healthcheck()

    if should_emit_json(is_json):
        print_json({"status": "healthy"})
    else:
        print_success("Instance is healthy.")


@app.command(LICENCE_NAME)
def licence(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Show licence information."""
    client = get_client(profile)
    info = client.get_current_license_info()
    # Project to the fields a user actually checks. The full pydantic dump
    # also includes nested SwitchableLicenseMetadata which is noisy.
    expiry = info.expiry_date.isoformat() if info.expiry_date else None
    data = {
        "uuid": info.uuid,
        "name": info.name,
        "type": info.type,
        "is_expired": info.is_expired,
        "expiry_date": expiry,
        "days_until_expiry": info.days_until_expiry,
        "platform_name": info.platform_name,
        # Both are `None` on a DataMasque version without licence activation.
        "requires_activation": info.requires_activation,
        "is_activated": info.is_activated,
    }
    render_output(data, is_json=is_json, title="Licence")


@app.command()
def logs(
    output_path: Path = typer.Option("datamasque-logs.tar.gz", "--output", "-o", help="Where to save the log file"),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
) -> None:
    """Download application logs."""
    client = get_client(profile)
    client.retrieve_application_logs(output_path)
    print_success(f"Logs saved to {output_path}")


@app.command("export", hidden=True, deprecated=True)
def export_config(
    output_path: Path = typer.Option("datamasque-export.zip", "--output", "-o", help="Where to save the export"),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
) -> None:
    """Deprecated alias for `dm rulesets export-bundle`."""
    print_warning("`dm system export` is deprecated; use `dm rulesets export-bundle` instead.")
    export_bundle(output_path=output_path, is_including_seed_files=False, profile=profile)


@app.command("import", hidden=True, deprecated=True)
def import_config(
    file: Path = typer.Option(..., "--file", "-f", help="Path to import file", exists=True, readable=True),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_confirmed: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Deprecated alias for `dm rulesets import-bundle`."""
    print_warning("`dm system import` is deprecated; use `dm rulesets import-bundle` instead.")
    import_bundle(
        file=file,
        overwrite_rulesets=False,
        overwrite_libraries=False,
        overwrite_seeds=False,
        fallback_project=None,
        profile=profile,
        is_confirmed=is_confirmed,
    )


@app.command(UPLOAD_LICENCE_NAME)
def upload_licence(
    file: Path = typer.Argument(help="Path to .lic licence file", exists=True, readable=True),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """
    Upload a DataMasque licence file.

    A licence that requires activation does not replace a licence that is already installed.
    DataMasque keeps it pending until it is activated,
    and any licence already installed stays in effect.
    """
    client = get_client(profile)
    uploaded_licence = client.upload_license_file(str(file))
    is_pending = isinstance(uploaded_licence, PendingLicense)

    if should_emit_json(is_json):
        status = LicenceStatus.PENDING if is_pending else LicenceStatus.INSTALLED
        print_json(_licence_status_json(uploaded_licence, status))
        return

    if not is_pending:
        print_success(f"Licence file '{file.name}' uploaded.")
        return

    print_warning(
        f"Licence '{uploaded_licence.name}' is uploaded but pending activation. "
        "Any licence already installed stays in effect."
    )
    print_info(f"Run `{ACTIVATION_REQUEST_COMMAND}` for the code to paste into the DataMasque Portal.")
    print_info(f"Run `{ACTIVATE_LICENCE_COMMAND}` with the response code that the Portal gives you.")
    print_info(f"Run `{ABANDON_PENDING_COMMAND}` to remove the pending licence.")


@app.command(ACTIVATION_REQUEST_NAME)
def licence_activation_request(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """
    Show the activation request code for the licence that is pending activation.

    Paste the code into the activation page of the DataMasque Portal.
    The code stays the same until the pending licence is abandoned or replaced,
    the platform identity of the DataMasque instance changes,
    or DataMasque restarts.

    The environment fingerprint is the identity of the platform DataMasque runs on,
    such as an EC2 instance, and the activation is for that fingerprint.
    It is already part of the code, and is shown for information only.
    A platform with no identity, such as a VM outside a cloud platform, has none.
    """
    client = get_client(profile)
    try:
        activation_request = client.get_license_activation_request()
    except LicenseActivationError as e:
        code, hint = ACTIVATION_ERROR_HANDLING.get(e.code, (ErrorCode.ERROR, None))
        abort(str(e), code=code, hint=hint)

    if should_emit_json(is_json):
        print_json(
            {
                "request_code": activation_request.request_code,
                "environment_fingerprint": activation_request.environment_fingerprint,
                "created_at": activation_request.created_at.isoformat(),
            }
        )
        return

    # Printed bare, because a table would wrap the code and break copying it.
    typer.echo(activation_request.request_code)
    fingerprint = activation_request.environment_fingerprint or "none on this platform"
    print_info(f"Environment fingerprint: {fingerprint}")
    print_info("Paste the code into the activation page of the DataMasque Portal.")
    print_info(f"Then pass the response code it gives you to `{ACTIVATE_LICENCE_COMMAND}`.")


@app.command(ACTIVATE_LICENCE_NAME)
def activate_licence(
    response_code: str = typer.Argument(
        help=f"Response code from the DataMasque Portal, or '{STDIN_MARKER}' to read it from stdin.",
    ),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """
    Activate the pending licence with the response code from the DataMasque Portal.

    The activation page of the DataMasque Portal gives the response code
    for the request code from `dm system licence-activation-request`.
    DataMasque checks that the response code was issued for this deployment and this pending licence,
    then installs the pending licence in place of any licence already installed.
    """
    response_code = read_value_or_stdin(response_code, subject="The response code")

    client = get_client(profile)
    try:
        activated = client.activate_license(response_code)
    except LicenseActivationError as e:
        code, hint = ACTIVATE_LICENCE_ERROR_HANDLING.get(e.code, (ErrorCode.ERROR, None))
        abort(str(e), code=code, hint=hint)

    if should_emit_json(is_json):
        print_json(_licence_status_json(activated, LicenceStatus.INSTALLED))
        return

    print_success(f"Licence '{activated.name}' activated and installed.")


@app.command(ABANDON_PENDING_NAME)
def abandon_pending_licence(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_confirmed: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """
    Remove the licence that is pending activation.

    Any licence already installed stays in effect.
    Does nothing when no licence is pending.
    """
    if not is_confirmed:
        confirm_or_abort("Abandon the licence that is pending activation?")
    client = get_client(profile)
    client.abandon_pending_license()
    print_success("No licence is pending activation.")


@app.command("admin-install")
def admin_install(
    email: str = typer.Option(..., help="Admin email address"),
    username: str = typer.Option("admin", help="Admin username"),
    password: str = typer.Option(..., prompt=True, hide_input=True, help="Admin password"),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
) -> None:
    """Initial admin setup for a fresh DataMasque instance.

    Uses an unauthenticated client because the admin-install endpoint is itself
    anonymous and on a fresh server there's no user account to authenticate as.
    """
    client = get_unauthenticated_client(profile)
    try:
        client.admin_install(email=email, username=username, password=password)
    except DataMasqueApiError as e:
        # The server returns 401 on /api/users/admin-install/ once any user exists
        # DataMasque treats it as a normal auth-required endpoint after that
        if e.response.status_code == HTTPStatus.UNAUTHORIZED:
            abort(
                "Admin install is already complete on this DataMasque instance.",
                code=ErrorCode.CONFLICT,
                hint="Use `dm auth login` to sign in as an existing user.",
            )
        abort_api_error("Admin install failed", e)
    print_success(f"Admin user '{username}' created.")


@app.command("set-locality")
def set_locality(
    locality: str = typer.Argument(help="Locality string to set"),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
) -> None:
    """Set the system locality."""
    client = get_client(profile)
    client.set_locality(locality)
    print_success(f"Locality set to '{locality}'.")


ai_engine_app = typer.Typer(help="Configure the AI Engine.", no_args_is_help=True)
app.add_typer(ai_engine_app, name="ai-engine")


@ai_engine_app.command("show")
def ai_engine_show(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
    is_json: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Show the configured AI Engine URL."""
    client = get_client(profile)
    response = client.make_request("GET", "/api/settings/")
    url = response.json().get("dm_ai_engine_url") or None
    if should_emit_json(is_json):
        print_json({"dm_ai_engine_url": url})
        return
    # An empty table cell would look like a rendering bug.
    render_output({"dm_ai_engine_url": url or "<not configured>"}, is_json=False, title="AI Engine")


@ai_engine_app.command("set")
def ai_engine_set(
    url: str = typer.Argument(help="AI Engine base URL"),
    profile: str | None = typer.Option(None, "--profile", "-p", help="Profile to use"),
) -> None:
    """Point DataMasque at an AI Engine."""
    client = get_client(profile)
    client.make_request("PATCH", "/api/settings/", data={"dm_ai_engine_url": url})
    print_success(f"AI Engine URL set to '{url}'.")
