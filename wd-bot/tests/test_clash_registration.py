"""Unit tests: a guild's Clash registration board, where captains enter teams and members confirm each day (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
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
    THIRD,
    asker,
    board_text,
    click,
    enable,
    entered,
    labels,
    link,
    make_team,
    nested,
    posted,
    refusal,
    store_world_days,
    texts,
    tournament,
)
from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.testing import RecordingClient, member_json

from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, ClashRegistration, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay, SkippedClash, store_days
from winter_dragon.cogs.clash.settings import change_settings
from winter_dragon.cogs.riot.routing import Platform


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine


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
    assert "**Worlds Clash Day 1**" in text
    assert "**Worlds Clash Day 2**" in text
    assert "(EUW)" not in text
    assert labels(components).count("Enter a team") == 2
    with Session(engine) as session:
        [registration] = session.exec(alive(ClashRegistration))
        assert (registration.guild_id, registration.message_id) == (GUILD, BOARD_MESSAGE)


async def test_nothing_is_posted_with_registration_off_or_for_a_skipped_clash(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
) -> None:
    first, _ = store_world_days(engine)
    link(engine, CAPTAIN)
    with Session(engine) as session:
        change_settings(session, GUILD, registration_enabled=False, channel_id=CHANNEL)
        session.commit()
    await posted(registrations)
    assert clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages") == []

    enable(engine)
    with Session(engine) as session:
        session.add(SkippedClash(guild_id=GUILD, first_day_id=first))
        session.commit()
    await posted(registrations)

    assert clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages") == []


async def test_a_captain_enters_a_team_into_a_day_and_every_member_is_listed_unanswered(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = make_team(engine, CAPTAIN, SECOND)
    await posted(registrations)

    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, CAPTAIN, first, [str(team)])

    with Session(engine) as session:
        [entry] = session.exec(alive(ClashEntry))
        assert (entry.day_id, entry.team_id) == (first, team)
        players = {player.user_id: player.confirmation for player in session.exec(alive(ClashEntryPlayer))}
    assert players == {CAPTAIN: Confirmation.PENDING, SECOND: Confirmation.PENDING}
    text = board_text(clash_discord)
    assert "Zeri Mains" in text
    assert f"<@{CAPTAIN}>" in text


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

    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, CAPTAIN, first, [str(one)])
    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, CAPTAIN, second, [str(one)])
    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, SECOND, first, [str(other)])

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

    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, SECOND, first, [str(team)])
    assert "captain" in refusal(clash_discord)
    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, CAPTAIN, first, [str(team)])
    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, CAPTAIN, first, [str(team)])
    assert "already" in refusal(clash_discord)


async def test_the_enter_button_offers_the_captains_teams(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    make_team(engine, CAPTAIN)
    await posted(registrations)

    await click(registrations, ClashRegistrations.enter_button, make_component_interaction, CAPTAIN, first)

    [reply] = clash_discord.interaction_responses()
    options = [option for each in nested(reply["data"]["components"]) if each["type"] == 3 for option in each["options"]]
    assert [option["label"] for option in options] == ["Zeri Mains"]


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

    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)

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
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)
    with Session(engine) as session:
        assert all(each.confirmation is Confirmation.PENDING for each in session.exec(alive(ClashEntryPlayer)))
    [reply] = clash_discord.interaction_responses()[-1:]
    options = [option for each in nested(reply["data"]["components"]) if each["type"] == 3 for option in each["options"]]
    assert len(options) == 2

    await click(registrations, ClashRegistrations.account_pick, make_component_interaction, SECOND, first, [str(smurf)])

    with Session(engine) as session:
        player = next(each for each in session.exec(alive(ClashEntryPlayer)) if each.user_id == SECOND)
        assert (player.confirmation, player.account_id) == (Confirmation.CONFIRMED, smurf)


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

    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)
    assert "Link" in refusal(clash_discord)

    with Session(engine) as session:
        assert all(each.confirmation is Confirmation.PENDING for each in session.exec(alive(ClashEntryPlayer)))


async def test_declining_shows_on_the_board_without_a_new_message(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.decline_button, make_component_interaction, SECOND, first)

    with Session(engine) as session:
        player = next(each for each in session.exec(alive(ClashEntryPlayer)) if each.user_id == SECOND)
        assert player.confirmation is Confirmation.DECLINED
    assert f"~~<@{SECOND}>~~ Declined" in board_text(clash_discord)
    assert len(clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")) == 1


async def test_a_member_outside_the_entry_cannot_answer_for_it(
    clash_discord: RecordingClient,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)

    await click(registrations, ClashRegistrations.decline_button, make_component_interaction, THIRD, first)
    assert "not listed" in refusal(clash_discord)


async def test_leaving_a_day_opens_the_spot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, SECOND, first)

    with Session(engine) as session:
        assert [each.user_id for each in session.exec(alive(ClashEntryPlayer))] == [CAPTAIN]
    assert f"<@{SECOND}>" not in board_text(clash_discord)
    assert "Open spot" in board_text(clash_discord)


async def test_the_deadline_turns_no_answer_into_declined_and_edits_the_board(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)
    with Session(engine) as session:
        change_settings(session, GUILD, deadline_hours_before=2)
        session.commit()

    await registrations.check(LOCK_IN_ONE - timedelta(hours=3))
    with Session(engine) as session:
        answers = {each.user_id: each.confirmation for each in session.exec(alive(ClashEntryPlayer))}
    assert answers == {CAPTAIN: Confirmation.PENDING, SECOND: Confirmation.CONFIRMED}

    await registrations.check(LOCK_IN_ONE - timedelta(hours=1))

    with Session(engine) as session:
        answers = {each.user_id: each.confirmation for each in session.exec(alive(ClashEntryPlayer))}
    assert answers == {CAPTAIN: Confirmation.DECLINED, SECOND: Confirmation.CONFIRMED}
    assert f"~~<@{CAPTAIN}>~~ Declined" in board_text(clash_discord)


async def test_without_a_set_deadline_lock_in_is_the_deadline(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)

    await registrations.check(LOCK_IN_ONE - timedelta(minutes=1))
    with Session(engine) as session:
        assert [each.confirmation for each in session.exec(alive(ClashEntryPlayer))] == [Confirmation.PENDING]

    await registrations.check(LOCK_IN_ONE)

    with Session(engine) as session:
        assert [each.confirmation for each in session.exec(alive(ClashEntryPlayer))] == [Confirmation.DECLINED]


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

    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, CAPTAIN, first)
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
