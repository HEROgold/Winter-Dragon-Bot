"""Unit tests: who may open which card, on the real name lookup over a recording Discord client (no HTTP, no network)."""

from typing import TYPE_CHECKING

import pytest
from sqlmodel import SQLModel
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, channel_json, member_json, role_json, user_json
from wd_discord.testing.payloads import GUILD_JSON

from winter_dragon.cogs import import_cogs
from winter_dragon.web.card_access import NO_SUCH_CARD, Card, CardAccess, Refusal
from winter_dragon.web.discord_lookup import DiscordLookup


if TYPE_CHECKING:
    from sqlalchemy import Engine


VIEWER = Snowflake(42)
STRANGER = Snowflake(77)
SHARED = Snowflake(7)
UNKNOWN_USER = {"code": 10013, "message": "Unknown User"}
UNKNOWN_MEMBER = {"code": 10007, "message": "Unknown Member"}
SEES_CHANNELS = [role_json(id="7", name="@everyone", permissions="1024"), role_json()]


@pytest.fixture
def discord() -> RecordingClient:
    client = RecordingClient()
    client.reply("GET", "/guilds/7", {**GUILD_JSON, "id": "7", "name": "Frost Guild", "owner_id": "11", "roles": SEES_CHANNELS})
    client.reply("GET", "/users/77", user_json(id="77", username="stranger", global_name="Stranger"))
    client.reply("GET", "/guilds/7/members/42", member_json(user=user_json(id="42")))
    client.reply("GET", "/guilds/7/members/77", member_json(user=user_json(id="77")))
    client.reply("GET", "/channels/5", channel_json(id="5", name="general", topic="Talk here"))
    return client


@pytest.fixture
def access(engine: Engine, discord: RecordingClient) -> CardAccess:
    import_cogs()
    SQLModel.metadata.create_all(engine)
    lookup = DiscordLookup("token")
    lookup._client = discord  # noqa: SLF001 - skip opening a real connection
    return CardAccess(lookup, frozenset({SHARED}), VIEWER, engine)


async def test_a_guild_the_viewer_shares_with_the_bot_has_a_card(access: CardAccess) -> None:
    card = await access.guild(SHARED)

    assert isinstance(card, Card)
    assert card.title == "Frost Guild"


async def test_a_guild_the_bot_is_not_in_is_missing(access: CardAccess) -> None:
    assert await access.guild(Snowflake(9)) is Refusal.MISSING


async def test_someone_in_a_shared_guild_has_a_card(access: CardAccess) -> None:
    card = await access.user(STRANGER)

    assert isinstance(card, Card)
    assert card.title == "Stranger"


async def test_someone_in_none_of_your_guilds_is_refused_like_an_unknown_id(
    access: CardAccess, discord: RecordingClient
) -> None:
    discord.reply("GET", "/guilds/7/members/77", UNKNOWN_MEMBER, status=404)
    discord.reply("GET", "/users/99", UNKNOWN_USER, status=404)
    discord.reply("GET", "/guilds/7/members/99", UNKNOWN_MEMBER, status=404)

    assert await access.user(STRANGER) is await access.user(Snowflake(99)) is Refusal.MISSING
    assert Refusal.MISSING.message == NO_SUCH_CARD


async def test_a_channel_card_opens_when_the_viewer_could_see_it(access: CardAccess) -> None:
    card = await access.channel(Snowflake(5))

    assert isinstance(card, Card)
    assert card.title == "general"


async def test_a_channel_hidden_from_the_viewer_is_missing(access: CardAccess, discord: RecordingClient) -> None:
    hidden = {"id": "7", "type": 0, "allow": "0", "deny": "1024"}
    discord.reply("GET", "/channels/5", channel_json(id="5", name="staff", permission_overwrites=[hidden]))

    assert await access.channel(Snowflake(5)) is Refusal.MISSING


async def test_a_card_is_unanswered_when_discord_does_not_answer(access: CardAccess, discord: RecordingClient) -> None:
    discord.reply("GET", "/users/77", {"code": 0, "message": "Service unavailable"}, status=503)

    assert await access.user(STRANGER) is Refusal.UNANSWERED
