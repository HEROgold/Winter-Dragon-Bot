"""Outbound request bodies and the keyword arguments :meth:`Client.request` accepts."""

from typing import TYPE_CHECKING, TypedDict


if TYPE_CHECKING:
    from httpxyz._client import UseClientDefault
    from httpxyz._types import (
        AuthTypes,
        CookieTypes,
        HeaderTypes,
        QueryParamTypes,
        RequestContent,
        RequestData,
        RequestExtensions,
        RequestFiles,
        TimeoutTypes,
    )

    from wd_discord.responses import InteractionCallbackType, MessageData, ModalData


class JsonPayload(TypedDict, total=False):
    """A JSON payload for a request."""

    recipient_id: str
    max_age: int
    max_uses: int
    temporary: bool
    unique: bool
    username: str
    avatar: str
    banner: str
    data: MessageData | ModalData
    type: InteractionCallbackType
    default_member_permissions: str
    channel_id: str | None
    nick: str | None
    communication_disabled_until: str | None
    delete_message_seconds: int
    messages: list[str]


class OverwritePayload(TypedDict):
    """A permission overwrite on a channel: what a role (``type`` 0) or member (``type`` 1) is allowed and denied."""

    id: str
    type: int
    allow: str
    deny: str


class MemberPayload(TypedDict, total=False):
    """The attributes of a guild member to change; ``None`` clears what Discord lets clear."""

    nick: str | None
    roles: list[str] | None
    mute: bool | None
    deaf: bool | None
    channel_id: str | None
    communication_disabled_until: str | None
    flags: int | None


class ScheduledEventPayload(TypedDict, total=False):
    """The settings of a guild scheduled event to create or change."""

    name: str
    description: str | None
    scheduled_start_time: str
    scheduled_end_time: str | None
    privacy_level: int
    entity_type: int
    channel_id: str | None
    entity_metadata: dict[str, str] | None
    status: int


class ChannelPayload(TypedDict, total=False):
    """The settings of a guild channel to create or change."""

    name: str
    type: int
    topic: str
    position: int
    bitrate: int
    user_limit: int
    rate_limit_per_user: int
    nsfw: bool
    parent_id: str
    permission_overwrites: list[OverwritePayload]


class ThreadPayload(TypedDict, total=False):
    """The settings of a thread to start."""

    name: str
    auto_archive_duration: int


class RequestKwargs(TypedDict, total=False, closed=True):
    """The keyword arguments accepted by :meth:`Client.request` and its convenience methods."""

    content: RequestContent
    data: RequestData
    files: RequestFiles
    json: (
        JsonPayload
        | MessageData
        | ChannelPayload
        | MemberPayload
        | ScheduledEventPayload
        | OverwritePayload
        | ThreadPayload
        | list[JsonPayload]
    )
    params: QueryParamTypes
    headers: HeaderTypes
    cookies: CookieTypes
    auth: AuthTypes | UseClientDefault
    follow_redirects: bool | UseClientDefault
    timeout: TimeoutTypes | UseClientDefault
    extensions: RequestExtensions
