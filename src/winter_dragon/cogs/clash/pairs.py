"""Pair results: how often two linked members won games they played in one team, kept per queue and nothing else.

The bot reads the latest games of every linked account in a fixed order, Clash first, then Ranked 5s, Flex and Solo/Duo.
A game with two or more linked members on one side adds to the result of each pair of them. The result is a count of
games and a count of wins. No match ID, PUUID or game time is kept, so the games are fetched again each round and the
totals replace the old ones: they cover the latest games Riot still lists, not every game ever played. The bot computes
no rating, MMR or ladder from them.
"""

from enum import StrEnum
from itertools import combinations
lazy from typing import TYPE_CHECKING, ClassVar, override

from sqlalchemy import BigInteger
from sqlmodel import Field, Session, col
from wd_db.extension.lifecycle import LifecycleModel, Ownership
lazy from wd_db.extension.lifecycle import DELETED_MEMBER, alive, soft_delete

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.config import CogConfig
lazy from winter_dragon.data_categories import DataCategory
lazy from winter_dragon.member_hidden import MemberHiddenHook


if TYPE_CHECKING:
    lazy from collections.abc import Collection, Iterable, Mapping, Sequence

    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.api import Match
    lazy from winter_dragon.cogs.riot.client import RiotApi
    lazy from winter_dragon.cogs.riot.linking import LinkedAccount

    from .brackets import Budget


class PairQueue(StrEnum):
    """The queues pair results are kept for, in the order they are collected."""

    CLASH = "clash"
    RANKED_5S = "ranked_5s"
    FLEX = "flex"
    SOLO_DUO = "solo_duo"


FLEX_QUEUE = 440
SOLO_DUO_QUEUE = 420
CLASH_QUEUES = (700, 720)
"""Clash on Summoner's Rift and ARAM."""


class PairSettings:
    """Settings for collecting pair results, in the ``cogs.ini`` section."""

    check_hours = CogConfig(6)
    """Hours between two collection rounds."""
    max_lookups = CogConfig(100)
    """The most Riot calls one round makes, so it stays under the key's rate limit."""
    games_per_queue = CogConfig(50)
    """How many of an account's latest games per queue one round reads (Riot allows up to 100)."""
    members_per_round = CogConfig(20)
    """How many members' game lists one round reads; the next round reads the next members, so each gets a turn."""
    ranked_5s_queue = CogConfig(0)
    """The queue ID of Ranked 5s, which Riot doesn't publish; 0 skips the queue until it is set."""


def queue_ids(queue: PairQueue) -> tuple[int, ...]:
    """Return the Riot queue IDs ``queue`` stands for; none for Ranked 5s while no ID is configured."""
    match queue:
        case PairQueue.CLASH:
            return CLASH_QUEUES
        case PairQueue.RANKED_5S:
            return (PairSettings.ranked_5s_queue,) if PairSettings.ranked_5s_queue else ()
        case PairQueue.FLEX:
            return (FLEX_QUEUE,)
        case PairQueue.SOLO_DUO:
            return (SOLO_DUO_QUEUE,)


class PairResult(LifecycleModel, table=True):
    """Games two members won or lost together in one queue. ``user_a`` is the smaller ID of the two.

    A member deleting the result sets their side to :data:`~wd_db.extension.lifecycle.DELETED_MEMBER` and leaves the row
    for the other member. Once both sides are gone the row is deleted.
    """

    ownership: ClassVar[Ownership] = Ownership()
    anonymised: ClassVar[tuple[str, ...]] = ("user_a", "user_b")

    user_a: int = Field(sa_type=BigInteger, index=True)
    user_b: int = Field(sa_type=BigInteger, index=True)
    queue: PairQueue
    games: int = 0
    """The games both played on one side."""
    wins: int = 0
    """How many of those games their side won."""


class CollectionOptOut(LifecycleModel, table=True):
    """A member who turned pair collection off. Deleting the row turns it back on."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id")
    natural_key: ClassVar[tuple[str, ...]] = ("user_id",)

    user_id: int = Field(sa_type=BigInteger)


class OfficialRank(LifecycleModel, table=True):
    """The tier and division Riot lists a member at in ranked, as league-v4 names them. It is not a rating the bot computes."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id")
    natural_key: ClassVar[tuple[str, ...]] = ("user_id",)

    user_id: int = Field(sa_type=BigInteger)
    tier: str
    """Riot's tier, such as ``GOLD``."""
    division: str = ""
    """Riot's division, such as ``II``; empty from Master up."""


TIERS = ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER")
DIVISIONS = ("IV", "III", "II", "I")
SOLO_DUO_LEAGUE = "RANKED_SOLO_5x5"
STEPS_PER_TIER = len(DIVISIONS)


def rank_step(tier: str, division: str) -> int | None:
    """Return the ladder step of ``tier`` and ``division``, only to tell how far two ranks are apart."""
    if tier not in TIERS:
        return None
    return TIERS.index(tier) * STEPS_PER_TIER + (DIVISIONS.index(division) if division in DIVISIONS else 0)


DataCategory(
    "Clash player data",
    (PairResult, CollectionOptOut, OfficialRank),
    note=(
        "Winter Dragon counts the games you and other linked members won together, per queue, to place teams. "
        "Deleting this data doesn't stop the collection; turn it off on the Riot accounts page."
    ),
    link="/profile/riot",
)

type PairKey = tuple[int, int, PairQueue]
type Tally = tuple[int, int]
"""Games and wins."""


def opted_out(session: Session) -> set[int]:
    """Return the members who turned collection off."""
    return {row.user_id for row in session.exec(alive(CollectionOptOut))}


def opt_out(session: Session, user_id: int) -> None:
    """Turn collection off for ``user_id``; their earlier results stay until they delete them."""
    if user_id not in opted_out(session):
        session.add(CollectionOptOut(user_id=user_id))
        session.flush()


def opt_in(session: Session, user_id: int) -> None:
    """Turn collection back on for ``user_id``."""
    for row in session.exec(alive(CollectionOptOut).where(CollectionOptOut.user_id == user_id)):
        soft_delete(session, row)
    session.flush()


async def _games_of(
    riot: RiotApi,
    account: LinkedAccount,
    queue: PairQueue,
    seen: dict[str, Match],
    budget: Budget,
) -> dict[str, Match]:
    """Read the latest games of ``account`` in ``queue`` that weren't read yet; return those, by match ID."""
    fresh: dict[str, Match] = {}
    for queue_id in queue_ids(queue):
        if not budget.spend():
            break
        ids = await riot.match_ids(account.platform, account.puuid, queue=queue_id, count=PairSettings.games_per_queue)
        if isinstance(ids, RiotUnavailable):
            continue
        for match_id in ids:
            if match_id in seen or match_id in fresh or not budget.spend():
                continue
            found = await riot.match(account.platform, match_id)
            if found is not None and not isinstance(found, RiotUnavailable):
                fresh[match_id] = found
    return fresh


def _pairs_in(match: Match, users: Mapping[str, int]) -> Iterable[tuple[tuple[int, int], bool]]:
    """Yield each pair of linked members who were on one side of ``match``, with whether that side won."""
    sides: dict[int, tuple[set[int], bool]] = {}
    for participant in match.info.participants:
        user = users.get(participant.puuid)
        if user is not None:
            sides.setdefault(participant.team_id, (set(), participant.win))[0].add(user)
    for members, won in sides.values():
        for pair in combinations(sorted(members), 2):
            yield pair, won


async def collect_pairs(
    riot: RiotApi,
    accounts: Sequence[LinkedAccount],
    budget: Budget,
    skipped: Collection[int],
    reading: Collection[int] | None = None,
) -> dict[PairKey, Tally]:
    """Read the latest games of ``accounts`` in each queue's turn and count the pairs; members in ``skipped`` are left out.

    Only the members in ``reading`` have their game lists read (everyone by default), but every member not skipped is
    recognised in those games. A game is read once, however many members played it. Counting stops when ``budget`` is spent.
    """
    known = [account for account in accounts if account.user_id not in skipped]
    users = {account.puuid: account.user_id for account in known}
    wanted = [account for account in known if reading is None or account.user_id in reading]
    totals: dict[PairKey, Tally] = {}
    for queue in PairQueue:
        seen: dict[str, Match] = {}
        for account in wanted:
            seen.update(await _games_of(riot, account, queue, seen, budget))
        for match in seen.values():
            for (a, b), won in _pairs_in(match, users):
                games, wins = totals.get((a, b, queue), (0, 0))
                totals[a, b, queue] = (games + 1, wins + int(won))
    return totals


def store_pairs(session: Session, totals: Mapping[PairKey, Tally]) -> bool:
    """Replace the stored totals of the pairs in ``totals`` with them; return whether anything changed."""
    changed = False
    for (a, b, queue), (games, wins) in totals.items():
        row = session.exec(
            alive(PairResult).where(PairResult.user_a == a, PairResult.user_b == b, PairResult.queue == queue),
        ).first()
        if row is None:
            session.add(PairResult(user_a=a, user_b=b, queue=queue, games=games, wins=wins))
            changed = True
        elif (row.games, row.wins) != (games, wins):
            row.games, row.wins = games, wins
            session.add(row)
            changed = True
    session.flush()
    return changed


async def collect_ranks(
    riot: RiotApi,
    accounts: Sequence[LinkedAccount],
    budget: Budget,
    reading: Collection[int],
) -> dict[int, tuple[str, str]]:
    """Read the ranked solo/duo tier and division of the members in ``reading``; return the best of each, by member.

    A member without a ranked entry in any account is left out.
    """
    best: dict[int, tuple[int, tuple[str, str]]] = {}
    for account in accounts:
        if account.user_id not in reading or not budget.spend():
            continue
        entries = await riot.league_entries(account.platform, account.puuid)
        if isinstance(entries, RiotUnavailable):
            continue
        for entry in entries:
            step = rank_step(entry.tier, entry.rank) if entry.queue_type == SOLO_DUO_LEAGUE else None
            if step is not None and (account.user_id not in best or step > best[account.user_id][0]):
                best[account.user_id] = (step, (entry.tier, entry.rank))
    return {user: rank for user, (_, rank) in best.items()}


def store_ranks(session: Session, ranks: Mapping[int, tuple[str, str]]) -> bool:
    """Replace the stored ranks of the members in ``ranks``; return whether anything changed."""
    changed = False
    for user_id, (tier, division) in ranks.items():
        row = session.exec(alive(OfficialRank).where(OfficialRank.user_id == user_id)).first()
        if row is None:
            session.add(OfficialRank(user_id=user_id, tier=tier, division=division))
            changed = True
        elif (row.tier, row.division) != (tier, division):
            row.tier, row.division = tier, division
            session.add(row)
            changed = True
    session.flush()
    return changed


def ranks_of(session: Session, users: Collection[int]) -> dict[int, int]:
    """Return the ladder step of each of ``users`` Riot lists a rank for."""
    steps: dict[int, int] = {}
    for row in session.exec(alive(OfficialRank).where(col(OfficialRank.user_id).in_(users))):
        step = rank_step(row.tier, row.division)
        if step is not None:
            steps[row.user_id] = step
    return steps


def pair_totals(session: Session, users: Collection[int]) -> dict[tuple[int, int], Tally]:
    """Return the games and wins of each pair among ``users``, over all queues, by the smaller ID first."""
    totals: dict[tuple[int, int], Tally] = {}
    wanted = col(PairResult.user_a).in_(users), col(PairResult.user_b).in_(users)
    for row in session.exec(alive(PairResult).where(*wanted)):
        games, wins = totals.get((row.user_a, row.user_b), (0, 0))
        totals[row.user_a, row.user_b] = (games + row.games, wins + row.wins)
    return totals


def results_with(session: Session, user_id: int, others: Iterable[int]) -> dict[int, Tally]:
    """Return the games and wins ``user_id`` has with each of ``others``, over all queues; pairs without games are left out."""
    wanted = set(others) - {user_id}
    found: dict[int, Tally] = {}
    query = alive(PairResult).where((PairResult.user_a == user_id) | (PairResult.user_b == user_id))
    for row in session.exec(query):
        other = row.user_b if row.user_a == user_id else row.user_a
        if other in wanted:
            games, wins = found.get(other, (0, 0))
            found[other] = (games + row.games, wins + row.wins)
    return found


def _other_side_gone(row: PairResult, member_id: int) -> bool:
    return (row.user_a == member_id and row.user_b == DELETED_MEMBER) or (
        row.user_b == member_id and row.user_a == DELETED_MEMBER
    )


class DeleteEmptiedPairs(MemberHiddenHook):
    """A pair result whose other member already deleted it is deleted with this member's side, not kept anonymously."""

    tables = (PairResult,)

    @classmethod
    @override
    def on_member_hidden(cls, session: Session, member_id: Snowflake) -> None:
        """Delete the pair results the member ``member_id`` shares with someone who deleted theirs."""
        rows = session.exec(
            alive(PairResult).where((PairResult.user_a == int(member_id)) | (PairResult.user_b == int(member_id))),
        )
        for row in rows:
            if _other_side_gone(row, int(member_id)):
                soft_delete(session, row)

    @classmethod
    @override
    def on_rows_hidden(
        cls,
        session: Session,
        member_id: Snowflake,
        model: type[LifecycleModel],
        ids: Collection[int],
    ) -> set[int]:
        """Delete the chosen pair results whose other side is gone; the rest are anonymised as usual."""
        if model.__table__.name != PairResult.__table__.name:
            return set()
        gone: set[int] = set()
        for row in session.exec(alive(PairResult).where(col(PairResult.id).in_(ids))):
            if _other_side_gone(row, int(member_id)):
                soft_delete(session, row)
                gone.add(row.id or 0)
        return gone
