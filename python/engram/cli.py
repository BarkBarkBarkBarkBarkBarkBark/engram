import getpass

import keyring
import typer

from engram.client import Connection, EngramClient
from engram.mcp_server import create_server

app = typer.Typer(no_args_is_help=True)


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
