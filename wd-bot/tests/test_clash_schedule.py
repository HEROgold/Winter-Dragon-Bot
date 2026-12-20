"""Unit tests: the Clash schedule reads Riot's Clash days and announces them in guilds that turned it on (no network)."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlmodel import Session, select
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.errors import ApiResponseError, JsonErrorCode
from wd_discord.permissions import Permissions
from wd_discord.testing import RecordingClient, member_json, message_json
from wd_types.clock import utc_now

from winter_dragon.cogs.clash.cog import Clash
from winter_dragon.cogs.clash.cards import clash_post, next_clash_line
from winter_dragon.cogs.clash.registration import ClashRegistration
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import (
    ClashDay,
    ClashPost,
    ScheduledEventLink,
    ScheduleSettings,
    clash_title,
    group_clashes,
    open_clashes,
    store_days,
)
from winter_dragon.cogs.clash.schedule_cog import ClashSchedule
from winter_dragon.cogs.clash.settings import GuildClashSettings, Posting, change_settings
from winter_dragon.cogs.riot.client import RiotUnavailable
from winter_dragon.cogs.riot.api import ClashPhase, ClashTournament
from winter_dragon.cogs.riot.linking import LinkedAccount, ProvenBy
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from collections.abc import Generator

    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

GUILD = 77
CHANNEL = 20
PING_ROLE = 31
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DAY_ONE = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
DAY_TWO = datetime(2026, 12, 6, 17, 0, tzinfo=UTC)


def _tournament(riot_id: int, key: str, day: str, start: datetime, *, cancelled: bool = False) -> ClashTournament:
    phase = ClashPhase(id=riot_id, registration_time=start - timedelta(hours=1), start_time=start, cancelled=cancelled)
    return ClashTournament(id=riot_id, theme_id=3, name_key=key, name_key_secondary=day, schedule=[phase])


def _worlds(*, cancelled_day_two: bool = False) -> list[ClashTournament]:
    return [
        _tournament(101, "worlds", "day_1", DAY_ONE),
        _tournament(102, "worlds", "day_2", DAY_TWO, cancelled=cancelled_day_two),
    ]


def _link(engine: Engine, user_id: int, platform: Platform) -> None:
    account = LinkedAccount(
        user_id=user_id,
        puuid=f"{user_id}{platform}".ljust(78, "x"),
        game_name="Player",
        tag_line="EUW",
        platform=platform,
        proven_by=ProvenBy.ICON_CHALLENGE,
    )
    with Session(engine) as session:
        session.add(account)
        session.commit()


def _enable(engine: Engine, **changes: object) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, **{"posting": Posting.SCHEDULE, "channel_id": CHANNEL} | changes)
        session.commit()


def _cog(engine: Engine, client: RecordingClient, riot: FakeRiotClient) -> ClashSchedule:
    cog = detached_cog(ClashSchedule, engine=engine, client=client)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    return cog


def _event_json(event_id: int, **fields: Any) -> dict[str, Any]:  # noqa: ANN401 - any JSON value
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
        **fields,
    }


@pytest.fixture
def riot() -> FakeRiotClient:
    fake = FakeRiotClient()
    fake.tournaments[Platform.EUW1] = _worlds()
    return fake


@pytest.fixture
def discord(discord_client: RecordingClient) -> RecordingClient:
    """Return the client interactions are bound to, answering what a guild's schedule asks Discord."""
    client = discord_client
    client.reply("GET", f"/guilds/{GUILD}/members/3", member_json())
    client.reply("POST", f"/channels/{CHANNEL}/messages", message_json(id="900", channel_id=str(CHANNEL)))
    client.reply_each("POST", f"/guilds/{GUILD}/scheduled-events", _event_json(501), _event_json(502))
    return client


def _nested(components: list[dict[str, Any]]) -> Generator[dict[str, Any]]:
    for component in components:
        yield component
        yield from _nested(component.get("components", []))
        if "accessory" in component:
            yield from _nested([component["accessory"]])


def _texts(components: list[dict[str, Any]]) -> str:
    return "\n".join(each["content"] for each in _nested(components) if each["type"] == 10)


def _posts(client: RecordingClient) -> list[Any]:
    return client.requests_to("POST", f"/channels/{CHANNEL}/messages")


def _events(client: RecordingClient) -> list[Any]:
    return client.requests_to("POST", f"/guilds/{GUILD}/scheduled-events")


def test_a_clash_day_is_named_from_riots_keys() -> None:
    assert clash_title("worlds") == "Worlds Clash"
    assert clash_title("bard_cup") == "Bard Cup"
    assert clash_title("") == "Clash"


def test_days_of_one_name_close_together_are_one_clash(engine: Engine) -> None:
    with Session(engine) as session:
        store_days(session, Platform.EUW1, [*_worlds(), _tournament(103, "worlds", "day_1", DAY_ONE + timedelta(days=14))])
        store_days(session, Platform.NA1, [_tournament(104, "worlds", "day_1", DAY_ONE)])
        session.commit()
        clashes = open_clashes(session, [Platform.EUW1, Platform.NA1], NOW)

    assert [(clash.platform, [clash.number_of(day) for day in clash.days]) for clash in clashes] == [
        (Platform.EUW1, [1, 2]),
        (Platform.NA1, [1]),
        (Platform.EUW1, [1]),
    ]
    assert group_clashes([]) == []


def test_a_clash_day_is_unique_on_riot_id_and_platform(engine: Engine) -> None:
    with Session(engine) as session:
        store_days(session, Platform.EUW1, _worlds())
        store_days(session, Platform.NA1, _worlds())
        store_days(session, Platform.EUW1, _worlds(cancelled_day_two=True))
        session.commit()
        days = list(session.exec(alive(ClashDay)))

    assert len(days) == 4
    changed = next(day for day in days if (day.riot_id, day.platform) == (102, Platform.EUW1))
    assert changed.cancelled is True
    assert next(day for day in days if (day.riot_id, day.platform) == (102, Platform.NA1)).cancelled is False


def test_a_tournament_without_a_schedule_has_no_day(engine: Engine) -> None:
    with Session(engine) as session:
        stored = store_days(session, Platform.EUW1, [ClashTournament(id=9, name_key="worlds")])

    assert stored == []


async def test_a_check_posts_the_clash_and_makes_an_event_for_each_day(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, ping_role_id=PING_ROLE)

    await _cog(engine, discord, riot).check(NOW)

    [post] = _posts(discord)
    text = _texts(post.json["components"][0]["components"])
    assert f"<@&{PING_ROLE}>" in text
    assert "## Worlds Clash" in text
    assert "**Worlds Clash Day 1**" in text
    assert "**Worlds Clash Day 2**" in text
    assert f"<t:{int(DAY_ONE.timestamp())}:F>" in text
    first, second = _events(discord)
    assert first.json["name"] == "Worlds Clash Day 1"
    assert second.json["name"] == "Worlds Clash Day 2"
    assert first.json["scheduled_start_time"] == "2026-12-05T17:00:00Z"
    assert first.json["scheduled_end_time"] == "2026-12-05T22:00:00Z"
    assert first.json["entity_metadata"] == {"location": ScheduleSettings.location}
    assert f"/channels/{GUILD}/{CHANNEL}/900" in first.json["description"]
    with Session(engine) as session:
        assert [link.event_id for link in session.exec(select(ScheduledEventLink).order_by(ScheduledEventLink.day_id))] == [
            501,
            502,
        ]
        assert [post.message_id for post in session.exec(select(ClashPost))] == [900]


async def test_another_check_makes_nothing_new(engine: Engine, riot: FakeRiotClient, discord: RecordingClient) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _cog(engine, discord, riot)

    await cog.check(NOW)
    await cog.check(NOW + timedelta(hours=24))

    assert len(_posts(discord)) == 1
    assert len(_events(discord)) == 2
    assert discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900") == []


async def test_nothing_is_posted_or_made_with_the_schedule_off(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, posting=Posting.OFF, channel_id=CHANNEL)
        session.commit()

    await _cog(engine, discord, riot).check(NOW)

    assert _posts(discord) == []
    assert _events(discord) == []
    assert discord.requests_to("GET", f"/guilds/{GUILD}/members/3") == []
    with Session(engine) as session:
        assert list(session.exec(alive(ClashDay))) == []


async def test_a_guild_with_members_in_two_regions_gets_each_regions_days(engine: Engine, discord: RecordingClient) -> None:
    riot = FakeRiotClient()
    riot.tournaments[Platform.EUW1] = _worlds()
    riot.tournaments[Platform.NA1] = [_tournament(201, "worlds", "day_1", DAY_ONE)]
    discord.reply("GET", f"/guilds/{GUILD}/members/4", member_json())
    discord.reply_each("POST", f"/guilds/{GUILD}/scheduled-events", _event_json(501), _event_json(502), _event_json(503))
    _link(engine, 3, Platform.EUW1)
    _link(engine, 4, Platform.NA1)
    _enable(engine)

    await _cog(engine, discord, riot).check(NOW)

    titles = sorted(_texts(post.json["components"][0]["components"]).split("\n")[0] for post in _posts(discord))
    assert titles == ["## Worlds Clash (EUW)", "## Worlds Clash (NA)"]
    assert len(_events(discord)) == 3


async def test_a_member_who_left_the_guild_does_not_bring_their_region(engine: Engine, discord: RecordingClient) -> None:
    riot = FakeRiotClient()
    riot.tournaments[Platform.EUW1] = _worlds()
    riot.tournaments[Platform.NA1] = [_tournament(201, "worlds", "day_1", DAY_ONE)]
    gone = ApiResponseError(code=JsonErrorCode.UNKNOWN_MEMBER, message="Unknown Member", status=404)
    discord.fail("GET", f"/guilds/{GUILD}/members/4", gone)
    _link(engine, 3, Platform.EUW1)
    _link(engine, 4, Platform.NA1)
    _enable(engine)

    await _cog(engine, discord, riot).check(NOW)

    assert [text.split("\n")[0] for text in (_texts(post.json["components"][0]["components"]) for post in _posts(discord))] == [
        "## Worlds Clash",
    ]


async def test_a_cancelled_day_updates_its_post_and_its_event_once(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _cog(engine, discord, riot)
    await cog.check(NOW)
    riot.tournaments[Platform.EUW1] = _worlds(cancelled_day_two=True)
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900", channel_id=str(CHANNEL)))
    discord.reply("PATCH", f"/guilds/{GUILD}/scheduled-events/502", _event_json(502, status=4))

    await cog.check(NOW + timedelta(hours=24))
    await cog.check(NOW + timedelta(hours=48))

    [edit] = discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900")
    assert "Cancelled" in _texts(edit.json["components"][0]["components"])
    [cancel] = discord.requests_to("PATCH", f"/guilds/{GUILD}/scheduled-events/502")
    assert cancel.json == {"name": "Cancelled: Worlds Clash Day 2", "status": 4}
    assert discord.requests_to("PATCH", f"/guilds/{GUILD}/scheduled-events/501") == []
    assert len(_posts(discord)) == 1


async def test_a_region_asked_within_check_hours_is_not_asked_again(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _cog(engine, discord, riot)
    await cog.check(NOW)
    riot.tournaments[Platform.EUW1] = _worlds(cancelled_day_two=True)
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900", channel_id=str(CHANNEL)))
    discord.reply("PATCH", f"/guilds/{GUILD}/scheduled-events/502", _event_json(502, status=4))

    await cog.check(NOW + timedelta(hours=ScheduleSettings.check_hours - 1))
    assert discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900") == []

    await cog.check(NOW + timedelta(hours=ScheduleSettings.check_hours))
    assert len(discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900")) == 1


async def test_a_region_linked_after_a_check_is_announced_at_the_next_tick(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _enable(engine)
    cog = _cog(engine, discord, riot)
    await cog.check(NOW)
    assert _posts(discord) == []

    _link(engine, 3, Platform.EUW1)
    await cog.check(NOW + timedelta(minutes=ScheduleSettings.tick_minutes))

    assert len(_posts(discord)) == 1
    assert ClashSchedule.check_schedule.interval() == ScheduleSettings.tick_minutes * 60


async def test_names_follow_the_guilds_pattern_and_times_its_timestamp_setting(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, naming_pattern="{clash}, round {n}", timestamps=False)

    await _cog(engine, discord, riot).check(NOW)

    text = _texts(_posts(discord)[0].json["components"][0]["components"])
    assert "**Worlds Clash, round 1**" in text
    assert "Sat 05 Dec 17:00 UTC" in text
    assert "<t:" not in text
    assert _events(discord)[0].json["name"] == "Worlds Clash, round 1"


async def test_the_banner_is_shown_on_the_post(engine: Engine, riot: FakeRiotClient, discord: RecordingClient) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, banner_url="https://example.com/clash.png")

    await _cog(engine, discord, riot).check(NOW)

    gallery = next(each for each in _nested(_posts(discord)[0].json["components"]) if each["type"] == 12)
    assert gallery["items"][0]["media"]["url"] == "https://example.com/clash.png"


async def test_without_a_channel_the_events_are_made_but_nothing_is_posted(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, posting=Posting.SCHEDULE)
        session.commit()

    await _cog(engine, discord, riot).check(NOW)

    assert _posts(discord) == []
    assert len(_events(discord)) == 2
    assert "description" in _events(discord)[0].json
    assert "Sign up" not in _events(discord)[0].json["description"]


async def test_a_day_that_already_started_gets_no_event(engine: Engine, riot: FakeRiotClient, discord: RecordingClient) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)

    await _cog(engine, discord, riot).check(DAY_ONE + timedelta(hours=1))

    assert len(_events(discord)) == 1
    assert _events(discord)[0].json["name"] == "Worlds Clash Day 2"


async def test_a_clash_that_is_over_is_not_posted(engine: Engine, riot: FakeRiotClient, discord: RecordingClient) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)

    await _cog(engine, discord, riot).check(DAY_TWO + timedelta(days=1))

    assert _posts(discord) == []
    assert _events(discord) == []


async def test_a_riot_outage_keeps_what_was_stored_and_posts_it(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _cog(engine, discord, riot)
    await cog.check(NOW)
    riot.down = True
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900"))

    await cog.check(NOW + timedelta(hours=24))

    with Session(engine) as session:
        assert len(list(session.exec(alive(ClashDay)))) == 2
    assert len(_posts(discord)) == 1


async def test_a_failed_post_is_tried_again_at_the_next_check(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    forbidden = ApiResponseError(code=JsonErrorCode.MISSING_PERMISSIONS, message="Missing Permissions", status=403)
    discord.fail("POST", f"/channels/{CHANNEL}/messages", forbidden)
    cog = _cog(engine, discord, riot)

    await cog.check(NOW)
    with Session(engine) as session:
        assert list(session.exec(select(ClashPost))) == []

    discord.reply("POST", f"/channels/{CHANNEL}/messages", message_json(id="901", channel_id=str(CHANNEL)))
    await cog.check(NOW + timedelta(hours=24))

    with Session(engine) as session:
        assert [post.message_id for post in session.exec(select(ClashPost))] == [901]


def test_the_panel_line_names_the_next_clash_found(engine: Engine) -> None:
    settings = GuildClashSettings(id=GUILD)
    with Session(engine) as session:
        assert next_clash_line(None, settings).startswith("No Clash found yet")
        store_days(session, Platform.EUW1, _worlds())
        session.commit()
        day = session.exec(alive(ClashDay).order_by(ClashDay.starts_at)).first()

    line = next_clash_line(day, settings)
    assert "**Worlds Clash Day 1**" in line
    assert "EUW" in line
    assert f"<t:{int(DAY_ONE.timestamp())}:F>" in line


def test_a_clash_post_without_a_ping_role_or_banner_has_only_text(engine: Engine) -> None:
    with Session(engine) as session:
        store_days(session, Platform.EUW1, _worlds())
        session.commit()
        [clash] = open_clashes(session, [Platform.EUW1], NOW)

    shown = clash_post(clash, GuildClashSettings(id=GUILD), show_region=False).model_dump(mode="json", exclude_none=True)

    assert {each["type"] for each in _nested([shown])} == {17, 10}


async def _both_checks(engine: Engine, discord: RecordingClient, riot: FakeRiotClient, now: datetime) -> None:
    """Run a schedule check, a registration check and a schedule check again, as the bot's ticks do."""
    schedule = _cog(engine, discord, riot)
    await schedule.check(now)
    await detached_cog(ClashRegistrations, engine=engine, client=discord).check(now)
    await schedule.check(now)


async def test_with_registration_the_board_is_the_only_message_and_the_events_link_to_it(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, posting=Posting.REGISTRATION, ping_role_id=PING_ROLE, banner_url="https://example.com/clash.png")

    await _both_checks(engine, discord, riot, NOW)

    [board] = _posts(discord)
    text = _texts(board.json["components"])
    assert f"<@&{PING_ROLE}>" in text
    assert f"Lock-in opens <t:{int((DAY_ONE - timedelta(hours=1)).timestamp())}:t>" in text
    assert any(each["type"] == 12 for each in _nested(board.json["components"])), "the banner is on the board"
    assert [event.json["name"] for event in _events(discord)] == ["Worlds Clash Day 1", "Worlds Clash Day 2"]
    assert all(
        f"Sign up: https://discord.com/channels/{GUILD}/{CHANNEL}/900" in e.json["description"] for e in _events(discord)
    )
    with Session(engine) as session:
        assert list(session.exec(alive(ClashPost))) == []


@pytest.mark.parametrize("later", [Posting.OFF, Posting.SCHEDULE])
async def test_a_changed_setting_leaves_the_board_of_a_posted_clash_working(
    later: Posting,
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, posting=Posting.REGISTRATION)
    await _both_checks(engine, discord, riot, NOW)

    _enable(engine, posting=later, naming_pattern="{clash} round {n}")
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900", channel_id=str(CHANNEL)))
    await _both_checks(engine, discord, riot, NOW + timedelta(hours=1))

    assert len(_posts(discord)) == 1
    edit = discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900")[-1]
    assert [each for each in _nested(edit.json["components"]) if each["type"] == 2], "its buttons stay"
    assert len(_events(discord)) == 2


async def test_turning_registration_on_leaves_the_posted_schedule_of_this_clash(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _both_checks(engine, discord, riot, NOW)

    _enable(engine, posting=Posting.REGISTRATION)
    await _both_checks(engine, discord, riot, NOW + timedelta(hours=1))

    assert len(_posts(discord)) == 1
    with Session(engine) as session:
        assert list(session.exec(alive(ClashRegistration))) == []


async def test_turning_posts_off_still_marks_a_cancelled_day_of_a_posted_clash(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _both_checks(engine, discord, riot, NOW)
    _enable(engine, posting=Posting.OFF)
    riot.tournaments[Platform.EUW1] = _worlds(cancelled_day_two=True)
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900", channel_id=str(CHANNEL)))
    discord.reply("PATCH", f"/guilds/{GUILD}/scheduled-events/502", _event_json(502, status=4))

    await _cog(engine, discord, riot).check(NOW + timedelta(hours=24))

    [edit] = discord.requests_to("PATCH", f"/channels/{CHANNEL}/messages/900")
    assert "Cancelled" in _texts(edit.json["components"])
    assert len(discord.requests_to("PATCH", f"/guilds/{GUILD}/scheduled-events/502")) == 1


async def test_the_schedule_with_tracking_on_is_one_message_without_buttons(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine, tracking_enabled=True)

    await _both_checks(engine, discord, riot, NOW)

    [board] = _posts(discord)
    assert [each for each in _nested(board.json["components"]) if each["type"] == 2] == []
    assert len(_events(discord)) == 2
    assert "Sign up" not in _events(discord)[0].json["description"]


async def test_with_posts_off_only_the_posted_clash_gets_events_for_new_days(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    _link(engine, 3, Platform.EUW1)
    riot.tournaments[Platform.EUW1] = _worlds()[:1]
    _enable(engine)
    await _both_checks(engine, discord, riot, NOW)
    _enable(engine, posting=Posting.OFF)
    later = _tournament(103, "bard_cup", "day_1", DAY_ONE + timedelta(days=14))
    riot.tournaments[Platform.EUW1] = [*_worlds(), later]
    discord.reply("PATCH", f"/channels/{CHANNEL}/messages/900", message_json(id="900", channel_id=str(CHANNEL)))

    await _both_checks(engine, discord, riot, NOW + timedelta(hours=24))

    assert [event.json["name"] for event in _events(discord)] == ["Worlds Clash Day 1", "Worlds Clash Day 2"]
    assert len(_posts(discord)) == 1


def _clash_cog(engine: Engine, client: RecordingClient, riot: FakeRiotClient) -> Clash:
    cog = detached_cog(Clash, engine=engine, client=client)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    return cog


def _pick_posting(make: "ComponentInteractionFactory", value: str) -> Any:  # noqa: ANN401 - the interaction under test
    return make("clash-pick:posting", guild_id=GUILD, permissions=Permissions.MANAGE_GUILD, values=[value])


@pytest.fixture
def coming() -> FakeRiotClient:
    """Return a Riot that lists a Clash starting in five days, whatever today is."""
    fake = FakeRiotClient()
    fake.tournaments[Platform.EUW1] = [_tournament(201, "worlds", "day_1", utc_now() + timedelta(days=5))]
    return fake


async def test_turning_posting_on_announces_at_once(
    engine: Engine,
    coming: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: "ComponentInteractionFactory",
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, channel_id=CHANNEL)
        session.commit()

    await Clash.pick_menu.invoke(
        _clash_cog(engine, discord, coming),
        _pick_posting(make_component_interaction, "schedule"),
        ["posting"],
    )

    assert len(_posts(discord)) == 1
    assert len(_events(discord)) == 1


async def test_changing_what_is_posted_while_on_waits_for_the_next_check(
    engine: Engine,
    coming: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: "ComponentInteractionFactory",
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _clash_cog(engine, discord, coming)

    await Clash.pick_menu.invoke(cog, _pick_posting(make_component_interaction, "registration"), ["posting"])

    assert _posts(discord) == []


async def test_a_riot_outage_still_answers_the_panel(
    engine: Engine,
    coming: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: "ComponentInteractionFactory",
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, channel_id=CHANNEL)
        store_days(session, Platform.EUW1, coming.tournaments[Platform.EUW1])
        session.commit()
    coming.down = True

    await Clash.pick_menu.invoke(
        _clash_cog(engine, discord, coming),
        _pick_posting(make_component_interaction, "schedule"),
        ["posting"],
    )

    assert discord.interaction_responses()
    assert len(_posts(discord)) == 1
