"""Module that contains Cogs: wd-native feature units with no discord.ext.commands dependency."""

lazy import asyncio
lazy from enum import IntFlag, auto
lazy from typing import TYPE_CHECKING, ClassVar, NotRequired, Required, Self, TypedDict, Unpack, override

lazy from herogold.log import LoggerMixin
lazy from sqlmodel import Session, SQLModel
lazy from wd_db.constants import engine
lazy from wd_db.schema import ensure_tables
lazy from wd_discord.interactions import InteractionContextType
lazy from wd_discord.snowflake import Snowflake

lazy from wd_bot.auto_reload import AutoReloadWatcher
lazy from wd_bot.commands import Command, CommandDefinition, CommandGroup
lazy from wd_bot.components import ComponentHandler, ModalHandler
lazy from wd_bot.listener import listener
lazy from wd_bot.periodic import PeriodicTask
lazy from wd_bot.registry import CommandPath


if TYPE_CHECKING:
    lazy from collections.abc import Awaitable, Callable, Generator

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_discord import AnyInteraction
    lazy from wd_discord.permissions import Permissions
    lazy from wd_discord.snowflake import SnowflakeLike

    lazy from wd_bot.bot import Bot
    lazy from wd_bot.commands import AppCommand, DefinitionOptions
    lazy from wd_bot.periodic import Seconds
    lazy from wd_bot.registry import CommandMention


def command(
    name: str,
    description: str,
    *,
    requires: Permissions | None = None,
    **options: Unpack[DefinitionOptions],
) -> Callable[[Callable[..., Awaitable[None]]], Command]:
    """Tag a Cog method as a chat-input application command, building a :class:`Command` for it.

    ``name``, ``description`` and ``options`` make its :class:`~wd_bot.commands.CommandDefinition`. ``guild_ids``
    registers the command in just those guilds instead of globally; on a :class:`GroupCog` the group's ``guild_ids``
    apply instead. ``requires`` lists permissions the invoker must hold, checked by wd-bot
    before the handler runs; use it for a subcommand needing more than its group.
    """
    # TODO: By default, when name isn't specified, user the method name.
    # TODO: When description isn't specified, use the first line of the docstring. (configurable in .ini)

    def decorator(func: Callable[..., Awaitable[None]]) -> Command:
        return Command(func, CommandDefinition.of(name, description, **options), requires=requires)

    return decorator


def component(prefix: str) -> Callable[[Callable[..., Awaitable[None]]], ComponentHandler]:
    """Tag a Cog method as the handler for components whose ``custom_id`` starts with ``prefix``."""

    def decorator(func: Callable[..., Awaitable[None]]) -> ComponentHandler:
        return ComponentHandler(func, prefix=prefix)

    return decorator


def modal(prefix: str) -> Callable[[Callable[..., Awaitable[None]]], ModalHandler]:
    """Tag a Cog method as the handler for modal submits whose ``custom_id`` starts with ``prefix``."""

    def decorator(func: Callable[..., Awaitable[None]]) -> ModalHandler:
        return ModalHandler(func, prefix=prefix)

    return decorator


def periodic(seconds: Seconds) -> Callable[[Callable[..., Awaitable[float | None]]], PeriodicTask]:
    """Tag a Cog method as a tick the bot runs every ``seconds`` while the cog is loaded; see :class:`PeriodicTask`.

    ``seconds`` may be a function returning them, read before every wait, such as ``lambda: Settings.interval``.
    """

    def decorator(func: Callable[..., Awaitable[float | None]]) -> PeriodicTask:
        return PeriodicTask(func, seconds=seconds)

    return decorator


class BotArgs(TypedDict):
    """TypedDict for bot arguments."""

    bot: Required[Bot]
    db_session: NotRequired[Session]


class CogFlags(IntFlag):
    """Flags for Cog behavior."""

    AutoLoad = auto()
    """Flag to indicate that the cog should be auto-loaded."""
    AutoReload = auto()
    """Flag to indicate that the cog should be auto-reloaded on file changes."""


default_flags = CogFlags.AutoLoad | CogFlags.AutoReload


class Cog(LoggerMixin):
    """A wd-native feature unit: a class whose methods can be tagged with @Cog.listener()."""

    bot: Bot
    flags: ClassVar[CogFlags] = default_flags
    __cog_name__: ClassVar[str]
    # Deliberately not staticmethod(listener): `Cog.listener(...)` is always accessed via the
    # class (never an instance) at class-body-decoration time, so a plain function attribute
    # already behaves correctly without it - and `ty` currently loses @overload resolution on a
    # staticmethod-wrapped overloaded function (confirmed: identical overloads type-check fine
    # as a bare class attribute, wrong as soon as staticmethod() wraps them).
    listener = listener
    command = command
    component = component
    modal = modal
    periodic = periodic
    _running: tuple[asyncio.Task[None], ...] = ()

    def __init__(self, **kwargs: Unpack[BotArgs]) -> None:
        """Initialize the Cog instance with a bot reference and a database session."""
        self.bot = kwargs["bot"]
        self.session = kwargs["db_session"] if "db_session" in kwargs else Session(engine)
        self._auto_reloader = AutoReloadWatcher(bot=self.bot, cog_cls=type(self))

        # Don't start the auto_load loop for the abstract/base Cog classes
        # (we only want concrete subclasses to be able to auto-load themselves).
        if self.__class__ not in (Cog, GroupCog):
            self.bot.loop.create_task(self.auto_load())
            self._auto_reloader.register()

    def __init_subclass__(cls: type[Self], *, auto_load: bool = True, flags: CogFlags | None = None) -> None:
        """Configure loader and hot-reload behavior for subclasses."""
        super().__init_subclass__()
        cls.__cog_name__ = cls.__name__
        if flags:
            cls.flags = flags
        if auto_load:
            cls.flags |= CogFlags.AutoLoad
        else:
            cls.flags &= ~CogFlags.AutoLoad

    @classmethod
    def available(cls) -> bool:
        """Whether what the cog depends on is set up; a cog that isn't available isn't loaded, so users never see it.

        Override it in a cog whose feature needs an optional setting, such as an API key.
        """
        return True

    async def auto_load(self) -> None:
        """Load the cog if auto_load is True and the cog is :meth:`available`."""
        if self.__cog_name__ in self.bot.cogs:
            return
        if not self.available():
            self.logger.info(t"Not loading Cog {type(self).__name__}: what it depends on isn't set up")
            return
        if self.flags & CogFlags.AutoLoad:
            self.logger.debug(t"Auto loaded Cog {type(self).__name__}")
            await self.bot.add_cog(self)

    @classmethod
    def attributes_of[T](cls, kind: type[T]) -> Generator[T]:
        """Yield the ``kind`` attributes defined on this cog class or inherited from its bases, by attribute name."""
        for attr_name in dir(cls):
            attr = getattr(cls, attr_name)
            if isinstance(attr, kind):
                yield attr

    @classmethod
    def commands(cls) -> Generator[Command]:
        """Yield the :class:`Command` attributes defined on this cog class or inherited from its bases."""
        yield from cls.attributes_of(Command)

    @classmethod
    def app_commands(cls) -> Generator[AppCommand]:
        """Yield what this cog registers as top-level Discord commands: each of its commands."""
        yield from cls.commands()

    @classmethod
    def components(cls) -> Generator[ComponentHandler]:
        """Yield the :class:`ComponentHandler` attributes defined on this cog class or inherited from its bases."""
        yield from cls.attributes_of(ComponentHandler)

    @classmethod
    def modals(cls) -> Generator[ModalHandler]:
        """Yield the :class:`ModalHandler` attributes defined on this cog class or inherited from its bases."""
        yield from cls.attributes_of(ModalHandler)

    @classmethod
    def periodic_tasks(cls) -> Generator[PeriodicTask]:
        """Yield the :class:`PeriodicTask` attributes defined on this cog class or inherited from its bases."""
        yield from cls.attributes_of(PeriodicTask)

    def start_periodic_tasks(self) -> None:
        """Start every periodic task of this cog; :meth:`wd_bot.bot.Bot.add_cog` calls it after :meth:`load`."""
        self._running = tuple(task.start(self) for task in type(self).periodic_tasks())

    async def stop_periodic_tasks(self) -> None:
        """Cancel this cog's periodic tasks and wait until they've stopped; :meth:`wd_bot.bot.Bot.remove_cog` calls it."""
        running, self._running = self._running, ()
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    @classmethod
    def path_of(cls, command: Command) -> CommandPath:
        """Return the path a user types to run ``command`` from this cog: ``/name``."""
        return CommandPath(command.name)

    @classmethod
    def guild_only(cls) -> bool:
        """Whether the cog is used in guilds only: every one of its commands is; its components inherit this."""
        commands = list(cls.commands())
        return bool(commands) and all(command.guild_only for command in commands)

    @classmethod
    def check_guild_handlers(cls) -> None:
        """Raise :class:`TypeError` if a handler expects a guild interaction it wouldn't get."""
        for command in cls.commands():
            if command.wants_guild and not (command.guild_only or cls.guild_only()):
                msg = f"{cls.__name__}.{command.name} takes a guild interaction, but isn't registered with contexts=[GUILD]"
                raise TypeError(msg)
        for handler in cls.components():
            if handler.wants_guild and not cls.guild_only():
                msg = f"{cls.__name__} component {handler.prefix!r} takes a guild interaction, but the cog isn't guild-only"
                raise TypeError(msg)

    @classmethod
    def audit_reason(cls, interaction: AnyInteraction, command: Command, action: str) -> str:
        """Return the audit-log reason for ``action``: what was done, by whom, with which command."""
        user = interaction.user
        who = "someone" if user is None else f"{user.username} ({user.id})"
        return f"{action} by {who} using /{cls.path_of(command)}"

    def mention(self, command: Command, *, guild: SnowflakeLike | None = None) -> CommandMention:
        """Return a mention of ``command``, as seen from ``guild``: clickable once Discord reported it, else ``/name``.

        ``command`` may belong to another cog; its path comes from the cog class it was defined on.
        """
        own = any(candidate is command for candidate in type(self).commands())
        owner = type(self) if own or command.owner is None else command.owner
        guild_id = None if guild is None else Snowflake.coerce(guild)
        return self.bot.registry.mention(owner.path_of(command), guild_id)

    @property
    def bind(self) -> Engine | Connection:
        """The database the cog's injected session connects to; open short-lived sessions on it per operation."""
        return self.session.get_bind()

    @property
    def engine(self) -> Engine:
        """The engine behind :attr:`bind`, for scopes: ``SteamSaleStore.begin(self.engine)``."""
        return self.bind.engine

    def create_tables(self, *models: type[SQLModel]) -> None:
        """Make sure the tables of ``models`` exist in :attr:`bind`; see :func:`wd_db.schema.ensure_tables`.

        A database the migrations manage must already have them; any other gets the missing ones created.
        """
        ensure_tables(self.bind, *models)

    async def load(self) -> None:
        """Run setup once registered with the bot; a hook for subclasses to override.

        No-op by default: there's no CommandTree yet to sync app commands against.
        """

    async def unload(self) -> None:
        """Unregister any auto-reload watcher."""
        self._auto_reloader.deregister()


class GroupCog(Cog):
    """A cog whose commands are registered as subcommands of one Discord command, ``/<group> <command>``.

    Configure the group with class keywords::

        class BotCommands(GroupCog, name="bot-commands", description="...", default_member_permissions=...):

    ``name`` defaults to the class name in kebab-case and ``description`` to the first line of the class
    docstring. ``default_member_permissions``, ``contexts`` and ``guild_ids`` apply to the whole group (Discord
    has none of them per subcommand).
    """

    group_definition: ClassVar[CommandDefinition]
    """The group's definition, from the class keywords."""

    def __init_subclass__(
        cls: type[Self],
        *,
        name: str | None = None,
        description: str | None = None,
        auto_load: bool = True,
        flags: CogFlags | None = None,
        **options: Unpack[DefinitionOptions],
    ) -> None:
        """Configure the subcommand group, plus the usual loader and hot-reload behavior."""
        super().__init_subclass__(auto_load=auto_load, flags=flags)
        cls.group_definition = CommandDefinition.of(
            name or _kebab_case(cls.__name__),
            description or (cls.__doc__ or cls.__name__).strip().splitlines()[0],
            **options,
        )

    @classmethod
    def app_commands(cls) -> Generator[AppCommand]:
        """Yield this cog's single top-level Discord command: the group holding its commands."""
        yield CommandGroup(cls.group_definition, cls.commands())

    @classmethod
    @override
    def path_of(cls, command: Command) -> CommandPath:
        """Return the path a user types to run the subcommand ``command``: ``/<group> <command>``."""
        return CommandPath(cls.group_definition.name, command.name)

    @classmethod
    @override
    def guild_only(cls) -> bool:
        """Whether the group is offered in guilds only; its subcommands and components then get guild interactions."""
        return cls.group_definition.contexts == (InteractionContextType.GUILD,)


def _kebab_case(name: str) -> str:
    """Turn a class name like ``BotCommands`` (or ``_BotCommands``) into a Discord command name like ``bot-commands``."""
    name = name.lstrip("_")
    return "".join(f"-{char.lower()}" if char.isupper() and index else char.lower() for index, char in enumerate(name))
