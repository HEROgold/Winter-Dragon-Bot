"""Joining a Clash day: a captain enters a team, a member joins one or any team, and a member leaves the day again.

A member plays a day in one place: listed in one team's entry, or in the pool to be placed. Every function takes an open
session and leaves committing to the caller. A refusal raises :class:`~wd_errors.Refused` saying why, for the member.
"""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session, select
lazy from wd_db.extension.lifecycle import upsert
lazy from wd_discord.snowflake import Snowflake
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.team.models import TeamKind
lazy from winter_dragon.cogs.team.service import members_of, membership

lazy from .pool import forget_gave_up, leave_pool, pool_member, pool_of
lazy from .registration import (
    ClashEntry,
    ClashEntryPlayer,
    Confirmation,
    confirm,
    leave,
    listed_on,
    listing_of,
    require_answerable,
)


if TYPE_CHECKING:
    lazy from collections.abc import Sequence
    lazy from datetime import datetime

    lazy from winter_dragon.cogs.riot.linking import LinkedAccount
    lazy from winter_dragon.cogs.team.models import Team

    lazy from .registration import ClashRegistration, Listed
    lazy from .schedule import ClashDay
    lazy from .settings import GuildClashSettings


@dataclass(frozen=True)
class Entered:
    """What entering a team did: its entry, and the members newly listed who still have to answer."""

    entry: ClashEntry
    asked: Sequence[int]


def _refuse_elsewhere(listing: tuple[Listed, ClashEntryPlayer] | None, team: Team) -> None:
    """Refuse when ``listing`` is a place in another team than ``team``."""
    if listing is not None and listing[0].team.id != team.id:
        msg = f"You're already in **{listing[0].team.name}** for that Clash day. Press Leave first."
        raise Refused(msg)


def _entry_for(session: Session, registration: ClashRegistration, day: ClashDay, team: Team) -> ClashEntry:
    """Return the entry of ``team`` on ``day``, started when it has none."""
    entry = upsert(
        session,
        ClashEntry(registration_id=registration.id or 0, day_id=day.id or 0, team_id=team.id or 0),
        lambda _: None,
    )
    session.flush()
    return entry


def _list(session: Session, entry: ClashEntry, user_id: int) -> ClashEntryPlayer:
    """List ``user_id`` in ``entry`` without an answer, keeping the place they already have."""

    def ask_again(row: ClashEntryPlayer) -> None:
        if row.confirmation is Confirmation.DECLINED:
            row.confirmation = Confirmation.PENDING

    player = upsert(session, ClashEntryPlayer(entry_id=entry.id or 0, user_id=user_id), ask_again)
    session.flush()
    return player


def enter(  # noqa: PLR0913 - the registration and day it is for, who enters which team, and the clock
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    team: Team,
    captain_id: Snowflake,
    settings: GuildClashSettings,
    now: datetime,
) -> Entered:
    """Enter the lasting ``team`` into ``day``, listing its captain and each member who still has to answer.

    An entry that was there keeps its answers. A member who left it, or who plays the day elsewhere, isn't asked.

    Raises:
        Refused: ``captain_id`` doesn't lead the team or plays in another, there is nobody left to ask, or the day is
            called off or past its deadline.

    """
    if team.kind is not TeamKind.LASTING or team.captain_id != int(captain_id):
        msg = "Only the captain of a lasting team can enter it."
        raise Refused(msg)
    require_answerable(day, settings, now)
    listing = listing_of(session, registration, day, int(captain_id))
    _refuse_elsewhere(listing, team)
    playing = {player.user_id for each in listed_on(session, registration, day) for player in each.players}
    playing |= {member.user_id for member in pool_of(session, registration, day)}
    entry = _entry_for(session, registration, day, team)
    known = set(session.exec(select(ClashEntryPlayer.user_id).where(ClashEntryPlayer.entry_id == entry.id)))
    skipped = playing | known | {int(captain_id)}
    asked = [member.user_id for member in members_of(session, team) if member.user_id not in skipped]
    if not asked and listing is not None and listing[1].confirmation is Confirmation.CONFIRMED:
        msg = f"**{team.name}** is already entered for that Clash day."
        raise Refused(msg)
    for user_id in (int(captain_id), *asked):
        _list(session, entry, user_id)
    _take_from_pool(session, registration, day, int(captain_id))
    return Entered(entry, asked)


def join_team(  # noqa: PLR0913 - who joins which team on which day with which account, and the clock
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    team: Team,
    account: LinkedAccount,
    settings: GuildClashSettings,
    now: datetime,
) -> None:
    """Confirm the owner of ``account`` in ``team`` for ``day``, listing them and starting its entry when needed.

    Raises:
        Refused: they aren't in the team or play in another, the account is on another server, or the day is called off
            or past its deadline.

    """
    require_answerable(day, settings, now)
    listing = listing_of(session, registration, day, account.user_id)
    _refuse_elsewhere(listing, team)
    if listing is None and membership(session, team, Snowflake(account.user_id)) is None:
        msg = f"You aren't in **{team.name}** any more."
        raise Refused(msg)
    player = listing[1] if listing is not None else None
    if player is None:
        player = _list(session, _entry_for(session, registration, day, team), account.user_id)
    confirm(session, player, day, account, settings, now)
    forget_gave_up(session, registration, day, account.user_id)
    _take_from_pool(session, registration, day, account.user_id)


def _take_from_pool(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> bool:
    """Take ``user_id`` out of the pool of ``day``; return whether they were in it."""
    pooled = pool_member(session, registration, day, user_id)
    if pooled is not None:
        leave_pool(session, pooled)
    return pooled is not None


def leave_day(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    user_id: Snowflake,
    now: datetime,
) -> Listed | None:
    """Take ``user_id`` out of ``day``: their team's entry, which opens their spot, or the pool; return the entry's listing.

    Raises:
        Refused: they aren't playing that day, or it started.

    """
    if now >= day.starts_at:
        msg = "That Clash day has started."
        raise Refused(msg)
    pooled = _take_from_pool(session, registration, day, int(user_id))
    listing = listing_of(session, registration, day, int(user_id))
    if listing is None:
        if not pooled:
            msg = "You aren't playing that day, so there's nothing to leave."
            raise Refused(msg)
        return None
    leave(session, *listing)
    return listing[0]
