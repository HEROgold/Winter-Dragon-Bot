"""Unit tests: who plays when a team has more than five, teams shorter than five, and filling a spot that opens (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.application import ApplicationId
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, member_json

from winter_dragon.cogs.clash import registration_cog
from winter_dragon.cogs.clash.pool import ClashDraw, ClashPoolMember, bench_count
from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.settings import PlacementStrategy, change_settings
from winter_dragon.cogs.clash.testing import (
    CAPTAIN,
    DAY_ONE,
    DAY_TWO,
    GUILD,
    LOCK_IN_ONE,
    NOW,
    board_text,
    click,
    entered,
    link,
    posted,
    puuid_of,
    seed_history,
)
from winter_dragon.cogs.clash.tracking_cog import ClashTracking
from winter_dragon.cogs.riot.api import ClashPlayer, ClashTeam, Match, MatchInfo, MatchMetadata, Participant
from winter_dragon.cogs.riot.testing import FakeRiotClient
from winter_dragon.cogs.team.models import Team


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

SIX = [CAPTAIN, 20, 21, 22, 23, 24]
"""A team of six, its captain first."""


def _set(engine: Engine, **changes: object) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, **changes)
        session.commit()


async def _join(registrations: ClashRegistrations, make: ComponentInteractionFactory, day: int, *members: int) -> None:
    for member in members:
        await click(registrations, ClashRegistrations.join_button, make, member, day)


async def _six(  # noqa: PLR0913 - the fixtures, the day, and who confirms in which order
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
    day: int,
    order: list[int],
) -> None:
    """Enter the team of six, whose members confirm a minute apart in ``order``."""
    for member in SIX[1:]:
        link(engine, member, name=f"Six{member}")
    await entered(engine, registrations, make, day, *SIX)
    for minute, member in enumerate(order, start=1):
        monkeypatch.setattr(registration_cog, "utc_now", lambda at=NOW + timedelta(minutes=minute): at)
        await _join(registrations, make, day, member)


def _teams(engine: Engine, day: int) -> dict[str, set[int]]:
    """Return the confirmed or proposed players of each entry of ``day``, by its team's name."""
    with Session(engine) as session:
        found: dict[str, set[int]] = {}
        for entry in session.exec(alive(ClashEntry).where(ClashEntry.day_id == day)):
            team = session.get(Team, entry.team_id)
            assert team is not None
            rows = session.exec(alive(ClashEntryPlayer).where(ClashEntryPlayer.entry_id == entry.id))
            found[team.name] = {row.user_id for row in rows if row.confirmation is not Confirmation.PENDING}
        return found


def _benched(engine: Engine, *users: int) -> dict[int, int]:
    with Session(engine) as session:
        return {user: bench_count(session, user, DAY_TWO) for user in users}


async def test_with_more_than_five_the_longest_benched_play_and_ties_go_to_who_joined_first(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    seed_history(engine, 24, False)
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, [22, 20, 21, 23, 24])
    assert "6 joined for 5 spots. The five are chosen at the deadline." in board_text(clash_discord)

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 24, 22, 20, 21}}
    text = board_text(clash_discord)
    assert "**Bench**\n<@23>" in text
    assert "joined for 5 spots" not in text


async def test_without_the_bench_rule_the_first_five_to_join_play(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    _set(engine, bench_first=False)
    seed_history(engine, 20, False)
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, [24, 23, 22, 21, 20])

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 24, 23, 22, 21}}


async def test_the_captain_keeps_a_spot_when_the_others_sat_out_longer(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    for member in SIX[1:]:
        seed_history(engine, member, False)
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 20, 21, 22, 23}}


async def test_someone_leaving_before_the_deadline_moves_the_next_person_up(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])
    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 20, first)

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 21, 22, 23, 24}}


async def test_a_member_left_over_joins_the_draw(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])
    link(engine, 10)
    await _join(registrations, make_component_interaction, first, 10)

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 20, 21, 22, 23}, "Team 1": {10, 24}}


async def test_with_captains_pick_a_member_left_over_looks_for_a_team(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    _set(engine, placement=PlacementStrategy.CAPTAINS_PICK)
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])

    await registrations.check(LOCK_IN_ONE)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 20, 21, 22, 23}}
    assert "**Looking for a team**\n<@24>" in board_text(clash_discord)


async def _solo(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    day: int,
    members: list[int],
) -> None:
    await posted(registrations)
    for member in members:
        link(engine, member, name=f"Solo{member}")
    await _join(registrations, make, day, *members)


@pytest.mark.parametrize(
    ("count", "sizes", "bench"),
    [(2, [2], 0), (4, [4], 0), (6, [5], 1), (8, [5, 3], 0), (11, [5, 5], 1), (1, [], 1)],
)
async def test_solo_members_left_after_the_full_teams_form_one_short_team(
    count: int,
    sizes: list[int],
    bench: int,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _solo(engine, registrations, make_component_interaction, first, list(range(40, 40 + count)))

    await registrations.check(LOCK_IN_ONE)

    assert [len(players) for players in _teams(engine, first).values()] == sizes
    text = board_text(clash_discord)
    assert ("**Bench**" in text) is (bench == 1)
    short = next((size for size in sizes if size < 5), None)
    if short is not None:
        assert f"({short} of 5 confirmed)" in text
        assert f"{5 - short} open spot" in text
        assert "Find more players in the League client." in text


def _game_of(riot: FakeRiotClient, match_id: str, mine: list[str]) -> None:
    """Have Riot report a Clash game of the first day that the accounts ``mine`` played on one side."""
    rivals = [f"{match_id}rival{number}".ljust(78, "x") for number in range(5)]
    for team_id, puuids in ((f"{match_id}A", mine), (f"{match_id}B", rivals)):
        players = [ClashPlayer(puuid=puuid, team_id=team_id) for puuid in puuids]
        riot.teams[team_id] = ClashTeam(id=team_id, tournament_id=101, name=team_id, tier=2, players=players)
        for puuid in puuids:
            riot.clash_players_by_puuid[puuid] = [ClashPlayer(puuid=puuid, team_id=team_id)]
    participants = [Participant(puuid=puuid, team_id=100, win=True) for puuid in mine]
    participants += [Participant(puuid=puuid, team_id=200, win=False) for puuid in rivals]
    riot.matches[match_id] = Match(
        metadata=MatchMetadata(match_id=match_id, participants=[each.puuid for each in participants]),
        info=MatchInfo(game_creation=DAY_ONE + timedelta(hours=1), queue_id=700, participants=participants),
    )


@pytest.mark.parametrize(("together", "weeks"), [(4, 0), (3, 1), (0, 1)])
async def test_a_short_drawn_team_counts_as_benched_unless_all_of_it_played_one_game_together(
    together: int,
    weeks: int,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    monkeypatch.setattr(ApplicationId, "value", Snowflake(4242))
    members = [40, 41, 42, 43]
    for user in members:
        clash_discord.reply("GET", f"/guilds/{GUILD}/members/{user}", member_json())
    await _solo(engine, registrations, make_component_interaction, first, members)
    await registrations.check(LOCK_IN_ONE)
    assert _teams(engine, first) == {"Team 1": set(members)}
    riot = FakeRiotClient()
    if together:
        _game_of(riot, "EUW1_1", [puuid_of(user, name=f"Solo{user}") for user in members[:together]])
    _set(engine, tracking_enabled=True)
    tracking = detached_cog(ClashTracking, engine=engine, client=clash_discord)
    tracking.riot = lambda: riot  # type: ignore[method-assign]

    await tracking.check(DAY_ONE + timedelta(hours=2))

    assert _benched(engine, *members) == dict.fromkeys(members, weeks)


async def test_a_full_team_that_moved_into_riots_bracket_counts_as_played(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    from wd_db.extension.lifecycle import soft_delete  # noqa: PLC0415

    first, _ = clash_days
    seed_history(engine, CAPTAIN, False)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    with Session(engine) as session:
        entry = session.exec(alive(ClashEntry).where(ClashEntry.day_id == first)).one()
        soft_delete(session, entry)
        session.commit()

    assert _benched(engine, CAPTAIN) == {CAPTAIN: 0}


async def test_a_spot_that_opens_after_the_deadline_goes_to_the_teams_own_member_first(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])
    await registrations.check(LOCK_IN_ONE)
    monkeypatch.setattr(registration_cog, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=5))

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 21, first)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 20, 22, 23, 24}}
    text = board_text(clash_discord)
    assert "Bench" not in text
    assert "<@21>" not in text
    assert _benched(engine, 21) == {21: 0}, "leaving is not sitting out"


async def test_an_open_spot_goes_to_the_longest_benched_when_the_team_has_nobody_left_over(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    _set(engine, placement=PlacementStrategy.APPROVAL)
    await _solo(engine, registrations, make_component_interaction, first, [40, 41, 42, 43, 44, 45])
    await registrations.check(LOCK_IN_ONE)
    monkeypatch.setattr(registration_cog, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=5))

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 40, first)

    assert _teams(engine, first) == {"Team 1": {41, 42, 43, 44, 45}}
    with Session(engine) as session:
        answers = {row.user_id: row.confirmation for row in session.exec(alive(ClashEntryPlayer))}
    assert answers[45] is Confirmation.PROPOSED, "the organiser still approves them"


async def test_with_captains_pick_an_open_spot_waits_for_the_captain(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    _set(engine, placement=PlacementStrategy.CAPTAINS_PICK)
    await _six(engine, registrations, make_component_interaction, monkeypatch, first, SIX[1:])
    await registrations.check(LOCK_IN_ONE)
    monkeypatch.setattr(registration_cog, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=5))

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 21, first)
    await registrations.check(LOCK_IN_ONE + timedelta(minutes=10))

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 20, 22, 23}}


async def _full_team_with_a_bench(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
    day: int,
) -> None:
    """Draw a day whose team left member 24 over, then put two more on the bench: 50, and 51 who sat out longest."""
    await _six(engine, registrations, make, monkeypatch, day, SIX[1:])
    await registrations.check(LOCK_IN_ONE)
    seed_history(engine, 51, False, False)
    with Session(engine) as session:
        registration = session.exec(alive(ClashDraw).where(ClashDraw.day_id == day)).one().registration_id
        session.add_all(ClashPoolMember(registration_id=registration, day_id=day, user_id=user) for user in (50, 51))
        session.commit()
    monkeypatch.setattr(registration_cog, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=5))


async def test_of_several_on_the_bench_the_teams_own_comes_first_then_the_longest_benched(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _full_team_with_a_bench(engine, registrations, make_component_interaction, monkeypatch, first)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 20, first)
    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 21, 22, 23, 24}}
    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 21, first)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 22, 23, 24, 51}}


async def test_after_a_switch_to_captains_pick_the_bot_fills_no_spot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _full_team_with_a_bench(engine, registrations, make_component_interaction, monkeypatch, first)
    _set(engine, placement=PlacementStrategy.CAPTAINS_PICK)

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 20, first)

    assert _teams(engine, first) == {"Zeri Mains": {CAPTAIN, 21, 22, 23}}
