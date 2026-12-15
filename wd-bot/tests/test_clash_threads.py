"""Unit tests: what the bot writes in a board's thread, and a captain giving up their spot (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_db.extension.lifecycle import alive
from wd_discord.errors import ApiResponseError, JsonErrorCode
from wd_discord.testing import RecordingClient, channel_json, message_json

from winter_dragon.cogs.clash import registration_cog
from winter_dragon.cogs.clash.pool import bench_count
from winter_dragon.cogs.clash.registration import ClashEntryPlayer
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.settings import change_settings
from winter_dragon.cogs.clash.testing import (
    BOARD_MESSAGE,
    CAPTAIN,
    CHANNEL,
    DAY_TWO,
    GUILD,
    LOCK_IN_ONE,
    SECOND,
    THIRD,
    board_text,
    click,
    entered,
    labels,
    link,
    make_team,
    menu_options,
    posted,
    refusal,
    seed_history,
    thread_texts,
)
from winter_dragon.cogs.team.models import Team


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

SIX = [CAPTAIN, 20, 21, 22, 23, 24]
"""A team of six, its captain first."""
UNKNOWN_CHANNEL = ApiResponseError(code=JsonErrorCode.UNKNOWN_CHANNEL, message="Unknown Channel", status=404)
FORBIDDEN = ApiResponseError(code=JsonErrorCode.MISSING_PERMISSIONS, message="Missing Permissions", status=403)


async def _six(engine: Engine, registrations: ClashRegistrations, make: ComponentInteractionFactory, day: int) -> int:
    for member in SIX[1:]:
        link(engine, member, name=f"Six{member}")
    return await entered(engine, registrations, make, day, *SIX)


async def _join(registrations: ClashRegistrations, make: ComponentInteractionFactory, day: int, *members: int) -> None:
    for member in members:
        await click(registrations, ClashRegistrations.join_button, make, member, day)


def _listed(engine: Engine) -> set[int]:
    with Session(engine) as session:
        return {row.user_id for row in session.exec(alive(ClashEntryPlayer))}


def _weeks(engine: Engine, user: int) -> int:
    with Session(engine) as session:
        return bench_count(session, user, DAY_TWO)


async def test_entering_a_team_mentions_everyone_once_in_the_boards_thread(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND, THIRD)

    [text] = thread_texts(clash_discord)
    assert all(f"<@{member}>" in text for member in (CAPTAIN, SECOND, THIRD))
    assert "**Zeri Mains**" in text
    assert "Worlds Clash Day 1" in text
    assert "spots" not in text

    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, first)
    link(engine, SECOND)
    await _join(registrations, make_component_interaction, first, SECOND)

    assert len(thread_texts(clash_discord)) == 1


async def test_a_captain_alone_in_their_team_starts_no_thread(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    await entered(engine, registrations, make_component_interaction, clash_days[0], CAPTAIN)

    assert thread_texts(clash_discord) == []


async def test_the_first_message_starts_the_thread_on_the_board(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    clash_discord.fail("POST", f"/channels/{BOARD_MESSAGE}/messages", UNKNOWN_CHANNEL)
    clash_discord.reply("POST", f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}/threads", channel_json(id="901", type=11))
    clash_discord.reply("POST", "/channels/901/messages", message_json(id="951", channel_id="901"))

    await entered(engine, registrations, make_component_interaction, clash_days[0], CAPTAIN, SECOND)

    [thread] = clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}/threads")
    assert thread.json["name"] == "Worlds Clash"
    [sent] = clash_discord.requests_to("POST", "/channels/901/messages")
    assert f"<@{SECOND}>" in sent.json["content"]


@pytest.mark.parametrize("why", [UNKNOWN_CHANNEL, FORBIDDEN])
async def test_without_a_thread_the_bot_replies_to_the_board(
    why: ApiResponseError,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    clash_discord.fail("POST", f"/channels/{BOARD_MESSAGE}/messages", why)
    clash_discord.fail("POST", f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}/threads", FORBIDDEN)

    await entered(engine, registrations, make_component_interaction, clash_days[0], CAPTAIN, SECOND)

    reply = clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")[-1]
    assert reply.json["message_reference"]["message_id"] == str(BOARD_MESSAGE)
    assert f"<@{SECOND}>" in reply.json["content"]


async def test_entering_more_than_five_names_who_may_be_benched_and_warns_only_them(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    seed_history(engine, 24, False)
    await _six(engine, registrations, make_component_interaction, first)

    [text] = thread_texts(clash_discord)
    assert "6 players for 5 spots. <@23> may be benched." in text

    await _join(registrations, make_component_interaction, first, 24)
    assert "Heads-up" not in refusal(clash_discord)
    await _join(registrations, make_component_interaction, first, 20, 21, 22)
    assert "Heads-up" not in refusal(clash_discord)
    await _join(registrations, make_component_interaction, first, 23)
    assert "Heads-up: if everyone accepts, **Zeri Mains** has 6 players for 5 spots and you may be benched." in refusal(
        clash_discord
    )
    assert len(thread_texts(clash_discord)) == 1, "the thread already said who may be benched"


async def test_a_member_who_joins_by_themselves_and_puts_another_at_risk_is_mentioned_in_the_thread(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    for member in SIX[1:]:
        link(engine, member, name=f"Six{member}")
    seed_history(engine, 24, False)
    team = make_team(engine, *SIX)
    await posted(registrations)
    for member in SIX[:5]:
        await click(registrations, ClashRegistrations.join_pick, make_component_interaction, member, first, [str(team)])
    assert thread_texts(clash_discord) == []

    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, 24, first, [str(team)])

    [text] = thread_texts(clash_discord)
    assert "<@24> joined **Zeri Mains**" in text
    assert "6 players for 5 spots. <@23> may be benched." in text


async def _outwaited(
    engine: Engine,
    registrations: ClashRegistrations,
    make: ComponentInteractionFactory,
    day: int,
) -> int:
    """Have all six confirm, the captain being the one who sat out the least; return the team's ID."""
    for member in SIX[1:]:
        seed_history(engine, member, False)
    team = await _six(engine, registrations, make, day)
    await _join(registrations, make, day, *SIX[1:])
    return team


async def test_a_captain_the_others_outwaited_is_asked_once_to_give_up_their_spot(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = await _outwaited(engine, registrations, make_component_interaction, first)
    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 24, first)
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, 24, first, [str(team)])
    assert 24 in _listed(engine)

    [asked] = [
        sent.json
        for sent in clash_discord.requests_to("POST", f"/channels/{BOARD_MESSAGE}/messages")
        if "give it up" in sent.json["content"]
    ]
    assert asked["content"].startswith(
        f"<@{CAPTAIN}>, 6 people joined **Zeri Mains** for 5 spots, and the others have sat out longer.",
    )
    assert labels(asked["components"]) == ["Give up my spot"]

    await registrations.check(LOCK_IN_ONE)

    assert CAPTAIN in _listed(engine), "doing nothing keeps the spot"


@pytest.mark.parametrize("change", [{"bench_first": False}, {}])
async def test_a_captain_the_bench_rule_would_not_drop_is_not_asked(
    change: dict[str, bool],
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, **change)
        session.commit()
    if not change:
        seed_history(engine, CAPTAIN, False)
    await _outwaited(engine, registrations, make_component_interaction, clash_days[0])

    assert not any("give it up" in text for text in thread_texts(clash_discord))


async def test_only_the_captain_can_give_up_their_spot_which_counts_as_sitting_out_until_they_join_again(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    team = await _outwaited(engine, registrations, make_component_interaction, first)
    params = (str(team),)

    await click(registrations, ClashRegistrations.give_up_button, make_component_interaction, 20, first, params=params)
    assert "captain" in refusal(clash_discord)
    assert CAPTAIN in _listed(engine)

    await click(registrations, ClashRegistrations.give_up_button, make_component_interaction, CAPTAIN, first, params=params)
    assert _listed(engine) == set(SIX[1:])
    assert f"<@{CAPTAIN}>" not in board_text(clash_discord)
    assert _weeks(engine, CAPTAIN) == 1

    await _join(registrations, make_component_interaction, first, CAPTAIN)
    assert menu_options(clash_discord) == {str(team): "Zeri Mains", "any": "Any team"}
    await click(registrations, ClashRegistrations.join_pick, make_component_interaction, CAPTAIN, first, [str(team)])
    assert CAPTAIN in _listed(engine)
    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, CAPTAIN, first)
    assert _weeks(engine, CAPTAIN) == 0, "a plain Leave isn't sitting out"


async def test_a_spot_filled_after_the_deadline_is_mentioned_in_the_thread(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, _ = clash_days
    await _six(engine, registrations, make_component_interaction, first)
    await _join(registrations, make_component_interaction, first, *SIX[1:])
    await registrations.check(LOCK_IN_ONE)
    monkeypatch.setattr(registration_cog, "utc_now", lambda: LOCK_IN_ONE + timedelta(minutes=5))

    await click(registrations, ClashRegistrations.leave_button, make_component_interaction, 20, first)

    text = thread_texts(clash_discord)[-1]
    assert "<@24>" in text
    assert "**Zeri Mains**" in text
    assert "Worlds Clash Day 1" in text


@pytest.mark.parametrize("name", ["@everyone", "@here", "<@&31>", "<@99>"])
async def test_a_teams_name_pings_nobody(
    name: str,
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    team = make_team(engine, CAPTAIN, SECOND)
    with Session(engine) as session:
        stored = session.get(Team, team)
        assert stored is not None
        stored.name = name
        session.add(stored)
        session.commit()
    await posted(registrations)

    await click(registrations, ClashRegistrations.team_button, make_component_interaction, CAPTAIN, clash_days[0])

    [text] = thread_texts(clash_discord)
    assert name not in text
    assert f"<@{SECOND}>" in text
