"""Who may open which Card, and what each Card shows.

A card shows what the viewer could already see in Discord or in Winter Dragon's own records, so each kind checks that
first. A viewer with no access, and an ID Discord doesn't know, both get :attr:`Refusal.MISSING`, so a card never
reveals that an ID exists. The guilds the viewer shares with the bot come from sign-in (ADR 0006).

:class:`CardAccess` is the one interface: ask it for a user, guild, role or channel and get a :class:`Card` or a
:class:`Refusal`. It takes the name lookup and the viewer's guilds, so a test drives it with a recording Discord client
and no HTTP.
"""

import asyncio
from dataclasses import dataclass
from enum import Enum
from http import HTTPStatus
lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from starlette.concurrency import run_in_threadpool
lazy from wd_discord.permission_solver import PermissionSolver
lazy from wd_discord.permissions import Permissions

lazy from winter_dragon.cogs.team.models import TeamKind
lazy from winter_dragon.cogs.team.service import teams_of
lazy from winter_dragon.web.discord_lookup import named_channel, named_guild, named_role, named_user
lazy from winter_dragon.web.references import LookupStatus, Named, ReferenceKind, ReferenceLink, link


if TYPE_CHECKING:
    from sqlalchemy import Engine
    from wd_discord.entities.channel import Channel
    from wd_discord.snowflake import Snowflake

    from winter_dragon.web.discord_lookup import DiscordLookup


NO_SUCH_CARD = "There's no such card, or you can't see it."


class Refusal(Enum):
    """Why there is no card to show, with the HTTP status and the words that stand in for it."""

    MISSING = (HTTPStatus.NOT_FOUND, NO_SUCH_CARD)
    """The ID is unknown to Discord, or the viewer may not see it; the two look the same."""
    UNANSWERED = (HTTPStatus.SERVICE_UNAVAILABLE, "Discord didn't answer. Try again in a moment.")
    """Discord couldn't be asked about the entity."""

    def __init__(self, status_code: HTTPStatus, message: str) -> None:
        """Pair the status the page is sent with and the message it shows."""
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class CardFact:
    """One labelled line of a card."""

    label: str
    value: str


@dataclass(frozen=True)
class Card:
    """What a card page shows: what the entity is called, its picture, facts, related cards and shared teams."""

    kind: ReferenceKind
    title: str
    image_url: str | None = None
    facts: tuple[CardFact, ...] = ()
    related: tuple[tuple[str, ReferenceLink], ...] = ()
    """Cards this one belongs to, such as the guild of a channel, with what each one is to this card."""
    teams: tuple[str, ...] = ()
    """The names of the lasting teams the viewer and a user card's user are both in."""


def _failure(lookup_status: LookupStatus) -> Refusal:
    """Return the refusal for a lookup that found nothing."""
    return Refusal.MISSING if lookup_status is LookupStatus.UNKNOWN else Refusal.UNANSWERED


def _guild_link(name: str | None, guild_id: Snowflake) -> ReferenceLink:
    """Return the reference link of a guild whose name is already known."""
    named = Named(LookupStatus.FOUND, name) if name is not None else Named(LookupStatus.UNAVAILABLE)
    return link(ReferenceKind.GUILD, guild_id, named)


def _shared_teams(bind: Engine, viewer: Snowflake, subject: Snowflake) -> tuple[str, ...]:
    """Return the names of the lasting teams both members are in."""
    with Session(bind) as session:
        theirs = {team.id for team in teams_of(session, subject)}
        return tuple(team.name for team in teams_of(session, viewer) if team.kind is TeamKind.LASTING and team.id in theirs)


@dataclass(frozen=True)
class CardAccess:
    """The cards one viewer may open."""

    lookup: DiscordLookup
    guilds: frozenset[Snowflake]
    """The guilds the viewer shares with the bot."""
    viewer: Snowflake
    bind: Engine

    async def user(self, subject: Snowflake) -> Card | Refusal:
        """Show a user: to themselves, to someone on a lasting team with them, and to anyone who shares a guild with them."""
        own = subject == self.viewer
        teams = () if own else await run_in_threadpool(_shared_teams, self.bind, self.viewer, subject)
        if not own and not teams and not await self._shares_guild(subject):
            return Refusal.MISSING
        fetched = await self.lookup.user(subject)
        if fetched.entity is None:
            return _failure(fetched.status)
        named = named_user(fetched)
        user = fetched.entity
        facts = (CardFact("Username", user.username),)
        if user.bot:
            facts += (CardFact("Account", "Bot"),)
        return Card(ReferenceKind.USER, named.name or user.username, named.image_url, facts, teams=teams)

    async def guild(self, subject: Snowflake) -> Card | Refusal:
        """Show a guild the viewer shares with the bot."""
        if subject not in self.guilds:
            return Refusal.MISSING
        fetched = await self.lookup.guild(subject)
        if fetched.entity is None:
            return _failure(fetched.status)
        named = named_guild(fetched)
        guild = fetched.entity
        facts = tuple(
            CardFact(label, value)
            for label, value in (
                ("Description", guild.description),
                ("Members", None if guild.approximate_member_count is None else str(guild.approximate_member_count)),
            )
            if value
        )
        return Card(ReferenceKind.GUILD, named.name or str(subject), named.image_url, facts)

    async def role(self, guild_id: Snowflake, role_id: Snowflake) -> Card | Refusal:
        """Show a role of a guild the viewer shares with the bot."""
        if guild_id not in self.guilds:
            return Refusal.MISSING
        fetched = await self.lookup.role(guild_id, role_id)
        if fetched.entity is None:
            return _failure(fetched.status)
        role = fetched.entity
        guild_name = named_guild(await self.lookup.guild(guild_id)).name
        facts = (
            CardFact("Colour", f"#{role.color:06x}" if role.color else "None"),
            CardFact("Shown separately", "Yes" if role.hoist else "No"),
            CardFact("Managed by an integration", "Yes" if role.managed else "No"),
        )
        related = (("Server", _guild_link(guild_name, guild_id)),)
        return Card(ReferenceKind.ROLE, named_role(fetched).name or str(role.id), None, facts, related)

    async def channel(self, channel_id: Snowflake) -> Card | Refusal:
        """Show a channel of a guild the viewer shares with the bot, if the viewer could see it in Discord."""
        fetched = await self.lookup.channel(channel_id)
        if fetched.entity is None:
            return _failure(fetched.status)
        channel = fetched.entity
        guild_id = None if channel.guild is None else channel.guild.id
        if guild_id is None or guild_id not in self.guilds or not await self._may_see(guild_id, channel):
            return Refusal.MISSING
        guild_name = named_guild(await self.lookup.guild(guild_id)).name
        facts = tuple(
            CardFact(label, value)
            for label, value in (
                ("Kind", channel.type.name.replace("_", " ").capitalize()),
                ("Topic", channel.topic),
                ("Age-restricted", "Yes" if channel.nsfw else None),
            )
            if value
        )
        related = (("Server", _guild_link(guild_name, guild_id)),)
        return Card(ReferenceKind.CHANNEL, named_channel(fetched).name or str(channel.id), None, facts, related)

    async def _shares_guild(self, user: Snowflake) -> bool:
        """Whether ``user`` is a member of any guild the viewer shares with the bot."""
        found = await asyncio.gather(*(self.lookup.member(guild, user) for guild in self.guilds))
        return any(member.status is LookupStatus.FOUND for member in found)

    async def _may_see(self, guild_id: Snowflake, channel: Channel) -> bool:
        """Whether the viewer could see ``channel`` in Discord: they are in its guild and hold View Channel there."""
        member, guild = await asyncio.gather(self.lookup.member(guild_id, self.viewer), self.lookup.guild(guild_id))
        if member.entity is None or guild.entity is None:
            return False
        return Permissions.VIEW_CHANNEL in PermissionSolver(guild.entity.model, member.entity.model).in_channel(channel.model)
