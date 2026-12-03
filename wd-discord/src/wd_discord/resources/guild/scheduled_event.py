"""Guild scheduled events and their request bodies (https://docs.discord.com/developers/resources/guild-scheduled-event)."""

from datetime import datetime
from typing import Annotated
lazy from typing import Self, override

from pydantic import BaseModel, ConfigDict, Field, model_validator

from wd_discord.image import ImageHash
from wd_discord.models import DiscordModel
from wd_discord.open_enum import OpenIntEnum
from wd_discord.resources.user import User
from wd_discord.snowflake import Snowflake
lazy from wd_discord.payloads import ScheduledEventPayload


MAX_EVENT_NAME_LENGTH = 100
"""The most characters a scheduled event's name may have."""
MAX_EVENT_DESCRIPTION_LENGTH = 1000
"""The most characters a scheduled event's description may have."""
MAX_EVENT_LOCATION_LENGTH = 100
"""The most characters an external event's location may have."""


class ScheduledEventPrivacyLevel(OpenIntEnum):
    """Who can see a scheduled event.

    https://docs.discord.com/developers/resources/guild-scheduled-event#guild-scheduled-event-object-guild-scheduled-event-privacy-level
    """

    GUILD_ONLY = 2
    """Only members of the guild can see it."""


class ScheduledEventEntityType(OpenIntEnum):
    """Where a scheduled event takes place.

    https://docs.discord.com/developers/resources/guild-scheduled-event#guild-scheduled-event-object-guild-scheduled-event-entity-types
    """

    STAGE_INSTANCE = 1
    VOICE = 2
    EXTERNAL = 3
    """Somewhere outside Discord, named by the event's location; it needs an end time."""


class ScheduledEventStatus(OpenIntEnum):
    """Where a scheduled event is in its life.

    https://docs.discord.com/developers/resources/guild-scheduled-event#guild-scheduled-event-object-guild-scheduled-event-status

    Once an event is completed or canceled its status can't change.
    """

    SCHEDULED = 1
    ACTIVE = 2
    COMPLETED = 3
    CANCELED = 4


class ScheduledEventMetadata(DiscordModel):
    """https://docs.discord.com/developers/resources/guild-scheduled-event#guild-scheduled-event-object-guild-scheduled-event-entity-metadata."""

    location: str | None = None
    """Where an external event takes place."""


class ScheduledEvent(DiscordModel):
    """https://docs.discord.com/developers/resources/guild-scheduled-event#guild-scheduled-event-object."""

    id: Snowflake
    """The event's ID."""
    guild_id: Snowflake
    """The guild the event is in."""
    channel_id: Snowflake | None = None
    """The stage or voice channel the event takes place in; ``None`` for an external event."""
    creator_id: Snowflake | None = None
    """The user who created the event; ``None`` for events made before 2021-10-25."""
    name: str
    """The event's name."""
    description: str | None = None
    """The event's description."""
    scheduled_start_time: datetime
    """When the event starts."""
    scheduled_end_time: datetime | None = None
    """When the event ends; always set for an external event."""
    privacy_level: ScheduledEventPrivacyLevel
    """Who can see the event."""
    status: ScheduledEventStatus
    """Where the event is in its life."""
    entity_type: ScheduledEventEntityType
    """Where the event takes place."""
    entity_id: Snowflake | None = None
    """The ID of what the event takes place in, when that has one."""
    entity_metadata: ScheduledEventMetadata | None = None
    """Where an external event takes place."""
    creator: User | None = None
    """The user who created the event."""
    user_count: int | None = None
    """How many users are interested in the event."""
    image: ImageHash | None = None
    """The event's cover image hash."""


class _EventSettings(BaseModel):
    """What a scheduled event is created with or changed to; only the fields set are sent.

    A field passed as ``None`` is sent as ``null``, which clears what Discord lets clear.
    """

    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=MAX_EVENT_DESCRIPTION_LENGTH)] | None = None
    """The event's description."""
    scheduled_end_time: datetime | None = None
    """When the event ends; an external event needs one."""
    channel_id: Snowflake | None = None
    """The stage or voice channel the event takes place in; ``None`` for an external event."""
    location: Annotated[str, Field(min_length=1, max_length=MAX_EVENT_LOCATION_LENGTH)] | None = None
    """Where an external event takes place; sent as the event's entity metadata."""

    def to_json(self) -> ScheduledEventPayload:
        """Return the request body: the fields set, with the location as entity metadata."""
        body = self.model_dump(mode="json", exclude_unset=True)
        if "location" in body:
            location = body.pop("location")
            body["entity_metadata"] = None if location is None else {"location": location}
        return ScheduledEventPayload(**body)


class GuildScheduledEventParams(_EventSettings):
    """A new scheduled event; Discord requires its name and start time.

    An :attr:`~ScheduledEventEntityType.EXTERNAL` event also needs a ``location`` and a ``scheduled_end_time``.
    """

    name: Annotated[str, Field(min_length=1, max_length=MAX_EVENT_NAME_LENGTH)]
    """The event's name."""
    scheduled_start_time: datetime
    """When the event starts."""
    privacy_level: ScheduledEventPrivacyLevel = ScheduledEventPrivacyLevel.GUILD_ONLY
    """Who can see the event; Discord only has guild-only events."""
    entity_type: ScheduledEventEntityType = ScheduledEventEntityType.EXTERNAL
    """Where the event takes place; external by default."""

    @model_validator(mode="after")
    def _check_external_event(self) -> Self:
        """Refuse an external event without the location and end time Discord requires of it."""
        if self.entity_type is ScheduledEventEntityType.EXTERNAL and (self.location is None or self.scheduled_end_time is None):
            msg = "An external event needs a location and an end time"
            raise ValueError(msg)
        return self

    @override
    def to_json(self) -> ScheduledEventPayload:
        """Return the request body: the fields set, the privacy level and the entity type always."""
        body = super().to_json()
        body["privacy_level"] = int(self.privacy_level)
        body["entity_type"] = int(self.entity_type)
        return body


class ScheduledEventParams(_EventSettings):
    """The scheduled event settings to change; the rest stay as they are."""

    name: Annotated[str, Field(min_length=1, max_length=MAX_EVENT_NAME_LENGTH)] | None = None
    """The event's name."""
    scheduled_start_time: datetime | None = None
    """When the event starts."""
    entity_type: ScheduledEventEntityType | None = None
    """Where the event takes place."""
    status: ScheduledEventStatus | None = None
    """The event's new status: scheduled to active or canceled, active to completed."""
