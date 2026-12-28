"""Opt-in hosted smoke test, not part of the automated pytest suite."""

import argparse
import getpass
import json
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, token, *, key=None, payload=None):
    headers = {"Authorization": f"Bearer {token}"}
    if key is not None:
        headers["apikey"] = key
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    request = Request(url, data=data, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as result:
            return result.status, json.load(result)
    except HTTPError as exc:
        with exc:
            return exc.code, None
    except (URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError("The HTTP request failed or returned invalid JSON.") from exc


def read_token(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass(prompt).strip()
        except getpass.GetPassWarning as exc:
            raise RuntimeError("Use an interactive terminal with hidden input.") from exc
    if not value or any(char.isspace() for char in value):
        raise RuntimeError("Expected a nonempty token without whitespace.")
    return value


def user_id(origin, key, token, label):
    status, body = request_json(f"{origin}/auth/v1/user", token, key=key)
    if status != 200:
        raise RuntimeError(f"{label} token was not accepted by Supabase (HTTP {status}).")
    try:
        return UUID(body["id"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise RuntimeError(f"Supabase did not return a valid {label} user ID.") from exc


def db_write(npx, project_ref, sql):
    with tempfile.TemporaryDirectory(prefix="engram-isolation-") as directory:
        path = Path(directory) / "fixture.sql"
        path.write_text(sql, encoding="utf-8")
        result = subprocess.run(
            [npx, "--no-install", "supabase", "db", "query",
             f"--remote={project_ref}", "--workdir", directory, "--file", str(path), "--yes"],
            capture_output=True, timeout=60, check=False,
        )
    if result.returncode:
        raise RuntimeError(
            f"Supabase CLI write failed (exit {result.returncode}). "
            "Check that the CLI is installed and signed in with database write access."
        )


def verify(engram, supabase, key, member, outsider, workspace, source, symbol):
    scope = {"workspace_id": str(workspace), "source_id": str(source), "symbol_id": str(symbol)}
    status, body = request_json(f"{engram}/api/fetch", member, payload=scope)
    evidence = body.get("source") if isinstance(body, dict) and body.get("status") == "FOUND" else None
    if status != 200 or not isinstance(evidence, dict) or evidence.get("id") != str(symbol):
        raise RuntimeError(f"Engram did not return the fixture to the member (HTTP {status}).")
    status, _ = request_json(f"{engram}/api/fetch", outsider, payload=scope)
    if status != 403:
        raise RuntimeError(f"Engram did not deny the non-member as expected (HTTP {status}).")
    endpoint = f"{supabase}/rest/v1/symbols?select=id&id=eq.{symbol}"
    status, body = request_json(endpoint, member, key=key)
    if status != 200 or body != [{"id": str(symbol)}]:
        raise RuntimeError(f"Supabase did not return the fixture to the member (HTTP {status}).")
    status, body = request_json(endpoint, outsider, key=key)
    if status != 200 or body != []:
        raise RuntimeError(f"Supabase did not hide the fixture from the non-member (HTTP {status}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--engram-url", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9]{20}", args.project_ref):
        parser.error("--project-ref must be a Supabase project ref")
    if not re.fullmatch(r"https://[a-z0-9.-]+/?", args.engram_url):
        parser.error("--engram-url must be a trusted HTTPS origin without a path")
    engram = args.engram_url.rstrip("/")
    supabase = f"https://{args.project_ref}.supabase.co"
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx:
        raise RuntimeError("npx was not found. Run this from the repository with npm installed.")
    print(f"Sending user tokens only to {engram} and {supabase}.")
    key = read_token("Supabase publishable key: ")
    if not key.startswith("sb_publishable_"):
        raise RuntimeError("Use a publishable key, not a secret or service-role key.")
    member = read_token("Workspace member access token: ")
    member_id = user_id(supabase, key, member, "member")
    outsider = read_token("Non-member access token: ")
    if user_id(supabase, key, outsider, "non-member") == member_id:
        raise RuntimeError("The two tokens belong to the same user.")
    if input("Type seed to create and remove a temporary hosted fixture: ").strip() != "seed":
        print("Cancelled without making database changes.")
        return
    workspace, source, symbol = uuid4(), uuid4(), uuid4()
    print(f"Temporary workspace ID: {workspace}", flush=True)
    try:
        db_write(npx, args.project_ref, f"""
begin;
insert into public.workspaces (id, name) values ('{workspace}', 'Engram isolation smoke test');
insert into public.workspace_members (workspace_id, user_id) values ('{workspace}', '{member_id}');
insert into public.sources (id, workspace_id, repository, repository_url, active_revision, index_state)
values ('{source}', '{workspace}', 'engram-synthetic', 'https://example.invalid/engram', 'synthetic', 'complete');
insert into public.symbols (id, workspace_id, source_id, revision, path, name, kind, start_line, end_line, source_text)
values ('{symbol}', '{workspace}', '{source}', 'synthetic', 'fixture.py', 'synthetic_symbol', 'function', 1, 1, 'def synthetic_symbol(): pass');
commit;
""")
        verify(engram, supabase, key, member, outsider, workspace, source, symbol)
    finally:
        try:
            db_write(npx, args.project_ref, f"""
delete from public.workspaces where id = '{workspace}' and name = 'Engram isolation smoke test';
""")
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"Cleanup could not be verified; check temporary workspace {workspace}.") from exc
        print("Temporary workspace and its dependent rows removed.")
    print("PASS: member access and non-member isolation verified through Engram and Supabase.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.TimeoutExpired, KeyboardInterrupt, EOFError) as error:
        message = str(error) if isinstance(error, RuntimeError) else (
            "Supabase CLI timed out." if isinstance(error, subprocess.TimeoutExpired) else "Cancelled."
        )
        print(f"Isolation test did not complete: {message}", file=sys.stderr)
        sys.exit(1)
