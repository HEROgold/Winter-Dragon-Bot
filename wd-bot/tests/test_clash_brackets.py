"""Unit tests: Riot's Clash brackets rebuilt as tournaments, and the results on the board (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.application import ApplicationId
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, member_json
from wd_errors import Refused

from winter_dragon.cogs.clash.brackets import ClashBracket, ClashTeam, results_of
from winter_dragon.cogs.clash.registration import ClashEntry, ClashRegistration
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay
from winter_dragon.cogs.clash.settings import change_settings
from winter_dragon.cogs.clash.testing import (
    CAPTAIN,
    DAY_ONE,
    GUILD,
    board_text,
    click,
    entered,
    puuid_of,
)
from winter_dragon.cogs.clash.tracking_cog import ClashTracking
from winter_dragon.cogs.riot.api import (
    ClashPlayer,
    Match,
    MatchInfo,
    MatchMetadata,
    Participant,
)
from winter_dragon.cogs.riot.api import ClashTeam as RiotClashTeam
from winter_dragon.cogs.riot.testing import FakeRiotClient
from winter_dragon.cogs.team.models import Team, TeamOrigin
from winter_dragon.cogs.tournament.models import (
    EntryPlayer,
    MatchLineup,
    MatchPhase,
    Tournament,
    TournamentEntry,
    TournamentMatch,
    TournamentStatus,
)
from winter_dragon.cogs.tournament.service import advance, cancel, start


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine


BOT = 4242
"""The bot's application ID in these tests."""
DAY_ONE_RIOT_ID = 101
DURING = DAY_ONE + timedelta(hours=2)
AFTER = DAY_ONE + timedelta(hours=11)
OPPONENT_PUUIDS = ["opponent-one".ljust(78, "x"), "opponent-two".ljust(78, "x")]
OTHER_PUUIDS = ["other-one".ljust(78, "x")]


@pytest.fixture(autouse=True)
def _application(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ApplicationId, "value", Snowflake(BOT))


def _team(riot: FakeRiotClient, team_id: str, name: str, tier: int, puuids: list[str]) -> None:
    players = [ClashPlayer(puuid=puuid, team_id=team_id) for puuid in puuids]
    riot.teams[team_id] = RiotClashTeam(id=team_id, tournament_id=DAY_ONE_RIOT_ID, name=name, tier=tier, players=players)
    for puuid in puuids:
        riot.clash_players_by_puuid[puuid] = [ClashPlayer(puuid=puuid, team_id=team_id)]


def _game(riot: FakeRiotClient, match_id: str, hours: int, mine: list[str], theirs: list[str], *, won: bool) -> None:
    participants = [Participant(puuid=puuid, team_id=100, win=won) for puuid in mine]
    participants += [Participant(puuid=puuid, team_id=200, win=not won) for puuid in theirs]
    riot.matches[match_id] = Match(
        metadata=MatchMetadata(match_id=match_id, participants=[each.puuid for each in participants]),
        info=MatchInfo(game_creation=DAY_ONE + timedelta(hours=hours), queue_id=700, participants=participants),
    )


def _tracking(engine: Engine, client: RecordingClient, riot: FakeRiotClient) -> ClashTracking:
    client.reply("GET", f"/guilds/{GUILD}/members/{CAPTAIN}", member_json())
    with Session(engine) as session:
        change_settings(session, GUILD, tracking_enabled=True)
        session.commit()
    cog = detached_cog(ClashTracking, engine=engine, client=client)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    return cog


async def _played_one_game(
    engine: Engine,
    registrations: ClashRegistrations,
    discord: RecordingClient,
    make: ComponentInteractionFactory,
    first: int,
    *,
    won: bool = True,
) -> tuple[ClashTracking, FakeRiotClient]:
    await entered(engine, registrations, make, first, CAPTAIN)
    await click(registrations, ClashRegistrations.confirm_button, make, CAPTAIN, first)
    riot = FakeRiotClient()
    mine = [puuid_of(CAPTAIN)]
    _team(riot, "MINE", "Zeri Mains", 2, mine)
    _team(riot, "THEIRS", "Rivals", 3, OPPONENT_PUUIDS)
    _game(riot, "EUW1_1", 1, mine, OPPONENT_PUUIDS, won=won)
    return _tracking(engine, discord, riot), riot


def _all(engine: Engine, model: type) -> list:
    with Session(engine) as session:
        return list(session.exec(alive(model)))


async def test_a_clash_game_makes_a_tournament_the_bot_organises(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(DURING)

    [bracket] = _all(engine, ClashBracket)
    assert bracket.consolation is False
    with Session(engine) as session:
        tournament = session.get(Tournament, bracket.tournament_id)
        assert tournament is not None
        assert (tournament.guild_id, tournament.organiser_id) == (GUILD, BOT)
        assert tournament.status is TournamentStatus.RUNNING
    [match] = _all(engine, TournamentMatch)
    assert match.phase is MatchPhase.FINISHED
    with Session(engine) as session:
        winner = session.get(TournamentEntry, match.winner_id)
        assert winner is not None
        assert winner.name == "Zeri Mains"


async def test_the_guilds_entry_moves_into_the_tournament_with_its_confirmed_players(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(DURING)

    assert _all(engine, ClashEntry) == []
    assert [row.user_id for row in _all(engine, EntryPlayer)] == [CAPTAIN]
    assert [row.user_id for row in _all(engine, MatchLineup)] == [CAPTAIN]


async def test_an_opponent_is_a_temporary_team_without_members_and_its_players_are_not_kept(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(DURING)

    with Session(engine) as session:
        [rival] = [team for team in session.exec(alive(Team)) if team.origin is TeamOrigin.CLASH_OPPONENT]
        assert rival.name == "Rivals"
        names = [entry.name for entry in session.exec(alive(TournamentEntry))]
    assert "Rivals (tier 3)" in names
    kept = repr(_all(engine, ClashBracket) + _all(engine, ClashTeam) + _all(engine, EntryPlayer) + _all(engine, MatchLineup))
    assert not any(puuid in kept for puuid in OPPONENT_PUUIDS)
    assert {row.riot_team_id for row in _all(engine, ClashTeam)} == {"MINE", "THEIRS"}


async def test_the_sync_makes_nothing_twice(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(DURING)
    await tracking.check(DURING + timedelta(minutes=10))

    assert (len(_all(engine, ClashBracket)), len(_all(engine, TournamentMatch)), len(_all(engine, TournamentEntry))) == (
        1,
        1,
        2,
    )


async def test_a_lost_team_plays_the_consolation_bracket_as_its_own_tournament(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, riot = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first, won=False)
    _team(riot, "OTHER", "Third Place", 4, OTHER_PUUIDS)
    _game(riot, "EUW1_2", 3, [puuid_of(CAPTAIN)], OTHER_PUUIDS, won=True)

    await tracking.check(DURING + timedelta(hours=3))

    brackets = _all(engine, ClashBracket)
    assert sorted(bracket.consolation for bracket in brackets) == [False, True]
    assert len({bracket.tournament_id for bracket in brackets}) == 2
    assert len(_all(engine, TournamentMatch)) == 2


async def test_the_tournament_finishes_once_the_day_is_over(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(AFTER)

    [tournament] = _all(engine, Tournament)
    assert tournament.status is TournamentStatus.FINISHED


async def test_the_bracket_actions_of_the_tournament_feature_refuse_a_clash_bracket(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)
    await tracking.check(DURING)

    with Session(engine) as session:
        [tournament] = session.exec(alive(Tournament))
        [match] = session.exec(alive(TournamentMatch))
        for action in (
            lambda: cancel(session, tournament),
            lambda: advance(session, match, Snowflake(CAPTAIN)),
            lambda: start(session, tournament, None),  # type: ignore[arg-type]
        ):
            with pytest.raises(Refused, match="Riot"):
                action()


async def test_the_board_lists_each_games_result_once_the_day_is_over(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    tracking, _ = await _played_one_game(engine, registrations, clash_discord, make_component_interaction, first)

    await tracking.check(AFTER)

    assert "Bracket round 1: **Zeri Mains** won against Rivals (tier 3)" in board_text(clash_discord)
    with Session(engine) as session:
        [bracket] = session.exec(alive(ClashBracket))
        registration = session.get(ClashRegistration, bracket.registration_id)
        day = session.get(ClashDay, bracket.day_id)
        assert registration is not None
        assert day is not None
        assert results_of(session, registration, day) == ["Bracket round 1: **Zeri Mains** won against Rivals (tier 3)"]
