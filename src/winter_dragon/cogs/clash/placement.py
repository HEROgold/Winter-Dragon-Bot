"""Placing by hand: an organiser reviews, swaps and approves the bot's proposal, or captains pick from the pool.

Every function takes an open session and leaves committing to the caller. A refusal raises
:class:`~wd_errors.Refused` saying why, for the member.
"""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from wd_db.extension.lifecycle import alive, soft_delete, upsert
lazy from wd_errors import Refused

lazy from .pool import ClashDraw, ClashPoolMember, placed_user_ids, pool_of
lazy from .registration import ClashEntry, ClashEntryPlayer, Confirmation, listed_on
lazy from .settings import PlacementStrategy


if TYPE_CHECKING:
    lazy from datetime import datetime

    lazy from sqlmodel import Session

    lazy from .registration import ClashRegistration, Listed
    lazy from .schedule import ClashDay
    lazy from .settings import GuildClashSettings


@dataclass(frozen=True)
class Position:
    """Where a member stands in a proposal: in an entry, or on the bench when ``entry`` is ``None``."""

    entry: ClashEntry | None
    account_id: int | None


def movable(session: Session, registration: ClashRegistration, day: ClashDay) -> list[int]:
    """Return the members an organiser may move: those proposed into a team, then those on the bench."""
    proposed = [
        player.user_id
        for each in listed_on(session, registration, day)
        for player in each.players
        if player.confirmation is Confirmation.PROPOSED
    ]
    placed = placed_user_ids(session, registration, day)
    benched = [member.user_id for member in pool_of(session, registration, day) if member.user_id not in placed]
    return [*proposed, *benched]


def _position(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> Position:
    for each in listed_on(session, registration, day):
        for player in each.players:
            if player.user_id == user_id and player.confirmation is Confirmation.PROPOSED:
                return Position(each.entry, player.account_id)
    placed = placed_user_ids(session, registration, day)
    for member in pool_of(session, registration, day):
        if member.user_id == user_id and user_id not in placed:
            return Position(None, member.account_id)
    msg = "That member's place was set by their captain, so it can't be swapped."
    raise Refused(msg)


def _leave(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int, where: Position) -> None:
    if where.entry is None:
        return
    for each in listed_on(session, registration, day):
        for player in each.players:
            if player.user_id == user_id and each.entry.id == where.entry.id:
                soft_delete(session, player)


def _arrive(  # noqa: PLR0913 - the registration and day, who arrives where, and on which account
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    user_id: int,
    where: Position,
    account_id: int | None,
) -> None:
    if where.entry is None:
        upsert(
            session,
            ClashPoolMember(registration_id=registration.id or 0, day_id=day.id or 0, user_id=user_id, account_id=account_id),
            lambda row: setattr(row, "account_id", account_id),
        )
        return
    upsert(
        session,
        ClashEntryPlayer(
            entry_id=where.entry.id or 0,
            user_id=user_id,
            confirmation=Confirmation.PROPOSED,
            account_id=account_id,
        ),
        lambda row: _propose(row, account_id),
    )


def _propose(player: ClashEntryPlayer, account_id: int | None) -> None:
    player.confirmation = Confirmation.PROPOSED
    player.account_id = account_id


def swap(session: Session, registration: ClashRegistration, day: ClashDay, first: int, second: int) -> None:
    """Swap the places of members ``first`` and ``second`` in the proposal.

    Raises:
        Refused: a member's place isn't part of the proposal, or both are in the same place.

    """
    one = _position(session, registration, day, first)
    other = _position(session, registration, day, second)
    if (one.entry.id if one.entry else None) == (other.entry.id if other.entry else None):
        msg = "Those two are in the same place already."
        raise Refused(msg)
    _leave(session, registration, day, first, one)
    _leave(session, registration, day, second, other)
    session.flush()
    _arrive(session, registration, day, first, other, one.account_id)
    _arrive(session, registration, day, second, one, other.account_id)


def approve(session: Session, registration: ClashRegistration, day: ClashDay) -> None:
    """Confirm every member proposed for ``day``, and mark the proposal approved.

    Raises:
        Refused: nothing is waiting for approval.

    """
    draw = session.exec(
        alive(ClashDraw).where(ClashDraw.registration_id == registration.id, ClashDraw.day_id == day.id),
    ).first()
    if draw is None or draw.approved:
        msg = "Nothing is waiting for approval on that Clash day."
        raise Refused(msg)
    for each in listed_on(session, registration, day):
        for player in each.players:
            if player.confirmation is Confirmation.PROPOSED:
                player.confirmation = Confirmation.CONFIRMED
                session.add(player)
    draw.approved = True
    session.add(draw)


def awaiting_approval(session: Session, registration: ClashRegistration, day: ClashDay) -> bool:
    """Whether ``day`` has a proposal that no organiser approved yet."""
    draw = session.exec(
        alive(ClashDraw).where(ClashDraw.registration_id == registration.id, ClashDraw.day_id == day.id),
    ).first()
    return draw is not None and not draw.approved


def open_entry_of(session: Session, registration: ClashRegistration, day: ClashDay, captain_id: int) -> Listed:
    """Return the entry on ``day`` led by ``captain_id`` that has an open spot.

    Raises:
        Refused: the member leads no entered team that day, or every one of theirs is full.

    """
    mine = [each for each in listed_on(session, registration, day) if each.team.captain_id == captain_id]
    if not mine:
        msg = "You don't captain a team entered for that Clash day."
        raise Refused(msg)
    found = next((each for each in mine if each.open_spots), None)
    if found is None:
        msg = "Your team has no open spot."
        raise Refused(msg)
    return found


def take(  # noqa: PLR0913 - who picks whom for which day, and the rules and clock that decide whether they may
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    captain_id: int,
    user_id: int,
    settings: GuildClashSettings,
    now: datetime,
) -> None:
    """Have the captain ``captain_id`` pick ``user_id`` from the pool into an open spot of their team.

    Raises:
        Refused: the guild doesn't place by captains pick, the day started, the member isn't a captain with an open
            spot, or the picked member isn't waiting in the pool.

    """
    if settings.placement is not PlacementStrategy.CAPTAINS_PICK:
        msg = "This server doesn't place by Captains pick."
        raise Refused(msg)
    if now >= day.starts_at:
        msg = "That Clash day has started."
        raise Refused(msg)
    where = open_entry_of(session, registration, day, captain_id)
    placed = placed_user_ids(session, registration, day)
    picked = next(
        (member for member in pool_of(session, registration, day) if member.user_id == user_id and user_id not in placed),
        None,
    )
    if picked is None:
        msg = "That member isn't waiting in the pool any more."
        raise Refused(msg)
    upsert(
        session,
        ClashEntryPlayer(
            entry_id=where.entry.id or 0,
            user_id=user_id,
            confirmation=Confirmation.CONFIRMED,
            account_id=picked.account_id,
        ),
        lambda row: _confirm(row, picked.account_id),
    )


def _confirm(player: ClashEntryPlayer, account_id: int | None) -> None:
    player.confirmation = Confirmation.CONFIRMED
    player.account_id = account_id


def waiting(session: Session, registration: ClashRegistration, day: ClashDay) -> list[ClashPoolMember]:
    """Return the pool members of ``day`` that no team took, in the order they joined."""
    placed = placed_user_ids(session, registration, day)
    return [member for member in pool_of(session, registration, day) if member.user_id not in placed]
