"""Bases of the high-level API: client-bound entities and the stores that create them.

wd-discord has three levels, and a consumer picks the one it needs:

- **Transport**: :class:`~wd_discord.client.Client`'s ``request``/``get``/``post``/... plus the pure
  pydantic data models (``wd_discord.resources.*``, ``wd_discord.gateway.events``).
- **Stores**: one per resource kind (``client.users``, ``client.application.commands``, ...).
  A store creates, fetches and lists, since no entity exists yet to act on.
- **Entities**: objects that carry their client, so acting on them needs nothing else
  (``await interaction.defer()``, ``await user.send(...)``, ``await command.delete()``).

A :class:`Partial` entity is an ID-only handle that acts without fetching first. The full entity wraps
the fetched data model, which stays reachable as ``entity.model``.

Every method returns failures as values (:data:`~wd_discord.client.NetworkError`), never raises; a response that
can't be read as the expected model is a failure too (:data:`~wd_discord.errors.JsonErrorCode.GENERAL_ERROR`).

A full entity exposes what Discord sent as properties named as Discord names them (``guild.name``,
``guild.verification_level``), so a new field becomes a new property. An ``*_id`` field becomes a relation named
without the suffix (``guild.owner``, ``channel.parent``): the related entity when the data in hand holds it, else its
:class:`Partial`, never the raw ID. ``entity.model`` keeps the raw data, for a field with no entity form yet.

Every ``fetch`` and ``fetch_*`` asks Discord. Pass ``reuse_response=True`` to accept an answer up to
:attr:`RestCache.ttl <wd_config.discord.RestCache.ttl>` seconds old instead; see :meth:`Client.request
<wd_discord.client.Client.request>`. That reuse is the REST client's own; it isn't the gateway
:class:`~wd_discord.cache.StateCache`. Each fetch's docstring says whether it writes its answer to the state cache.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
lazy from types import get_original_bases
lazy from typing import TYPE_CHECKING, Any, ClassVar, Protocol, TypeAliasType, cast, get_args, get_origin

lazy from herogold.errors import with_known_exception

lazy from wd_discord.client import is_network_error
lazy from wd_discord.errors import ApiResponseError, JsonErrorCode
lazy from wd_discord.log import get_logger
lazy from wd_discord.models import DiscordModel
lazy from wd_discord.snowflake import Snowflake


if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Iterable

    from httpxyz import Response

    from wd_discord.client import Client, NetworkError, RequestResult
    from wd_discord.snowflake import SnowflakeLike


logger = get_logger("wd_discord.entities")


@with_known_exception(ValueError)  # an empty or non-JSON body, and pydantic's ValidationError, are ValueErrors
def _validate[M: DiscordModel](response: Response, model: type[M]) -> M:
    return model.model_validate(response.json())


@with_known_exception(ValueError)
def _validate_all[M: DiscordModel](response: Response, model: type[M]) -> list[M]:
    return [model.model_validate(item) for item in response.json()]


def _unreadable(response: Response, model: type[DiscordModel], error: ValueError) -> ApiResponseError:
    """Return the failure of a response that can't be read as ``model``, after logging why."""
    logger.warning(t"Unreadable {model.__name__} response ({response.status_code}): {error}")
    message = f"Discord's {model.__name__} response couldn't be read"
    return ApiResponseError(code=JsonErrorCode.GENERAL_ERROR, message=message, status=response.status_code)


def parse[M: DiscordModel](result: RequestResult, model: type[M]) -> M | NetworkError:
    """Return the failure in ``result``, or its JSON body validated as ``model``; an unreadable body is a failure."""
    if is_network_error(result):
        return result
    parsed = cast("M | ValueError", _validate(result, model))  # herogold 7 types the wrapped call as maybe-async
    return _unreadable(result, model, parsed) if isinstance(parsed, ValueError) else parsed


def parse_all[M: DiscordModel](result: RequestResult, model: type[M]) -> list[M] | NetworkError:
    """Return the failure in ``result``, or each item of its JSON array validated as ``model``.

    Validates every item up front, so a bad one is a failure here rather than an error while iterating.
    """
    if is_network_error(result):
        return result
    parsed = _validate_all(result, model)
    return _unreadable(result, model, parsed) if isinstance(parsed, ValueError) else parsed


async def every_page[T](
    fetch: Callable[[T | None], Awaitable[Iterable[T] | NetworkError]],
    page_size: int,
) -> list[T] | NetworkError:
    """Return every item of a paged list, or the failure of a page.

    ``fetch`` gets the page after the item it's given, the first page for ``None``; a page shorter than
    ``page_size`` is the last.
    """
    items: list[T] = []
    last: T | None = None
    while True:
        page = await fetch(last)
        if is_network_error(page):
            return page
        fetched = list(page)
        items.extend(fetched)
        if len(fetched) < page_size or not fetched:
            return items
        last = fetched[-1]


def no_content(result: RequestResult) -> NetworkError | None:
    """Return the failure in ``result``, or ``None`` for an endpoint that answers without a body."""
    return result if is_network_error(result) else None


@dataclass(frozen=True)
class ClientBound:
    """Something that acts through a client, and wraps what the client returns in entities bound to it."""

    client: Client

    def _entity[E: Entity[Any]](self, result: RequestResult, entity: type[E], *args: object) -> E | NetworkError:
        """Return the failure in ``result``, or its body validated as ``entity``'s model and wrapped in ``entity``.

        ``args`` follow the model in ``entity``'s constructor (``self._entity(result, Role, guild_id)``).
        """
        parsed = parse(result, entity.model_type)
        return parsed if is_network_error(parsed) else entity(self.client, parsed, *args)

    def _entities[E: Entity[Any]](
        self,
        result: RequestResult,
        entity: type[E],
        *args: object,
    ) -> Generator[E] | NetworkError:
        """Return the failure in ``result``, or each item of its JSON array as ``entity``'s model wrapped in ``entity``.

        ``args`` follow the model in each ``entity``'s constructor.
        """
        parsed = parse_all(result, entity.model_type)
        return parsed if is_network_error(parsed) else (entity(self.client, item, *args) for item in parsed)

    def _partial[P: Partial[Any]](
        self,
        partial: type[P],
        id: Snowflake | None,  # noqa: A002 - Discord's name for it
        *args: object,
    ) -> P | None:
        """Return a ``partial`` handle on ``id`` bound to this client (``args`` follow the ID), or ``None`` without one."""
        return None if id is None else partial(self.client, id, *args)


@dataclass(frozen=True)
class Store(ClientBound):
    """Client-scoped access point for one resource kind."""


@dataclass(frozen=True)
class Entity[M: DiscordModel](ClientBound):
    """A Discord object bound to the client that can act on it.

    A subclass names its model once, as the type argument (``class User(Entity[UserModel])``); :attr:`model_type`
    is read from it, so :meth:`ClientBound._entity` needs only the entity class.
    """

    model: M
    """The low-level data this entity wraps."""

    model_type: ClassVar[type[DiscordModel]]
    """The model class this entity wraps: the type argument of its ``Entity[...]`` base, inherited by subclasses.

    A class that is still generic (``class Interaction[M: InteractionModel](Entity[M])``) has none until a subclass
    names a concrete model.
    """

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Set :attr:`model_type` from the subclass's ``Entity[...]`` base, if it names a concrete model."""
        super().__init_subclass__(**kwargs)
        model = _model_argument(cls)
        if model is not None:
            cls.model_type = model


def _model_argument(cls: type) -> type[DiscordModel] | None:
    """Return the concrete model ``cls`` passes to an ``Entity`` base, or ``None`` if it passes none (or a TypeVar)."""
    for base in get_original_bases(cls):
        origin = get_origin(base)
        if not (isinstance(origin, type) and issubclass(origin, Entity)):
            continue
        for argument in get_args(base):
            if isinstance(argument, type) and issubclass(argument, DiscordModel):
                return argument
    return None


@dataclass(frozen=True)
class Partial[E](ClientBound, ABC):
    """A Discord object known only by ID, which can act without fetching it first.

    A subclass lists its actions' mixin first (``class PartialUser(BaseUser, Partial[User])``), so the mixin's
    :meth:`fetch` is the one that runs.
    """

    id: Snowflake

    @abstractmethod
    async def fetch(self, *, reuse_response: bool = False) -> E | NetworkError:
        """Fetch the full entity; with ``reuse_response``, a recent answer may be reused.

        Each implementation says whether it writes to the client's gateway :class:`~wd_discord.cache.StateCache`.
        """


type EntityType = type[Entity[Any] | Partial[Any]] | TypeAliasType
"""An entity class, or a ``type`` alias naming a union of them (``AnyInteraction``).

Python's typing can't say "an alias whose members are entities", so ``test_entities_events.py`` checks that part.
"""


class _PartialFactory[E](Protocol):
    def partial(self, id: SnowflakeLike, /) -> Partial[E]: ...  # noqa: A002 - mirrors EntityStore.partial


@dataclass(frozen=True)
class EntityStore[P: Partial[object]](Store):
    """A store of one kind of entity that can be handled by ID: ``partial(id)`` and ``fetch(id)``."""

    partial_type: type[P]

    def partial(self, id: SnowflakeLike) -> P:  # noqa: A002 - Discord's name for it
        """Return a handle on the object ``id``, without fetching it."""
        return self.partial_type(self.client, Snowflake.coerce(id))

    async def fetch[E](self: _PartialFactory[E], id: SnowflakeLike, *, reuse_response: bool = False) -> E | NetworkError:  # noqa: A002 - Discord's name for it
        """Fetch the object ``id``; with ``reuse_response``, a recent answer may be reused.

        Writes to the client's gateway :class:`~wd_discord.cache.StateCache` only if the entity's own ``fetch`` does.
        """
        return await self.partial(id).fetch(reuse_response=reuse_response)
