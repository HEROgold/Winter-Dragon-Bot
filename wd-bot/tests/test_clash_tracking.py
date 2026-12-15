"""Unit tests: following members' Clash teams in the client, client-first entries and the lock-in reminder (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import alive
from wd_discord.testing import RecordingClient, member_json

from winter_dragon.cogs.clash.registration import ClashEntry, ClashEntryPlayer, Confirmation
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.settings import Posting, change_settings
from winter_dragon.cogs.clash.testing import (
    CAPTAIN,
    CHANNEL,
    GUILD,
    LOCK_IN_ONE,
    NOW,
    SECOND,
    board_text,
    click,
    entered,
    labels,
    link,
    make_team,
    posted,
    puuid_of,
    texts,
)
from winter_dragon.cogs.clash.tracking import TrackingSettings
from winter_dragon.cogs.clash.tracking_cog import ClashTracking
from winter_dragon.cogs.riot.api import ClashPlayer, ClashTeam
from winter_dragon.cogs.riot.linking import LinkedAccount
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.riot.testing import FakeRiotClient
from winter_dragon.cogs.team.models import Team, TeamOrigin


if TYPE_CHECKING:
    from conftest import ComponentInteractionFactory
    from sqlalchemy import Engine

DAY_ONE_RIOT_ID = 101
"""The Riot tournament ID of the test Clash's first day."""


class CountingRiot(FakeRiotClient):
    """A fake Riot that counts how many accounts were asked about their Clash team."""

    asked: int = 0

    async def clash_players(self, platform: Platform, puuid: str) -> list[ClashPlayer]:  # type: ignore[override]
        """Count the question, then answer it."""
        self.asked += 1
        return await super().clash_players(platform, puuid)  # type: ignore[return-value]


def _on_riot_team(
    riot: FakeRiotClient, team_id: str, tournament: int, members: dict[int, str], name: str = "Riot Team"
) -> None:
    """Put the members, given as user ID and account name, on one Riot Clash team of ``tournament``."""
    puuids = [puuid_of(user, name=account) for user, account in members.items()]
    players = [ClashPlayer(puuid=puuid, team_id=team_id) for puuid in puuids]
    riot.teams[team_id] = ClashTeam(id=team_id, tournament_id=tournament, name=name, players=players)
    for puuid in puuids:
        riot.clash_players_by_puuid[puuid] = [ClashPlayer(puuid=puuid, team_id=team_id)]


def _members(engine: Engine, client: RecordingClient) -> None:
    """Make every member with a linked account a member of the guild, as far as Discord answers."""
    with Session(engine) as session:
        users = {account.user_id for account in session.exec(alive(LinkedAccount))}
    for user in users:
        client.reply("GET", f"/guilds/{GUILD}/members/{user}", member_json())


def _tracking(engine: Engine, client: RecordingClient, riot: FakeRiotClient) -> ClashTracking:
    _members(engine, client)
    with Session(engine) as session:
        change_settings(session, GUILD, tracking_enabled=True)
        session.commit()
    cog = detached_cog(ClashTracking, engine=engine, client=client)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    return cog


def _players(engine: Engine) -> dict[int, ClashEntryPlayer]:
    with Session(engine) as session:
        return {row.user_id: row for row in session.exec(alive(ClashEntryPlayer))}


async def test_members_on_the_riot_team_are_marked_in_the_client(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    link(engine, SECOND, name="Second")
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _on_riot_team(riot, "T1", DAY_ONE_RIOT_ID, {CAPTAIN: "Player"})
    tracking = _tracking(engine, clash_discord, riot)

    await tracking.check(NOW)

    players = _players(engine)
    assert (players[CAPTAIN].in_client, players[SECOND].in_client) == (True, False)
    assert "<@3> Waiting for an answer (in the client)" in board_text(clash_discord)

    _on_riot_team(riot, "T1", DAY_ONE_RIOT_ID, {CAPTAIN: "Player", SECOND: "Second"})
    await tracking.check(NOW + timedelta(minutes=10))

    assert all(player.in_client for player in _players(engine).values())


async def test_a_riot_team_of_another_day_is_ignored(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    riot = FakeRiotClient()
    _on_riot_team(riot, "T1", 102, {CAPTAIN: "Player"})

    await _tracking(engine, clash_discord, riot).check(NOW)

    assert _players(engine)[CAPTAIN].in_client is False


async def test_a_team_made_in_the_client_first_gets_an_entry(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    for user in (10, 11):
        link(engine, user, name=f"Pool{user}")
    _members(engine, clash_discord)
    await posted(registrations)
    riot = FakeRiotClient()
    _on_riot_team(riot, "T2", DAY_ONE_RIOT_ID, {10: "Pool10", 11: "Pool11"}, name="Zeri Fans")

    await _tracking(engine, clash_discord, riot).check(NOW)

    players = _players(engine)
    assert {user: (row.confirmation, row.in_client) for user, row in players.items()} == {
        10: (Confirmation.CONFIRMED, True),
        11: (Confirmation.CONFIRMED, True),
    }
    with Session(engine) as session:
        [entry] = session.exec(alive(ClashEntry))
        team = session.get(Team, entry.team_id)
        assert team is not None
        assert (team.name, team.origin) == ("Zeri Fans", TeamOrigin.CLIENT_FIRST)
    assert "Zeri Fans" in board_text(clash_discord)


async def test_a_lone_linked_member_on_a_riot_team_is_shown_only_when_they_joined_the_pool(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    for user in (10, 11):
        link(engine, user, name=f"Pool{user}")
    _members(engine, clash_discord)
    await posted(registrations)
    riot = FakeRiotClient()
    _on_riot_team(riot, "T2", DAY_ONE_RIOT_ID, {10: "Pool10"})
    _on_riot_team(riot, "T3", DAY_ONE_RIOT_ID, {11: "Pool11"})
    await click(registrations, ClashRegistrations.pool_button, make_component_interaction, 11, first)

    await _tracking(engine, clash_discord, riot).check(NOW)

    assert set(_players(engine)) == {11}


async def test_the_reminder_names_captains_of_ready_and_short_teams_once(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
) -> None:
    first, _ = clash_days
    ready_members = [20, 21, 22, 23, 24]
    for user in ready_members:
        link(engine, user, name=f"Ready{user}")
    link(engine, SECOND, name="Second")
    _members(engine, clash_discord)
    ready_team = make_team(engine, *ready_members)
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN, SECOND)
    await click(registrations, ClashRegistrations.enter_pick, make_component_interaction, 20, first, [str(ready_team)])
    riot = FakeRiotClient()
    _on_riot_team(riot, "R", DAY_ONE_RIOT_ID, {user: f"Ready{user}" for user in ready_members})
    _on_riot_team(riot, "S", DAY_ONE_RIOT_ID, {CAPTAIN: "Player", SECOND: "Second"})
    tracking = _tracking(engine, clash_discord, riot)

    await tracking.check(LOCK_IN_ONE - timedelta(hours=2))
    assert len(clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")) == 1

    await tracking.check(LOCK_IN_ONE - timedelta(minutes=30))
    await tracking.check(LOCK_IN_ONE - timedelta(minutes=20))

    posts = clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")
    assert len(posts) == 2
    text = texts(posts[1].json["components"][0]["components"])
    assert "Ready: <@20>" in text
    assert "Still short" in text
    assert "<@3> (Zeri Mains, 2/5 in the client)" in text


async def test_a_round_asks_riot_about_no_more_accounts_than_its_limit(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
    make_component_interaction: ComponentInteractionFactory,
    monkeypatch: object,
) -> None:
    first, _ = clash_days
    await entered(engine, registrations, make_component_interaction, first, CAPTAIN)
    for user in (10, 11, 12, 13):
        link(engine, user, name=f"Pool{user}")
    monkeypatch.setattr(TrackingSettings, "max_lookups", 2)  # type: ignore[attr-defined]
    riot = CountingRiot()

    await _tracking(engine, clash_discord, riot).check(NOW)

    assert riot.asked == 2


async def test_nothing_is_asked_with_tracking_off(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    await posted(registrations)
    riot = CountingRiot()
    tracking = _tracking(engine, clash_discord, riot)
    with Session(engine) as session:
        change_settings(session, GUILD, tracking_enabled=False)
        session.commit()

    await tracking.check(NOW)

    assert riot.asked == 0


async def test_a_guild_with_only_tracking_gets_a_board_without_answer_buttons(
    engine: Engine,
    registrations: ClashRegistrations,
    clash_discord: RecordingClient,
    clash_days: tuple[int, int],
) -> None:
    with Session(engine) as session:
        change_settings(session, GUILD, posting=Posting.OFF, tracking_enabled=True)
        session.commit()

    await posted(registrations)

    [post] = clash_discord.requests_to("POST", f"/channels/{CHANNEL}/messages")
    assert labels(post.json["components"][0]["components"]) == []
