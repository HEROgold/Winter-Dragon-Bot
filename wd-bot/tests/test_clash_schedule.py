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

import winter_dragon.cogs.clash.cog as clash_cog
from winter_dragon.cogs.clash.cards import clash_post, next_clash_line
from winter_dragon.cogs.clash.cog import Clash
from winter_dragon.cogs.clash.schedule import (
    ClashDay,
    ClashPost,
    ScheduledEventLink,
    ScheduleSettings,
    SkippedClash,
    clash_title,
    group_clashes,
    open_clashes,
    store_days,
)
from winter_dragon.cogs.clash.schedule_cog import ClashSchedule
from winter_dragon.cogs.clash.settings import GuildClashSettings, change_settings
from winter_dragon.cogs.riot.api import ClashPhase, ClashTournament
from winter_dragon.cogs.riot.linking import LinkedAccount
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from collections.abc import Generator

    from conftest import ComponentInteractionFactory, InteractionFactory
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
    )
    with Session(engine) as session:
        session.add(account)
        session.commit()


def _enable(engine: Engine, **changes: object) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, schedule_enabled=True, channel_id=CHANNEL, **changes)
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
        change_settings(session, GUILD, schedule_enabled=False, channel_id=CHANNEL)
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
        change_settings(session, GUILD, schedule_enabled=True)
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


# --- /clash schedule: the season's Clashes, and skipping one -------------------------------------------------------

MANAGER = Permissions.MANAGE_GUILD
ORGANISER_ROLE = 41
LATER = NOW + timedelta(days=7)


def _season(riot: FakeRiotClient) -> None:
    """Know a Clash that is over, one that is on now, and one still to come, all on EUW."""
    riot.tournaments[Platform.EUW1] = [
        _tournament(11, "bard", "day_1", NOW - timedelta(days=20)),
        _tournament(12, "bard", "day_2", NOW - timedelta(days=19)),
        _tournament(21, "worlds", "day_1", NOW - timedelta(hours=1)),
        _tournament(22, "worlds", "day_2", NOW + timedelta(days=1)),
        _tournament(31, "zeri", "day_1", LATER),
        _tournament(32, "zeri", "day_2", LATER + timedelta(days=1)),
    ]


def _clash_cog(engine: Engine, client: RecordingClient, monkeypatch: pytest.MonkeyPatch) -> Clash:
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOW)
    return detached_cog(Clash, engine=engine, client=client)


def _last_card(client: RecordingClient) -> list[dict[str, Any]]:
    """Return the components of the last message the bot sent or edited for an interaction."""
    sent = [each for each in client.sent if each.path.startswith(("/webhooks/", "/interactions/"))]
    assert sent, [(each.method, each.path) for each in client.sent][-8:]
    body = sent[-1].json
    return body["data"]["components"] if "data" in body else body["components"]


def _buttons(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [each for each in _nested(components) if each["type"] == 2]


async def _announced(engine: Engine, riot: FakeRiotClient, discord: RecordingClient, now: datetime = NOW) -> None:
    """Run a check, so the season's open Clashes are posted and have their events."""
    discord.reply_each(
        "POST",
        f"/guilds/{GUILD}/scheduled-events",
        *(_event_json(600 + index) for index in range(1, 7)),
    )
    discord.reply_each(
        "POST",
        f"/channels/{CHANNEL}/messages",
        *(message_json(id=str(900 + index), channel_id=str(CHANNEL)) for index in range(3)),
    )
    await _cog(engine, discord, riot).check(now)


async def test_the_schedule_lists_done_current_and_coming_clashes(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_interaction: InteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _announced(engine, riot, discord)

    await Clash.schedule.invoke(
        _clash_cog(engine, discord, monkeypatch),
        make_interaction("schedule", guild_id=GUILD, permissions=Permissions.SEND_MESSAGES),
        [],
    )

    text = _texts(_last_card(discord))
    lines = text.split("\n")
    assert [line for line in lines if line.startswith(("●", "◉", "○"))] == [
        "● **Bard Clash**",
        "◉ **Worlds Clash** is on now",
        "○ **Zeri Clash**",
    ]
    assert "Zeri Clash Day 2" in text
    assert _buttons(_last_card(discord)) == []


async def test_only_the_last_few_done_clashes_are_listed(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_interaction: InteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    riot.tournaments[Platform.EUW1] = [
        _tournament(index, f"cup{index}", "day_1", NOW - timedelta(days=30 * index)) for index in range(1, 6)
    ]
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    with Session(engine) as session:
        store_days(session, Platform.EUW1, riot.tournaments[Platform.EUW1])
        session.commit()

    await Clash.schedule.invoke(
        _clash_cog(engine, discord, monkeypatch),
        make_interaction("schedule", guild_id=GUILD, permissions=MANAGER),
        [],
    )

    listed = [line for line in _texts(_last_card(discord)).split("\n") if line.startswith("●")]
    assert listed == ["● **Cup3 Clash**", "● **Cup2 Clash**", "● **Cup1 Clash**"]


async def test_the_schedule_says_when_nothing_is_known(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await Clash.schedule.invoke(
        _clash_cog(engine, discord, monkeypatch),
        make_interaction("schedule", guild_id=GUILD, permissions=MANAGER),
        [],
    )

    assert "No Clash found yet" in _texts(_last_card(discord))


@pytest.mark.parametrize(
    ("permissions", "roles", "gets_buttons"),
    [(MANAGER, (), True), (Permissions.SEND_MESSAGES, (ORGANISER_ROLE,), True), (Permissions.SEND_MESSAGES, (), False)],
)
async def test_organisers_get_a_skip_button_on_each_coming_clash_and_others_do_not(
    permissions: Permissions,
    roles: tuple[int, ...],
    gets_buttons: bool,  # noqa: FBT001 - the case's expectation
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_interaction: InteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    _link(engine, 3, Platform.EUW1)
    _enable(engine, organiser_role_id=ORGANISER_ROLE)
    await _announced(engine, riot, discord)

    await Clash.schedule.invoke(
        _clash_cog(engine, discord, monkeypatch),
        make_interaction("schedule", guild_id=GUILD, permissions=permissions, roles=roles),
        [],
    )

    buttons = _buttons(_last_card(discord))
    assert [button["label"] for button in buttons] == (["Skip"] if gets_buttons else [])
    if gets_buttons:
        with Session(engine) as session:
            zeri = next(
                day for day in session.exec(alive(ClashDay)) if day.name_key == "zeri" and day.name_key_secondary == "day_1"
            )
        assert buttons[0]["custom_id"] == f"clash-skip:{zeri.id}"


async def test_skipping_a_clash_takes_back_its_post_and_events(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_interaction: InteractionFactory,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _announced(engine, riot, discord)
    with Session(engine) as session:
        zeri = next(
            day for day in session.exec(alive(ClashDay)) if day.name_key == "zeri" and day.name_key_secondary == "day_1"
        )
        zeri_post = next(post for post in session.exec(alive(ClashPost)) if post.first_day_id == zeri.id)
        zeri_events = [
            link.event_id for link in session.exec(alive(ScheduledEventLink)) if link.day_id in {zeri.id, zeri.id + 1}
        ]
        zeri_id, post_id = zeri.id, zeri_post.message_id
    discord.reply("DELETE", f"/channels/{CHANNEL}/messages/{post_id}", None, status=204)
    for event_id in zeri_events:
        discord.reply("DELETE", f"/guilds/{GUILD}/scheduled-events/{event_id}", None, status=204)
    cog = _clash_cog(engine, discord, monkeypatch)
    click = make_component_interaction(f"clash-skip:{zeri_id}", guild_id=GUILD, permissions=MANAGER)

    await Clash.skip_button.invoke(cog, click, [str(zeri_id)])

    assert len(discord.requests_to("DELETE", f"/channels/{CHANNEL}/messages/{post_id}")) == 1
    assert sorted(len(discord.requests_to("DELETE", f"/guilds/{GUILD}/scheduled-events/{event}")) for event in zeri_events) == [
        1,
        1,
    ]
    with Session(engine) as session:
        assert [skipped.first_day_id for skipped in session.exec(alive(SkippedClash))] == [zeri_id]
        assert all(post.first_day_id != zeri_id for post in session.exec(alive(ClashPost)))
        assert all(link.event_id not in zeri_events for link in session.exec(alive(ScheduledEventLink)))
    text = _texts(_last_card(discord))
    assert "~~**Zeri Clash**~~ Skipped" in text
    assert [button["label"] for button in _buttons(_last_card(discord))] == ["Restore"]


async def test_a_skipped_clash_gets_no_post_or_event_at_later_checks(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
) -> None:
    riot.tournaments[Platform.EUW1] = [
        _tournament(31, "zeri", "day_1", LATER),
        _tournament(32, "zeri", "day_2", LATER + timedelta(days=1)),
        *_worlds(),
    ]
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _cog(engine, discord, riot)
    await cog.fetch_days({Platform.EUW1})
    with Session(engine) as session:
        zeri = next(day for day in session.exec(alive(ClashDay)) if day.name_key == "zeri" and day.riot_id == 31)
        session.add(SkippedClash(guild_id=GUILD, first_day_id=zeri.id or 0))
        session.commit()

    await cog.check(NOW)

    [post] = _posts(discord)
    assert "Zeri" not in _texts(post.json["components"][0]["components"])
    assert [event.json["name"] for event in _events(discord)] == ["Worlds Clash Day 1", "Worlds Clash Day 2"]


async def test_restoring_a_skipped_clash_announces_it_again(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _announced(engine, riot, discord)
    with Session(engine) as session:
        zeri_id = next(day.id for day in session.exec(alive(ClashDay)) if day.name_key == "zeri" and day.riot_id == 31)
    cog = _clash_cog(engine, discord, monkeypatch)
    click = make_component_interaction(f"clash-skip:{zeri_id}", guild_id=GUILD, permissions=MANAGER)
    await Clash.skip_button.invoke(cog, click, [str(zeri_id)])
    posts_before, events_before = len(_posts(discord)), len(_events(discord))
    discord.reply("POST", f"/channels/{CHANNEL}/messages", message_json(id="950", channel_id=str(CHANNEL)))

    await Clash.skip_button.invoke(cog, click, [str(zeri_id)])

    assert len(_posts(discord)) == posts_before + 1
    assert len(_events(discord)) == events_before + 2
    with Session(engine) as session:
        assert list(session.exec(alive(SkippedClash))) == []
    assert [button["label"] for button in _buttons(_last_card(discord))] == ["Skip"]


async def test_turning_the_schedule_on_announces_the_clash_straight_away(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, channel_id=CHANNEL)
        session.commit()
    cog = _clash_cog(engine, discord, monkeypatch)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    click = make_component_interaction("clash-set:schedule", guild_id=GUILD, permissions=MANAGER)

    await Clash.change_button.invoke(cog, click, ["schedule"])

    assert len(_posts(discord)) == 1
    assert [event.json["name"] for event in _events(discord)] == ["Worlds Clash Day 1", "Worlds Clash Day 2"]


@pytest.mark.parametrize("toggle", ["registration", "tracking"])
async def test_turning_another_feature_on_announces_nothing(
    toggle: str,
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _link(engine, 3, Platform.EUW1)
    with Session(engine) as session:
        change_settings(session, GUILD, channel_id=CHANNEL)
        session.commit()
    cog = _clash_cog(engine, discord, monkeypatch)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    click = make_component_interaction(f"clash-set:{toggle}", guild_id=GUILD, permissions=MANAGER)

    await Clash.change_button.invoke(cog, click, [toggle])

    assert _posts(discord) == []


async def test_turning_the_schedule_off_announces_nothing(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    cog = _clash_cog(engine, discord, monkeypatch)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    click = make_component_interaction("clash-set:schedule", guild_id=GUILD, permissions=MANAGER)

    await Clash.change_button.invoke(cog, click, ["schedule"])

    assert _posts(discord) == []
    assert _events(discord) == []


async def test_a_riot_outage_while_turning_the_schedule_on_still_answers_the_panel(
    engine: Engine,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _link(engine, 3, Platform.EUW1)
    cog = _clash_cog(engine, discord, monkeypatch)
    cog.riot = lambda: FakeRiotClient(down=True)  # type: ignore[method-assign]
    click = make_component_interaction("clash-set:schedule", guild_id=GUILD, permissions=MANAGER)

    await Clash.change_button.invoke(cog, click, ["schedule"])

    assert discord.interaction_responses()[-1]["type"] == 7
    assert _posts(discord) == []


def test_riot_is_asked_for_the_schedule_once_a_week() -> None:
    assert ScheduleSettings.check_hours == 7 * 24


async def test_only_organisers_skip_a_clash(
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    _link(engine, 3, Platform.EUW1)
    _enable(engine)
    await _announced(engine, riot, discord)
    with Session(engine) as session:
        zeri_id = next(day.id for day in session.exec(alive(ClashDay)) if day.name_key == "zeri" and day.riot_id == 31)
    click = make_component_interaction(f"clash-skip:{zeri_id}", guild_id=GUILD, permissions=Permissions.SEND_MESSAGES)

    await Clash.skip_button.invoke(_clash_cog(engine, discord, monkeypatch), click, [str(zeri_id)])

    assert "Only organisers can skip a Clash" in discord.interaction_responses()[-1]["data"]["content"]
    with Session(engine) as session:
        assert list(session.exec(alive(SkippedClash))) == []
    assert discord.requests_to("DELETE", f"/channels/{CHANNEL}/messages/902") == []


@pytest.mark.parametrize(("day_name", "riot_id"), [("bard", 11), ("worlds", 21)])
async def test_a_clash_that_has_begun_cannot_be_skipped(
    day_name: str,
    riot_id: int,
    engine: Engine,
    riot: FakeRiotClient,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _season(riot)
    with Session(engine) as session:
        store_days(session, Platform.EUW1, riot.tournaments[Platform.EUW1])
        session.commit()
        chosen = next(day.id for day in session.exec(alive(ClashDay)) if day.riot_id == riot_id)
    click = make_component_interaction(f"clash-skip:{chosen}", guild_id=GUILD, permissions=MANAGER)

    await Clash.skip_button.invoke(_clash_cog(engine, discord, monkeypatch), click, [str(chosen)])

    assert "has begun" in discord.interaction_responses()[-1]["data"]["content"]
    with Session(engine) as session:
        assert list(session.exec(alive(SkippedClash))) == []


async def test_a_clash_that_is_gone_cannot_be_skipped(
    engine: Engine,
    discord: RecordingClient,
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    click = make_component_interaction("clash-skip:999", guild_id=GUILD, permissions=MANAGER)

    await Clash.skip_button.invoke(_clash_cog(engine, discord, monkeypatch), click, ["999"])

    assert "gone" in discord.interaction_responses()[-1]["data"]["content"]
