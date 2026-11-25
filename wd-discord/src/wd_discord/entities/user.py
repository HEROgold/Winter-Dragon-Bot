"""Users (https://docs.discord.com/developers/resources/user)."""

from dataclasses import dataclass
lazy from typing import TYPE_CHECKING, override

lazy from wd_discord.client import is_network_error
lazy from wd_discord.entities.base import ClientBound, Entity, EntityStore, Partial
lazy from wd_discord.entities.channel import Channel
lazy from wd_discord.resources.channel import Channel as ChannelModel
lazy from wd_discord.resources.guild.user_guild import UserGuild as UserGuildModel
lazy from wd_discord.resources.user import User as UserModel
lazy from wd_discord.resources.user.connection import Connection as ConnectionModel


MAX_GUILDS_PER_PAGE = 200
"""Most guilds Discord returns from one ``GET /users/@me/guilds`` request."""


if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from wd_discord.client import NetworkError
    from wd_discord.components import MessageComponent
    from wd_discord.embed import Embed
    from wd_discord.entities.message import Message
    from wd_discord.image import ImageHash
    from wd_discord.payloads import JsonPayload
    from wd_discord.snowflake import Snowflake


class BaseUser(ClientBound):
    """What can be done to a user knowing only their ID: read them, open a DM, message them."""

    if TYPE_CHECKING:

        @property
        def id(self) -> Snowflake:
            """The ID this object acts on."""

    @property
    def mention(self) -> str:
        """A clickable mention of the user, as ``<@id>``."""
        return f"<@{self.id}>"

    async def fetch(self, *, reuse_response: bool = False) -> User | NetworkError:
        """GET /users/{user_id}.

        Doesn't write to the client's gateway :class:`~wd_discord.cache.StateCache`.
        """
        return self._entity(await self.client.get(t"/users/{self.id}", reuse_response=reuse_response), UserModel, User)

    async def dm(self) -> Channel | NetworkError:
        """POST /users/@me/channels - open the DM channel with this user, or return the one already open."""
        result = await self.client.post(t"/users/@me/channels", json={"recipient_id": str(self.id)})
        return self._entity(result, ChannelModel, Channel)

    async def send(
        self,
        content: str | None = None,
        *,
        embeds: Sequence[Embed] | None = None,
        components: Sequence[MessageComponent] | None = None,
    ) -> Message | NetworkError:
        """Send this user a direct message, opening the DM channel first.

        Fails, as a value, when the user doesn't accept DMs from the bot.
        """
        channel = await self.dm()
        if is_network_error(channel):
            return channel
        return await channel.send(content, embeds=embeds, components=components)


class User(Entity[UserModel], BaseUser):
    """A user, as Discord returned or sent them."""

    @property
    @override
    def id(self) -> Snowflake:
        """The user's ID."""
        return self.model.id

    @property
    def username(self) -> str:
        """The user's username; not unique across the platform."""
        return self.model.username

    @property
    def global_name(self) -> str | None:
        """The user's display name, if set."""
        return self.model.global_name

    @property
    def display_name(self) -> str:
        """The name Discord shows for the user: their display name, else their username."""
        return self.model.global_name or self.model.username

    @property
    def bot(self) -> bool:
        """Whether the user belongs to an application."""
        return bool(self.model.bot)


class CurrentUser(User):
    """The user behind the client's token."""

    async def edit(
        self,
        *,
        username: str | None = None,
        avatar: ImageHash | None = None,
        banner: ImageHash | None = None,
    ) -> CurrentUser | NetworkError:
        """PATCH /users/@me - change the username, avatar or banner; a ``None`` argument leaves it unchanged."""
        payload: JsonPayload = {}
        if username is not None:
            payload["username"] = username
        if avatar is not None:
            payload["avatar"] = str(avatar)
        if banner is not None:
            payload["banner"] = str(banner)
        return self._entity(await self.client.patch(t"/users/@me", json=payload), UserModel, CurrentUser)


class PartialUser(BaseUser, Partial[User]):
    """A user known only by ID."""


class UserGuild(Entity[UserGuildModel]):
    """A guild in the list of the user behind the client's token, with the permissions they hold there."""

    @property
    def id(self) -> Snowflake:
        """The guild's ID."""
        return self.model.id

    @property
    def name(self) -> str:
        """The guild's name."""
        return self.model.name

    @property
    def is_owner(self) -> bool:
        """Whether the user owns the guild."""
        return self.model.owner


class UserConnection(Entity[ConnectionModel]):
    """An account the user behind the client's token connected to Discord, such as their Riot or Steam account."""

    @property
    def id(self) -> str:
        """The account's ID on the connected service."""
        return self.model.id

    @property
    def name(self) -> str:
        """The account's username on the connected service."""
        return self.model.name

    @property
    def type(self) -> str:
        """The connected service, such as ``riotgames``."""
        return self.model.type

    @property
    def verified(self) -> bool:
        """Whether the connection is verified."""
        return self.model.verified

    @property
    def revoked(self) -> bool:
        """Whether the connection is revoked."""
        return self.model.revoked


@dataclass(frozen=True)
class UserStore(EntityStore[PartialUser]):
    """Users the client can see."""

    async def connections(self) -> Generator[UserConnection] | NetworkError:
        """GET /users/@me/connections - the accounts the user behind the client's bearer token connected to Discord.

        Needs the ``connections`` scope.
        """
        return self._entities(await self.client.get(t"/users/@me/connections"), ConnectionModel, UserConnection)

    async def guilds(self) -> Generator[UserGuild] | NetworkError:
        """GET /users/@me/guilds - every guild the user behind the client's token is in.

        A bot token lists the bot's guilds; a bearer token needs the ``guilds`` scope. Reads the pages of 200 one
        after the other, so a failure on any page is the failure returned.
        """
        found: list[UserGuild] = []
        while True:
            params = {"limit": str(MAX_GUILDS_PER_PAGE)}
            if found:
                params["after"] = str(found[-1].id)
            page = self._entities(await self.client.get(t"/users/@me/guilds", params=params), UserGuildModel, UserGuild)
            if is_network_error(page):
                return page
            batch = list(page)
            found.extend(batch)
            if len(batch) < MAX_GUILDS_PER_PAGE:
                return (guild for guild in found)

    async def me(self) -> CurrentUser | NetworkError:
        """GET /users/@me - the user behind the client's token; the client's cache keeps it."""
        me = self._entity(await self.client.get(t"/users/@me"), UserModel, CurrentUser)
        if not is_network_error(me):
            self.client.cache.user = me.model
        return me
