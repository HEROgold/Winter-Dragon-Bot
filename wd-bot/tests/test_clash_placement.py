"""Unit tests: organiser approval of a proposed placement, and captains picking members from the pool (no network)."""

from typing import TYPE_CHECKING, Any

from sqlmodel import Session
from wd_db.extension.lifecycle import alive
from wd_discord.permissions import Permissions
from wd_discord.testing import RecordingClient

from winter_dragon.cogs.clash.pool import ClashDraw, ClashPoolMember
from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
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
    labels,
    link,
    make_team,
    nested,
    posted,
    refusal,
)


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

POOL = [10, 11, 12, 13, 14, 15]
ORGANISER = 90
MANAGER = Permissions.MANAGE_GUILD


def _strategy(engine: Engine, strategy: PlacementStrategy) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, placement=strategy)
        session.commit()


async def _pooled(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    day: int,
    members: list[int],
) -> None:
    await posted(registrations)
    for member in members:
        link(engine, member, name=f"Pool{member}")
        await click(registrations, ClashRegistrations.join_button, make, member, day)


def _answers(engine: Engine) -> dict[int, Confirmation]:
    with Session(engine) as session:
        return {row.user_id: row.confirmation for row in session.exec(alive(ClashEntryPlayer))}


def _menus(client: RecordingClient) -> list[dict[str, Any]]:
    return [each for each in nested(client.interaction_responses()[-1]["data"]["components"]) if each["type"] == 3]


async def _proposed(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    day: int,
) -> None:
    _strategy(engine, PlacementStrategy.APPROVAL)
    await _pooled(engine, registrations, make, day, POOL)
    await registrations.check(LOCK_IN_ONE)


async def test_organiser_approval_proposes_a_placement_without_confirming_anyone(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _proposed(engine, registrations, make_component_interaction, first)

    answers = _answers(engine)
    assert {user for user, answer in answers.items() if answer is Confirmation.PROPOSED} == {10, 11, 12, 13, 14}
    with Session(engine) as session:
        [draw] = session.exec(alive(ClashDraw))
        assert draw.approved is False
    text = board_text(clash_discord)
    assert "waiting for an organiser to approve" in text
    assert "**Bench**\n<@15>" in text
    assert "Review placement" in labels(_board_components(clash_discord))


def _board_components(client: RecordingClient) -> list[dict[str, Any]]:
    edits = client.requests_to("PATCH", "/channels/20/messages/900")
    return edits[-1].json["components"][0]["components"]


async def test_only_organisers_open_the_approval_panel(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _proposed(engine, registrations, make_component_interaction, first)

    await click(registrations, ClashRegistrations.review_button, make_component_interaction, 10, first)
    assert "Only organisers" in refusal(clash_discord)

    await click(
        registrations, ClashRegistrations.review_button, make_component_interaction, ORGANISER, first, permissions=MANAGER
    )
    components = clash_discord.interaction_responses()[-1]["data"]["components"]
    assert "Approve" in labels(components)
    assert "<@15>" in "\n".join(each.get("content", "") for each in nested(components))
    [menu] = _menus(clash_discord)
    assert {option["value"] for option in menu["options"]} == {"10", "11", "12", "13", "14", "15"}


async def test_an_organiser_swaps_a_bench_member_with_a_proposed_one(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _proposed(engine, registrations, make_component_interaction, first)
    await click(
        registrations, ClashRegistrations.review_button, make_component_interaction, ORGANISER, first, permissions=MANAGER
    )

    await click(
        registrations, ClashRegistrations.swap_first, make_component_interaction, ORGANISER, first, ["15"], permissions=MANAGER
    )
    [menu] = _menus(clash_discord)
    assert "15" not in {option["value"] for option in menu["options"]}
    await click(
        registrations,
        ClashRegistrations.swap_second,
        make_component_interaction,
        ORGANISER,
        first,
        ["10"],
        permissions=MANAGER,
        params=("15",),
    )

    answers = _answers(engine)
    assert {user for user, answer in answers.items() if answer is Confirmation.PROPOSED} == {15, 11, 12, 13, 14}
    text = board_text(clash_discord)
    assert "**Bench**\n<@10>" in text


async def test_a_swap_is_refused_to_a_member_who_is_not_an_organiser(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _proposed(engine, registrations, make_component_interaction, first)

    await click(registrations, ClashRegistrations.swap_first, make_component_interaction, 10, first, ["15"])
    await click(registrations, ClashRegistrations.swap_second, make_component_interaction, 10, first, ["10"], params=("15",))

    assert "Only organisers" in refusal(clash_discord)
    assert {user for user, answer in _answers(engine).items() if answer is Confirmation.PROPOSED} == {10, 11, 12, 13, 14}


async def test_approving_confirms_the_placement_and_updates_the_board(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await _proposed(engine, registrations, make_component_interaction, first)

    await click(registrations, ClashRegistrations.approve_button, make_component_interaction, 10, first)
    assert "Only organisers" in refusal(clash_discord)
    await click(
        registrations, ClashRegistrations.approve_button, make_component_interaction, ORGANISER, first, permissions=MANAGER
    )

    assert {user for user, answer in _answers(engine).items() if answer is Confirmation.CONFIRMED} == {10, 11, 12, 13, 14}
    with Session(engine) as session:
        [draw] = session.exec(alive(ClashDraw))
        assert draw.approved is True
    text = board_text(clash_discord)
    assert "waiting for an organiser" not in text
    assert "Review placement" not in labels(_board_components(clash_discord))


async def test_approving_with_nothing_proposed_is_refused(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _strategy(engine, PlacementStrategy.APPROVAL)
    await posted(registrations)

    await click(
        registrations, ClashRegistrations.approve_button, make_component_interaction, ORGANISER, first, permissions=MANAGER
    )

    assert "Nothing is waiting" in refusal(clash_discord)


async def test_a_captain_picks_a_pool_member_into_their_open_spot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _strategy(engine, PlacementStrategy.CAPTAINS_PICK)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _pooled(engine, registrations, make_component_interaction, first, [10, 11])
    assert "Pick a player" in labels(_board_components(clash_discord))

    await click(registrations, ClashRegistrations.take_button, make_component_interaction, CAPTAIN, first)
    [menu] = _menus(clash_discord)
    assert [option["value"] for option in menu["options"]] == ["10", "11"]
    await click(registrations, ClashRegistrations.take_pick, make_component_interaction, CAPTAIN, first, ["11"])

    assert _answers(engine)[11] is Confirmation.CONFIRMED
    text = board_text(clash_discord)
    assert "<@11> plays Pool11#EUW" in text
    assert "**Looking for a team**\n<@10>" in text
    with Session(engine) as session:
        assert len(list(session.exec(alive(ClashPoolMember)))) == 2


async def test_a_captain_cannot_fill_a_spot_that_is_not_theirs(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _strategy(engine, PlacementStrategy.CAPTAINS_PICK)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _pooled(engine, registrations, make_component_interaction, first, [10, 11])

    await click(registrations, ClashRegistrations.take_pick, make_component_interaction, 11, first, ["10"])
    assert "captain" in refusal(clash_discord)

    full = [20, 21, 22, 23]
    for member in full:
        link(engine, member)
    team = make_team(engine, 24, *full)
    link(engine, 24)
    await click(registrations, ClashRegistrations.team_pick, make_component_interaction, 24, first, [str(team)])
    await click(registrations, ClashRegistrations.take_pick, make_component_interaction, 24, first, ["10"])
    assert "no open spot" in refusal(clash_discord)
    assert 10 not in _answers(engine)


async def test_picking_is_only_for_the_captains_pick_strategy_and_before_the_day_starts(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: Any,
) -> None:
    from winter_dragon.cogs.clash import registration_cog  # noqa: PLC0415

    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await _pooled(engine, registrations, make_component_interaction, first, [10])
    await click(registrations, ClashRegistrations.take_pick, make_component_interaction, CAPTAIN, first, ["10"])
    assert "captains pick" in refusal(clash_discord).lower()

    _strategy(engine, PlacementStrategy.CAPTAINS_PICK)
    monkeypatch.setattr(registration_cog, "utc_now", lambda: DAY_ONE)
    await click(registrations, ClashRegistrations.take_pick, make_component_interaction, CAPTAIN, first, ["10"])

    assert "started" in refusal(clash_discord)


async def test_with_captains_pick_nothing_is_drawn_but_leftover_members_count_as_benched_once_the_day_starts(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    _strategy(engine, PlacementStrategy.CAPTAINS_PICK)
    await _pooled(engine, registrations, make_component_interaction, first, POOL)

    await registrations.check(LOCK_IN_ONE)
    with Session(engine) as session:
        assert list(session.exec(alive(ClashEntry))) == []
        assert list(session.exec(alive(ClashDraw))) == []

    await registrations.check(DAY_ONE)

    with Session(engine) as session:
        assert list(session.exec(alive(ClashEntry))) == []
        assert len(list(session.exec(alive(ClashDraw)))) == 1
