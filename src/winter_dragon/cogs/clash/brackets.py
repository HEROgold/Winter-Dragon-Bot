"""Riot's Clash brackets, rebuilt as tournaments from the games the guild's players played.

The bot reads its members' Clash games from match-v5 and looks up each side's Riot team in clash-v1. Games that connect
teams make one bracket, and a team that already lost plays in the consolation bracket, which is its own. Each bracket is
a tournament the bot organises, so the guild reads it like any other. These tournaments are run by Riot, so the bracket
actions of the tournament feature refuse them.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
lazy from typing import TYPE_CHECKING, ClassVar

from sqlmodel import Field, Session, col, select
from wd_db.extension.lifecycle import LifecycleModel, Ownership, Through
lazy from wd_db.extension.lifecycle import alive, soft_delete, upsert

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.team.models import Team, TeamKind, TeamOrigin
lazy from winter_dragon.cogs.tournament.models import (
    EntryPlayer,
    MatchLineup,
    MatchPhase,
    TeamMode,
    Tournament,
    TournamentEntry,
    TournamentMatch,
    TournamentStatus,
)
lazy from winter_dragon.cogs.tournament.service import EXTERNAL_BRACKETS
lazy from winter_dragon.data_categories import DataCategory

from .registration import TEAM_SIZE, ClashEntry, ClashRegistration, Confirmation, listed_on
from .registration import players_of as entry_players


if TYPE_CHECKING:
    lazy from collections.abc import Iterable, Mapping, Sequence

    lazy from winter_dragon.cogs.riot.api import ClashTeam as RiotClashTeam
    lazy from winter_dragon.cogs.riot.api import Match
    lazy from winter_dragon.cogs.riot.client import RiotApi
    lazy from winter_dragon.cogs.riot.linking import LinkedAccount

    from .schedule import Clash, ClashDay


class ClashBracket(LifecycleModel, table=True):
    """A tournament the bot built from one Riot bracket of a Clash day."""

    ownership: ClassVar[Ownership] = Ownership(through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("tournament_id",)

    tournament_id: int = Field(foreign_key="tournament.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    consolation: bool = False
    """Whether this is the consolation bracket, which teams that lost play in."""


class ClashTeam(LifecycleModel, table=True):
    """What the bot knows of a Riot Clash team in one bracket: its Riot ID and tier. The PUUIDs of its players aren't kept."""

    ownership: ClassVar[Ownership] = Ownership(through=Through("bracket_id", ClashBracket))
    natural_key: ClassVar[tuple[str, ...]] = ("bracket_id", "team_id")

    bracket_id: int = Field(foreign_key="clashbracket.id", index=True)
    team_id: int = Field(foreign_key="team.id", index=True)
    riot_team_id: str = Field(index=True)
    tier: int = 0


DataCategory("Clash brackets", (ClashBracket, ClashTeam))

QUEUES = (700, 720)
"""The queue IDs of Clash games: Summoner's Rift, and ARAM."""


@dataclass(frozen=True)
class SeenTeam:
    """A Riot Clash team that played a game, as clash-v1 names it, and the PUUIDs of its players in that game."""

    riot_id: str
    name: str
    tier: int
    played: frozenset[str]


@dataclass(frozen=True)
class SeenGame:
    """One Clash game between two Riot teams."""

    match_id: str
    at: datetime
    first: SeenTeam
    second: SeenTeam
    winner: str
    """The Riot ID of the team that won."""

    @property
    def loser(self) -> str:
        """The Riot ID of the team that lost."""
        return self.second.riot_id if self.winner == self.first.riot_id else self.first.riot_id


@dataclass(frozen=True)
class BracketGames:
    """The games of one bracket, in the order they were played."""

    consolation: bool
    games: Sequence[SeenGame]

    @property
    def team_ids(self) -> set[str]:
        """The Riot IDs of the teams in the bracket."""
        return {team.riot_id for game in self.games for team in (game.first, game.second)}


def group_games(games: Iterable[SeenGame]) -> list[BracketGames]:
    """Group ``games`` into brackets: games that share a team and are both main or both consolation games.

    A game is a consolation game once either team lost an earlier game.
    """
    lost: set[str] = set()
    kinds: list[tuple[bool, SeenGame]] = []
    for game in sorted(games, key=lambda each: each.at):
        kinds.append((game.first.riot_id in lost or game.second.riot_id in lost, game))
        lost.add(game.loser)
    groups: list[tuple[bool, list[SeenGame]]] = []
    for consolation, game in kinds:
        ids = {game.first.riot_id, game.second.riot_id}
        joined = [group for group in groups if group[0] == consolation and ids & _ids_of(group[1])]
        if not joined:
            groups.append((consolation, [game]))
            continue
        head = joined[0]
        head[1].append(game)
        for other in joined[1:]:
            head[1].extend(other[1])
            groups.remove(other)
        head[1].sort(key=lambda each: each.at)
    return [BracketGames(consolation, games) for consolation, games in groups]


def _ids_of(games: Iterable[SeenGame]) -> set[str]:
    return {team.riot_id for game in games for team in (game.first, game.second)}


@dataclass
class Budget:
    """How many more accounts and teams one round may ask Riot about."""

    left: int

    def spend(self) -> bool:
        """Use one lookup; return whether any was left."""
        if self.left <= 0:
            return False
        self.left -= 1
        return True


async def _team_of(
    riot: RiotApi,
    day: ClashDay,
    puuids: Sequence[str],
    budget: Budget,
    cache: dict[str, RiotClashTeam | None],
) -> RiotClashTeam | None:
    """Return the Riot Clash team of ``day`` that one of ``puuids`` is on, trying at most two of them."""
    for puuid in puuids[:2]:
        if puuid in cache:
            if cache[puuid] is not None:
                return cache[puuid]
            continue
        if not budget.spend():
            return None
        players = await riot.clash_players(day.platform, puuid)
        found = None
        if not isinstance(players, RiotUnavailable):
            for player in players:
                if player.team_id is not None and budget.spend():
                    team = await riot.clash_team(day.platform, player.team_id)
                    if team is not None and not isinstance(team, RiotUnavailable) and team.tournament_id == day.riot_id:
                        found = team
                        break
        cache[puuid] = found
        if found is not None:
            return found
    return None


async def collect_games(
    riot: RiotApi,
    day: ClashDay,
    accounts: Iterable[LinkedAccount],
    budget: Budget,
) -> list[SeenGame]:
    """Read the Clash games of ``accounts`` on ``day`` and look up both Riot teams of each; return the games found."""
    matches = await _read_matches(riot, day, accounts, budget)
    cache: dict[str, RiotClashTeam | None] = {}
    games: list[SeenGame] = []
    for match in matches.values():
        sides: dict[int, list[str]] = {}
        wins: dict[int, bool] = {}
        for participant in match.info.participants:
            sides.setdefault(participant.team_id, []).append(participant.puuid)
            wins[participant.team_id] = participant.win
        if len(sides) != 2:  # noqa: PLR2004 - a game has two sides
            continue
        (side_a, puuids_a), (_, puuids_b) = sorted(sides.items())
        team_a = await _team_of(riot, day, puuids_a, budget, cache)
        team_b = await _team_of(riot, day, puuids_b, budget, cache)
        if team_a is None or team_b is None or team_a.id == team_b.id:
            continue
        first = SeenTeam(team_a.id, team_a.name, team_a.tier, frozenset(puuids_a))
        second = SeenTeam(team_b.id, team_b.name, team_b.tier, frozenset(puuids_b))
        winner = first.riot_id if wins[side_a] else second.riot_id
        games.append(SeenGame(match.metadata.match_id, match.info.game_creation, first, second, winner))
    return games


async def _read_matches(
    riot: RiotApi,
    day: ClashDay,
    accounts: Iterable[LinkedAccount],
    budget: Budget,
) -> dict[str, Match]:
    """Return the Clash matches the accounts played from an hour before ``day`` starts, by match ID."""
    matches: dict[str, Match] = {}
    for account in accounts:
        for queue in QUEUES:
            if not budget.spend():
                break
            ids = await riot.match_ids(
                account.platform,
                account.puuid,
                queue=queue,
                start_time=day.starts_at - timedelta(hours=1),
            )
            if isinstance(ids, RiotUnavailable):
                continue
            for match_id in ids:
                if match_id not in matches and budget.spend():
                    found = await riot.match(account.platform, match_id)
                    if found is not None and not isinstance(found, RiotUnavailable):
                        matches[match_id] = found
    return matches


def _is_clash_bracket(session: Session, tournament_id: int) -> str | None:
    found = session.exec(alive(ClashBracket).where(ClashBracket.tournament_id == tournament_id)).first()
    return None if found is None else "That bracket is Riot's Clash bracket. The bot only follows it; Riot runs it."


if _is_clash_bracket not in EXTERNAL_BRACKETS:
    EXTERNAL_BRACKETS.append(_is_clash_bracket)


DAY_LENGTH = timedelta(hours=10)
"""How long after it starts a Clash day is taken to last: its brackets finish by then."""
READ_FOR = timedelta(days=1)
"""How long after a day is over the bot still looks for its games."""


def window_of(day: ClashDay) -> tuple[datetime, datetime]:
    """Return when the bot reads the games of ``day``: from its start to a day after it is over."""
    return day.starts_at, day.starts_at + DAY_LENGTH + READ_FOR


def is_over(day: ClashDay, now: datetime) -> bool:
    """Whether ``day`` has run its course at ``now``."""
    return now >= day.starts_at + DAY_LENGTH


def is_followed(session: Session, registration: ClashRegistration, day: ClashDay, now: datetime) -> bool:
    """Whether the bot still reads the games of ``day``: it started, and its brackets aren't finished yet."""
    start, end = window_of(day)
    if day.cancelled or not start <= now < end:
        return False
    for bracket in _brackets_of(session, registration, day):
        tournament = session.get(Tournament, bracket.tournament_id)
        if tournament is not None and tournament.status is TournamentStatus.FINISHED:
            return False
    return True


def players_of(session: Session, registration: ClashRegistration, day: ClashDay) -> set[int]:
    """Return the members the games of ``day`` are read from: confirmed players of its entries and of its brackets."""
    users = {
        player.user_id
        for each in listed_on(session, registration, day)
        for player in each.players
        if player.confirmation is Confirmation.CONFIRMED
    }
    for bracket in _brackets_of(session, registration, day):
        entries = session.exec(alive(TournamentEntry).where(TournamentEntry.tournament_id == bracket.tournament_id))
        for entry in entries:
            users.update(row.user_id for row in session.exec(alive(EntryPlayer).where(EntryPlayer.entry_id == entry.id)))
    return users


def has_bracket(session: Session, registration: ClashRegistration, day: ClashDay) -> bool:
    """Whether a Riot bracket of ``day`` was built for ``registration``."""
    query = alive(ClashBracket).where(ClashBracket.registration_id == registration.id, ClashBracket.day_id == day.id)
    return session.exec(query).first() is not None


def _brackets_of(session: Session, registration: ClashRegistration, day: ClashDay) -> list[ClashBracket]:
    query = alive(ClashBracket).where(ClashBracket.registration_id == registration.id, ClashBracket.day_id == day.id)
    return list(session.exec(query.order_by(col(ClashBracket.id))))


def _teams_of(session: Session, bracket: ClashBracket) -> list[ClashTeam]:
    return list(session.exec(alive(ClashTeam).where(ClashTeam.bracket_id == bracket.id)))


def _entry_of(session: Session, bracket: ClashBracket, team: ClashTeam) -> TournamentEntry | None:
    query = alive(TournamentEntry).where(
        TournamentEntry.tournament_id == bracket.tournament_id,
        TournamentEntry.team_id == team.team_id,
    )
    return session.exec(query).first()


def sync_brackets(  # noqa: PLR0913 - the registration and day, what was seen, who plays, and who organises
    session: Session,
    registration: ClashRegistration,
    clash: Clash,
    day: ClashDay,
    found: Sequence[BracketGames],
    accounts: Mapping[str, LinkedAccount],
    organiser_id: int,
) -> bool:
    """Make a tournament of each bracket in ``found``, or bring the one made before up to date; return whether anything changed.

    ``accounts`` are the guild's linked accounts by PUUID, who are the players of the guild's teams.
    """
    changed = mark_played_together(session, registration, day, found, accounts)
    for group in found:
        bracket = _bracket_for(session, registration, clash, day, group, organiser_id)
        changed |= _sync_one(session, registration, day, bracket, group, accounts)
    return changed


def mark_played_together(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    found: Sequence[BracketGames],
    accounts: Mapping[str, LinkedAccount],
) -> bool:
    """Mark the drawn teams of ``day`` whose every member is on one side of a game in ``found``; return whether any was new.

    An entry that moved into a bracket is looked at too: its members may only meet in a later game.
    """
    sides = [
        {accounts[puuid].user_id for puuid in team.played if puuid in accounts}
        for group in found
        for game in group.games
        for team in (game.first, game.second)
    ]
    changed = False
    query = select(ClashEntry).where(ClashEntry.registration_id == registration.id, ClashEntry.day_id == day.id)
    for entry in session.exec(query):
        team = session.get(Team, entry.team_id)
        if entry.played_together or team is None or team.origin is not TeamOrigin.CLASH_POOL:
            continue
        users = {each.user_id for each in entry_players(session, entry) if each.confirmation is Confirmation.CONFIRMED}
        if users and any(users <= side for side in sides):
            entry.played_together = True
            session.add(entry)
            changed = True
    return changed


def _bracket_for(  # noqa: PLR0913 - the registration, day and group, and who organises a new tournament
    session: Session,
    registration: ClashRegistration,
    clash: Clash,
    day: ClashDay,
    group: BracketGames,
    organiser_id: int,
) -> ClashBracket:
    own = [
        bracket
        for bracket in _brackets_of(session, registration, day)
        if bracket.consolation == group.consolation
        and any(team.riot_team_id in group.team_ids for team in _teams_of(session, bracket))
    ]
    if not own:
        number = 1 + sum(each.consolation == group.consolation for each in _brackets_of(session, registration, day))
        label = "consolation bracket" if group.consolation else "bracket"
        tournament = Tournament(
            guild_id=registration.guild_id,
            organiser_id=organiser_id,
            name=f"{clash.title} day {clash.number_of(day)} {label} {number}"[:100],
            mode=TeamMode.CAPTAINS,
            team_size=TEAM_SIZE,
            status=TournamentStatus.RUNNING,
        )
        session.add(tournament)
        session.flush()
        bracket = ClashBracket(
            tournament_id=tournament.id or 0,
            day_id=day.id or 0,
            registration_id=registration.id or 0,
            consolation=group.consolation,
        )
        session.add(bracket)
        session.flush()
        return bracket
    head, *rest = own
    for other in rest:
        _merge(session, head, other)
    return head


def _merge(session: Session, into: ClashBracket, other: ClashBracket) -> None:
    """Move everything of the bracket ``other`` into ``into``, which Riot turned out to be the same bracket as."""
    for model in (TournamentEntry, TournamentMatch):
        for row in session.exec(alive(model).where(col(model.tournament_id) == other.tournament_id)):
            row.tournament_id = into.tournament_id
            session.add(row)
    for team in _teams_of(session, other):
        team.bracket_id = into.id or 0
        session.add(team)
    tournament = session.get(Tournament, other.tournament_id)
    soft_delete(session, other)
    if tournament is not None:
        soft_delete(session, tournament)
    session.flush()


def _sync_one(  # noqa: PLR0913 - the registration, day, bracket and group, and the guild's accounts
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    bracket: ClashBracket,
    group: BracketGames,
    accounts: Mapping[str, LinkedAccount],
) -> bool:
    changed = False
    entries: dict[str, TournamentEntry] = {}
    users: dict[str, list[int]] = {}
    seen = {team.riot_id: team for game in group.games for team in (game.first, game.second)}
    for riot_id, team in seen.items():
        entry, made = _ensure_entry(session, registration, day, bracket, team, accounts)
        entries[riot_id] = entry
        users[riot_id] = [account.user_id for puuid in team.played if (account := accounts.get(puuid)) is not None]
        changed |= made
    played_before: dict[str, int] = {}
    for game in group.games:
        a, b = entries[game.first.riot_id], entries[game.second.riot_id]
        round_ = max(played_before.get(game.first.riot_id, 0), played_before.get(game.second.riot_id, 0))
        played_before[game.first.riot_id] = played_before[game.second.riot_id] = round_ + 1
        changed |= _ensure_match(session, bracket, game, a, b, entries[game.winner], round_, users)
    return changed


def _ensure_entry(  # noqa: PLR0913 - the registration, day, bracket and team, and the guild's accounts
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    bracket: ClashBracket,
    team: SeenTeam,
    accounts: Mapping[str, LinkedAccount],
) -> tuple[TournamentEntry, bool]:
    """Return the entry of ``team`` in ``bracket``, made if it wasn't there yet, and whether it was made."""
    for known in _teams_of(session, bracket):
        if known.riot_team_id == team.riot_id:
            existing = _entry_of(session, bracket, known)
            if existing is not None:
                return existing, False
    guild_players = _guild_players(session, registration, day, team, accounts)
    users: list[int] = []
    if guild_players is None:
        stored = Team(name=team.name or "Opponent", kind=TeamKind.TEMPORARY, origin=TeamOrigin.CLASH_OPPONENT)
        session.add(stored)
        label = f"{team.name or 'Opponent'} (tier {team.tier})"
    else:
        stored, label, users = guild_players
    session.flush()
    entry = TournamentEntry(tournament_id=bracket.tournament_id, team_id=stored.id or 0, name=label[:100])
    session.add(entry)
    session.flush()
    session.add(ClashTeam(bracket_id=bracket.id or 0, team_id=stored.id or 0, riot_team_id=team.riot_id, tier=team.tier))
    if guild_players is not None:
        for user_id in users:
            upsert(session, EntryPlayer(entry_id=entry.id or 0, user_id=user_id))
    session.flush()
    return entry, True


def _guild_players(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    team: SeenTeam,
    accounts: Mapping[str, LinkedAccount],
) -> tuple[Team, str, list[int]] | None:
    """Return the guild's team that played as ``team``, its entry name and confirmed players; ``None`` for an opponent.

    The Clash entry of the guild's team moves into the bracket: it is soft-deleted, and its confirmed players are listed
    in the tournament entry. A team that was moved before is found again through its earlier bracket.
    """
    mine = {account.id for puuid, account in accounts.items() if puuid in team.played}
    for listed in listed_on(session, registration, day):
        confirmed = [player for player in listed.players if player.confirmation is Confirmation.CONFIRMED]
        if any(player.account_id in mine for player in confirmed):
            soft_delete(session, listed.entry)
            return listed.team, listed.team.name, [player.user_id for player in confirmed]
    for bracket in _brackets_of(session, registration, day):
        for known in _teams_of(session, bracket):
            if known.riot_team_id != team.riot_id:
                continue
            stored = session.get(Team, known.team_id)
            entry = _entry_of(session, bracket, known)
            if stored is None or entry is None or stored.origin is TeamOrigin.CLASH_OPPONENT:
                return None
            players = list(session.exec(alive(EntryPlayer).where(EntryPlayer.entry_id == entry.id)))
            return stored, stored.name, [player.user_id for player in players]
    return None


def _ensure_match(  # noqa: PLR0913 - the bracket, the game, its two entries and winner, its round, and who played
    session: Session,
    bracket: ClashBracket,
    game: SeenGame,
    first: TournamentEntry,
    second: TournamentEntry,
    winner: TournamentEntry,
    round_: int,
    users: Mapping[str, Sequence[int]],
) -> bool:
    """Record ``game`` as a decided match between ``first`` and ``second``; return whether it was new."""
    pair = {first.id, second.id}
    for existing in session.exec(alive(TournamentMatch).where(TournamentMatch.tournament_id == bracket.tournament_id)):
        if {existing.entry_a_id, existing.entry_b_id} == pair:
            return False
    slot = sum(
        1
        for each in session.exec(
            alive(TournamentMatch).where(
                TournamentMatch.tournament_id == bracket.tournament_id,
                TournamentMatch.round == round_,
            ),
        )
    )
    match = TournamentMatch(
        tournament_id=bracket.tournament_id,
        round=round_,
        slot=slot,
        entry_a_id=first.id,
        entry_b_id=second.id,
        phase=MatchPhase.FINISHED,
        winner_id=winner.id,
        decided_at=game.at,
    )
    session.add(match)
    session.flush()
    for entry, riot_id in ((first, game.first.riot_id), (second, game.second.riot_id)):
        guild_team = session.get(Team, entry.team_id)
        if guild_team is not None and guild_team.origin is not TeamOrigin.CLASH_OPPONENT:
            for user_id in users.get(riot_id, ()):
                upsert(session, MatchLineup(match_id=match.id or 0, entry_id=entry.id or 0, user_id=user_id))
    return True


def finish_over(session: Session, registration: ClashRegistration, day: ClashDay) -> bool:
    """Mark the tournaments of ``day`` finished; return whether any changed."""
    changed = False
    for bracket in _brackets_of(session, registration, day):
        tournament = session.get(Tournament, bracket.tournament_id)
        if tournament is not None and tournament.status is TournamentStatus.RUNNING:
            tournament.status = TournamentStatus.FINISHED
            session.add(tournament)
            changed = True
    return changed


def results_of(session: Session, registration: ClashRegistration, day: ClashDay) -> list[str]:
    """Return each guild team's run on ``day``, game by game, for the results on the board."""
    lines: list[str] = []
    for bracket in _brackets_of(session, registration, day):
        entries = {
            entry.id: entry
            for entry in session.exec(alive(TournamentEntry).where(TournamentEntry.tournament_id == bracket.tournament_id))
        }
        opponents = {
            entry.id
            for entry in entries.values()
            if (team := session.get(Team, entry.team_id)) is not None and team.origin is TeamOrigin.CLASH_OPPONENT
        }
        kind = "Consolation" if bracket.consolation else "Bracket"
        matches = session.exec(
            alive(TournamentMatch)
            .where(TournamentMatch.tournament_id == bracket.tournament_id)
            .order_by(col(TournamentMatch.round), col(TournamentMatch.slot)),
        )
        for match in matches:
            for mine, other in ((match.entry_a_id, match.entry_b_id), (match.entry_b_id, match.entry_a_id)):
                if mine in opponents or mine not in entries or other not in entries:
                    continue
                verdict = "won against" if match.winner_id == mine else "lost to"
                lines.append(f"{kind} round {match.round + 1}: **{entries[mine].name}** {verdict} {entries[other].name}")
    return lines
