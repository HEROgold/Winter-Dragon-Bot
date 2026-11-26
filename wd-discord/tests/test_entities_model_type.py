"""Unit tests: each :class:`~wd_discord.entities.base.Entity` reads its ``model_type`` from its ``Entity[...]`` base."""

from typing import TYPE_CHECKING

import wd_discord
from wd_discord import CommandInteraction, CurrentUser, GatewayGuild, GlobalCommand, Guild
from wd_discord.entities.base import Entity
from wd_discord.entities.interaction import Interaction
from wd_discord.gateway.events import CommandInteraction as CommandInteractionModel
from wd_discord.interactions import ApplicationCommand
from wd_discord.resources.guild import Guild as GuildModel
from wd_discord.resources.user import User as UserModel


if TYPE_CHECKING:
    from collections.abc import Generator


def _subclasses(cls: type) -> Generator[type]:
    for subclass in cls.__subclasses__():
        yield subclass
        yield from _subclasses(subclass)


def test_every_concrete_entity_has_a_model_type() -> None:
    assert wd_discord.__name__  # importing the package imports every entity module
    concrete = [cls for cls in _subclasses(Entity) if not getattr(cls, "__parameters__", ())]
    assert concrete
    missing = [cls.__qualname__ for cls in concrete if not hasattr(cls, "model_type")]
    assert missing == []


def test_model_type_is_the_type_argument() -> None:
    assert Guild.model_type is GuildModel


def test_subclass_inherits_model_type() -> None:
    assert CurrentUser.model_type is UserModel
    assert GatewayGuild.model_type is GuildModel
    assert GlobalCommand.model_type is ApplicationCommand


def test_model_type_comes_through_a_generic_intermediate() -> None:
    assert CommandInteraction.model_type is CommandInteractionModel


def test_generic_entity_has_no_model_type() -> None:
    assert not hasattr(Interaction, "model_type")
