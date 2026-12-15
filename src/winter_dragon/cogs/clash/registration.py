"""Clash registration: the teams a guild enters into each Clash day, and which of their members play.

A guild has one registration per Clash. A captain enters a lasting team into a Clash day, which lists every member of
the team as unanswered. Each listed member then confirms the day with the linked account they play on, or declines it.
At the deadline, members who haven't answered count as declined. Every function takes an open session and leaves
committing to the caller. A refusal raises :class:`~wd_errors.Refused` saying why, for the member.
"""

from datetime import datetime, timedelta
lazy from dataclasses import dataclass
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING, ClassVar, Protocol

from sqlalchemy import BigInteger
from sqlmodel import Field, Session, col, select
from wd_db.extension.lifecycle import LifecycleModel, Ownership, Through
lazy from wd_db.extension.lifecycle import alive, alive_by_id, soft_delete, upsert
lazy from wd_discord.snowflake import Snowflake
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.riot.linking import LinkedAccount
lazy from winter_dragon.cogs.team.models import Team, TeamKind
lazy from winter_dragon.cogs.team.service import members_of
lazy from winter_dragon.data_categories import DataCategory

lazy from .schedule import ClashPost, clash_of
lazy from .settings import GuildClashSettings, Posting


if TYPE_CHECKING:
    lazy from collections.abc import Sequence

    lazy from winter_dragon.cogs.riot.routing import Platform

    from .schedule import Clash, ClashDay


TEAM_SIZE = 5
"""How many players a Clash team has."""


class Confirmation(StrEnum):
    """What a listed member answered for one Clash day."""

    PENDING = "pending"
    PROPOSED = "proposed"
    """Placed by the draw, waiting for an organiser to approve."""
    CONFIRMED = "confirmed"
    DECLINED = "declined"


class ClashRegistration(LifecycleModel, table=True):
    """A guild's registration for one Clash: the board it posted, edited as entries change."""

    ownership: ClassVar[Ownership] = Ownership(guild="guild_id")
    natural_key: ClassVar[tuple[str, ...]] = ("guild_id", "first_day_id")

    guild_id: int = Field(sa_type=BigInteger, index=True)
    first_day_id: int = Field(foreign_key="clashday.id", index=True)
    """The Clash's earliest day, which names the Clash."""
    channel_id: int = Field(sa_type=BigInteger)
    message_id: int = Field(sa_type=BigInteger)
    signature: str = ""
    """A digest of what the board shows, so it is only edited when that changes."""
    takes_answers: bool = True
    """Whether members register on the board; set when it's posted, so a changed setting leaves this Clash alone."""


class ClashEntry(LifecycleModel, table=True):
    """A lasting team entered into one Clash day of a registration."""

    ownership: ClassVar[Ownership] = Ownership(through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("registration_id", "day_id", "team_id")

    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    team_id: int = Field(foreign_key="team.id", index=True)


class ClashEntryPlayer(LifecycleModel, table=True):
    """A member listed in an entry, with their answer and the linked account they play on."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id", through=Through("entry_id", ClashEntry))
    natural_key: ClassVar[tuple[str, ...]] = ("entry_id", "user_id")

    entry_id: int = Field(foreign_key="clashentry.id", index=True)
    user_id: int = Field(sa_type=BigInteger, index=True)
    confirmation: Confirmation = Confirmation.PENDING
    account_id: int | None = Field(default=None, foreign_key="linkedaccount.id")
    """The linked account the member plays on; set while they are confirmed."""
    in_client: bool = False
    """Whether the account was last seen on the Riot Clash team of the day in the League client."""


DataCategory("Clash registrations", (ClashEntryPlayer,))


@dataclass(frozen=True)
class Listed:
    """An entry with its team and the members listed in it, for the board and for answering."""

    entry: ClashEntry
    team: Team
    players: Sequence[ClashEntryPlayer]

    @property
    def open_spots(self) -> int:
        """How many of the team's five places nobody has taken: those with no member, or a member who declined."""
        taking = sum(player.confirmation is not Confirmation.DECLINED for player in self.players)
        return max(TEAM_SIZE - taking, 0)


def guilds_using_clash(session: Session, now: datetime) -> list[Snowflake]:
    """Return the guilds to look after: those that post or track Clashes, and those with a message of one not yet over."""
    wanted = (col(GuildClashSettings.posting) != Posting.OFF) | col(GuildClashSettings.tracking_enabled)
    guilds = {row.id for row in session.exec(alive(GuildClashSettings).where(wanted))}
    for posted in (*session.exec(alive(ClashPost)), *session.exec(alive(ClashRegistration))):
        if posted.guild_id in guilds:
            continue
        clash = clash_of(session, posted.first_day_id)
        if clash is not None and clash.ends_at > now:
            guilds.add(posted.guild_id)
    return [Snowflake(guild_id) for guild_id in sorted(guilds)]


def registration_of(session: Session, guild_id: Snowflake, clash: Clash) -> ClashRegistration | None:
    """Return the guild's registration for ``clash``, if it has one."""
    mine = alive(ClashRegistration).where(
        ClashRegistration.guild_id == int(guild_id),
        ClashRegistration.first_day_id == clash.first.id,
    )
    return session.exec(mine).first()


def deadline_of(day: ClashDay, settings: GuildClashSettings) -> datetime:
    """Return when members must have answered for ``day``: the set hours before lock-in opens, else when it opens."""
    return day.lock_in_at - timedelta(hours=settings.deadline_hours_before or 0)


def players_of(session: Session, entry: ClashEntry) -> list[ClashEntryPlayer]:
    """Return the members listed in ``entry``, in the order they were listed."""
    query = alive(ClashEntryPlayer).where(ClashEntryPlayer.entry_id == entry.id).order_by(col(ClashEntryPlayer.id))
    return list(session.exec(query))


def listed_on(session: Session, registration: ClashRegistration, day: ClashDay) -> list[Listed]:
    """Return the entries of ``registration`` on ``day``, oldest first, each with its team and listed members."""
    query = (
        alive(ClashEntry)
        .where(ClashEntry.registration_id == registration.id, ClashEntry.day_id == day.id)
        .order_by(col(ClashEntry.id))
    )
    found: list[Listed] = []
    for entry in session.exec(query):
        team = alive_by_id(session, Team, entry.team_id)
        if team is not None:
            found.append(Listed(entry, team, players_of(session, entry)))
    return found


def listing_of(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    user_id: Snowflake,
) -> tuple[Listed, ClashEntryPlayer]:
    """Return the entry of ``registration`` on ``day`` that lists ``user_id``, and their place in it.

    Raises:
        Refused: no entry on ``day`` lists the member.

    """
    for listed in listed_on(session, registration, day):
        for player in listed.players:
            if player.user_id == int(user_id):
                return listed, player
    msg = "You're not listed for that Clash day. A captain has to enter your team first."
    raise Refused(msg)


def accounts_in(session: Session, user_id: Snowflake, platform: Platform) -> list[LinkedAccount]:
    """Return the accounts ``user_id`` linked that play on ``platform``."""
    query = alive(LinkedAccount).where(LinkedAccount.user_id == int(user_id), LinkedAccount.platform == platform)
    return list(session.exec(query.order_by(col(LinkedAccount.id))))


def captained_teams(session: Session, captain_id: Snowflake) -> list[Team]:
    """Return the lasting teams ``captain_id`` leads, by name."""
    query = alive(Team).where(
        Team.captain_id == int(captain_id),
        Team.kind == TeamKind.LASTING,
        col(Team.ended_at).is_(None),
    )
    return list(session.exec(query.order_by(col(Team.name))))


def require_answerable(day: ClashDay, settings: GuildClashSettings, now: datetime) -> None:
    """Refuse once the deadline for ``day`` has passed, or the day is called off."""
    if day.cancelled:
        msg = "That Clash day is cancelled."
        raise Refused(msg)
    if now >= deadline_of(day, settings):
        msg = "The confirmation deadline for that Clash day has passed."
        raise Refused(msg)


def enter(  # noqa: PLR0913 - the registration and day it is for, who enters which team, and the clock
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    team: Team,
    captain_id: Snowflake,
    settings: GuildClashSettings,
    now: datetime,
) -> ClashEntry:
    """Enter the lasting ``team`` into ``day`` and list each of its members as unanswered; return the entry.

    Raises:
        Refused: ``captain_id`` doesn't lead the team, it is already entered, a member is already in another team that
            day, or the day is called off or past its deadline.

    """
    if team.kind is not TeamKind.LASTING or team.captain_id != int(captain_id):
        msg = "Only the captain of a lasting team can enter it."
        raise Refused(msg)
    require_answerable(day, settings, now)
    members = [member.user_id for member in members_of(session, team)]
    for listed in listed_on(session, registration, day):
        if listed.team.id == team.id:
            msg = "That team is already entered for that Clash day."
            raise Refused(msg)
        taken = next((player.user_id for player in listed.players if player.user_id in members), None)
        if taken is not None:
            msg = f"<@{taken}> is already in another team for that Clash day."
            raise Refused(msg)
    entry = upsert(session, ClashEntry(registration_id=registration.id or 0, day_id=day.id or 0, team_id=team.id or 0))
    session.flush()
    for user_id in members:
        upsert(
            session,
            ClashEntryPlayer(entry_id=entry.id or 0, user_id=user_id, confirmation=Confirmation.PENDING, account_id=None),
            lambda row: _answer(row, Confirmation.PENDING, None),
        )
    return entry


def _answer(player: ClashEntryPlayer, confirmation: Confirmation, account_id: int | None) -> None:
    player.confirmation = confirmation
    player.account_id = account_id


def confirm(  # noqa: PLR0913 - who confirms the day with which account, and the rules of the day
    session: Session,
    player: ClashEntryPlayer,
    day: ClashDay,
    account: LinkedAccount,
    settings: GuildClashSettings,
    now: datetime,
) -> None:
    """Confirm ``player`` for ``day`` playing on ``account``.

    Raises:
        Refused: the account isn't the member's, doesn't play in the day's region, or the deadline has passed.

    """
    require_answerable(day, settings, now)
    if account.user_id != player.user_id or account.platform is not day.platform:
        msg = f"Link a Riot account on {day.platform.label} to confirm for this Clash day."
        raise Refused(msg)
    _answer(player, Confirmation.CONFIRMED, account.id)
    session.add(player)


def decline(session: Session, player: ClashEntryPlayer) -> None:
    """Mark ``player`` as not playing that day; their spot is open, and the board shows it."""
    _answer(player, Confirmation.DECLINED, None)
    session.add(player)


def leave(session: Session, listed: Listed, player: ClashEntryPlayer) -> None:
    """Take ``player`` out of the entry, which opens their spot; an entry left without members is removed too."""
    soft_delete(session, player)
    if all(other.id == player.id for other in listed.players):
        soft_delete(session, listed.entry)


def apply_deadline(
    session: Session,
    registration: ClashRegistration,
    days: Sequence[ClashDay],
    settings: GuildClashSettings,
    now: datetime,
) -> bool:
    """Decline every member who hasn't answered a day of ``registration`` past its deadline; return whether any did."""
    changed = False
    for day in days:
        if now < deadline_of(day, settings):
            continue
        for listed in listed_on(session, registration, day):
            for player in listed.players:
                if player.confirmation is Confirmation.PENDING:
                    decline(session, player)
                    changed = True
    return changed


class HasAccount(Protocol):
    """A member's place in an entry or the pool, with the linked account they play on."""

    user_id: int
    account_id: int | None


def riot_ids_of(session: Session, players: Sequence[HasAccount]) -> dict[int, str]:
    """Return the Riot ID each of ``players`` plays on, by user ID; a player without an account has none."""
    ids = [player.account_id for player in players if player.account_id is not None]
    if not ids:
        return {}
    accounts = {account.id: account for account in session.exec(select(LinkedAccount).where(col(LinkedAccount.id).in_(ids)))}
    return {player.user_id: str(accounts[player.account_id].riot_id) for player in players if player.account_id in accounts}
