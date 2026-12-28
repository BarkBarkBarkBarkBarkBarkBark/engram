from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class Connection:
    url: str
    instance_id: str
    workspace_id: str
    source_id: str

    def __post_init__(self) -> None:
        parts = urlsplit(self.url)
        if (
            not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
            or parts.path not in ("", "/")
            or not (
                parts.scheme == "https"
                or (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1"))
            )
        ):
            raise ValueError("URL must be an HTTPS origin (HTTP is allowed only for loopback development).")
        if not self.instance_id.strip():
            raise ValueError("instance_id is required.")

    @property
    def keyring_service(self) -> str:
        return f"engram:{self.url.rstrip('/')}:{self.instance_id}"


class EngramClient:
    def __init__(self, connection: Connection, token: str) -> None:
        if not token:
            raise ValueError("An access token is required.")
        self.connection = connection
        self._token = token

    async def request(self, action: str, **params: str | int) -> dict:
        if action not in {"sources", "status", "search", "find_symbol", "fetch"}:
            raise ValueError("Unsupported API action.")
        query = {"workspace_id": self.connection.workspace_id, **params}
        if action != "sources":
            query["source_id"] = self.connection.source_id
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                response = await client.post(
                    f"{self.connection.url.rstrip('/')}/api/{action}",
                    json=query,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.HTTPError as exc:
            raise RuntimeError("Engram instance unavailable; no other instance was queried.") from exc
        try:
            result = response.json()
        except ValueError as exc:
            raise RuntimeError(f"Engram returned a non-JSON response (HTTP {response.status_code}).") from exc
        if not isinstance(result, dict):
            raise RuntimeError("Engram returned an invalid response.")
        if result.get("instance_id") != self.connection.instance_id:
            raise RuntimeError("Engram instance identity does not match the selected profile.")
        if response.is_redirect:
            raise RuntimeError("Engram redirects are not followed.")
        return result
