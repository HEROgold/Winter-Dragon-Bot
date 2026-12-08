"""Linking a Riot account to a member, by the Riot ID they type.

Riot Sign On isn't granted to personal projects, and the bot trusts what a member enters: it doesn't check that the
member owns the account. :func:`link_riot_id` resolves the Riot ID through Riot and links the account. Several members
may each link the same account; a member who no longer plays one unlinks it. Links never expire.
"""

from dataclasses import dataclass
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field, Session, col, func
from wd_db.extension.lifecycle import LifecycleModel, Ownership
lazy from wd_db.extension.lifecycle import alive_by_id, owned_by, soft_delete, upsert
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.riot.routing import Platform, Puuid, RiotId
lazy from winter_dragon.data_categories import DataCategory


if TYPE_CHECKING:
    from collections.abc import Generator

    from winter_dragon.cogs.riot.api import Account
    from winter_dragon.cogs.riot.client import RiotApi


LINKING_PAGE = "/profile/riot"
"""The dashboard page where members link Riot accounts; /clash link opens it."""


class LinkedAccount(LifecycleModel, table=True):
    """A Riot account a member linked; Clash and Ranked tracking follow it. ``user_id`` owns it."""

    ownership: ClassVar[Ownership] = Ownership(member="user_id")
    natural_key: ClassVar[tuple[str, ...]] = ("user_id", "puuid")

    user_id: int = Field(sa_type=BigInteger, index=True)
    puuid: str = Field(index=True)
    game_name: str
    """The account's game name as Riot last spelled it; an old one is overwritten, never kept."""
    tag_line: str
    platform: Platform
    """The server the account plays on, from account-v1's active region."""

    @property
    def riot_id(self) -> RiotId:
        """The account's Riot ID, as Riot last spelled it."""
        return RiotId(self.game_name, self.tag_line)

    @property
    def connected(self) -> ConnectedAccount:
        """The account this row names."""
        return ConnectedAccount(self.puuid, self.riot_id, self.platform)


DataCategory("Riot accounts", (LinkedAccount,))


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


async def link_riot_id(session: Session, riot: RiotApi, user_id: int, riot_id: RiotId) -> LinkedAccount:
    """Link the account going by ``riot_id`` to the member ``user_id``; linking it again refreshes its Riot ID.

    The caller commits.

    Raises:
        Refused: no account goes by ``riot_id``, it never played League, or Riot couldn't be asked.

    """
    account = _available(await riot.account_by_riot_id(riot_id))
    if account is None:
        msg = f"No Riot account goes by {riot_id}. Check the name and tag."
        raise Refused(msg)
    connected = await _connected(riot, account)
    if connected is None:
        msg = f"{account.riot_id} hasn't played League of Legends yet."
        raise Refused(msg)
    return link(session, user_id, connected)


def linked_accounts(session: Session, user_id: int) -> Generator[LinkedAccount]:
    """Yield the member ``user_id``'s linked accounts, by Riot ID."""
    by_riot_id = (func.lower(LinkedAccount.game_name), func.lower(LinkedAccount.tag_line))
    yield from session.exec(owned_by(LinkedAccount, member=user_id).order_by(*by_riot_id))


def is_linked(session: Session, user_id: int, puuid: Puuid) -> bool:
    """Whether the member ``user_id`` linked the account ``puuid``."""
    query = owned_by(LinkedAccount, member=user_id).where(col(LinkedAccount.puuid) == puuid).limit(1)
    return session.exec(query).first() is not None


def link(session: Session, user_id: int, account: ConnectedAccount) -> LinkedAccount:
    """Link ``account`` to the member ``user_id``; linking it again refreshes its Riot ID.

    The caller commits.
    """
    row = LinkedAccount(
        user_id=user_id,
        puuid=account.puuid,
        game_name=account.riot_id.game_name,
        tag_line=account.riot_id.tag_line,
        platform=account.platform,
    )
    return upsert(session, row)


def unlink(session: Session, user_id: int, linked_id: int | None) -> bool:
    """Unlink the member ``user_id``'s linked account ``linked_id``; whether there was one. The caller commits."""
    row = alive_by_id(session, LinkedAccount, linked_id)
    if row is None or row.user_id != user_id:
        return False
    soft_delete(session, row)
    return True
