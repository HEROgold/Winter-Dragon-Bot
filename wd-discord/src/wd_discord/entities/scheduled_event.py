"""Guild scheduled events (https://docs.discord.com/developers/resources/guild-scheduled-event)."""

from dataclasses import dataclass
lazy from typing import TYPE_CHECKING, override

lazy from wd_discord.audit import reason_headers
lazy from wd_discord.entities.base import ClientBound, Entity, Partial, no_content
lazy from wd_discord.entities.guild import PartialGuild
lazy from wd_discord.entities.user import User
lazy from wd_discord.resources.guild import ScheduledEvent as ScheduledEventModel


if TYPE_CHECKING:
    from datetime import datetime

    from wd_discord.audit import Reason
    from wd_discord.client import NetworkError, RequestResult
    from wd_discord.image import ImageHash
    from wd_discord.resources.guild import (
        ScheduledEventEntityType,
        ScheduledEventParams,
        ScheduledEventPrivacyLevel,
        ScheduledEventStatus,
    )
    from wd_discord.snowflake import Snowflake


class BaseScheduledEvent(ClientBound):
    """What can be done to a scheduled event knowing only its guild and ID: read it, change it, delete it."""

    if TYPE_CHECKING:

        @property
        def id(self) -> Snowflake:
            """The event's ID."""

        @property
        def guild_id(self) -> Snowflake:
            """The guild the event is in."""

    @property
    def guild(self) -> PartialGuild:
        """The guild the event is in."""
        return PartialGuild(self.client, self.guild_id)

    async def fetch(self, *, reuse_response: bool = False) -> ScheduledEvent | NetworkError:
        """GET /guilds/{guild_id}/scheduled-events/{event_id}."""
        route = t"/guilds/{self.guild_id}/scheduled-events/{self.id}"
        return self._event(await self.client.get(route, reuse_response=reuse_response))

    async def edit(self, params: ScheduledEventParams, *, reason: Reason = None) -> ScheduledEvent | NetworkError:
        """PATCH /guilds/{guild_id}/scheduled-events/{event_id} - change the settings set in ``params``.

        Needs MANAGE_EVENTS, or CREATE_EVENTS for an event the client created.
        """
        route = t"/guilds/{self.guild_id}/scheduled-events/{self.id}"
        return self._event(await self.client.patch(route, json=params.to_json(), headers=reason_headers(reason)))

    async def delete(self, *, reason: Reason = None) -> NetworkError | None:
        """DELETE /guilds/{guild_id}/scheduled-events/{event_id}.

        Needs MANAGE_EVENTS, or CREATE_EVENTS for an event the client created.
        """
        route = t"/guilds/{self.guild_id}/scheduled-events/{self.id}"
        return no_content(await self.client.delete(route, headers=reason_headers(reason)))

    def _event(self, result: RequestResult) -> ScheduledEvent | NetworkError:
        """Return the failure in ``result``, or its body as a :class:`ScheduledEvent`."""
        return self._entity(result, ScheduledEvent)


@dataclass(frozen=True)
class ScheduledEvent(Entity[ScheduledEventModel], BaseScheduledEvent):
    """A guild scheduled event, as Discord returned it."""

    @property
    @override
    def id(self) -> Snowflake:
        """The event's ID."""
        return self.model.id

    @property
    @override
    def guild_id(self) -> Snowflake:
        """The guild the event is in."""
        return self.model.guild_id

    @property
    def name(self) -> str:
        """The event's name."""
        return self.model.name

    @property
    def description(self) -> str | None:
        """The event's description."""
        return self.model.description

    @property
    def starts_at(self) -> datetime:
        """When the event starts."""
        return self.model.scheduled_start_time

    @property
    def ends_at(self) -> datetime | None:
        """When the event ends; always set for an external event."""
        return self.model.scheduled_end_time

    @property
    def privacy_level(self) -> ScheduledEventPrivacyLevel:
        """Who can see the event."""
        return self.model.privacy_level

    @property
    def status(self) -> ScheduledEventStatus:
        """Where the event is in its life."""
        return self.model.status

    @property
    def entity_type(self) -> ScheduledEventEntityType:
        """Where the event takes place."""
        return self.model.entity_type

    @property
    def location(self) -> str | None:
        """Where an external event takes place."""
        metadata = self.model.entity_metadata
        return None if metadata is None else metadata.location

    @property
    def creator(self) -> User | None:
        """The user who created the event, when Discord sent them."""
        return None if self.model.creator is None else User(self.client, self.model.creator)

    @property
    def user_count(self) -> int | None:
        """How many users are interested in the event, when Discord counted them."""
        return self.model.user_count

    @property
    def image(self) -> ImageHash | None:
        """The event's cover image hash."""
        return self.model.image


@dataclass(frozen=True)
class PartialScheduledEvent(BaseScheduledEvent, Partial[ScheduledEvent]):
    """A scheduled event known only by guild and ID."""

    guild_id: Snowflake
    """The guild the event is in."""
