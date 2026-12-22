"""A guild's Clash settings: which parts of Clash it uses, where posts go, who organises, and how posts look."""

lazy import re
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field
from wd_db.extension.lifecycle import DiscordKeyedModel, Ownership
lazy from wd_db.extension.lifecycle import alive_by_id, upsert


if TYPE_CHECKING:
    lazy from sqlmodel import Session
    lazy from wd_discord.snowflake import Snowflake


DEFAULT_NAMING_PATTERN = "{clash} Day {n}"
"""How a Clash day is named by default, such as ``Worlds Clash Day 2``."""
MAX_NAMING_PATTERN_LENGTH = 60
"""The longest naming pattern accepted; Discord names a scheduled event with at most 100 characters."""
MAX_BANNER_URL_LENGTH = 512
"""The longest banner address accepted."""
MAX_DEADLINE_HOURS = 24 * 7
"""The most hours before lock-in opens that a confirmation deadline may be set: a week."""
NAMING_PATTERN = r"(?:[^{}]|\{clash\}|\{n\})+"
"""What a naming pattern may hold: plain text, ``{clash}`` for the Clash's name and ``{n}`` for the day's number."""


class Posting(StrEnum):
    """What the bot posts for each Clash; a Clash already posted stays as it was posted when this changes."""

    OFF = "off"
    SCHEDULE = "schedule"
    REGISTRATION = "registration"

    @property
    def label(self) -> str:
        """The choice's name, as the setup panel shows it."""
        match self:
            case Posting.OFF:
                return "Off"
            case Posting.SCHEDULE:
                return "Schedule"
            case Posting.REGISTRATION:
                return "Schedule + registration"

    @property
    def description(self) -> str:
        """What the bot posts, in one sentence."""
        match self:
            case Posting.OFF:
                return "Posts nothing about new Clashes."
            case Posting.SCHEDULE:
                return "Posts each Clash and makes a Discord event for each day."
            case Posting.REGISTRATION:
                return "The same, with buttons to join alone or as a team."


class PlacementStrategy(StrEnum):
    """How members of the clash pool are placed into teams."""

    AUTOMATIC = "automatic"
    APPROVAL = "approval"
    CAPTAINS_PICK = "captains_pick"

    @property
    def label(self) -> str:
        """The strategy's name, as the setup panel shows it."""
        match self:
            case PlacementStrategy.AUTOMATIC:
                return "Automatic draw"
            case PlacementStrategy.APPROVAL:
                return "Organiser approves"
            case PlacementStrategy.CAPTAINS_PICK:
                return "Captains pick"

    @property
    def description(self) -> str:
        """What the strategy does, in one sentence."""
        match self:
            case PlacementStrategy.AUTOMATIC:
                return "The bot places pool members into teams without asking anyone."
            case PlacementStrategy.APPROVAL:
                return "The bot proposes placements and an organiser approves or swaps them."
            case PlacementStrategy.CAPTAINS_PICK:
                return "Captains with an open spot pick members from the pool themselves."


class PlacementRule(StrEnum):
    """A rule the automatic draw follows after the hard rule that members are placed only within their region."""

    KEEP_TEAMS = "keep_teams"
    BENCH_FIRST = "bench_first"
    PAIR_RESULTS = "pair_results"
    OFFICIAL_RANK = "official_rank"

    @property
    def column(self) -> str:
        """The settings column that switches the rule on or off."""
        return self.value

    @property
    def label(self) -> str:
        """The rule's name, as the setup panel shows it."""
        match self:
            case PlacementRule.KEEP_TEAMS:
                return "Keep a captain's confirmed members together"
            case PlacementRule.BENCH_FIRST:
                return "Place the member benched longest first"
            case PlacementRule.PAIR_RESULTS:
                return "Prefer members who won games together"
            case PlacementRule.OFFICIAL_RANK:
                return "Prefer members of a similar official rank"

    @property
    def description(self) -> str:
        """What the rule does, in one sentence."""
        match self:
            case PlacementRule.KEEP_TEAMS:
                return "Pool members fill a team's open spots. Off, a team short of five is drawn again with the pool."
            case PlacementRule.BENCH_FIRST:
                return "Members who sat out the most Clash weeks are placed first. Off, the order is first come, first placed."
            case PlacementRule.PAIR_RESULTS:
                return "Among equally benched members, the draw prefers those who won more of the games they played together."
            case PlacementRule.OFFICIAL_RANK:
                return "After that, it prefers members whose official Riot rank is close to their team's."


class GuildClashSettings(DiscordKeyedModel, table=True):
    """One guild's Clash settings; ``id`` is the guild's. A guild without a row has every default."""

    ownership: ClassVar[Ownership] = Ownership(guild="id")

    posting: Posting = Posting.OFF
    """What the bot posts for each new Clash: nothing, its schedule, or its schedule with registration."""
    tracking_enabled: bool = False
    """Whether the bot follows members' Clash teams in the client."""
    channel_id: int | None = Field(default=None, sa_type=BigInteger)
    """The channel Clash posts go to; ``None`` while none is set."""
    organiser_role_id: int | None = Field(default=None, sa_type=BigInteger)
    """The role whose members organise Clash besides those who may manage the server."""
    ping_role_id: int | None = Field(default=None, sa_type=BigInteger)
    """The role pinged when a Clash week starts."""
    placement: PlacementStrategy = PlacementStrategy.AUTOMATIC
    deadline_hours_before: int | None = None
    """How many hours before lock-in opens members must confirm; ``None`` means when lock-in opens."""
    timestamps: bool = True
    """Whether times are Discord timestamps, shown in each reader's time zone, rather than plain UTC text."""
    banner_url: str | None = None
    """The picture shown on Clash posts and events; ``None`` for no picture."""
    naming_pattern: str = DEFAULT_NAMING_PATTERN
    """How a Clash day is named: ``{clash}`` is the Clash's name and ``{n}`` the day's number."""
    keep_teams: bool = True
    """Placement rule: a captain's confirmed members stay together, and the pool fills their open spots."""
    bench_first: bool = True
    """Placement rule: the member benched for the most Clash weeks is placed first."""
    pair_results: bool = True
    """Placement rule: among equally benched members, those who won games together are placed together."""
    official_rank: bool = True
    """Placement rule: among those, members of a similar official rank are placed together."""

    @property
    def posts_board(self) -> bool:
        """Whether a new Clash gets a registration board: to register on, or to show the teams tracking follows."""
        return self.posting is Posting.REGISTRATION or self.tracking_enabled

    def rule_on(self, rule: PlacementRule) -> bool:
        """Whether the guild follows ``rule``."""
        return bool(getattr(self, rule.column))


def settings_of(session: Session, guild_id: Snowflake) -> GuildClashSettings:
    """Return the Clash settings of the guild ``guild_id``; a guild that never changed any gets the defaults, unsaved."""
    return alive_by_id(session, GuildClashSettings, int(guild_id)) or GuildClashSettings(id=int(guild_id))


def change_settings(session: Session, guild_id: Snowflake, **changes: object) -> GuildClashSettings:
    """Set the named settings of the guild ``guild_id``, keeping the others; return the stored row. The caller commits."""

    def apply(stored: GuildClashSettings) -> None:
        for name, value in changes.items():
            setattr(stored, name, value)

    fresh = GuildClashSettings(id=int(guild_id))
    apply(fresh)
    return upsert(session, fresh, apply)


def is_naming_pattern(pattern: str) -> bool:
    """Whether ``pattern`` is a usable naming pattern: short, plain text with only ``{clash}`` and ``{n}`` in braces."""
    return len(pattern) <= MAX_NAMING_PATTERN_LENGTH and re.fullmatch(NAMING_PATTERN, pattern) is not None


def clash_day_name(pattern: str, clash: str, day: int) -> str:
    """Return the name ``pattern`` gives day ``day`` of the Clash called ``clash``."""
    return pattern.replace("{clash}", clash).replace("{n}", str(day))
