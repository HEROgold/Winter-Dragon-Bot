"""The clash pool: members without a team join a Clash day alone, and the draw places them into teams.

A pool member joins with the linked account they play on, which has to play in the day's region, so a member is only
ever placed with members of their own region. At the deadline a team with more than five confirmed members keeps five and
leaves the rest to the draw. The draw fills the open spots of teams that captains entered, then makes new teams of five
from whoever is left, and one shorter team from the last two to four. A member still left is on the bench. The member
who sat out the most Clash weeks in a row is placed first.
"""

from dataclasses import dataclass
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field, Session, col
from wd_db.extension.lifecycle import LifecycleModel, Ownership, Through
lazy from wd_db.extension.lifecycle import alive, soft_delete, upsert
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.cogs.team.models import Team, TeamOrigin
lazy from winter_dragon.cogs.team.service import create_temporary_teams
lazy from winter_dragon.data_categories import DataCategory

from .pairs import pair_totals, ranks_of
from .registration import (
    TEAM_SIZE,
    ClashEntry,
    ClashEntryPlayer,
    ClashRegistration,
    Confirmation,
    deadline_of,
    listed_on,
    listing_of,
    players_of,
)
from .schedule import ClashDay
from .settings import PlacementRule, PlacementStrategy


if TYPE_CHECKING:
    from datetime import datetime
    lazy from collections.abc import Iterable, Mapping, Sequence

    from .registration import Listed
    from .settings import GuildClashSettings


class ClashPoolMember(LifecycleModel, table=True):
    """A member waiting in the pool of one Clash day, with the linked account they play on."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id", through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("registration_id", "day_id", "user_id")

    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    user_id: int = Field(sa_type=BigInteger, index=True)
    account_id: int | None = Field(default=None, foreign_key="linkedaccount.id")
    left_entry_id: int | None = Field(default=None, foreign_key="clashentry.id")
    """The entry of the member's own team, when it had more than five members and they got no spot in it."""


class ClashDraw(LifecycleModel, table=True):
    """Marks a Clash day of a registration as drawn: its pool was placed, and what is left is the bench."""

    ownership: ClassVar[Ownership] = Ownership(through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("registration_id", "day_id")

    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    approved: bool = True
    """Whether the placement stands; ``False`` while an organiser still has to approve a proposal."""


class ClashGaveUp(LifecycleModel, table=True):
    """A captain who gave up their spot on a Clash day to someone who sat out longer; it counts as sitting the day out."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id", through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("registration_id", "day_id", "user_id")

    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    user_id: int = Field(sa_type=BigInteger, index=True)


DataCategory("Clash pool", (ClashPoolMember, ClashGaveUp))


@dataclass(frozen=True)
class Candidate:
    """A member the draw places, and the account they play on."""

    user_id: int
    account_id: int | None


def pool_of(session: Session, registration: ClashRegistration, day: ClashDay) -> list[ClashPoolMember]:
    """Return the members in the pool of ``day``, in the order they joined."""
    query = alive(ClashPoolMember).where(
        ClashPoolMember.registration_id == registration.id,
        ClashPoolMember.day_id == day.id,
    )
    return list(session.exec(query.order_by(col(ClashPoolMember.id))))


def pool_member(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> ClashPoolMember | None:
    """Return the pool place of ``user_id`` on ``day``, if they have one."""
    return next((each for each in pool_of(session, registration, day) if each.user_id == user_id), None)


def draw_of(session: Session, registration: ClashRegistration, day: ClashDay) -> ClashDraw | None:
    """Return the draw of ``day``, if it was done."""
    query = alive(ClashDraw).where(ClashDraw.registration_id == registration.id, ClashDraw.day_id == day.id)
    return session.exec(query).first()


def is_drawn(session: Session, registration: ClashRegistration, day: ClashDay) -> bool:
    """Whether the pool of ``day`` was drawn already."""
    return draw_of(session, registration, day) is not None


def is_in_team(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> bool:
    """Whether an entry of ``registration`` on ``day`` lists ``user_id``."""
    return listing_of(session, registration, day, user_id) is not None


def join_pool(  # noqa: PLR0913 - who joins which day of the registration with which account, and the clock
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    user_id: int,
    account_id: int,
    settings: GuildClashSettings,
    now: datetime,
) -> None:
    """Put ``user_id`` in the pool of ``day``, playing on ``account_id``.

    Raises:
        Refused: the day is called off or past its deadline, was drawn already, or a team lists the member.

    """
    from wd_errors import Refused  # noqa: PLC0415

    from .registration import require_answerable  # noqa: PLC0415

    require_answerable(day, settings, now)
    if is_drawn(session, registration, day):
        msg = "The draw for that Clash day is done."
        raise Refused(msg)
    if is_in_team(session, registration, day, user_id):
        msg = "You're already in a team for that Clash day."
        raise Refused(msg)
    upsert(
        session,
        ClashPoolMember(registration_id=registration.id or 0, day_id=day.id or 0, user_id=user_id, account_id=account_id),
        lambda row: setattr(row, "account_id", account_id),
    )
    forget_gave_up(session, registration, day, user_id)


def forget_gave_up(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> None:
    """Drop that ``user_id`` gave up their spot on ``day``, as they play after all."""
    given = alive(ClashGaveUp).where(
        ClashGaveUp.registration_id == registration.id,
        ClashGaveUp.day_id == day.id,
        ClashGaveUp.user_id == user_id,
    )
    for row in session.exec(given):
        soft_delete(session, row)


def leave_pool(session: Session, member: ClashPoolMember) -> None:
    """Take ``member`` out of the pool."""
    soft_delete(session, member)


def bench_count(session: Session, user_id: int, before: datetime) -> int:
    """Return how many Clash weeks before ``before`` the member sat on the bench since they last played.

    A week counts when a drawn day had the member in its pool and gave them no place, or placed them in a drawn team short
    of five that didn't play together; see :func:`sat_out_together`. So does a week they gave up their
    spot. Playing in any team resets the count, so the newest weeks are read first and the count stops at the first one
    the member played. An abandoned Clash counts as neither, as if the guild never had it.
    """
    ignored = {row.id for row in session.exec(alive(ClashRegistration).where(col(ClashRegistration.abandoned)))}
    gave_up = session.exec(alive(ClashGaveUp).where(ClashGaveUp.user_id == user_id))
    played: set[int] = set()
    benched = {row.day_id for row in gave_up if row.registration_id not in ignored}
    for player in session.exec(
        alive(ClashEntryPlayer).where(
            ClashEntryPlayer.user_id == user_id,
            ClashEntryPlayer.confirmation == Confirmation.CONFIRMED,
        ),
    ):
        # An entry is soft-deleted once Riot's bracket takes it over, but its players stay: they played.
        entry = session.get(ClashEntry, player.entry_id)
        if entry is not None and entry.registration_id not in ignored:
            (benched if sat_out_together(session, entry) else played).add(entry.day_id)
    for pooled in session.exec(alive(ClashPoolMember).where(ClashPoolMember.user_id == user_id)):
        drawn = alive(ClashDraw).where(
            ClashDraw.registration_id == pooled.registration_id,
            ClashDraw.day_id == pooled.day_id,
        )
        if pooled.registration_id not in ignored and session.exec(drawn).first() is not None:
            benched.add(pooled.day_id)
    days = [day for day in session.exec(alive(ClashDay)) if day.id in played | benched and day.starts_at < before]
    count = 0
    for day in sorted(days, key=lambda each: each.starts_at, reverse=True):
        if day.id in played:
            break
        count += 1
    return count


def sat_out_together(session: Session, entry: ClashEntry) -> bool:
    """Whether the members of ``entry`` count as benched: a drawn team short of five that Riot never saw play together."""
    if entry.played_together:
        return False
    team = session.get(Team, entry.team_id)
    if team is None or team.origin is not TeamOrigin.CLASH_POOL:
        return False
    return sum(player.confirmation is Confirmation.CONFIRMED for player in players_of(session, entry)) < TEAM_SIZE


def placed_user_ids(session: Session, registration: ClashRegistration, day: ClashDay) -> set[int]:
    """Return the members listed in a team of ``registration`` on ``day``."""
    return {player.user_id for listed in listed_on(session, registration, day) for player in listed.players}


def weeks_waited(session: Session, settings: GuildClashSettings, day: ClashDay, user_ids: Iterable[int]) -> dict[int, int]:
    """Return how many Clash weeks each of ``user_ids`` sat out before ``day``; empty when the guild has the bench rule off."""
    if not settings.rule_on(PlacementRule.BENCH_FIRST):
        return {}
    return {user_id: bench_count(session, user_id, day.starts_at) for user_id in user_ids}


def by_priority(
    session: Session,
    each: Listed,
    players: Sequence[ClashEntryPlayer],
    day: ClashDay,
    settings: GuildClashSettings,
) -> list[ClashEntryPlayer]:
    """Return ``players``, members of ``each``, in the order they get its five spots.

    The captain is first. The others follow by the Clash weeks they sat out, with the bench rule on, and then by when they
    confirmed; whoever didn't yet comes last.
    """
    waited = weeks_waited(session, settings, day, [player.user_id for player in players])
    return sorted(
        players,
        key=lambda player: (
            player.user_id != each.team.captain_id,
            -waited.get(player.user_id, 0),
            player.answered_at is None,
            player.answered_at or day.starts_at,
            player.id or 0,
        ),
    )


def choose_five(session: Session, registration: ClashRegistration, day: ClashDay, settings: GuildClashSettings) -> bool:
    """Move the members without a spot of every team with more than five to the pool; return whether there were any."""
    moved = False
    for each in listed_on(session, registration, day):
        for player in by_priority(session, each, each.confirmed, day, settings)[TEAM_SIZE:]:
            soft_delete(session, player)
            upsert(
                session,
                ClashPoolMember(
                    registration_id=registration.id or 0,
                    day_id=day.id or 0,
                    user_id=player.user_id,
                    account_id=player.account_id,
                    left_entry_id=each.entry.id,
                ),
            )
            moved = True
    session.flush()
    return moved


@dataclass(frozen=True)
class Filled:
    """A bench member who got a spot that opened in a team."""

    listed: Listed
    user_id: int


def fill_open_spots(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    settings: GuildClashSettings,
) -> list[Filled]:
    """Give the open spots of ``day``'s teams to its bench, once it was drawn; return who got which.

    A team's own member who got no spot in it comes first, then the member benched longest. Members placed in a team stay
    there. With captains pick the captains fill their spots, so nobody is moved.
    """
    drawn = draw_of(session, registration, day)
    if drawn is None or settings.placement is PlacementStrategy.CAPTAINS_PICK:
        return []
    confirmation = Confirmation.CONFIRMED if drawn.approved else Confirmation.PROPOSED
    placed = placed_user_ids(session, registration, day)
    bench = [member for member in pool_of(session, registration, day) if member.user_id not in placed]
    waited = weeks_waited(session, settings, day, [member.user_id for member in bench])
    bench.sort(key=lambda member: -waited.get(member.user_id, 0))
    filled: list[Filled] = []
    for each in listed_on(session, registration, day):
        for _ in range(min(each.open_spots, len(bench))):
            chosen = next((member for member in bench if member.left_entry_id == each.entry.id), bench[0])
            bench.remove(chosen)
            _place(session, each.entry, Candidate(chosen.user_id, chosen.account_id), confirmation)
            filled.append(Filled(each, chosen.user_id))
    session.flush()
    return filled


def draw(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    settings: GuildClashSettings,
    *,
    propose: bool = False,
) -> None:
    """Place the pool of ``day`` and mark the day drawn; the caller commits.

    With ``propose`` the members are only proposed, and an organiser has to approve them.

    Pool members fill the open spots of the teams captains entered, highest bench count first. Those left form new teams
    of five, and the last two to four one shorter team. Without the keep-teams rule, a team short of five is dissolved and
    its confirmed members are drawn with the pool. One member left alone stays in the pool, on the bench.
    """
    listed = listed_on(session, registration, day)
    taken = {player.user_id for each in listed for player in each.players}
    candidates = [
        Candidate(pooled.user_id, pooled.account_id)
        for pooled in pool_of(session, registration, day)
        if pooled.user_id not in taken
    ]
    staying: Sequence[Listed] = listed
    if not settings.rule_on(PlacementRule.KEEP_TEAMS):
        staying, dissolved = _dissolve(session, listed)
        candidates.extend(dissolved)
    fit = _fit_for(session, settings, day, candidates, listed)
    placed = Confirmation.PROPOSED if propose else Confirmation.CONFIRMED
    queue = list(candidates)
    for each in staying:
        together = [player.user_id for player in each.players if player.confirmation is Confirmation.CONFIRMED]
        for _ in range(each.open_spots):
            if queue:
                chosen = fit.pick(queue, together)
                together.append(chosen.user_id)
                _place(session, each.entry, chosen, placed)
    groups: list[list[Candidate]] = []
    while len(queue) > 1:
        group = [fit.pick(queue, [])]
        while queue and len(group) < TEAM_SIZE:
            group.append(fit.pick(queue, [member.user_id for member in group]))
        groups.append(group)
    teams = create_temporary_teams(
        session,
        [[Snowflake(candidate.user_id) for candidate in group] for group in groups],
        TeamOrigin.CLASH_POOL,
    )
    session.flush()
    for team, group in zip(teams, groups, strict=True):
        entry = upsert(session, ClashEntry(registration_id=registration.id or 0, day_id=day.id or 0, team_id=team.id or 0))
        session.flush()
        for candidate in group:
            _place(session, entry, candidate, placed)
    upsert(session, ClashDraw(registration_id=registration.id or 0, day_id=day.id or 0, approved=not propose))


@dataclass
class _Fit:
    """How well each candidate suits the members already together: bench count first, then pair results, then rank."""

    waited: Mapping[int, int]
    """Clash weeks each candidate sat out; empty when the guild switched the bench rule off, so all count the same."""
    pairs: Mapping[tuple[int, int], tuple[int, int]]
    """Games and wins of each pair, by the smaller ID first; empty when the pair rule is off."""
    ranks: Mapping[int, int]
    """The ladder step of each ranked member; empty when the rank rule is off."""

    def pick(self, queue: list[Candidate], together: Sequence[int]) -> Candidate:
        """Take the candidate of ``queue`` who suits ``together`` best, among those benched longest; the first on a tie."""
        longest = max(self.waited.get(each.user_id, 0) for each in queue)
        tier = [each for each in queue if self.waited.get(each.user_id, 0) == longest]
        chosen = min(tier, key=lambda each: (-self._win_rate(each.user_id, together), self._rank_gap(each.user_id, together)))
        queue.remove(chosen)
        return chosen

    def _win_rate(self, user_id: int, together: Sequence[int]) -> float:
        """Return the mean share of games ``user_id`` won with each of ``together``; a pair without games counts as even."""
        if not together:
            return 0
        rates = []
        for other in together:
            games, wins = self.pairs.get((min(user_id, other), max(user_id, other)), (0, 0))
            rates.append(wins / games if games else 0.5)
        return sum(rates) / len(rates)

    def _rank_gap(self, user_id: int, together: Sequence[int]) -> float:
        """Return how far ``user_id``'s rank is from the mean of ``together``; zero when either side has no rank."""
        known = [self.ranks[other] for other in together if other in self.ranks]
        if user_id not in self.ranks or not known:
            return 0
        return abs(self.ranks[user_id] - sum(known) / len(known))


def _fit_for(
    session: Session,
    settings: GuildClashSettings,
    day: ClashDay,
    candidates: Sequence[Candidate],
    listed: Sequence[Listed],
) -> _Fit:
    """Collect what the draw needs to prefer members, for the rules the guild has on."""
    users = {candidate.user_id for candidate in candidates} | {player.user_id for each in listed for player in each.players}
    waited = weeks_waited(session, settings, day, [candidate.user_id for candidate in candidates])
    pairs = pair_totals(session, users) if settings.rule_on(PlacementRule.PAIR_RESULTS) else {}
    ranks = ranks_of(session, users) if settings.rule_on(PlacementRule.OFFICIAL_RANK) else {}
    return _Fit(waited, pairs, ranks)


def _dissolve(session: Session, listed: Sequence[Listed]) -> tuple[list[Listed], list[Candidate]]:
    """Dissolve every entry of ``listed`` with fewer than five confirmed members; return the full ones and who was freed."""
    full: list[Listed] = []
    freed: list[Candidate] = []
    for each in listed:
        confirmed = [player for player in each.players if player.confirmation is Confirmation.CONFIRMED]
        if len(confirmed) >= TEAM_SIZE:
            full.append(each)
            continue
        freed.extend(Candidate(player.user_id, player.account_id) for player in confirmed)
        for player in each.players:
            soft_delete(session, player)
        soft_delete(session, each.entry)
    return full, freed


def _place(session: Session, entry: ClashEntry, candidate: Candidate, confirmation: Confirmation) -> None:
    """List ``candidate`` in ``entry`` as ``confirmation``, playing on their account."""

    def confirmed(row: ClashEntryPlayer) -> None:
        row.confirmation = confirmation
        row.account_id = candidate.account_id

    upsert(
        session,
        ClashEntryPlayer(
            entry_id=entry.id or 0,
            user_id=candidate.user_id,
            confirmation=confirmation,
            account_id=candidate.account_id,
        ),
        confirmed,
    )


def draw_due(
    session: Session,
    registration: ClashRegistration,
    days: Sequence[ClashDay],
    settings: GuildClashSettings,
    now: datetime,
) -> bool:
    """Choose each team's five and draw every day of ``registration`` that is due; return whether anything changed.

    The automatic strategy places at the deadline and the approval strategy proposes then. With captains pick the
    captains place, so the day is only marked drawn once it starts, which makes whoever is left count as benched.
    """
    drawn = False
    for day in days:
        if day.cancelled or now < deadline_of(day, settings) or is_drawn(session, registration, day):
            continue
        drawn = choose_five(session, registration, day, settings) or drawn
        if settings.placement is PlacementStrategy.CAPTAINS_PICK:
            if now >= day.starts_at:
                upsert(session, ClashDraw(registration_id=registration.id or 0, day_id=day.id or 0))
                drawn = True
        else:
            draw(session, registration, day, settings, propose=settings.placement is PlacementStrategy.APPROVAL)
            drawn = True
    return drawn
