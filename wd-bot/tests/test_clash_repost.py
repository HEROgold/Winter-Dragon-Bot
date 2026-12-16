"""Unit tests: deleting a Clash's message abandons the Clash, and Repost brings it back (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.errors import ApiResponseError, JsonErrorCode
from wd_discord.gateway import EventName, parse_dispatch
from wd_discord.permissions import Permissions
from wd_discord.testing import RecordingClient, message_json

import winter_dragon.cogs.clash.cog as clash_cog
from winter_dragon.cogs.clash.cog import Clash
from winter_dragon.cogs.clash.pool import ClashDraw, ClashGaveUp, bench_count
from winter_dragon.cogs.clash.registration import ClashEntryPlayer, ClashRegistration
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay, ClashPost, ScheduledEventLink, store_days
from winter_dragon.cogs.clash.schedule_cog import ClashSchedule
from winter_dragon.cogs.clash.settings import Posting, change_settings
from winter_dragon.cogs.clash.testing import (
    BOARD_MESSAGE,
    CAPTAIN,
    CHANNEL,
    DAY_ONE,
    DAY_TWO,
    GUILD,
    LOCK_IN_ONE,
    NOW,
    SECOND,
    click,
    enable,
    entered,
    labels,
    link,
    menu_options,
    refusal,
    seed_history,
    texts,
    tournament,
)
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from datetime import datetime

    from conftest import ComponentInteractionFactory, InteractionFactory
    from sqlalchemy import Engine

NEW_MESSAGE = 901
"""The message a Clash is reposted as."""
NEW_CHANNEL = 21
BOARD_PATH = f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}"
EVENTS = f"/guilds/{GUILD}/scheduled-events"
UNKNOWN_MESSAGE = ApiResponseError(code=JsonErrorCode.UNKNOWN_MESSAGE, message="Unknown Message", status=404)
UNKNOWN_CHANNEL = ApiResponseError(code=JsonErrorCode.UNKNOWN_CHANNEL, message="Unknown Channel", status=404)
NO_ACCESS = ApiResponseError(code=JsonErrorCode.MISSING_ACCESS, message="Missing Access", status=403)


def _event_json(event_id: int) -> dict[str, Any]:
    return {
        "id": str(event_id),
        "guild_id": str(GUILD),
        "name": "x",
        "scheduled_start_time": "2026-12-05T17:00:00+00:00",
        "scheduled_end_time": "2026-12-05T22:00:00+00:00",
        "privacy_level": 2,
        "status": 1,
        "entity_type": 3,
        "entity_metadata": {"location": "x"},
    }


@pytest.fixture(autouse=True)
def events(clash_discord: RecordingClient) -> None:
    """Answer the guild's Discord events: two are made, then two more after a Repost."""
    clash_discord.reply_each("POST", EVENTS, *(_event_json(each) for each in (501, 502, 503, 504)))
    for event in (501, 502, 503, 504):
        clash_discord.reply("PATCH", f"{EVENTS}/{event}", _event_json(event))


@pytest.fixture
def setup(engine: Engine, clash_discord: RecordingClient, monkeypatch: pytest.MonkeyPatch) -> Clash:
    """Return the cog of /clash setup, on the test Clash's clock."""
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOW)
    return detached_cog(Clash, engine=engine, client=clash_discord)


async def _announce(engine: Engine, client: RecordingClient, now: datetime = NOW) -> None:
    """Run a schedule check whose Riot lists the test Clash."""
    fake = FakeRiotClient()
    fake.tournaments[Platform.EUW1] = [tournament(101, "day_1", DAY_ONE), tournament(102, "day_2", DAY_TWO)]
    cog = detached_cog(ClashSchedule, engine=engine, client=client)
    cog.riot = lambda: fake  # type: ignore[method-assign]
    await cog.check(now)


async def _deleted(registrations: ClashRegistrations, client: RecordingClient, message: int = BOARD_MESSAGE) -> None:
    """Tell the cog that ``message`` was deleted, as the gateway does."""
    data = {"id": str(message), "channel_id": str(CHANNEL), "guild_id": str(GUILD)}
    await registrations.on_message_delete(client.receive(parse_dispatch(EventName.MESSAGE_DELETE, data)).event)


async def _repost(
    setup: Clash,
    client: RecordingClient,
    make: ComponentInteractionFactory,
    *,
    channel: int = CHANNEL,
    permissions: Permissions = Permissions.MANAGE_GUILD,
) -> None:
    client.reply("POST", f"/channels/{channel}/messages", message_json(id=str(NEW_MESSAGE), channel_id=str(channel)))
    client.reply("PATCH", f"/channels/{channel}/messages/{NEW_MESSAGE}", message_json(id=str(NEW_MESSAGE)))
    client.reply("POST", "/webhooks/2/tok", message_json())
    interaction = make("clash-repost", guild_id=GUILD, permissions=permissions)
    await Clash.repost_button.invoke(setup, interaction, [])


def _sent(client: RecordingClient, channel: int = CHANNEL) -> list[Any]:
    return client.requests_to("POST", f"/channels/{channel}/messages")


def _told(client: RecordingClient) -> str:
    """Return the last follow-up: what a moderator reads after a Repost."""
    return client.requests_to("POST", "/webhooks/2/tok")[-1].json["content"]


def _rows(engine: Engine, model: type) -> list[Any]:
    with Session(engine) as session:
        rows = list(session.exec(alive(model)))
        session.expunge_all()
    return rows


def _weeks(engine: Engine, user: int, before: datetime) -> int:
    with Session(engine) as session:
        return bench_count(session, user, before)


async def test_deleting_the_board_abandons_the_clash_and_its_events(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _announce(engine, clash_discord)

    await _deleted(registrations, clash_discord)

    [registration] = _rows(engine, ClashRegistration)
    assert registration.abandoned
    assert len(clash_discord.requests_to("DELETE", f"{EVENTS}/501")) == 1
    assert len(clash_discord.requests_to("DELETE", f"{EVENTS}/502")) == 1
    assert _rows(engine, ScheduledEventLink) == []

    sent = len(clash_discord.sent)
    await registrations.check(LOCK_IN_ONE + timedelta(minutes=5))
    await _announce(engine, clash_discord, NOW + timedelta(hours=1))

    changed = [each for each in clash_discord.sent[sent:] if each.method != "GET"]
    assert changed == [], "no board, no edit, no thread and no events while it is abandoned"
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    assert "no registration here any more" in refusal(clash_discord)


async def test_nothing_is_decided_about_an_abandoned_clash(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _deleted(registrations, clash_discord)

    await registrations.check(DAY_ONE + timedelta(minutes=5))

    assert {row.user_id for row in _rows(engine, ClashEntryPlayer)} == {CAPTAIN, SECOND}, "no deadline took anyone out"
    assert _rows(engine, ClashDraw) == []


@pytest.mark.parametrize("failure", [UNKNOWN_MESSAGE, UNKNOWN_CHANNEL])
async def test_a_message_deleted_while_the_bot_was_offline_is_noticed_at_the_next_check(
    failure: ApiResponseError,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await registrations.check(NOW)
    clash_discord.fail("GET", BOARD_PATH, failure)

    await registrations.check(NOW + timedelta(minutes=15))

    [registration] = _rows(engine, ClashRegistration)
    assert registration.abandoned
    assert len(_sent(clash_discord)) == 1, "the board isn't posted again by itself"


async def test_a_channel_the_bot_may_not_read_does_not_abandon_the_clash(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await registrations.check(NOW)
    clash_discord.fail("GET", BOARD_PATH, NO_ACCESS)

    await registrations.check(NOW + timedelta(minutes=15))

    [registration] = _rows(engine, ClashRegistration)
    assert not registration.abandoned


async def test_deleting_the_plain_schedule_abandons_the_clash_too(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    enable(engine, posting=Posting.SCHEDULE)
    await _announce(engine, clash_discord)
    data = {"ids": ["12", str(BOARD_MESSAGE)], "channel_id": str(CHANNEL), "guild_id": str(GUILD)}

    event = clash_discord.receive(parse_dispatch(EventName.MESSAGE_DELETE_BULK, data)).event
    await registrations.on_messages_delete(event)
    await _announce(engine, clash_discord, NOW + timedelta(hours=1))

    [post] = _rows(engine, ClashPost)
    assert post.abandoned
    assert _rows(engine, ScheduledEventLink) == []
    assert len(_sent(clash_discord)) == 1


async def test_an_event_discord_would_not_delete_is_tried_again(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await registrations.check(NOW)
    await _announce(engine, clash_discord)
    clash_discord.fail("DELETE", f"{EVENTS}/501", NO_ACCESS)
    await _deleted(registrations, clash_discord)
    assert [row.event_id for row in _rows(engine, ScheduledEventLink)] == [501]

    clash_discord.reply("DELETE", f"{EVENTS}/501", status=204)
    await registrations.check(NOW + timedelta(minutes=15))

    assert _rows(engine, ScheduledEventLink) == []


async def test_other_deleted_messages_change_nothing(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await registrations.check(NOW)

    await _deleted(registrations, clash_discord, 12)

    [registration] = _rows(engine, ClashRegistration)
    assert not registration.abandoned


async def test_cleaning_up_the_message_of_a_clash_that_is_over_keeps_its_bench_counts(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
) -> None:
    seed_history(engine, CAPTAIN, False)
    assert _weeks(engine, CAPTAIN, DAY_ONE) == 1

    await _deleted(registrations, clash_discord, 800)

    assert _weeks(engine, CAPTAIN, DAY_ONE) == 1


@pytest.mark.parametrize("played", [True, False])
async def test_an_abandoned_clash_counts_neither_as_played_nor_as_benched(played: bool, engine: Engine) -> None:  # noqa: FBT001
    seed_history(engine, CAPTAIN, False, played)
    before = _weeks(engine, CAPTAIN, DAY_ONE)

    with Session(engine) as session:
        latest = max(session.exec(alive(ClashRegistration)), key=lambda row: row.message_id)
        latest.abandoned = True
        session.add(latest)
        session.commit()

    assert before == (0 if played else 2)
    assert _weeks(engine, CAPTAIN, DAY_ONE) == 1


async def test_giving_up_a_spot_in_an_abandoned_clash_is_not_benched(engine: Engine) -> None:
    seed_history(engine, CAPTAIN, True)
    with Session(engine) as session:
        [registration] = session.exec(alive(ClashRegistration))
        day_id = registration.first_day_id
        for entry in session.exec(alive(ClashEntryPlayer)):
            session.delete(entry)
        session.add(ClashGaveUp(registration_id=registration.id or 0, day_id=day_id, user_id=CAPTAIN))
        session.commit()
        assert bench_count(session, CAPTAIN, DAY_ONE) == 1
        registration.abandoned = True
        session.add(registration)
        session.commit()

    assert _weeks(engine, CAPTAIN, DAY_ONE) == 0


async def test_deleting_the_board_beside_an_older_plain_post_abandons_the_clash(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    first, _ = clash_days
    await registrations.check(NOW)
    with Session(engine) as session:
        session.add(ClashPost(guild_id=GUILD, first_day_id=first, channel_id=CHANNEL, message_id=700))
        session.commit()

    await _deleted(registrations, clash_discord, 700)
    [registration] = _rows(engine, ClashRegistration)
    assert not registration.abandoned, "the board still runs the Clash"

    with Session(engine) as session:
        [post] = session.exec(alive(ClashPost))
        post.abandoned = False
        session.add(post)
        session.commit()
    await _deleted(registrations, clash_discord)

    assert [row.abandoned for row in (*_rows(engine, ClashRegistration), *_rows(engine, ClashPost))] == [True, True]


async def test_repost_brings_an_abandoned_clash_back_with_its_answers_and_events(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _announce(engine, clash_discord)
    await _deleted(registrations, clash_discord)

    await _repost(setup, clash_discord, make_component_interaction)

    board = _sent(clash_discord)[-1]
    assert "Zeri Mains" in texts(board.json["components"])
    assert {"Join", "Leave", "Join as team"} <= set(labels(board.json["components"]))
    assert "Worlds Clash" in _told(clash_discord)
    [registration] = _rows(engine, ClashRegistration)
    assert (registration.abandoned, registration.message_id) == (False, NEW_MESSAGE)
    made = clash_discord.requests_to("POST", EVENTS)
    assert len(made) == 4
    assert all(
        f"Sign up: https://discord.com/channels/{GUILD}/{CHANNEL}/{NEW_MESSAGE}" in e.json["description"] for e in made[2:]
    )

    link(engine, SECOND)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    assert "You're confirmed for **Zeri Mains**" in refusal(clash_discord), "registration goes on where it was"


async def test_repost_replaces_a_message_that_is_still_there(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await registrations.check(NOW)
    await _announce(engine, clash_discord)
    with Session(engine) as session:
        change_settings(session, GUILD, channel_id=NEW_CHANNEL)
        session.commit()

    await _repost(setup, clash_discord, make_component_interaction, channel=NEW_CHANNEL)
    await _deleted(registrations, clash_discord)

    assert len(_sent(clash_discord, NEW_CHANNEL)) == 1
    assert len(clash_discord.requests_to("DELETE", BOARD_PATH)) == 1
    [registration] = _rows(engine, ClashRegistration)
    assert (registration.channel_id, registration.message_id, registration.abandoned) == (NEW_CHANNEL, NEW_MESSAGE, False)
    assert len(clash_discord.requests_to("POST", EVENTS)) == 2, "the events stay"
    [edited] = clash_discord.requests_to("PATCH", f"{EVENTS}/501")
    assert f"/{NEW_CHANNEL}/{NEW_MESSAGE}" in edited.json["description"]
    assert "name" not in edited.json


async def test_repost_makes_an_event_again_that_someone_deleted(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await registrations.check(NOW)
    await _announce(engine, clash_discord)
    gone = ApiResponseError(code=10070, message="Unknown Guild Scheduled Event", status=404)
    clash_discord.fail("PATCH", f"{EVENTS}/501", gone)

    await _repost(setup, clash_discord, make_component_interaction)

    assert {row.event_id for row in _rows(engine, ScheduledEventLink)} == {502, 503}


async def test_repost_turns_a_posted_schedule_into_a_registration(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    enable(engine, posting=Posting.SCHEDULE)
    await _announce(engine, clash_discord)
    enable(engine)

    await _repost(setup, clash_discord, make_component_interaction)

    assert "Join" in labels(_sent(clash_discord)[-1].json["components"])
    assert _rows(engine, ClashPost) == []
    assert len(clash_discord.requests_to("DELETE", BOARD_PATH)) == 1
    [registration] = _rows(engine, ClashRegistration)
    assert registration.takes_answers


async def test_repost_without_registration_sends_the_schedule_and_keeps_the_answers(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    enable(engine, posting=Posting.SCHEDULE)

    await _repost(setup, clash_discord, make_component_interaction)
    await registrations.check(NOW + timedelta(minutes=15))

    assert labels(_sent(clash_discord)[-1].json["components"]) == []
    [post] = _rows(engine, ClashPost)
    assert (post.message_id, post.abandoned) == (NEW_MESSAGE, False)
    assert len(_sent(clash_discord)) == 2, "no board beside it"
    [registration] = _rows(engine, ClashRegistration)
    assert registration.abandoned, "its answers are kept, but decide and count for nothing"

    enable(engine)
    await _repost(setup, clash_discord, make_component_interaction)
    assert "Zeri Mains" in texts(_sent(clash_discord)[-1].json["components"])


async def test_a_repost_that_cannot_be_sent_leaves_everything_as_it_was(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await registrations.check(NOW)
    clash_discord.fail("POST", f"/channels/{CHANNEL}/messages", NO_ACCESS)
    clash_discord.reply("POST", "/webhooks/2/tok", message_json())

    interaction = make_component_interaction("clash-repost", guild_id=GUILD, permissions=Permissions.MANAGE_GUILD)
    await Clash.repost_button.invoke(setup, interaction, [])

    assert "couldn't send" in _told(clash_discord)
    assert clash_discord.requests_to("DELETE", BOARD_PATH) == []
    [registration] = _rows(engine, ClashRegistration)
    assert (registration.message_id, registration.abandoned) == (BOARD_MESSAGE, False)


async def test_repost_needs_a_posted_clash_posts_turned_on_and_a_channel(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await _repost(setup, clash_discord, make_component_interaction)
    assert "no posted Clash" in refusal(clash_discord)
    await registrations.check(NOW)

    enable(engine, posting=Posting.OFF)
    await _repost(setup, clash_discord, make_component_interaction)
    assert "Turn on Clash posts" in refusal(clash_discord)

    with Session(engine) as session:
        change_settings(session, GUILD, posting=Posting.REGISTRATION, channel_id=None)
        session.commit()
    await _repost(setup, clash_discord, make_component_interaction)
    assert "Set a Clash channel" in refusal(clash_discord)
    assert len(_sent(clash_discord)) == 1


async def test_only_who_may_manage_the_server_reposts(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await registrations.check(NOW)

    await _repost(setup, clash_discord, make_component_interaction, permissions=Permissions.SEND_MESSAGES)

    assert "Only members who may manage the server" in refusal(clash_discord)
    assert len(_sent(clash_discord)) == 1


async def test_repost_asks_which_clash_when_several_are_posted(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        store_days(session, Platform.EUW1, [tournament(201, "day_1", DAY_ONE + timedelta(days=14))])
        session.commit()
        later = max(session.exec(alive(ClashDay)), key=lambda day: day.starts_at).id or 0
    clash_discord.reply_each(
        "POST",
        f"/channels/{CHANNEL}/messages",
        message_json(id=str(BOARD_MESSAGE), channel_id=str(CHANNEL)),
        message_json(id="899", channel_id=str(CHANNEL)),
    )
    await registrations.check(NOW)
    assert len(_rows(engine, ClashRegistration)) == 2

    await _repost(setup, clash_discord, make_component_interaction)
    assert set(menu_options(clash_discord)) == {str(first), str(later)}
    assert len(_sent(clash_discord)) == 2, "nothing is sent before they pick"

    picked = make_component_interaction(
        "clash-repost-pick",
        guild_id=GUILD,
        permissions=Permissions.MANAGE_GUILD,
        values=[str(later)],
    )
    await Clash.repost_pick.invoke(setup, picked, [])

    assert {row.first_day_id: row.message_id for row in _rows(engine, ClashRegistration)} == {
        first: BOARD_MESSAGE,
        later: NEW_MESSAGE,
    }
    assert len(clash_discord.requests_to("DELETE", f"/channels/{CHANNEL}/messages/899")) == 1


async def test_a_clash_that_is_over_cannot_be_reposted(
    engine: Engine,
    registrations: ClashRegistrations,
    setup: Clash,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await registrations.check(NOW)
    monkeypatch.setattr(clash_cog, "utc_now", lambda: DAY_TWO + timedelta(days=1))

    await _repost(setup, clash_discord, make_component_interaction)

    assert "no posted Clash" in refusal(clash_discord)


async def test_the_setup_panel_has_a_repost_button(
    setup: Clash,
    clash_discord: RecordingClient,
    make_interaction: InteractionFactory,
) -> None:
    interaction = make_interaction("setup", guild_id=GUILD, permissions=Permissions.MANAGE_GUILD)

    await Clash.setup.invoke(setup, interaction, [])

    shown = clash_discord.interaction_responses()[-1]["data"]["components"]
    assert labels(shown)[-1] == "Repost"
    assert "Repost" in texts(shown)
