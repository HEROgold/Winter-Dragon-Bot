"""Unit tests: GET /users/@me/connections through the user store (no network)."""

from wd_discord import is_network_error
from wd_discord.entities.user import UserConnection
from wd_discord.testing import RecordingClient


CONNECTIONS = "/users/@me/connections"


def connection_json(service: str, name: str, *, verified: bool = True) -> dict[str, object]:
    return {
        "id": f"{service}-id",
        "name": name,
        "type": service,
        "verified": verified,
        "friend_sync": False,
        "show_activity": True,
        "two_way_link": False,
        "visibility": 1,
    }


async def test_connections_returns_bound_entities() -> None:
    client = RecordingClient()
    client.reply("GET", CONNECTIONS, [connection_json("riotgames", "Name#EUW"), connection_json("steam", "x", verified=False)])  # type: ignore[arg-type] - a JSON array, not an object

    connections = await client.users.connections()

    assert not is_network_error(connections)
    found = list(connections)
    assert all(isinstance(connection, UserConnection) for connection in found)
    assert [(c.type, c.id, c.name, c.verified, c.revoked) for c in found] == [
        ("riotgames", "riotgames-id", "Name#EUW", True, False),
        ("steam", "steam-id", "x", False, False),
    ]


async def test_connections_returns_the_failure() -> None:
    client = RecordingClient()
    client.reply("GET", CONNECTIONS, {"message": "401: Unauthorized", "code": 0}, status=401)

    assert is_network_error(await client.users.connections())
