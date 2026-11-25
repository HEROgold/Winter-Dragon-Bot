"""Linking a Riot account to a member, once they proved they own it.

Riot Sign On isn't granted to personal projects, so ownership is proven in one of two ways:

* **Discord connection.** The member connected their Riot account to Discord; :func:`connected_accounts` reads the
  verified ``riotgames`` connections Discord lists for them. Discord doesn't document what such a connection holds, so
  its ``id`` is taken as the PUUID when it has that shape, and its ``name`` is resolved as a Riot ID otherwise.
* **Icon challenge.** :func:`start_challenge` picks a starter profile icon the account doesn't wear;
  :func:`check_challenge` links the account once the member set it in the client, within
  :attr:`LinkingSettings.challenge_minutes`.

Several members may each link the same account; a member who no longer owns one unlinks it. Links never expire.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field, Session, col, delete
from wd_db.extension.columns import AwareDateTime
from wd_db.extension.lifecycle import LifecycleModel, Ownership
lazy from wd_db.extension.lifecycle import alive_by_id, owned_by, soft_delete, upsert
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.riot.routing import Platform, RiotId, is_puuid
lazy from winter_dragon.config import CogConfig
lazy from winter_dragon.data_categories import DataCategory


if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from wd_discord.entities.user import UserConnection

    from winter_dragon.cogs.riot.api import Account
    from winter_dragon.cogs.riot.client import RiotApi
    from winter_dragon.cogs.riot.routing import Puuid


RIOT_CONNECTION = "riotgames"
"""The ``type`` of a Riot Games connection on a Discord profile."""


class LinkingSettings:
    """Settings for linking Riot accounts, in their ``cogs.ini`` section."""

    challenge_minutes = CogConfig(10)
    """Minutes a member has to set the challenge's icon before it expires."""
    last_starter_icon = CogConfig(28)
    """The highest profile icon ID every account owns; challenges pick from 0 up to it."""
    icon_url = CogConfig("https://ddragon.leagueoflegends.com/cdn/14.1.1/img/profileicon/{icon}.png")
    """Where the dashboard shows a profile icon's picture from, with ``{icon}`` for its ID; Riot's Data Dragon by default."""


class ProvenBy(StrEnum):
    """How a member proved they own a linked account."""

    DISCORD_CONNECTION = "discord_connection"
    ICON_CHALLENGE = "icon_challenge"

    @property
    def label(self) -> str:
        """The proof in words, as the dashboard shows it."""
        return "Discord connection" if self is ProvenBy.DISCORD_CONNECTION else "Profile icon"


class LinkedAccount(LifecycleModel, table=True):
    """A Riot account a member proved is theirs; Clash and Ranked tracking follow it. ``user_id`` owns it."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id")
    natural_key: ClassVar[tuple[str, ...]] = ("user_id", "puuid")

    user_id: int = Field(sa_type=BigInteger, index=True)
    puuid: str = Field(index=True)
    game_name: str
    """The account's current game name; the old one is overwritten, never kept."""
    tag_line: str
    platform: Platform
    """The server the account plays on, from account-v1's active region."""
    proven_by: ProvenBy

    @property
    def riot_id(self) -> RiotId:
        """The account's Riot ID, as it was when last read from Riot."""
        return RiotId(self.game_name, self.tag_line)


class IconChallenge(LifecycleModel, table=True):
    """An open icon challenge: the member links the account once it wears ``icon_id``, before ``expires_at``."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id")
    natural_key: ClassVar[tuple[str, ...]] = ("user_id", "puuid")

    user_id: int = Field(sa_type=BigInteger, index=True)
    puuid: str
    game_name: str
    tag_line: str
    platform: Platform
    icon_id: int
    """The profile icon the member must set."""
    expires_at: datetime = Field(sa_type=AwareDateTime, index=True)

    @property
    def riot_id(self) -> RiotId:
        """The Riot ID the member typed, as Riot spelled it."""
        return RiotId(self.game_name, self.tag_line)


DataCategory("Riot accounts", (LinkedAccount, IconChallenge))


@dataclass(frozen=True)
class ConnectedAccount:
    """A Riot account read from Riot, ready to link: who it is now, and where it plays."""

    puuid: Puuid
    riot_id: RiotId
    platform: Platform


def _available[T](answer: T | RiotUnavailable) -> T:
    """Return ``answer``, or refuse with why Riot couldn't answer."""
    if isinstance(answer, RiotUnavailable):
        raise Refused(str(answer))
    return answer


async def _connected(riot: RiotApi, account: Account) -> ConnectedAccount | None:
    """Return ``account`` with the platform it plays on; ``None`` when it never played League."""
    platform = _available(await riot.active_platform(account.puuid))
    return None if platform is None else ConnectedAccount(account.puuid, account.riot_id, platform)


async def connected_accounts(riot: RiotApi, connections: Iterable[UserConnection]) -> list[ConnectedAccount]:
    """Return the League accounts behind the verified Riot connections among ``connections``, each once.

    A connection Riot doesn't know, or whose account never played League, is left out.

    Raises:
        Refused: Riot couldn't be asked.

    """
    found: dict[str, ConnectedAccount] = {}
    for connection in connections:
        if connection.type != RIOT_CONNECTION or not connection.verified or connection.revoked:
            continue
        riot_id = RiotId.parse(connection.name)
        if is_puuid(connection.id):
            account = _available(await riot.account_by_puuid(connection.id))
        elif riot_id is not None:
            account = _available(await riot.account_by_riot_id(riot_id))
        else:
            continue
        if account is None or account.puuid in found:
            continue
        connected = await _connected(riot, account)
        if connected is not None:
            found[account.puuid] = connected
    return list(found.values())


def linked_accounts(session: Session, user_id: int) -> Generator[LinkedAccount]:
    """Yield the member ``user_id``'s linked accounts, by Riot ID."""
    rows = session.exec(owned_by(LinkedAccount, member=user_id)).all()
    yield from sorted(rows, key=lambda row: str(row.riot_id).casefold())


def link(session: Session, user_id: int, account: ConnectedAccount, proven_by: ProvenBy) -> LinkedAccount:
    """Link ``account`` to the member ``user_id``, proven by ``proven_by``; linking it again refreshes its Riot ID.

    The caller commits.
    """
    row = LinkedAccount(
        user_id=user_id,
        puuid=account.puuid,
        game_name=account.riot_id.game_name,
        tag_line=account.riot_id.tag_line,
        platform=account.platform,
        proven_by=proven_by,
    )
    return upsert(session, row)


def unlink(session: Session, user_id: int, linked_id: int | None) -> bool:
    """Unlink the member ``user_id``'s linked account ``linked_id``; whether there was one. The caller commits."""
    row = alive_by_id(session, LinkedAccount, linked_id)
    if row is None or row.user_id != user_id:
        return False
    soft_delete(session, row)
    return True


def open_challenges(session: Session, user_id: int, now: datetime) -> Generator[IconChallenge]:
    """Yield the member ``user_id``'s icon challenges that haven't expired at ``now``, soonest to expire first."""
    rows = session.exec(owned_by(IconChallenge, member=user_id)).all()
    yield from sorted((row for row in rows if row.expires_at > now), key=lambda row: row.expires_at)


def purge_expired_challenges(session: Session, now: datetime) -> int:
    """Delete every icon challenge expired at ``now``, for good; return how many. The caller commits."""
    result = session.exec(delete(IconChallenge).where(col(IconChallenge.expires_at) <= now))
    return result.rowcount


async def start_challenge(  # noqa: PLR0913 - the clock and dice are passed in so tests can fix them
    session: Session,
    riot: RiotApi,
    user_id: int,
    riot_id: RiotId,
    now: datetime,
    dice: random.Random | None = None,
) -> IconChallenge:
    r"""Open an icon challenge for the account going by ``riot_id``, replacing the member's open one for it.

    The icon is a starter icon the account doesn't wear now. The challenge is flushed, so it has its ``id``; the
    caller commits.

    Raises:
        Refused: no account goes by ``riot_id``, it never played League, the member linked it already, or Riot
            couldn't be asked.

    """
    account = _available(await riot.account_by_riot_id(riot_id))
    if account is None:
        msg = f"No Riot account goes by {riot_id}. Check the name and tag."
        raise Refused(msg)
    if any(row.puuid == account.puuid for row in linked_accounts(session, user_id)):
        msg = f"You already linked {account.riot_id}."
        raise Refused(msg)
    connected = await _connected(riot, account)
    summoner = None if connected is None else _available(await riot.summoner(connected.platform, account.puuid))
    if connected is None or summoner is None:
        msg = f"{account.riot_id} hasn't played League of Legends yet."
        raise Refused(msg)
    icons = [icon for icon in range(LinkingSettings.last_starter_icon + 1) if icon != summoner.profile_icon_id]
    challenge = IconChallenge(
        user_id=user_id,
        puuid=account.puuid,
        game_name=connected.riot_id.game_name,
        tag_line=connected.riot_id.tag_line,
        platform=connected.platform,
        icon_id=(dice or random.SystemRandom()).choice(icons),
        expires_at=now + timedelta(minutes=LinkingSettings.challenge_minutes),
    )
    stored = upsert(session, challenge)
    session.flush()
    return stored


async def check_challenge(
    session: Session,
    riot: RiotApi,
    user_id: int,
    challenge_id: int | None,
    now: datetime,
) -> LinkedAccount:
    """Link the account of the member ``user_id``'s challenge ``challenge_id`` if it wears the challenge's icon at ``now``.

    A passed challenge is deleted, and the caller commits; an expired one is deleted and committed at once.

    Raises:
        Refused: the challenge isn't the member's or is gone, it expired, the icon isn't set yet, or Riot couldn't be
            asked.

    """
    challenge = alive_by_id(session, IconChallenge, challenge_id)
    if challenge is None or challenge.user_id != user_id:
        msg = "That challenge is gone. Start a new one."
        raise Refused(msg)
    if challenge.expires_at <= now:
        session.delete(challenge)
        session.commit()
        msg = "That challenge expired. Start a new one."
        raise Refused(msg)
    summoner = _available(await riot.summoner(challenge.platform, challenge.puuid))
    if summoner is None or summoner.profile_icon_id != challenge.icon_id:
        msg = f"{challenge.riot_id} still wears another icon. Set icon {challenge.icon_id}, wait a moment, and check again."
        raise Refused(msg)
    account = ConnectedAccount(challenge.puuid, challenge.riot_id, challenge.platform)
    session.delete(challenge)
    return link(session, user_id, account, ProvenBy.ICON_CHALLENGE)
