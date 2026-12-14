"""Unit tests: Bot's command registry, INTERACTION_CREATE dispatch, startup sync and hot reload (no real Discord calls)."""

import asyncio
import importlib
import sys
import types
from typing import TYPE_CHECKING, ClassVar

import pytest
from wd_bot.auto_sync import CommandSyncer
from wd_bot.bot import Bot
from wd_bot.cogs import Cog, GroupCog
from wd_bot.commands import CommandGroup
from wd_bot.registry import GLOBAL, Scope
from wd_discord import CommandInteraction, Message
from wd_discord.gateway import EventName
from wd_discord.gateway.events import InteractionDataOption
from wd_discord.gateway.events import Message as MessageModel
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, message_json, user_json
from wd_errors.extension import ExtensionError


if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from conftest import InteractionFactory
    from wd_bot.registry import Entry


CALLS: list[CommandInteraction] = []


class _PingCog(Cog, auto_load=False):
    @Cog.command(name="ping", description="d")
    async def ping(self, interaction: CommandInteraction) -> None:
        CALLS.append(interaction)


class _SubPingCog(_PingCog, auto_load=False):
    """Inherits the command from a parent class."""


class _AutoPingCog(Cog):
    """Auto-loading cog (the default), as real extension cogs are."""

    @Cog.command(name="auto-ping", description="d")
    async def auto_ping(self, interaction: CommandInteraction) -> None:
        CALLS.append(interaction)


def _make_bot(client: RecordingClient | None = None) -> Bot:
    bot = Bot()
    bot.loop = asyncio.get_running_loop()
    bot.client = client or RecordingClient()
    return bot


def _entry(bot: Bot, name: str, guild_id: int | None = None) -> Entry:
    entry = bot.registry.entry(name, None if guild_id is None else Snowflake(guild_id))
    assert entry is not None
    return entry


async def test_add_cog_registers_commands() -> None:
    bot = _make_bot()
    cog = _PingCog(bot=bot)
    await bot.add_cog(cog)
    assert _entry(bot, "ping").cog is cog


async def test_add_cog_registers_inherited_commands() -> None:
    bot = _make_bot()
    cog = _SubPingCog(bot=bot)
    await bot.add_cog(cog)
    assert _entry(bot, "ping").cog is cog


class _OtherPingCog(Cog, auto_load=False):
    @Cog.command(name="ping", description="d")
    async def ping(self, interaction: CommandInteraction) -> None:
        CALLS.append(interaction)


async def test_add_cog_warns_on_duplicate_command_name(caplog: pytest.LogCaptureFixture) -> None:
    bot = _make_bot()
    await bot.add_cog(_PingCog(bot=bot))
    other = _OtherPingCog(bot=bot)
    await bot.add_cog(other)
    assert _entry(bot, "ping").cog is other
    assert "Duplicate command 'ping'" in caplog.text


async def test_dispatch_interaction_invokes_matching_command(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    CALLS.clear()
    bot = _make_bot(discord_client)
    await bot.add_cog(_PingCog(bot=bot))
    interaction = make_interaction("ping")
    await bot._dispatch_interaction(interaction)
    assert [interaction] == CALLS


async def _drain_tasks() -> None:
    """Wait for every task :meth:`Bot._dispatch` scheduled."""
    await asyncio.gather(*(task for task in asyncio.all_tasks() if task is not asyncio.current_task()))


async def test_dispatch_routes_an_interaction_to_its_command(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    CALLS.clear()
    bot = _make_bot(discord_client)
    await bot.add_cog(_PingCog(bot=bot))
    interaction = make_interaction("ping")
    await bot._dispatch(EventName.INTERACTION_CREATE, interaction.model)
    await _drain_tasks()
    assert [interaction] == CALLS


class _MessageCog(Cog, auto_load=False):
    received: ClassVar[list[Message]] = []

    @Cog.listener(EventName.MESSAGE_CREATE)
    async def on_message_create(self, message: Message) -> None:
        self.received.append(message)


async def test_dispatch_hands_listeners_the_bound_entity(discord_client: RecordingClient) -> None:
    bot = _make_bot(discord_client)
    await bot.add_cog(_MessageCog(bot=bot))
    data = message_json(id="1", channel_id="2", author=user_json(), content="hi", timestamp="2026-10-22T00:00:00+00:00")
    model = MessageModel.model_validate(data)
    await bot._dispatch(EventName.MESSAGE_CREATE, model)
    await _drain_tasks()
    assert _MessageCog.received == [Message(discord_client, model)]
    discord_client.reply("POST", "/channels/2/messages", data)
    await _MessageCog.received[0].channel.send("pong")
    assert len(discord_client.requests_to("POST", "/channels/2/messages")) == 1


async def test_a_removed_cogs_listeners_are_no_longer_called(discord_client: RecordingClient) -> None:
    _MessageCog.received.clear()
    bot = _make_bot(discord_client)
    cog = _MessageCog(bot=bot)
    await bot.add_cog(cog)
    await bot.remove_cog(cog)
    model = MessageModel.model_validate(
        message_json(id="1", channel_id="2", author=user_json(), content="hi", timestamp="2026-10-22T00:00:00+00:00")
    )
    await bot._dispatch(EventName.MESSAGE_CREATE, model)
    await _drain_tasks()
    assert _MessageCog.received == []


async def test_dispatch_unknown_command_is_ignored(make_interaction: InteractionFactory) -> None:
    CALLS.clear()
    bot = _make_bot()
    await bot._dispatch_interaction(make_interaction("nope"))
    assert CALLS == []


async def test_add_cogs_registers_commands_before_any_other_await() -> None:
    bot = _make_bot()
    module = types.ModuleType("fake_ext")
    module._AutoPingCog = _AutoPingCog  # noqa: SLF001
    module.Cog = Cog
    # add_cogs must not rely on the scheduled auto_load task: the registry is filled on return.
    await bot.extensions.add_cogs(module)
    assert bot.registry.entry("auto-ping") is not None


async def test_a_cog_that_is_not_available_is_not_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_AutoPingCog, "available", classmethod(lambda _cls: False))
    bot = _make_bot()
    module = types.ModuleType("fake_ext")
    module._AutoPingCog = _AutoPingCog  # noqa: SLF001

    await bot.extensions.add_cogs(module)

    assert bot.registry.entry("auto-ping") is None
    assert "_AutoPingCog" not in bot.cogs


class _FakeSyncer:
    def __init__(self) -> None:
        self.calls: list[tuple[object, set[Scope]]] = []
        self.allow_writes: bool | None = None

    async def sync(self, client: object, scopes: Iterable[Scope], *, allow_writes: bool = True) -> None:
        self.calls.append((client, set(scopes)))
        self.allow_writes = allow_writes


def _fake_syncer(bot: Bot) -> _FakeSyncer:
    fake = _FakeSyncer()
    bot.syncer = fake
    return fake


async def test_syncer_defaults_and_can_be_swapped() -> None:
    bot = _make_bot()
    assert isinstance(bot.syncer, CommandSyncer)
    fake = _fake_syncer(bot)
    assert bot.syncer is fake


async def test_sync_commands_delegates_every_scope_to_syncer() -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    await bot.add_cog(_PingCog(bot=bot))
    client = object()
    await bot.sync_commands(client)  # type: ignore[arg-type]
    assert len(fake.calls) == 1
    assert fake.calls[0][0] is client
    assert fake.calls[0][1] == {GLOBAL}


async def test_sync_commands_allows_writes_by_default() -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    await bot.add_cog(_PingCog(bot=bot))
    await bot.sync_commands(object())  # type: ignore[arg-type]
    assert fake.allow_writes is True


async def test_sync_commands_refuses_writes_with_no_commands_registered() -> None:
    """An empty registry almost always means loading broke; a PUT would wipe every command from Discord."""
    bot = _make_bot()
    fake = _fake_syncer(bot)
    await bot.sync_commands(object())  # type: ignore[arg-type]
    assert fake.allow_writes is False


def _extensions_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    modules: dict[str, str],
) -> types.ModuleType:
    """Write a package ``name`` holding ``modules`` (module name -> source) and import it."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "modules", dict(sys.modules))
    monkeypatch.syspath_prepend(str(tmp_path))
    package = tmp_path / name
    package.mkdir()
    (package / "__init__.py").write_text("")
    for module, source in modules.items():
        (package / f"{module}.py").write_text(source)
    return importlib.import_module(name)


async def test_failed_extension_disables_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    await bot.add_cog(_PingCog(bot=bot))
    bot.extensions.package = _extensions_package(tmp_path, monkeypatch, "wd_ext_broken", {"broken": "raise ValueError"})
    await bot.extensions.load_all()
    await bot.sync_commands(object())  # type: ignore[arg-type]
    assert fake.allow_writes is False
    assert bot.extensions.failed == {"broken"}


async def test_successful_load_clears_failed_extension(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bot = _make_bot()
    bot.extensions.package = _extensions_package(tmp_path, monkeypatch, "wd_ext_fixed", {"fixed": "raise ValueError"})
    await bot.extensions.load_all()
    (tmp_path / "wd_ext_fixed" / "fixed.py").write_text("")
    importlib.invalidate_caches()
    await bot.extensions.load("fixed")
    assert bot.extensions.failed == set()


class _BrokenSyncer:
    async def sync(self, client: object, scopes: Iterable[Scope], *, allow_writes: bool = True) -> None:  # noqa: ARG002
        msg = "discord is down"
        raise RuntimeError(msg)


async def test_startup_sync_logs_failure_instead_of_raising(caplog: pytest.LogCaptureFixture) -> None:
    bot = _make_bot()
    bot.syncer = _BrokenSyncer()
    await bot._startup_sync(object())  # type: ignore[arg-type]
    err = caplog.text
    assert "Startup command sync failed" in err
    assert "discord is down" in err


async def test_discovery_failure_disables_writes() -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    await bot.add_cog(_PingCog(bot=bot))
    bot.extensions.package = types.ModuleType("no_path_package")  # no __path__: discovery raises
    await bot.extensions.load_all()
    await bot.sync_commands(object())  # type: ignore[arg-type]
    assert fake.allow_writes is False
    assert bot.extensions.failed == {"no_path_package"}


class _BoomCog(Cog, auto_load=False):
    @Cog.command(name="boom", description="d")
    async def boom(self, interaction: CommandInteraction) -> None:  # noqa: ARG002
        msg = "handler broke"
        raise RuntimeError(msg)


FOLLOWUP_JSON = message_json(content="Something went wrong running this command.")


class _DeferThenBoomCog(Cog, auto_load=False):
    @Cog.command(name="defer-boom", description="d")
    async def defer_boom(self, interaction: CommandInteraction) -> None:
        await interaction.defer()
        msg = "handler broke after deferring"
        raise RuntimeError(msg)


async def test_dispatch_sends_ephemeral_error_when_handler_raises(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    error_reply: dict[str, object],
) -> None:
    bot = _make_bot(discord_client)
    await bot.add_cog(_BoomCog(bot=bot))

    await bot._dispatch_interaction(make_interaction("boom"))

    assert discord_client.interaction_responses() == [
        {"type": 4, "data": error_reply},
    ]


async def test_dispatch_error_reply_after_a_deferred_response_is_a_followup(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    error_reply: dict[str, object],
) -> None:
    bot = _make_bot(discord_client)
    discord_client.reply("POST", "/webhooks/2/tok", FOLLOWUP_JSON)
    await bot.add_cog(_DeferThenBoomCog(bot=bot))

    await bot._dispatch_interaction(make_interaction("defer-boom"))

    assert [(sent.path, sent.json) for sent in discord_client.sent] == [
        ("/interactions/1/tok/callback", {"type": 5}),
        ("/webhooks/2/tok", error_reply),
    ]


async def test_dispatch_sends_no_error_reply_on_success(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    bot = _make_bot(discord_client)
    await bot.add_cog(_PingCog(bot=bot))

    await bot._dispatch_interaction(make_interaction("ping"))

    assert discord_client.sent == []


class _AdminTools(GroupCog, auto_load=False):
    """Admin tools."""

    @Cog.command(name="ping", description="d")
    async def ping(self, interaction: CommandInteraction) -> None:
        CALLS.append(interaction)


async def test_group_cog_registers_one_group_and_dispatches_subcommands(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    CALLS.clear()
    bot = _make_bot(discord_client)
    cog = _AdminTools(bot=bot)
    await bot.add_cog(cog)

    group = _entry(bot, "admin-tools").command
    assert isinstance(group, CommandGroup)
    assert group.description == "Admin tools."
    assert list(group.subcommands) == ["ping"]
    assert bot.registry.entry("ping") is None

    interaction = make_interaction("admin-tools", options=[InteractionDataOption(name="ping", type=1)])
    await bot._dispatch_interaction(interaction)
    assert [interaction] == CALLS


async def test_load_extension_reuses_an_already_imported_module() -> None:
    """A module another extension imported isn't executed again; a second copy would redefine its SQLModel tables."""
    bot = _make_bot()
    bot.extensions.package = importlib.import_module("winter_dragon.cogs")
    imported = importlib.import_module("winter_dragon.cogs.steam.models")

    await bot.extensions.load("steam.models")

    assert bot.extensions.failed == set()
    assert sys.modules["winter_dragon.cogs.steam.models"] is imported


GUILD_CALLS: list[CommandInteraction] = []


class _GuildPingCog(Cog, auto_load=False):
    @Cog.command(name="ping", description="d", guild_ids=[9])
    async def ping(self, interaction: CommandInteraction) -> None:
        GUILD_CALLS.append(interaction)


async def test_dispatch_prefers_the_guilds_own_command_over_the_global_one(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    CALLS.clear()
    GUILD_CALLS.clear()
    bot = _make_bot(discord_client)
    await bot.add_cog(_PingCog(bot=bot))
    await bot.add_cog(_GuildPingCog(bot=bot))
    guild_model = make_interaction("ping").model.model_copy(update={"guild_id": Snowflake(9)})
    in_guild = CommandInteraction(discord_client, guild_model)
    in_dm = make_interaction("ping")

    await bot._dispatch_interaction(in_guild)
    await bot._dispatch_interaction(in_dm)

    assert [in_guild] == GUILD_CALLS
    assert [in_dm] == CALLS
    assert bot.registry.scopes() == {GLOBAL, Scope(Snowflake(9))}


async def test_remove_cog_unregisters_its_commands_and_returns_their_scopes() -> None:
    bot = _make_bot()
    cog = _GuildPingCog(bot=bot)
    await bot.add_cog(cog)

    scopes = await bot.remove_cog(cog)

    assert scopes == {Scope(Snowflake(9))}
    assert bot.registry.entry("ping", Snowflake(9)) is None
    assert "_GuildPingCog" not in bot.cogs


_EXTENSION_SOURCE = """
from wd_bot.cogs import Cog


class ReloadMe(Cog):
    @Cog.command(name="{name}", description="d")
    async def run(self, interaction) -> None:
        pass
"""


async def _load_reloadable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bot: Bot, module_name: str) -> Path:
    """Write a one-command extension module, import it and register its cog; return the module's file."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(tmp_path))
    path = tmp_path / f"{module_name}.py"
    path.write_text(_EXTENSION_SOURCE.format(name="old"))
    module = importlib.import_module(module_name)
    monkeypatch.setitem(sys.modules, module_name, module)
    await bot.extensions.add_cogs(module)
    return path


async def test_reload_extension_swaps_the_cogs_and_syncs_their_scopes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    path = await _load_reloadable(tmp_path, monkeypatch, bot, "wd_reload_ok")
    old_cog = _entry(bot, "old").cog
    path.write_text(_EXTENSION_SOURCE.format(name="new"))

    await bot.reload_extension("wd_reload_ok")

    assert bot.registry.entry("old") is None
    assert _entry(bot, "new").cog is not old_cog
    assert fake.calls[-1][1] == {GLOBAL}


async def test_failed_reload_keeps_the_old_cogs_registered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bot = _make_bot()
    fake = _fake_syncer(bot)
    path = await _load_reloadable(tmp_path, monkeypatch, bot, "wd_reload_broken")
    old_cog = _entry(bot, "old").cog
    path.write_text("this is not python")

    with pytest.raises(ExtensionError):
        await bot.reload_extension("wd_reload_broken")

    assert _entry(bot, "old").cog is old_cog
    assert fake.calls == []


_TABLE_EXTENSION_SOURCE = (
    _EXTENSION_SOURCE
    + """
from sqlmodel import Field, SQLModel


class ReloadRow(SQLModel, table=True):
    __tablename__ = "{table}"

    id: int = Field(primary_key=True)
    {column}: int = 0
"""
)


async def test_reload_extension_redefines_the_modules_tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A module defining a SQLModel table reloads, and the metadata holds the new table (#208)."""
    from sqlmodel import SQLModel

    bot = _make_bot()
    _fake_syncer(bot)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(tmp_path))
    path = tmp_path / "wd_reload_table.py"
    path.write_text(_TABLE_EXTENSION_SOURCE.format(name="old", table="wd_reload_row", column="before"))
    module = importlib.import_module("wd_reload_table")
    monkeypatch.setitem(sys.modules, "wd_reload_table", module)
    await bot.extensions.add_cogs(module)
    path.write_text(_TABLE_EXTENSION_SOURCE.format(name="new", table="wd_reload_row", column="after"))

    try:
        await bot.reload_extension("wd_reload_table")

        assert _entry(bot, "new").cog is not None
        assert set(SQLModel.metadata.tables["wd_reload_row"].c.keys()) == {"id", "after"}
    finally:
        SQLModel.metadata.remove(SQLModel.metadata.tables["wd_reload_row"])


async def test_failed_reload_puts_the_modules_tables_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A reload that fails after defining its tables leaves the old tables in the metadata."""
    from sqlmodel import SQLModel

    bot = _make_bot()
    _fake_syncer(bot)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(tmp_path))
    path = tmp_path / "wd_reload_table_broken.py"
    path.write_text(_TABLE_EXTENSION_SOURCE.format(name="old", table="wd_reload_row_broken", column="before"))
    module = importlib.import_module("wd_reload_table_broken")
    monkeypatch.setitem(sys.modules, "wd_reload_table_broken", module)
    await bot.extensions.add_cogs(module)
    old_table = SQLModel.metadata.tables["wd_reload_row_broken"]
    path.write_text(
        _TABLE_EXTENSION_SOURCE.format(name="new", table="wd_reload_row_broken", column="after") + "\nraise ValueError\n",
    )

    try:
        with pytest.raises(ExtensionError):
            await bot.reload_extension("wd_reload_table_broken")

        assert SQLModel.metadata.tables["wd_reload_row_broken"] is old_table
    finally:
        SQLModel.metadata.remove(SQLModel.metadata.tables["wd_reload_row_broken"])
