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
from sqlmodel import Field, Session, col, delete, func
from wd_db.extension.columns import AwareDateTime
from wd_db.extension.lifecycle import LifecycleModel, Ownership
lazy from wd_db.extension.lifecycle import alive, alive_by_id, owned_by, soft_delete, upsert
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.riot.routing import Platform, Puuid, RiotId, is_puuid
lazy from winter_dragon.config import CogConfig
lazy from winter_dragon.data_categories import DataCategory
lazy from winter_dragon.notify import notify


if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from wd_discord.entities.user import UserConnection

    from winter_dragon.cogs.riot.api import Account
    from winter_dragon.cogs.riot.client import RiotApi


RIOT_CONNECTION = "riotgames"
"""The ``type`` of a Riot Games connection on a Discord profile."""
LINKING_PAGE = "/profile/riot"
"""The dashboard page where members link Riot accounts; /clash link opens it."""


class LinkingSettings:
    """Settings for linking Riot accounts, in their ``cogs.ini`` section."""

    challenge_minutes = CogConfig(15)
    """Minutes a member has to set the challenge's icon before it expires."""
    check_span_seconds = CogConfig(355)
    """Seconds over which the bot checks a new challenge five times, each wait twice the last.

    Riot's summoner-v4 shows a new icon only after a while it doesn't document; 355 is the gap measured on the first
    live challenge, from starting it to the icon showing.
    """
    late_check_seconds = CogConfig(120)
    """Seconds between the bot's checks of a challenge after :attr:`check_span_seconds`, until it expires."""
    poll_seconds = CogConfig(5)
    """Seconds between the dashboard page's looks at whether the bot linked the account."""
    tick_seconds = CogConfig(5)
    """Seconds between the bot's looks for challenges with a check due; a check runs at most this late."""
    last_starter_icon = CogConfig(28)
    """The highest profile icon ID every account owns; challenges pick from 0 up to it."""
    icon_url = CogConfig("https://ddragon.leagueoflegends.com/cdn/14.1.1/img/profileicon/{icon}.png")
    """Where the dashboard shows a profile icon's picture from, with ``{icon}`` for its ID; Riot's Data Dragon by default."""


STARTER_ICON_NAMES = (
    "Blue Minion Bruiser Icon",
    "Blue Minion Hammer Time Icon",
    "Blue Cannon Minion Icon",
    "Blue Minion Caster Icon",
    "Blue Mountain Icon",
    "Blue Super Minion Icon",
    "Ole Paw Icon",
    "Debonair Rose Icon",
    "Ancient Golem Icon",
    "Daggers Icon",
    "Winged Sword Icon",
    "Lizard Elder Icon",
    "Fully Stacked Mejai's Icon",
    "Red Cannon Minion Icon",
    "Red Siege Minion Icon",
    "Red Bruiser Minion Icon",
    "Red Caster Minion Icon",
    "Red Super Minion Icon",
    "Mix Mix Icon",
    "Targon Icon",
    "Shurima Icon",
    "Tree of Life Icon",
    "Revive Icon",
    "Lil' Sprout Icon",
    "Spike Shield Icon",
    "Level One Critter Icon",
    "Level Two Critter Icon",
    "Wraith Icon",
    "Tibbers Icon",
)
"""The names the League client shows for the starter profile icons, by icon ID; from CommunityDragon's summoner-icons.json."""


def icon_name(icon_id: int) -> str:
    """Return the name the League client shows for the profile icon ``icon_id``, or ``icon <id>`` past the starter icons."""
    if 0 <= icon_id < len(STARTER_ICON_NAMES):
        return STARTER_ICON_NAMES[icon_id]
    return f"icon {icon_id}"


class ProvenBy(StrEnum):
    """How a member proved they own a linked account."""

    DISCORD_CONNECTION = "discord_connection"
    ICON_CHALLENGE = "icon_challenge"
    TRUSTED = "trusted"
    """Not proven: linked by its Riot ID alone while a bot owner trusted typed Riot IDs; see :class:`RiotTrust`."""

    @property
    def label(self) -> str:
        """The proof in words, as the dashboard shows it."""
        match self:
            case ProvenBy.DISCORD_CONNECTION:
                return "Discord connection"
            case ProvenBy.ICON_CHALLENGE:
                return "Profile icon"
            case ProvenBy.TRUSTED:
                return "Trusted Riot ID"


class RiotAccountRow(LifecycleModel):
    """What a linked account and an open icon challenge share: the member who owns it, and the Riot account it names."""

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


class LinkedAccount(RiotAccountRow, table=True):
    """A Riot account a member proved is theirs; Clash and Ranked tracking follow it. ``user_id`` owns it."""

    proven_by: ProvenBy


class IconChallenge(RiotAccountRow, table=True):
    """An open icon challenge: the member links the account once it wears ``icon_id``, before ``expires_at``."""

    icon_id: int
    """The profile icon the member must set."""
    started_at: datetime = Field(sa_type=AwareDateTime)
    """When the member started it; the bot's checks are timed from here, see :func:`check_times`."""
    expires_at: datetime = Field(sa_type=AwareDateTime, index=True)


class LinkNotice(RiotAccountRow, table=True):
    """A link the bot still has to tell its member about; written with the link, soft-deleted once told.

    The dashboard links accounts in another process than the bot's, so this row carries the news across: the bot
    reads the alive ones, as :func:`pending_notices` yields them, and :data:`LINKED_CHANNEL` wakes it on Postgres.
    """

    proven_by: ProvenBy


class RiotTrust(LifecycleModel, table=True):
    """A while in which a typed Riot ID links its account at once, with no icon challenge.

    A bot owner opens one with /clash trust, for instance just before Clash, so a wave of members links without waiting
    on Riot. Links made then are :attr:`ProvenBy.TRUSTED`, so they can be found and revoked later.
    """

    ends_at: datetime = Field(sa_type=AwareDateTime)
    started_by: int = Field(sa_type=BigInteger)
    """The bot owner who opened it."""


LINKED_CHANNEL = "riot_linked"
"""The Postgres ``NOTIFY`` channel a link is announced on, so the bot tells the member at once."""


DataCategory("Riot accounts", (LinkedAccount, IconChallenge, LinkNotice))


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
    by_riot_id = (func.lower(LinkedAccount.game_name), func.lower(LinkedAccount.tag_line))
    yield from session.exec(owned_by(LinkedAccount, member=user_id).order_by(*by_riot_id))


def linked_account(session: Session, user_id: int, puuid: Puuid) -> LinkedAccount | None:
    """Return the member ``user_id``'s link of the account ``puuid``, if they linked it."""
    query = owned_by(LinkedAccount, member=user_id).where(col(LinkedAccount.puuid) == puuid).limit(1)
    return session.exec(query).first()


def is_linked(session: Session, user_id: int, puuid: Puuid) -> bool:
    """Whether the member ``user_id`` linked the account ``puuid``."""
    return linked_account(session, user_id, puuid) is not None


def link(session: Session, user_id: int, account: ConnectedAccount, proven_by: ProvenBy) -> LinkedAccount:
    """Link ``account`` to the member ``user_id``, proven by ``proven_by``; linking it again refreshes its Riot ID.

    It also leaves a :class:`LinkNotice`, so the bot tells the member, and wakes the bot on :data:`LINKED_CHANNEL`. The
    caller commits; Postgres only delivers the wake-up once it does.
    """
    riot_id = account.riot_id
    notice = LinkNotice(
        user_id=user_id,
        puuid=account.puuid,
        game_name=riot_id.game_name,
        tag_line=riot_id.tag_line,
        platform=account.platform,
        proven_by=proven_by,
    )
    upsert(session, notice)
    notify(session, LINKED_CHANNEL)
    linked = LinkedAccount(
        user_id=user_id,
        puuid=account.puuid,
        game_name=riot_id.game_name,
        tag_line=riot_id.tag_line,
        platform=account.platform,
        proven_by=proven_by,
    )
    return upsert(session, linked)


def pending_notices(session: Session) -> Generator[LinkNotice]:
    """Yield the links the bot hasn't told their members about yet, oldest first."""
    yield from session.exec(alive(LinkNotice).order_by(col(LinkNotice.created_at)))


def unlink(session: Session, user_id: int, linked_id: int | None) -> bool:
    """Unlink the member ``user_id``'s linked account ``linked_id``; whether there was one. The caller commits."""
    row = alive_by_id(session, LinkedAccount, linked_id)
    if row is None or row.user_id != user_id:
        return False
    soft_delete(session, row)
    return True


def open_challenges(session: Session, user_id: int, now: datetime) -> Generator[IconChallenge]:
    """Yield the member ``user_id``'s icon challenges that haven't expired at ``now``, soonest to expire first."""
    query = owned_by(IconChallenge, member=user_id).where(col(IconChallenge.expires_at) > now)
    yield from session.exec(query.order_by(col(IconChallenge.expires_at)))


def trust_until(session: Session, ends_at: datetime, owner_id: int) -> None:
    """Trust typed Riot IDs until ``ends_at``, replacing any trust open now; ``owner_id`` opened it. The caller commits."""
    end_trust(session)
    session.add(RiotTrust(ends_at=ends_at, started_by=owner_id))


def end_trust(session: Session) -> None:
    """Stop trusting typed Riot IDs now. The caller commits."""
    for trust in session.exec(alive(RiotTrust)):
        soft_delete(session, trust)


def trusted_until(session: Session, now: datetime) -> datetime | None:
    """Return until when typed Riot IDs link at once, as of ``now``; ``None`` while they need an icon challenge."""
    ends = [trust.ends_at for trust in session.exec(alive(RiotTrust)) if trust.ends_at > now]
    return max(ends, default=None)


async def link_trusted(session: Session, riot: RiotApi, user_id: int, riot_id: RiotId, *, now: datetime) -> LinkedAccount:
    """Link the account going by ``riot_id`` to the member ``user_id`` with no challenge, while trust is on at ``now``.

    The caller commits.

    Raises:
        Refused: trust is off, no account goes by ``riot_id``, it never played League, the member linked it already, or
            Riot couldn't be asked.

    """
    if trusted_until(session, now) is None:
        msg = "Typed Riot IDs aren't trusted right now. Prove the account with a profile icon."
        raise Refused(msg)
    connected = await _resolve(session, riot, user_id, riot_id)
    return link(session, user_id, connected, ProvenBy.TRUSTED)


FIRST_CHECKS = 5
"""How many checks the bot spreads over :attr:`LinkingSettings.check_span_seconds`."""


def check_times(challenge: IconChallenge) -> Generator[datetime]:
    """Yield when the bot checks ``challenge``, earliest first, until it expires.

    The first :data:`FIRST_CHECKS` back off over :attr:`LinkingSettings.check_span_seconds`, each wait twice the last,
    so a quick member is linked soon without asking Riot every few seconds. After that the bot checks every
    :attr:`LinkingSettings.late_check_seconds`.
    """
    span = LinkingSettings.check_span_seconds
    for step in range(FIRST_CHECKS):
        yield challenge.started_at + timedelta(seconds=span / 2 ** (FIRST_CHECKS - 1 - step))
    late = timedelta(seconds=LinkingSettings.late_check_seconds)
    when = challenge.started_at + timedelta(seconds=span) + late
    while when < challenge.expires_at:
        yield when
        when += late


def due_challenges(session: Session, since: datetime, now: datetime) -> list[IconChallenge]:
    """Return the open challenges with a check due after ``since`` up to ``now``."""
    query = alive(IconChallenge).where(col(IconChallenge.expires_at) > now)
    return [challenge for challenge in session.exec(query) if any(since < when <= now for when in check_times(challenge))]


def purge_expired_challenges(session: Session, now: datetime) -> int:
    """Delete every icon challenge expired at ``now``, for good; return how many. The caller commits."""
    result = session.exec(delete(IconChallenge).where(col(IconChallenge.expires_at) <= now))
    return result.rowcount


async def _resolve(session: Session, riot: RiotApi, user_id: int, riot_id: RiotId) -> ConnectedAccount:
    """Return the League account going by ``riot_id``, which the member ``user_id`` hasn't linked yet.

    Raises:
        Refused: no account goes by ``riot_id``, the member linked it already, it never played League, or Riot couldn't
            be asked.

    """
    account = _available(await riot.account_by_riot_id(riot_id))
    if account is None:
        msg = f"No Riot account goes by {riot_id}. Check the name and tag."
        raise Refused(msg)
    if is_linked(session, user_id, account.puuid):
        msg = f"You already linked {account.riot_id}."
        raise Refused(msg)
    connected = await _connected(riot, account)
    if connected is None:
        msg = f"{account.riot_id} hasn't played League of Legends yet."
        raise Refused(msg)
    return connected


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
    connected = await _resolve(session, riot, user_id, riot_id)
    summoner = _available(await riot.summoner(connected.platform, connected.puuid))
    if summoner is None:
        msg = f"{connected.riot_id} hasn't played League of Legends yet."
        raise Refused(msg)
    icons = [icon for icon in range(LinkingSettings.last_starter_icon + 1) if icon != summoner.profile_icon_id]
    challenge = IconChallenge(
        user_id=user_id,
        puuid=connected.puuid,
        game_name=connected.riot_id.game_name,
        tag_line=connected.riot_id.tag_line,
        platform=connected.platform,
        icon_id=(dice or random.SystemRandom()).choice(icons),
        started_at=now,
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

    A passed or expired challenge is deleted. The caller commits, after a refusal too, so an expired challenge
    stays deleted.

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
        msg = "That challenge expired. Start a new one."
        raise Refused(msg)
    summoner = _available(await riot.summoner(challenge.platform, challenge.puuid))
    if summoner is None or summoner.profile_icon_id != challenge.icon_id:
        wanted = icon_name(challenge.icon_id)
        msg = f"{challenge.riot_id} still wears another icon. Set {wanted}, wait a moment, and check again."
        raise Refused(msg)
    session.delete(challenge)
    return link(session, user_id, challenge.connected, ProvenBy.ICON_CHALLENGE)
