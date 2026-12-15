"""Unit tests: a guild's Clash registration board, where captains enter teams and members confirm each day (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.testing import RecordingClient, member_json

from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, ClashRegistration, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay, store_days
from winter_dragon.cogs.clash.settings import Posting, change_settings
from winter_dragon.cogs.clash.testing import (
    BOARD_MESSAGE,
    CAPTAIN,
    CHANNEL,
    DAY_ONE,
    GUILD,
    LOCK_IN_ONE,
    NOW,
    SECOND,
    THIRD,
    asker,
    board_text,
    click,
    enable,
    entered,
    labels,
    link,
    make_team,
    menu_options,
    posted,
    refusal,
    store_world_days,
    texts,
    tournament,
)
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.team.models import Team
from winter_dragon.cogs.team.service import join


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine


def _answer_of(engine: Engine, user_id: int) -> tuple[Confirmation, int | None] | None:
    """Return the answer and account of ``user_id``, or ``None`` when no team lists them."""
    with Session(engine) as session:
        found = next((each for each in session.exec(alive(ClashEntryPlayer)) if each.user_id == user_id), None)
        return None if found is None else (found.confirmation, found.account_id)


async def test_a_check_posts_one_board_per_clash_with_a_section_for_each_day(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await posted(registrations)
    await posted(registrations, NOW + timedelta(hours=1))

    [post] = clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")
    components = post.json["components"][0]["components"]
    text = texts(components)
    assert "## Worlds Clash" in text
    assert "### Worlds Clash Day 1" in text
    assert "### Worlds Clash Day 2" in text
    assert "(EUW)" not in text
    assert labels(components) == ["Join", "Leave", "Join as team"] * 2
    with Session(engine) as session:
        [registration] = session.exec(alive(ClashRegistration))
        assert (registration.guild_id, registration.message_id) == (GUILD, BOARD_MESSAGE)


@pytest.mark.parametrize("posting", [Posting.OFF, Posting.SCHEDULE])
async def test_no_board_is_posted_without_registration(
    posting: Posting,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
) -> None:
    store_world_days(engine)
    link(engine, CAPTAIN)
    with Session(engine) as session:
        change_settings(session, GUILD, posting=posting, channel_id=CHANNEL)
        session.commit()

    await posted(registrations)

    assert clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages") == []


async def test_a_captain_who_enters_a_team_is_confirmed_and_the_other_members_are_asked(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = make_team(engine, CAPTAIN, SECOND)
    await posted(registrations)

    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, first, [str(team)])

    with Session(engine) as session:
        [entry] = session.exec(alive(ClashEntry))
        assert (entry.day_id, entry.team_id) == (first, team)
        players = {player.user_id: player.confirmation for player in session.exec(alive(ClashEntryPlayer))}
    assert players == {CAPTAIN: Confirmation.CONFIRMED, SECOND: Confirmation.PENDING}
    text = board_text(clash_discord)
    assert (
        f"**Teams**\n**Zeri Mains** (1 of 5 confirmed)\n<@{CAPTAIN}> plays Player#EUW\n<@{SECOND}> Waiting for an answer"
        in text
    )
    assert f"<@{SECOND}>" in refusal(clash_discord), "the captain is told who still has to answer"


async def test_a_team_can_enter_both_days_and_a_guild_can_enter_several_teams_into_one(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, second = clash_days
    one, other = make_team(engine, CAPTAIN), make_team(engine, SECOND)
    link(engine, SECOND)
    await posted(registrations)

    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, first, [str(one)])
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, second, [str(one)])
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, SECOND, first, [str(other)])

    with Session(engine) as session:
        assert sorted((entry.day_id, entry.team_id) for entry in session.exec(alive(ClashEntry))) == sorted(
            [(first, one), (second, one), (first, other)],
        )


async def test_only_a_teams_captain_can_enter_it_and_only_once_a_day(
    clash_discord: RecordingClient,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = make_team(engine, CAPTAIN, SECOND)
    await posted(registrations)

    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, SECOND, first, [str(team)])
    assert "captain" in refusal(clash_discord)
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, first, [str(team)])
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, first, [str(team)])
    assert "already" in refusal(clash_discord)


async def test_join_as_team_asks_which_team_only_a_captain_of_several(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    one = make_team(engine, CAPTAIN, SECOND)
    await posted(registrations)

    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, first)

    assert menu_options(clash_discord) == {}
    with Session(engine) as session:
        assert [entry.team_id for entry in session.exec(alive(ClashEntry))] == [one]

    other = make_team(engine, CAPTAIN, THIRD)
    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, first)

    assert set(menu_options(clash_discord)) == {str(one), str(other)}


async def test_a_member_confirms_with_their_account_in_the_days_region(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    account = link(engine, SECOND, name="Second")
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)

    with Session(engine) as session:
        player = next(each for each in session.exec(alive(ClashEntryPlayer)) if each.user_id == SECOND)
        assert (player.confirmation, player.account_id) == (Confirmation.CONFIRMED, account)
    assert "Second#EUW" in board_text(clash_discord)


async def test_a_member_with_two_accounts_picks_which_one_they_play_on(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND, name="Main")
    smurf = link(engine, SECOND, name="Smurf")
    team = await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    assert _answer_of(engine, SECOND) == (Confirmation.PENDING, None)
    assert set(menu_options(clash_discord).values()) == {"Main#EUW", "Smurf#EUW"}

    await click(
        registrations,
        ClashRegistrations.account_pick,
        make_component_interaction,
        SECOND,
        first,
        [str(smurf)],
        params=(str(team),),
    )

    assert _answer_of(engine, SECOND) == (Confirmation.CONFIRMED, smurf)


@pytest.mark.parametrize("platform", [None, Platform.NA1])
async def test_a_member_cannot_confirm_without_an_account_in_the_days_region(
    platform: Platform | None,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    if platform is not None:
        link(engine, SECOND, platform)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)

    assert "Link" in refusal(clash_discord)
    assert _answer_of(engine, SECOND) == (Confirmation.PENDING, None)


async def test_a_member_who_is_not_playing_has_nothing_to_leave(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, THIRD, first)

    assert "aren't playing" in refusal(clash_discord)


async def test_leaving_takes_a_member_off_the_board_until_they_join_again(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND, name="Second")
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, SECOND, first)

    with Session(engine) as session:
        assert [each.user_id for each in session.exec(alive(ClashEntryPlayer))] == [CAPTAIN]
    assert f"<@{SECOND}>" not in board_text(clash_discord)
    assert len(clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")) == 1

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    [team] = [value for value in menu_options(clash_discord) if value != "any"]
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, SECOND, first, [team])

    assert f"<@{SECOND}> plays Second#EUW" in board_text(clash_discord)


async def test_the_deadline_takes_out_who_did_not_answer_and_edits_the_board(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND, THIRD)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    with Session(engine) as session:
        change_settings(session, GUILD, deadline_hours_before=2)
        session.commit()

    await registrations.check(LOCK_IN_ONE - timedelta(hours=3))
    assert _answer_of(engine, THIRD) == (Confirmation.PENDING, None)

    await registrations.check(LOCK_IN_ONE - timedelta(hours=1))

    assert _answer_of(engine, THIRD) is None
    with Session(engine) as session:
        assert {each.user_id for each in session.exec(alive(ClashEntryPlayer))} == {CAPTAIN, SECOND}
    assert f"<@{THIRD}>" not in board_text(clash_discord)


async def test_without_a_set_deadline_lock_in_is_the_deadline(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await registrations.check(LOCK_IN_ONE - timedelta(minutes=1))
    assert _answer_of(engine, SECOND) == (Confirmation.PENDING, None)

    await registrations.check(LOCK_IN_ONE)

    assert _answer_of(engine, SECOND) is None


async def test_an_entry_nobody_confirmed_is_gone_after_the_deadline(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, SECOND, THIRD)
    assert "/clash link" in refusal(clash_discord), "a captain without an account is told to link one"
    assert _answer_of(engine, SECOND) == (Confirmation.PENDING, None)

    await registrations.check(LOCK_IN_ONE)

    with Session(engine) as session:
        assert list(session.exec(alive(ClashEntry))) == []
    assert "Zeri Mains" not in board_text(clash_discord)


async def test_a_member_of_a_team_picks_it_or_any_team_and_starts_its_entry_alone(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = make_team(engine, CAPTAIN, SECOND, THIRD)
    link(engine, SECOND, name="Second")
    await posted(registrations)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    assert menu_options(clash_discord) == {str(team): "Zeri Mains", "any": "Any team"}
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, SECOND, first, [str(team)])

    with Session(engine) as session:
        assert [each.user_id for each in session.exec(alive(ClashEntryPlayer))] == [SECOND]

    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, first)

    assert _answer_of(engine, SECOND)[0] is Confirmation.CONFIRMED, "their answer stays"
    assert _answer_of(engine, CAPTAIN)[0] is Confirmation.CONFIRMED
    assert _answer_of(engine, THIRD) == (Confirmation.PENDING, None)


async def test_entering_a_team_again_does_not_ask_who_left_or_plays_elsewhere(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, THIRD, name="Third")
    team = await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, SECOND, first)
    with Session(engine) as session:
        stored = session.get(Team, team)
        assert stored is not None
        join(session, stored, asker(THIRD).id)
        session.commit()
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, THIRD, first, ["any"])

    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, first)

    assert "already" in refusal(clash_discord)
    with Session(engine) as session:
        assert [each.user_id for each in session.exec(alive(ClashEntryPlayer))] == [CAPTAIN]


async def test_a_member_moves_from_any_team_to_their_own_team(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    from winter_dragon.cogs.clash.pool import ClashPoolMember  # noqa: PLC0415

    first, _ = clash_days
    team = make_team(engine, CAPTAIN)
    await posted(registrations)
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, CAPTAIN, first, ["any"])
    assert f"**Looking for a team**\n<@{CAPTAIN}>" in board_text(clash_discord)

    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, CAPTAIN, first, [str(team)])

    with Session(engine) as session:
        assert list(session.exec(alive(ClashPoolMember))) == []
    assert "Looking for a team" not in board_text(clash_discord)


async def test_a_member_who_declined_before_the_board_changed_is_not_shown(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    with Session(engine) as session:
        player = next(each for each in session.exec(alive(ClashEntryPlayer)) if each.user_id == SECOND)
        player.confirmation = Confirmation.DECLINED
        session.add(player)
        session.commit()

    await registrations.check(NOW)

    assert f"<@{SECOND}>" not in board_text(clash_discord)


async def test_a_member_cannot_leave_once_the_day_started(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import winter_dragon.cogs.clash.registration_cog as module  # noqa: PLC0415

    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    monkeypatch.setattr(module, "utc_now", lambda: DAY_ONE)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, CAPTAIN, first)

    assert "started" in refusal(clash_discord)
    assert _answer_of(engine, CAPTAIN) is not None


async def test_the_board_says_so_when_every_day_is_cancelled(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await posted(registrations)
    with Session(engine) as session:
        for day in session.exec(alive(ClashDay)):
            day.cancelled = True
            session.add(day)
        session.commit()

    await registrations.check(NOW)

    text = board_text(clash_discord)
    assert "Every day of this Clash is cancelled." in text
    assert "Press Join" not in text


async def test_a_member_cannot_confirm_after_the_deadline(
    clash_discord: RecordingClient,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import winter_dragon.cogs.clash.registration_cog as module  # noqa: PLC0415

    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    monkeypatch.setattr(module, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=1))

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, CAPTAIN, first)
    assert "deadline" in refusal(clash_discord)


async def test_a_board_shows_each_region_when_the_guild_plays_in_more_than_one(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
) -> None:
    with Session(engine) as session:
        store_days(session, Platform.EUW1, [tournament(101, "day_1", DAY_ONE)])
        store_days(session, Platform.NA1, [tournament(201, "day_1", DAY_ONE)])
        session.commit()
    link(engine, CAPTAIN, Platform.EUW1)
    link(engine, SECOND, Platform.NA1)
    clash_discord.reply("GET", f"/guilds/{GUILD}/members/{SECOND}", member_json())
    enable(engine)

    await registrations.check(NOW)

    titles = sorted(
        texts(post.json["components"][0]["components"]).split("\n")[0]
        for post in clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")
    )
    assert titles == ["## Worlds Clash (EUW)", "## Worlds Clash (NA)"]


async def test_a_guild_with_only_registration_on_still_gets_the_days_fetched_but_no_schedule_post(
    engine: Engine,
    clash_discord: RecordingClient,
) -> None:
    from winter_dragon.cogs.clash.schedule_cog import ClashSchedule  # noqa: PLC0415
    from winter_dragon.cogs.riot.testing import FakeRiotClient  # noqa: PLC0415

    riot = FakeRiotClient()
    riot.tournaments[Platform.EUW1] = [tournament(101, "day_1", DAY_ONE)]
    link(engine, CAPTAIN)
    enable(engine)
    schedule = detached_cog(ClashSchedule, engine=engine, client=clash_discord)
    schedule.riot = lambda: riot  # type: ignore[method-assign]

    await schedule.check(NOW)

    with Session(engine) as session:
        assert len(list(session.exec(alive(ClashDay)))) == 1
    assert clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages") == []


async def test_a_member_cannot_join_a_team_they_are_not_in_or_play_a_day_twice(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND)
    theirs = await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    other = make_team(engine, CAPTAIN)

    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, SECOND, first, [str(theirs)])
    assert "You aren't in **Zeri Mains**" in refusal(clash_discord)
    assert _answer_of(engine, SECOND) is None

    for target in (str(other), "any"):
        await click(registrations, ClashRegistrations.join_pick, make_component_interaction, CAPTAIN, first, [target])
        assert "You're already in" in refusal(clash_discord)
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, CAPTAIN, first, [str(other)])
    assert "Press Leave first" in refusal(clash_discord)
    with Session(engine) as session:
        assert [entry.team_id for entry in session.exec(alive(ClashEntry))] == [theirs]
