from engram.client import EngramClient
from engram.mcp_server import create_server


class FixtureClient(EngramClient):
    async def request(self, action, **params):
        return {"instance_id": "fixture", "status": "INCOMPLETE", "action": action, "params": params}


if __name__ == "__main__":
    create_server(FixtureClient.__new__(FixtureClient)).run(transport="stdio")
