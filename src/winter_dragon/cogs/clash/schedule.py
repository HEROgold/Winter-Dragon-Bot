"""The Clash schedule: the Clash days Riot lists, and what a guild posts and makes for them.

Riot lists a Clash day as a tournament, so a Clash weekend is several tournaments that share a name key and start within
days of each other. Clash days are shared data owned by no guild. A guild's post of a Clash and the Discord event it made
for a Clash day belong to the guild.
"""

from datetime import datetime, timedelta
lazy import hashlib
lazy import re
lazy from dataclasses import dataclass
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field, Session
from wd_db.extension.columns import AwareDateTime
from wd_db.extension.lifecycle import LifecycleModel, Ownership
lazy from wd_db.extension.lifecycle import alive, alive_by_id, soft_delete, upsert
lazy from wd_discord import is_network_error

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.riot.linking import LinkedAccount
lazy from winter_dragon.cogs.riot.routing import Platform
lazy from winter_dragon.config import CogConfig


if TYPE_CHECKING:
    lazy from collections.abc import Callable, Iterable, Sequence

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_discord.client import Client
    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.api import ClashTournament
    lazy from winter_dragon.cogs.riot.client import RiotApi


class ScheduleSettings:
    """Settings for the Clash schedule, in its ``cogs.ini`` section."""

    check_hours = CogConfig(24)
    """Hours before a platform's Clashes are asked of Riot again; a cancelled Clash day shows up at the next ask."""
    tick_minutes = CogConfig(15)
    """Minutes between schedule checks; each asks Riot only about platforms not asked within :attr:`check_hours`."""
    event_hours = CogConfig(5)
    """How many hours a Clash day's Discord event lasts; Discord needs an end time, and Riot gives none."""
    same_clash_days = CogConfig(3)
    """Clash days of one name that start within this many days of each other belong to one Clash."""
    done_shown = CogConfig(3)
    """How many Clashes that are over /clash schedule still lists."""
    location = CogConfig("In the League of Legends client")
    """Where a Clash day's Discord event says it takes place."""


NAME_SEPARATORS = re.compile(r"[_\-\s]+")
"""What splits the words of one of Riot's name keys."""
DAY_NUMBER = re.compile(r"\d+")
"""The day's number inside Riot's secondary name key, such as the ``2`` of ``day_2``."""
CANCELLED_MARK = "Cancelled"
"""What a cancelled Clash day's name starts with in its Discord event."""


class ClashDay(LifecycleModel, table=True):
    """One Clash day as Riot lists it on a platform; shared data, owned by no guild."""

    natural_key: ClassVar[tuple[str, ...]] = ("riot_id", "platform")

    riot_id: int = Field(sa_type=BigInteger)
    """Riot's ID of the tournament that is this Clash day."""
    platform: Platform
    """The server the Clash is played on; each platform lists its own days."""
    theme_id: int = 0
    name_key: str = ""
    """Riot's key for the Clash's name, such as ``worlds``."""
    name_key_secondary: str = ""
    """Riot's key for the day, such as ``day_2``."""
    lock_in_at: datetime = Field(sa_type=AwareDateTime)
    """When lock-in opens: the first of the day's phases' registration times."""
    starts_at: datetime = Field(sa_type=AwareDateTime, index=True)
    """When the day starts: the first of its phases' start times."""
    cancelled: bool = False
    """Whether Riot called the day off: every phase is cancelled."""


class ScheduleFetch(LifecycleModel, table=True):
    """When the bot last read a platform's Clashes from Riot; shared data, owned by no guild."""

    natural_key: ClassVar[tuple[str, ...]] = ("platform",)

    platform: Platform
    fetched_at: datetime = Field(sa_type=AwareDateTime)


class ClashPost(LifecycleModel, table=True):
    """A guild's message announcing one Clash, edited as its days change."""

    ownership: ClassVar[Ownership] = Ownership(guild="guild_id")
    natural_key: ClassVar[tuple[str, ...]] = ("guild_id", "first_day_id")

    guild_id: int = Field(sa_type=BigInteger, index=True)
    first_day_id: int = Field(foreign_key="clashday.id", index=True)
    """The Clash's earliest day, which names the Clash."""
    channel_id: int = Field(sa_type=BigInteger)
    message_id: int = Field(sa_type=BigInteger)
    signature: str = ""
    """A digest of what the message shows, so it is only edited when that changes."""


class ScheduledEventLink(LifecycleModel, table=True):
    """The Discord scheduled event a guild made for one Clash day."""

    ownership: ClassVar[Ownership] = Ownership(guild="guild_id")
    natural_key: ClassVar[tuple[str, ...]] = ("guild_id", "day_id")

    guild_id: int = Field(sa_type=BigInteger, index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    event_id: int = Field(sa_type=BigInteger)
    """Discord's ID of the event."""
    closed: bool = False
    """Whether the event was cancelled or removed; it isn't made or changed again."""


class SkippedClash(LifecycleModel, table=True):
    """A Clash a guild skips: it gets no post, event or registration board there."""

    ownership: ClassVar[Ownership] = Ownership(guild="guild_id")
    natural_key: ClassVar[tuple[str, ...]] = ("guild_id", "first_day_id")

    guild_id: int = Field(sa_type=BigInteger, index=True)
    first_day_id: int = Field(foreign_key="clashday.id", index=True)
    """The Clash's earliest day, which names the Clash."""


@dataclass(frozen=True)
class Clash:
    """The Clash days of one Clash on one platform, earliest first."""

    days: Sequence[ClashDay]

    @property
    def first(self) -> ClashDay:
        """The Clash's earliest day."""
        return self.days[0]

    @property
    def platform(self) -> Platform:
        """The server the Clash is played on."""
        return self.first.platform

    @property
    def title(self) -> str:
        """The Clash's name, such as ``Worlds Clash``."""
        return clash_title(self.first.name_key)

    @property
    def cancelled(self) -> bool:
        """Whether every day of the Clash is cancelled."""
        return all(day.cancelled for day in self.days)

    def number_of(self, day: ClashDay) -> int:
        """Return ``day``'s number: the one in Riot's key for it, else its place among the Clash's days."""
        found = DAY_NUMBER.search(day.name_key_secondary)
        return int(found.group()) if found else self.days.index(day) + 1

    @property
    def ends_at(self) -> datetime:
        """When the Clash's last day is over."""
        return self.days[-1].starts_at + timedelta(hours=ScheduleSettings.event_hours)


def clash_title(name_key: str) -> str:
    """Return the name Riot's ``name_key`` stands for: ``worlds`` is ``Worlds Clash``, ``bard_cup`` is ``Bard Cup``."""
    words = [word for word in NAME_SEPARATORS.split(name_key) if word]
    if not words:
        return "Clash"
    title = " ".join(word.capitalize() for word in words)
    return title if words[-1].casefold() in {"clash", "cup"} else f"{title} Clash"


def group_clashes(days: Iterable[ClashDay]) -> list[Clash]:
    """Return ``days`` grouped into Clashes: days on one platform with one name and theme, starting close together."""
    window = timedelta(days=ScheduleSettings.same_clash_days)
    groups: list[list[ClashDay]] = []
    for day in sorted(days, key=lambda each: (each.platform, each.theme_id, each.name_key, each.starts_at)):
        last = groups[-1][-1] if groups else None
        same = (
            last is not None
            and (last.platform, last.theme_id, last.name_key) == (day.platform, day.theme_id, day.name_key)
            and day.starts_at - last.starts_at <= window
        )
        if same:
            groups[-1].append(day)
        else:
            groups.append([day])
    return sorted((Clash(group) for group in groups), key=lambda clash: clash.first.starts_at)


def store_days(session: Session, platform: Platform, tournaments: Iterable[ClashTournament]) -> list[ClashDay]:
    """Store the Clash days ``tournaments`` list on ``platform``, updating those stored before; return them. The caller commits.

    A tournament without a schedule has no day to show and is left out.
    """
    stored: list[ClashDay] = []
    for tournament in tournaments:
        if not tournament.schedule:
            continue
        fresh = ClashDay(
            riot_id=tournament.id,
            platform=platform,
            theme_id=tournament.theme_id,
            name_key=tournament.name_key,
            name_key_secondary=tournament.name_key_secondary,
            lock_in_at=min(phase.registration_time for phase in tournament.schedule),
            starts_at=min(phase.start_time for phase in tournament.schedule),
            cancelled=all(phase.cancelled for phase in tournament.schedule),
        )

        def update(row: ClashDay, fresh: ClashDay = fresh) -> None:
            for name in ("theme_id", "name_key", "name_key_secondary", "lock_in_at", "starts_at", "cancelled"):
                setattr(row, name, getattr(fresh, name))

        stored.append(upsert(session, fresh, update))
    session.flush()
    return stored


def stale_platforms(session: Session, platforms: Iterable[Platform], now: datetime) -> list[Platform]:
    """Return those of ``platforms`` whose Clashes weren't read from Riot within :attr:`ScheduleSettings.check_hours`."""
    fresh_since = now - timedelta(hours=ScheduleSettings.check_hours)
    fresh = {row.platform for row in session.exec(alive(ScheduleFetch)) if row.fetched_at > fresh_since}
    return sorted(set(platforms) - fresh)


async def fetch_days(
    bind: Engine | Connection,
    riot: Callable[[], RiotApi],
    platforms: Iterable[Platform],
    now: datetime,
) -> dict[Platform, RiotUnavailable]:
    """Read the Clashes of each of ``platforms`` not read lately from Riot, and store their days.

    Return why Riot couldn't answer, by platform; such a platform keeps its stored days and is asked again next time.
    """
    with Session(bind) as session:
        stale = stale_platforms(session, platforms, now)
    failed: dict[Platform, RiotUnavailable] = {}
    if not stale:
        return failed
    async with riot() as client:
        for platform in stale:
            listed = await client.clash_tournaments(platform)
            if isinstance(listed, RiotUnavailable):
                failed[platform] = listed
                continue
            with Session(bind) as session:
                store_days(session, platform, listed)
                upsert(session, ScheduleFetch(platform=platform, fetched_at=now))
                session.commit()
    return failed


def open_clashes(session: Session, platforms: Iterable[Platform], now: datetime) -> list[Clash]:
    """Return the Clashes stored on ``platforms`` that aren't over at ``now``, earliest first."""
    wanted = set(platforms)
    days = [day for day in session.exec(alive(ClashDay)) if day.platform in wanted]
    return [clash for clash in group_clashes(days) if clash.ends_at > now]


def next_day(session: Session, now: datetime) -> ClashDay | None:
    """Return the next Clash day that starts after ``now`` and isn't cancelled, on any platform."""
    coming = [day for day in session.exec(alive(ClashDay)) if day.starts_at > now and not day.cancelled]
    coming.sort(key=lambda day: day.starts_at)
    return coming[0] if coming else None


def digest(text: str) -> str:
    """Return a short digest of ``text``, to tell when what a post shows changed."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def post_of(session: Session, guild_id: Snowflake, clash: Clash) -> ClashPost | None:
    """Return the guild's post of ``clash``, if it has one."""
    found = session.exec(alive(ClashPost).where(ClashPost.guild_id == int(guild_id), ClashPost.first_day_id == clash.first.id))
    return found.first()


def event_of(session: Session, guild_id: Snowflake, day: ClashDay) -> ScheduledEventLink | None:
    """Return the guild's link to the Discord event of ``day``, if it made one."""
    found = session.exec(
        alive(ScheduledEventLink).where(ScheduledEventLink.guild_id == int(guild_id), ScheduledEventLink.day_id == day.id),
    )
    return found.first()


def skip_of(session: Session, guild_id: Snowflake, clash: Clash) -> SkippedClash | None:
    """Return the guild's skip of ``clash``, if it skipped it."""
    mine = alive(SkippedClash).where(SkippedClash.guild_id == int(guild_id), SkippedClash.first_day_id == clash.first.id)
    return session.exec(mine).first()


def is_skipped(session: Session, guild_id: Snowflake, clash: Clash) -> bool:
    """Whether the guild skipped ``clash``."""
    return skip_of(session, guild_id, clash) is not None


def skip(session: Session, guild_id: Snowflake, clash: Clash) -> None:
    """Skip ``clash`` for the guild. The caller commits."""
    upsert(session, SkippedClash(guild_id=int(guild_id), first_day_id=clash.first.id or 0))


def unskip(session: Session, guild_id: Snowflake, clash: Clash) -> None:
    """Take the guild's skip of ``clash`` back. The caller commits."""
    found = skip_of(session, guild_id, clash)
    if found is not None:
        soft_delete(session, found)


class ClashState(StrEnum):
    """Where a Clash is as of now."""

    DONE = "done"
    NOW = "now"
    UPCOMING = "upcoming"


def state_of(clash: Clash, now: datetime) -> ClashState:
    """Return where ``clash`` is as of ``now``: over, begun, or still to come."""
    if clash.ends_at <= now:
        return ClashState.DONE
    return ClashState.NOW if clash.first.starts_at <= now else ClashState.UPCOMING


def season(session: Session, platforms: Iterable[Platform], now: datetime) -> list[Clash]:
    """Return the Clashes on ``platforms`` the bot knows, earliest first: the last few that are done, and all the rest."""
    wanted = set(platforms)
    clashes = group_clashes(day for day in session.exec(alive(ClashDay)) if day.platform in wanted)
    done = [clash for clash in clashes if state_of(clash, now) is ClashState.DONE]
    coming = [clash for clash in clashes if state_of(clash, now) is not ClashState.DONE]
    return [*done[-ScheduleSettings.done_shown :], *coming]


async def guild_member_accounts(client: Client, bind: Engine | Connection, guild_id: Snowflake) -> list[LinkedAccount]:
    """Return the linked accounts of the guild's members; a member who left brings none."""
    with Session(bind) as session:
        accounts = list(session.exec(alive(LinkedAccount)))
        session.expunge_all()
    guild = client.guilds.partial(guild_id)
    here: set[int] = set()
    for user_id in sorted({account.user_id for account in accounts}):
        member = await guild.member(user_id).fetch(reuse_response=True)
        if not is_network_error(member):
            here.add(user_id)
    return [account for account in accounts if account.user_id in here]


async def guild_platforms(client: Client, bind: Engine | Connection, guild_id: Snowflake) -> set[Platform]:
    """Return the platforms the linked accounts of the guild's members play on; a member who left brings none."""
    return {account.platform for account in await guild_member_accounts(client, bind, guild_id)}


def clash_of(session: Session, day_id: int) -> Clash | None:
    """Return the Clash that the stored day ``day_id`` belongs to, with all its days; ``None`` when there is no such day."""
    day = alive_by_id(session, ClashDay, day_id)
    if day is None:
        return None
    same = [other for other in session.exec(alive(ClashDay)) if other.platform is day.platform]
    return next(clash for clash in group_clashes(same) if day in clash.days)
