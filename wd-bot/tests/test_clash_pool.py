"""Unit tests: members without a team join a day's pool, and the draw places them by bench count (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlmodel import Session
from wd_bot.testing import detached_cog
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
    asker,
    board_text,
    click,
    enable,
    entered,
    link,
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
        await click(registrations, ClashRegistrations.pool_button, make, member, day)


def _answers(engine: Engine) -> dict[int, tuple[int, Confirmation]]:
    """Return each listed member's entry and answer."""
    with Session(engine) as session:
        return {row.user_id: (row.entry_id, row.confirmation) for row in session.exec(alive(ClashEntryPlayer))}


def _placed(engine: Engine, entry_id: int) -> set[int]:
    return {user for user, (entry, answer) in _answers(engine).items() if entry == entry_id and answer is Confirmation.CONFIRMED}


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

    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, 10, first)

    with Session(engine) as session:
        [member] = session.exec(alive(ClashPoolMember))
        assert (member.user_id, member.day_id) == (10, first)
    assert "Pool: <@10> plays Pool10#EUW" in board_text(clash_discord)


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

    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, 10, first)
    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, 11, first)

    assert "Link a Riot account" in refusal(clash_discord)
    with Session(engine) as session:
        assert list(session.exec(alive(ClashPoolMember))) == []


async def test_a_member_listed_in_a_team_cannot_also_join_the_pool(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    link(engine, SECOND)

    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, SECOND, first)

    assert "already in a team" in refusal(clash_discord)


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
    assert "Bench: <@15>" in text
    assert "Pool:" not in text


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
    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, 16, first)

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
    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, CAPTAIN, first)
    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)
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
    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, CAPTAIN, first)
    await click(registrations, ClashRegistrations.confirm_button, make_component_interaction, SECOND, first)
    seed_history(engine, 10, False, False, False)
    _join_all(engine, POOL[:4])
    await _pool(registrations, make_component_interaction, first, POOL[:4])

    await registrations.check(AT_DEADLINE)

    with Session(engine) as session:
        [entry] = [entry for entry in session.exec(alive(ClashEntry)) if entry.day_id == first]
    assert _placed(engine, entry.id or 0) == {10, 11, 12, 13, CAPTAIN}


async def test_only_the_automatic_strategy_draws_by_itself(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    with Session(engine) as session:
        change_settings(session, GUILD, placement=PlacementStrategy.APPROVAL)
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
