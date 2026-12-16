"""Unit tests: members without a team join a day's pool, and the draw places them by bench count (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlmodel import Session
from wd_db.extension.lifecycle import alive
from wd_discord.testing import RecordingClient

from winter_dragon.cogs.clash.pool import ClashDraw, ClashPoolMember, bench_count
from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay
from winter_dragon.cogs.clash.settings import PlacementStrategy, change_settings
from winter_dragon.cogs.clash.testing import (
    CAPTAIN,
    DAY_ONE,
    GUILD,
    LOCK_IN_ONE,
    SECOND,
    board_text,
    click,
    entered,
    link,
    menu_options,
    posted,
    refusal,
    seed_history,
)
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.team.models import Team, TeamOrigin


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

POOL = [10, 11, 12, 13, 14, 15]
"""Members with no team; each has one linked account in the day's region."""
AT_DEADLINE = LOCK_IN_ONE


def _join_all(engine: Engine, members: list[int]) -> None:
    for member in members:
        link(engine, member, name=f"Pool{member}")


async def _pool(
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    day: int,
    members: list[int],
) -> None:
    for member in members:
        await click(registrations, ClashRegistrations.join_button, make, member, day)


def _answers(engine: Engine) -> dict[int, tuple[int, Confirmation]]:
    """Return each listed member's entry and answer."""
    with Session(engine) as session:
        return {row.user_id: (row.entry_id, row.confirmation) for row in session.exec(alive(ClashEntryPlayer))}


def _placed(engine: Engine, entry_id: int) -> set[int]:
    return {
        user for user, (entry, answer) in _answers(engine).items() if entry == entry_id and answer is Confirmation.CONFIRMED
    }


async def test_a_member_joins_the_pool_with_their_account_and_the_board_lists_them(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, [10])
    await posted(registrations)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 10, first)

    with Session(engine) as session:
        [member] = session.exec(alive(ClashPoolMember))
        assert (member.user_id, member.day_id) == (10, first)
    assert "**Looking for a team**\n<@10>" in board_text(clash_discord)


async def test_a_member_needs_an_account_in_the_days_region_to_join_the_pool(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, 10, Platform.NA1)
    await posted(registrations)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 10, first)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 11, first)

    assert "Link a Riot account" in refusal(clash_discord)
    with Session(engine) as session:
        assert list(session.exec(alive(ClashPoolMember))) == []


async def test_a_member_without_a_team_is_not_asked_which_team_and_is_told_they_will_be_placed(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, [10])
    await posted(registrations)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 10, first)

    assert menu_options(clash_discord) == {}
    assert "You will automatically be placed into a team." in refusal(clash_discord)


async def test_with_captains_pick_a_member_is_told_a_captain_can_pick_them(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, placement=PlacementStrategy.CAPTAINS_PICK)
        session.commit()
    _join_all(engine, [10])
    await posted(registrations)

    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 10, first)

    assert "A captain can pick you" in refusal(clash_discord)
    assert "automatically" not in refusal(clash_discord)


async def test_leaving_takes_a_member_out_of_the_pool(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, [10])
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, [10])

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 10, first)

    with Session(engine) as session:
        assert list(session.exec(alive(ClashPoolMember))) == []


async def test_the_draw_makes_a_team_of_five_from_the_pool_and_benches_the_rest(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
        team = session.get(Team, entry.team_id)
        assert team is not None
        assert team.origin is TeamOrigin.CLASH_POOL
        assert len(list(session.exec(alive(ClashDraw)))) == 1
    assert _placed(engine, entry.id or 0) == {10, 11, 12, 13, 14}
    text = board_text(clash_discord)
    assert "**Bench**\n<@15>" in text
    assert "Looking for a team" not in text


async def test_the_draw_runs_once(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)
    await registrations.check(AT_DEADLINE)
    link(engine, 16, name="Late")
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, 16, first)

    await registrations.check(AT_DEADLINE + timedelta(minutes=10))

    with Session(engine) as session:
        assert len([entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]) == 1


async def test_the_draw_waits_for_the_deadline(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)

    await registrations.check(AT_DEADLINE - timedelta(minutes=1))

    with Session(engine) as session:
        assert list(session.exec(alive(ClashEntry))) == []
        assert list(session.exec(alive(ClashDraw))) == []


async def test_a_captains_confirmed_members_stay_together_and_the_pool_fills_their_open_spots(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, CAPTAIN, first)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    _join_all(engine, POOL[:4])
    await _pool(registrations, make_component_interaction, first, POOL[:4])

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    assert _placed(engine, entry.id or 0) == {CAPTAIN, SECOND, 10, 11, 12}


async def test_the_member_benched_longest_is_placed_first(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    seed_history(engine, 15, False, False)
    seed_history(engine, 14, False)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    assert _placed(engine, entry.id or 0) == {15, 14, 10, 11, 12}


async def test_without_the_bench_rule_the_pool_is_placed_in_the_order_it_joined(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, bench_first=False)
        session.commit()
    _join_all(engine, POOL)
    seed_history(engine, 15, False, False)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    assert _placed(engine, entry.id or 0) == {10, 11, 12, 13, 14}


async def test_without_the_keep_teams_rule_an_incomplete_team_is_drawn_again_with_the_pool(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, keep_teams=False)
        session.commit()
    link(engine, SECOND)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, CAPTAIN, first)
    await click(registrations, ClashRegistrations.join_button, make_component_interaction, SECOND, first)
    seed_history(engine, 10, False, False, False)
    _join_all(engine, POOL[:4])
    await _pool(registrations, make_component_interaction, first, POOL[:4])

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    assert _placed(engine, entry.id or 0) == {10, 11, 12, 13, CAPTAIN}


async def test_captains_pick_is_not_drawn_by_the_bot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, placement=PlacementStrategy.CAPTAINS_PICK)
        session.commit()
    _join_all(engine, POOL)
    await posted(registrations)
    await _pool(registrations, make_component_interaction, first, POOL)

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        assert list(session.exec(alive(ClashEntry))) == []


def test_a_member_benched_in_a_row_has_a_bench_count_that_resets_when_they_play(engine: Engine) -> None:
    seed_history(engine, 10, True, False, False)
    seed_history(engine, 11, False, False, True)
    seed_history(engine, 12, True)
    with Session(engine) as session:
        day = ClashDay(riot_id=1, platform=Platform.EUW1, lock_in_at=DAY_ONE, starts_at=DAY_ONE)
        counts = {user: bench_count(session, user, day.starts_at) for user in (10, 11, 12, 13)}

    assert counts == {10: 2, 11: 0, 12: 0, 13: 0}


def _seed_pair(engine: Engine, a: int, b: int, games: int, wins: int) -> None:
    from winter_dragon.cogs.clash.pairs import PairQueue, PairResult  # noqa: PLC0415

    with Session(engine) as session:
        session.add(PairResult(user_a=min(a, b), user_b=max(a, b), queue=PairQueue.SOLO_DUO, games=games, wins=wins))
        session.commit()


def _seed_rank(engine: Engine, user: int, tier: str, division: str = "II") -> None:
    from winter_dragon.cogs.clash.pairs import OfficialRank  # noqa: PLC0415

    with Session(engine) as session:
        session.add(OfficialRank(user_id=user, tier=tier, division=division))
        session.commit()


async def _drawn_team(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    first: int,
) -> set[int]:
    await posted(registrations)
    await _pool(registrations, make, first, POOL)
    await registrations.check(AT_DEADLINE)
    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    return _placed(engine, entry.id or 0)


async def test_pair_results_break_ties_in_the_bench_count(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    for other in (11, 12, 13, 14, 15):
        _seed_pair(engine, 10, other, 4, 4 if other == 15 else (0 if other == 11 else 2))

    placed = await _drawn_team(engine, registrations, make_component_interaction, first)

    assert placed == {10, 15, 12, 13, 14}


async def test_without_the_pair_rule_the_results_are_ignored(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, pair_results=False)
        session.commit()
    _join_all(engine, POOL)
    _seed_pair(engine, 10, 11, 4, 0)
    _seed_pair(engine, 10, 15, 4, 4)

    assert await _drawn_team(engine, registrations, make_component_interaction, first) == {10, 11, 12, 13, 14}


async def test_the_bench_count_still_comes_before_the_pair_results(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    seed_history(engine, 15, False)
    for other in (10, 11, 12, 13, 14):
        _seed_pair(engine, 15, other, 4, 0)
        _seed_pair(engine, 10, other, 4, 4)

    assert 15 in await _drawn_team(engine, registrations, make_component_interaction, first)


async def test_official_rank_breaks_ties_after_the_pair_results(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _join_all(engine, POOL)
    for user in (10, 11, 12, 13, 15):
        _seed_rank(engine, user, "GOLD")
    _seed_rank(engine, 14, "IRON", "IV")

    placed = await _drawn_team(engine, registrations, make_component_interaction, first)

    assert placed == {10, 11, 12, 13, 15}


async def test_without_the_rank_rule_the_official_rank_is_ignored(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, official_rank=False)
        session.commit()
    _join_all(engine, POOL)
    for user in (10, 11, 12, 13, 15):
        _seed_rank(engine, user, "GOLD")
    _seed_rank(engine, 14, "IRON", "IV")

    assert await _drawn_team(engine, registrations, make_component_interaction, first) == {10, 11, 12, 13, 14}


async def test_pair_results_with_a_teams_members_pick_who_fills_its_open_spot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND, name="Second")
    _join_all(engine, [10, 11, 12, 13])
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    for member in (CAPTAIN, SECOND):
        await click(registrations, ClashRegistrations.join_button, make_component_interaction, member, first)
    _seed_pair(engine, CAPTAIN, 13, 6, 6)
    _seed_pair(engine, CAPTAIN, 12, 6, 0)
    await _pool(registrations, make_component_interaction, first, [12, 10, 11, 13])

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        entry = session.exec(alive(ClashEntry)).first()
        assert entry is not None
    assert _placed(engine, entry.id or 0) == {CAPTAIN, SECOND, 13, 10, 11}
