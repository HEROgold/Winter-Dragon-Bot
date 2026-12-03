"""Unit tests: creating, reading, changing and deleting guild scheduled events (no network)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from wd_discord import PartialScheduledEvent, ScheduledEvent
from wd_discord.audit import REASON_HEADER
from wd_discord.resources.guild import (
    GuildScheduledEventParams,
    ScheduledEventEntityType,
    ScheduledEventParams,
    ScheduledEventStatus,
)
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, user_json


START = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
END = datetime(2026, 12, 5, 22, 0, tzinfo=UTC)
EVENT_JSON = {
    "id": "40",
    "guild_id": "1",
    "channel_id": None,
    "creator_id": "7",
    "name": "Worlds Clash Day 1",
    "description": "Sign up in #clash",
    "scheduled_start_time": "2026-12-05T17:00:00+00:00",
    "scheduled_end_time": "2026-12-05T22:00:00+00:00",
    "privacy_level": 2,
    "status": 1,
    "entity_type": 3,
    "entity_id": None,
    "entity_metadata": {"location": "League of Legends"},
    "creator": user_json(id="7"),
    "user_count": 3,
}


def _external(**overrides: object) -> GuildScheduledEventParams:
    values = {
        "name": "Worlds Clash Day 1",
        "scheduled_start_time": START,
        "scheduled_end_time": END,
        "location": "League of Legends",
    }
    return GuildScheduledEventParams(**{**values, **overrides})


def test_a_new_external_event_is_sent_with_its_location_as_entity_metadata() -> None:
    assert _external().to_json() == {
        "name": "Worlds Clash Day 1",
        "scheduled_start_time": "2026-12-05T17:00:00Z",
        "scheduled_end_time": "2026-12-05T22:00:00Z",
        "entity_metadata": {"location": "League of Legends"},
        "privacy_level": 2,
        "entity_type": 3,
    }


def test_an_external_event_needs_a_location_and_an_end_time() -> None:
    with pytest.raises(ValidationError, match="needs a location and an end time"):
        GuildScheduledEventParams(name="x", scheduled_start_time=START, scheduled_end_time=END)
    with pytest.raises(ValidationError, match="needs a location and an end time"):
        GuildScheduledEventParams(name="x", scheduled_start_time=START, location="Somewhere")


def test_a_voice_event_needs_neither() -> None:
    params = GuildScheduledEventParams(
        name="x",
        scheduled_start_time=START,
        entity_type=ScheduledEventEntityType.VOICE,
        channel_id=Snowflake(5),
    )

    assert params.to_json()["entity_type"] == 2
    assert params.to_json()["channel_id"] == "5"


def test_an_event_name_is_one_to_a_hundred_characters() -> None:
    with pytest.raises(ValidationError):
        _external(name="")
    with pytest.raises(ValidationError):
        _external(name="x" * 101)
    assert _external(name="x" * 100).name == "x" * 100


def test_changing_an_event_sends_only_what_is_set() -> None:
    assert ScheduledEventParams(status=ScheduledEventStatus.CANCELED).to_json() == {"status": 4}
    assert ScheduledEventParams(name="New", description=None).to_json() == {"name": "New", "description": None}
    assert ScheduledEventParams(location=None).to_json() == {"entity_metadata": None}


async def test_guild_creates_an_event_with_a_reason() -> None:
    client = RecordingClient()
    client.reply("POST", "/guilds/1/scheduled-events", EVENT_JSON)

    event = await client.guilds.partial(1).create_scheduled_event(_external(), reason="Clash schedule")

    assert isinstance(event, ScheduledEvent)
    assert (event.id, event.guild_id) == (Snowflake(40), Snowflake(1))
    assert (event.name, event.location) == ("Worlds Clash Day 1", "League of Legends")
    assert event.status is ScheduledEventStatus.SCHEDULED
    assert (event.starts_at, event.ends_at) == (START, END)
    assert event.creator is not None
    assert client.sent[0].headers == {REASON_HEADER: "Clash schedule"}


async def test_guild_lists_its_events_and_hands_out_a_partial() -> None:
    client = RecordingClient()
    client.reply("GET", "/guilds/1/scheduled-events", [EVENT_JSON, {**EVENT_JSON, "id": "41"}])
    guild = client.guilds.partial(1)

    events = await guild.fetch_scheduled_events(with_user_count=True)

    assert [event.id for event in events] == [Snowflake(40), Snowflake(41)]
    assert client.sent[0].params == {"with_user_count": "true"}
    partial = guild.scheduled_event(40)
    assert isinstance(partial, PartialScheduledEvent)
    assert (partial.id, partial.guild_id) == (Snowflake(40), Snowflake(1))


async def test_an_event_is_fetched_changed_and_deleted_by_its_ids() -> None:
    client = RecordingClient()
    client.reply("GET", "/guilds/1/scheduled-events/40", EVENT_JSON)
    client.reply("PATCH", "/guilds/1/scheduled-events/40", {**EVENT_JSON, "status": 4})
    client.reply("DELETE", "/guilds/1/scheduled-events/40", None)
    event = client.guilds.partial(1).scheduled_event(40)

    fetched = await event.fetch()
    cancelled = await event.edit(ScheduledEventParams(status=ScheduledEventStatus.CANCELED), reason="Called off")
    deleted = await event.delete()

    assert isinstance(fetched, ScheduledEvent)
    assert isinstance(cancelled, ScheduledEvent)
    assert cancelled.status is ScheduledEventStatus.CANCELED
    assert deleted is None
    assert client.sent[1].json == {"status": 4}
    assert client.sent[1].headers == {REASON_HEADER: "Called off"}
