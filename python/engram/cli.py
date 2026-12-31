import getpass
import json
import subprocess
from pathlib import Path

import keyring
import typer

from engram.client import Connection, EngramClient
from engram.functional import compare_manifest
from engram.ingest import dry_run
from engram.local_index import LocalIndex
from engram.local_semantic import local_semantic
from engram.mcp_server import create_local_server, create_server

app = typer.Typer(no_args_is_help=True)


@app.command("ingest")
def ingest(
    repo: Path = typer.Argument(..., exists=True, file_okay=False, resolve_path=True),
    revision: str = typer.Option(..., help="Full commit hash to inspect."),
    manifest: Path = typer.Option(..., help="New manifest path outside the source repository."),
    gitleaks: str = typer.Option("gitleaks", help="Path to the local Gitleaks executable."),
    local_only: bool = typer.Option(False, "--dry-run", help="Required. No upload is implemented."),
    source_identifiers: bool = typer.Option(
        False, "--source-identifiers", help="Include body identifiers in the local graph for retrieval evaluation.",
    ),
) -> None:
    """Scan a committed snapshot and write a review manifest without uploading."""
    if not local_only:
        raise typer.BadParameter("--dry-run is required; upload is not implemented.")
    try:
        result = dry_run(repo, revision, manifest, gitleaks, include_source_identifiers=source_identifiers)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        typer.echo(f"Dry run failed ({type(exc).__name__}): {exc}" if isinstance(exc, ValueError)
                   else f"Dry run failed ({type(exc).__name__}); check the local paths and tools.", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{result['status']}: manifest written. No upload performed.")
    if result["status"] != "REVIEW_REQUIRED":
        raise typer.Exit(1)


@app.command("compare-functions")
def compare_functions(
    manifest: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    left: str = typer.Argument(..., help="First symbol node ID from the manifest."),
    right: str = typer.Argument(..., help="Second symbol node ID from the manifest."),
) -> None:
    """Compare two local functional descriptors without implying equivalence."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        result = compare_manifest(data, left, right)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        typer.echo("Could not read the graph manifest as UTF-8 JSON.", err=True)
        raise typer.Exit(1) from exc
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(json.dumps(result, indent=2))


@app.command("token-set")
def token_set(
    url: str = typer.Option(..., envvar="ENGRAM_URL", help="Engram HTTPS origin."),
    instance_id: str = typer.Option(..., envvar="ENGRAM_INSTANCE_ID"),
) -> None:
    """Store a short-lived access token in the OS credential store."""
    try:
        connection = Connection(url, instance_id, "", "")
        token = getpass.getpass("Supabase user access token: ").strip()
        if not token:
            raise ValueError("Token cannot be empty.")
        keyring.set_password(connection.keyring_service, "access_token", token)
    except (ValueError, keyring.errors.KeyringError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo("Token stored in the OS credential store.")


@app.command("logout")
def logout(
    url: str = typer.Option(..., envvar="ENGRAM_URL"),
    instance_id: str = typer.Option(..., envvar="ENGRAM_INSTANCE_ID"),
) -> None:
    """Remove the locally stored token; this does not revoke the server session."""
    try:
        connection = Connection(url, instance_id, "", "")
        keyring.delete_password(connection.keyring_service, "access_token")
    except (ValueError, keyring.errors.KeyringError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo("Local token removed; revoke the session separately if needed.")


@app.command("mcp")
def mcp(
    url: str = typer.Option(..., envvar="ENGRAM_URL"),
    instance_id: str = typer.Option(..., envvar="ENGRAM_INSTANCE_ID"),
    workspace_id: str = typer.Option(..., envvar="ENGRAM_WORKSPACE_ID"),
    source_id: str = typer.Option(..., envvar="ENGRAM_SOURCE_ID"),
) -> None:
    """Serve the selected Engram as a local, read-only stdio MCP server."""
    try:
        connection = Connection(url, instance_id, workspace_id, source_id)
        token = keyring.get_password(connection.keyring_service, "access_token")
        if not token:
            raise ValueError("No token in the credential store; run engram token-set.")
        server = create_server(EngramClient(connection, token))
    except (ValueError, keyring.errors.KeyringError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    server.run(transport="stdio")


@app.command("mcp-local")
def mcp_local(
    config: Path = typer.Option(..., exists=True, dir_okay=False, readable=True, help="Local repository configuration."),
    model_dir: Path | None = typer.Option(None, exists=True, file_okay=False, help="Optional offline BGE-small ONNX assets."),
) -> None:
    """Serve explicitly configured, pinned Git snapshots over read-only stdio."""
    try:
        semantic = local_semantic(model_dir) if model_dir is not None else None
        index = LocalIndex(config, semantic)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    except (OSError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        raise typer.BadParameter("Cannot initialize the configured local repository indexes.") from exc
    create_local_server(index).run(transport="stdio")
