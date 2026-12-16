"""Shared fixtures for the wd-bot test suite: an in-memory database, a recording client, and interaction builders."""

lazy from typing import TYPE_CHECKING, Protocol

lazy import pytest
lazy from wd_bot.testing import detached_cog
lazy from wd_db.testing import sqlite_engine
lazy from wd_discord import CommandInteraction, ComponentInteraction, ModalSubmitInteraction
lazy from wd_discord.components import ComponentType
lazy from wd_discord.gateway.events import CommandInteraction as CommandInteractionModel
lazy from wd_discord.gateway.events import ComponentInteraction as ComponentInteractionModel
lazy from wd_discord.gateway.events import InteractionData, InteractionType, MessageComponentData, ModalSubmitData
lazy from wd_discord.gateway.events import ModalSubmitInteraction as ModalSubmitInteractionModel
lazy from wd_discord.permissions import Permissions
lazy from wd_discord.resources.guild import GuildMember
lazy from wd_discord.resources.user import User
lazy from wd_discord.snowflake import Snowflake
lazy from wd_discord.testing import RecordingClient, member_json, message_json, user_json


if TYPE_CHECKING:
    lazy from collections.abc import Sequence

    lazy from sqlalchemy import Engine
    lazy from wd_discord.gateway.events import InteractionDataOption, ResolvedData


@pytest.fixture(autouse=True)
def riot_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the bot a Riot API key, so the Riot features are on; a test of a missing key sets it to ``""``."""
    from winter_dragon.cogs.riot.settings import RiotSettings  # noqa: PLC0415

    monkeypatch.setattr(RiotSettings, "api_key", "RGAPI-test")


@pytest.fixture
def no_riot_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Take the bot's Riot API key away, after :func:`riot_api_key` set it; request it before fixtures that build an app."""
    from winter_dragon.cogs.riot.settings import RiotSettings  # noqa: PLC0415

    monkeypatch.setattr(RiotSettings, "api_key", "")


@pytest.fixture
def discord_client() -> RecordingClient:
    """Return a client that records requests instead of sending them; the builders' interactions use it."""
    return RecordingClient()


@pytest.fixture
def engine() -> Engine:
    """Return an in-memory sqlite engine with every table created, shared across threads."""
    return sqlite_engine()


class InteractionFactory(Protocol):
    """Builds an application-command interaction, as the ``make_interaction`` fixture returns."""

    def __call__(  # noqa: PLR0913 - mirrors the fixture's builder
        self,
        name: str = "c",
        *,
        options: Sequence[InteractionDataOption] = (),
        resolved: ResolvedData | None = None,
        user: User | None = ...,
        guild_id: int | None = None,
        channel_id: int | None = None,
        permissions: Permissions | None = None,
        app_permissions: Permissions | None = None,
        roles: Sequence[int] = (),
    ) -> CommandInteraction:
        """Build the interaction."""
        ...


ASKER = User.model_validate(user_json(username="asker"))
"""The default invoking user of :func:`make_interaction`."""

_ERROR_REPLY = {
    "embeds": [
        {
            "title": "Something went wrong",
            "description": "Something went wrong running this command.",
            "color": 0xFF0000,
            "footer": {"text": "If it keeps happening, tell the bot's owners this ID: 1"},
        },
    ],
    "flags": 64,
}
"""The ephemeral error reply to interaction 1 (the ID ``make_interaction`` and ``make_component_interaction`` give)."""


@pytest.fixture
def error_reply() -> dict[str, object]:
    """Return the ephemeral error reply wd-bot sends to interaction 1 when its handler raises."""
    return _ERROR_REPLY


DEFAULT_GUILD_ID = 1
"""The guild a :func:`make_interaction` member is in when the test names none: Discord sends members with their guild."""
DEFAULT_CHANNEL_ID = 2
"""The channel a guild interaction comes from when a test doesn't say."""


def _sender(
    user: User | None,
    guild_id: int | None,
    channel_id: int | None,
    permissions: Permissions | None,
    roles: Sequence[int] = (),
) -> dict[str, object]:
    """Return who sent an interaction from where, as Discord does: from a guild, the user comes inside ``member``."""
    if guild_id is None and permissions is None:
        return {"user": user, "channel_id": channel_id}
    member = GuildMember(
        user=user, roles=[Snowflake(role) for role in roles], joined_at=None, deaf=False, mute=False, permissions=permissions
    )
    channel = channel_id if channel_id is not None else DEFAULT_CHANNEL_ID
    return {"member": member, "guild_id": DEFAULT_GUILD_ID if guild_id is None else guild_id, "channel_id": channel}


@pytest.fixture
def make_interaction(discord_client: RecordingClient) -> InteractionFactory:
    """Return a builder for a ``/name`` interaction with the given options, invoked by ``user``, bound to ``discord_client``.

    ``guild_id`` and ``channel_id`` say where it was sent from; by default, nowhere in particular. From a guild,
    ``user`` is a member holding ``permissions`` and ``roles``; ``app_permissions`` are the bot's in that channel.
    """

    def build(  # noqa: PLR0913 - one keyword per interaction field a test may set
        name: str = "c",
        *,
        options: Sequence[InteractionDataOption] = (),
        resolved: ResolvedData | None = None,
        user: User | None = ASKER,
        guild_id: int | None = None,
        channel_id: int | None = None,
        permissions: Permissions | None = None,
        app_permissions: Permissions | None = None,
        roles: Sequence[int] = (),
    ) -> CommandInteraction:
        model = CommandInteractionModel(
            id="1",
            application_id="2",
            type=InteractionType.APPLICATION_COMMAND,
            token="tok",  # noqa: S106
            version=1,
            **_sender(user, guild_id, channel_id, permissions, roles),
            app_permissions=app_permissions,
            data=InteractionData(id="10", name=name, type=1, options=list(options), resolved=resolved),
        )
        return CommandInteraction(discord_client, model)

    return build


class ComponentInteractionFactory(Protocol):
    """Builds a button-click or select-menu interaction, as the ``make_component_interaction`` fixture returns."""

    def __call__(
        self,
        custom_id: str,
        *,
        user: User | None = ...,
        guild_id: int | None = None,
        permissions: Permissions | None = None,
        values: Sequence[str] | None = None,
        roles: Sequence[int] = (),
    ) -> ComponentInteraction:
        """Build the interaction."""
        ...


@pytest.fixture
def make_component_interaction(discord_client: RecordingClient) -> ComponentInteractionFactory:
    """Return a builder for a click on the component ``custom_id``, by ``user``, bound to ``discord_client``.

    ``guild_id`` makes it a click on a message in that guild, by a member holding ``permissions``.
    ``values`` makes it a pick in a user select menu, with those chosen IDs, instead of a button click.
    """

    def build(
        custom_id: str,
        *,
        user: User | None = ASKER,
        guild_id: int | None = None,
        permissions: Permissions | None = None,
        values: Sequence[str] | None = None,
        roles: Sequence[int] = (),
    ) -> ComponentInteraction:
        data = (
            MessageComponentData(custom_id=custom_id, component_type=ComponentType.USER_SELECT, values=list(values))
            if values is not None
            else MessageComponentData(custom_id=custom_id, component_type=ComponentType.BUTTON)
        )
        model = ComponentInteractionModel(
            id="1",
            application_id="2",
            type=InteractionType.MESSAGE_COMPONENT,
            token="tok",  # noqa: S106
            version=1,
            **_sender(user, guild_id, None, permissions, roles),
            data=data,
            message=message_json(id="11"),
        )
        return ComponentInteraction(discord_client, model)

    return build


class ModalSubmitFactory(Protocol):
    """Builds a modal-submit interaction, as the ``make_modal_submit`` fixture returns."""

    def __call__(
        self,
        custom_id: str,
        values: dict[str, str],
        *,
        user: User | None = ...,
        guild_id: int | None = None,
        channel_id: int | None = None,
        permissions: Permissions | None = None,
    ) -> ModalSubmitInteraction:
        """Build the interaction."""
        ...


@pytest.fixture
def make_modal_submit(discord_client: RecordingClient) -> ModalSubmitFactory:
    """Return a builder for the submit of the modal ``custom_id`` with one text input per ``values`` entry.

    From a guild, ``user`` is a member holding ``permissions``.
    """

    def build(
        custom_id: str,
        values: dict[str, str],
        *,
        user: User | None = ASKER,
        guild_id: int | None = None,
        channel_id: int | None = None,
        permissions: Permissions | None = None,
    ) -> ModalSubmitInteraction:
        inputs = [{"type": 18, "component": {"type": 4, "custom_id": name, "value": value}} for name, value in values.items()]
        model = ModalSubmitInteractionModel(
            id="1",
            application_id="2",
            type=InteractionType.MODAL_SUBMIT,
            token="tok",  # noqa: S106
            version=1,
            **_sender(user, guild_id, channel_id, permissions),
            data=ModalSubmitData(custom_id=custom_id, components=inputs),
        )
        return ModalSubmitInteraction(discord_client, model)

    return build


@pytest.fixture
def clash_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix the clock of the Clash registration cog at :data:`~winter_dragon.cogs.clash.testing.NOW`."""
    from winter_dragon.cogs.clash import registration_cog  # noqa: PLC0415
    from winter_dragon.cogs.clash.testing import NOW  # noqa: PLC0415

    monkeypatch.setattr(registration_cog, "utc_now", lambda: NOW)


@pytest.fixture
def clash_discord(discord_client: RecordingClient) -> RecordingClient:
    """Return the client interactions are bound to, answering what a Clash board asks Discord."""
    from winter_dragon.cogs.clash.testing import BOARD_MESSAGE, CAPTAIN, CHANNEL, GUILD, SECOND, THIRD  # noqa: PLC0415

    for member in (CAPTAIN, SECOND, THIRD):
        discord_client.reply("GET", f"/guilds/{GUILD}/members/{member}", member_json())
    discord_client.reply(
        "POST",
        f"/channels/{CHANNEL}/messages",
        message_json(id=str(BOARD_MESSAGE), channel_id=str(CHANNEL)),
    )
    discord_client.reply("PATCH", f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}", message_json(id=str(BOARD_MESSAGE)))
    # The board's thread has the board's ID.
    discord_client.reply("POST", f"/channels/{BOARD_MESSAGE}/messages", message_json(id="950", channel_id=str(BOARD_MESSAGE)))
    return discord_client


@pytest.fixture
def registrations(engine: Engine, clash_discord: RecordingClient, clash_clock: None) -> object:
    """Return the Clash registration cog, on a clock fixed at the test Clash's week."""
    from winter_dragon.cogs.clash.registration_cog import ClashRegistrations  # noqa: PLC0415

    return detached_cog(ClashRegistrations, engine=engine, client=clash_discord)


@pytest.fixture
def clash_days(engine: Engine) -> tuple[int, int]:
    """Store the test Clash with a linked captain and registration on; return the IDs of its two days."""
    from winter_dragon.cogs.clash.testing import CAPTAIN, enable, link, store_world_days  # noqa: PLC0415

    first, second = store_world_days(engine)
    link(engine, CAPTAIN)
    enable(engine)
    return first, second
