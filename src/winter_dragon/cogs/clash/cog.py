"""The /clash command group: linking Riot accounts, and the settings panel a guild's Clash is run from."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.checks import member_has
lazy from wd_bot.cogs import Cog, GroupCog

# Command resolves handler annotations from module globals at runtime, so the interactions must be available here.
lazy from wd_discord import (  # noqa: TC002 - wd_bot reads the handler's interaction type at runtime
    CommandInteraction,
    ComponentInteraction,
    GuildCommandInteraction,
    ModalSubmitInteraction,
)
lazy from wd_discord.components import ActionRow, Button, ButtonStyle, Label, Modal, TextInput, TextInputStyle
lazy from wd_discord.interactions import InteractionContextType
lazy from wd_discord.permissions import Permissions
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.linking import LINKING_PAGE
lazy from winter_dragon.config import Settings

lazy from .cards import Setting, SetupControls, picker, setup_panel
lazy from .schedule import next_day
lazy from .settings import (
    DEFAULT_NAMING_PATTERN,
    MAX_BANNER_URL_LENGTH,
    MAX_DEADLINE_HOURS,
    MAX_NAMING_PATTERN_LENGTH,
    PlacementStrategy,
    change_settings,
    is_naming_pattern,
    settings_of,
)


if TYPE_CHECKING:
    lazy from collections.abc import Mapping

    lazy from wd_discord import AnyInteraction
    lazy from wd_discord.snowflake import Snowflake

    lazy from .settings import GuildClashSettings


LINK_MESSAGE = (
    "Link your Riot account on the dashboard, through the Riot connection on your Discord profile or with a profile "
    "icon. Linking opts you in to Winter Dragon collecting the account's Clash and ranked data; to opt out, unlink it "
    "there or delete its data on Your data."
)
"""The reply to /clash link, above the button; it says what linking consents to and how to opt out."""

PICKED_COLUMNS = {
    Setting.CHANNEL: "channel_id",
    Setting.ORGANISER: "organiser_role_id",
    Setting.PING: "ping_role_id",
}
"""The settings column a role or channel menu sets; an emptied menu unsets it."""
FORM_SETTINGS = frozenset({Setting.DEADLINE, Setting.FORMAT})
"""The settings a Change button asks for in a form instead of a menu."""
HOURS_INPUT = "hours"
"""The ``custom_id`` of the confirmation deadline's text input."""
PATTERN_INPUT = "pattern"
"""The ``custom_id`` of the naming pattern's text input."""
BANNER_INPUT = "banner"
"""The ``custom_id`` of the banner address's text input."""


def _manager(interaction: AnyInteraction) -> Snowflake:
    """Return the guild ``interaction`` came from, when whoever sent it may manage that server.

    Raises:
        Refused: the interaction wasn't sent from a guild, or its sender may not manage it.

    """
    guild = interaction.guild
    if guild is None or not member_has(interaction, Permissions.MANAGE_GUILD):
        msg = "Only members who may manage the server can change its Clash settings."
        raise Refused(msg)
    return guild.id


def _setting(name: str) -> Setting:
    """Return the setting called ``name``, as a Change button carries it; refuse when it names none."""
    if name not in Setting:
        msg = "That setting is gone."
        raise Refused(msg)
    return Setting(name)


class Clash(GroupCog, name="clash", description="League of Legends Clash"):
    """Cog for League of Legends Clash."""

    @property
    def controls(self) -> SetupControls:
        """The handlers behind the setup panel's buttons and menus."""
        return SetupControls(change=self.change_button, pick=self.pick_menu, back=self.back_button)

    @Cog.command(name="link", description="Link your Riot account on the dashboard")
    async def link(self, interaction: CommandInteraction) -> None:
        """Reply with a button that opens the dashboard's Riot accounts page."""
        dashboard = str(Settings.dashboard_url).rstrip("/")
        if not dashboard.startswith(("https://", "http://")):
            msg = "The dashboard isn't set up, so Riot accounts can't be linked yet."
            raise Refused(msg)
        button = Button(style=ButtonStyle.LINK, label="Link a Riot account", url=f"{dashboard}{LINKING_PAGE}")
        await interaction.respond(LINK_MESSAGE, components=[ActionRow(components=[button])], ephemeral=True)

    @Cog.command(
        name="setup",
        description="Open the Clash settings panel",
        requires=Permissions.MANAGE_GUILD,
        contexts=[InteractionContextType.GUILD],
    )
    async def setup(self, interaction: GuildCommandInteraction) -> None:
        """Show the guild's Clash settings, each with a button to change it."""
        with Session(self.bind) as session:
            panel = setup_panel(settings_of(session, interaction.guild_id), self.controls, next_day(session, utc_now()))
        await interaction.respond(components=[panel], ephemeral=True)

    @Cog.component("clash-set")
    async def change_button(self, interaction: ComponentInteraction, setting: str) -> None:
        """Flip a toggle, or open the menu or form that changes the setting the clicked button names."""
        guild_id = _manager(interaction)
        chosen = _setting(setting)
        column = chosen.toggled_column
        with Session(self.bind) as session:
            if column is not None:
                current = settings_of(session, guild_id)
                change_settings(session, guild_id, **{column: not getattr(current, column)})
                session.commit()
            stored = settings_of(session, guild_id)
            if column is not None:
                reply = setup_panel(stored, self.controls, next_day(session, utc_now()))
            elif chosen in FORM_SETTINGS:
                reply = self._form(chosen, stored)
            else:
                reply = picker(chosen, stored, self.controls)
        if isinstance(reply, Modal):
            await interaction.show_modal(reply)
            return
        await interaction.update(components=[reply])

    def _form(self, setting: Setting, stored: GuildClashSettings) -> Modal:
        """Return the form that asks for ``setting``'s new value, holding the current one."""
        if setting is Setting.DEADLINE:
            hours = stored.deadline_hours_before
            field = Label(
                label="Hours before lock-in opens",
                description=f"Empty confirms until lock-in opens. Up to {MAX_DEADLINE_HOURS}.",
                component=TextInput(
                    custom_id=HOURS_INPUT,
                    required=False,
                    max_length=3,
                    value=None if hours is None else str(hours),
                ),
            )
            return Modal(custom_id=self.form_submit.custom_id(setting), title="Confirmation deadline", components=[field])
        name = Label(
            label="Naming pattern",
            description="{clash} is the Clash's name, {n} the day's number.",
            component=TextInput(
                custom_id=PATTERN_INPUT,
                min_length=1,
                max_length=MAX_NAMING_PATTERN_LENGTH,
                value=stored.naming_pattern,
            ),
        )
        image = Label(
            label="Banner address",
            description="A https:// link to the picture; empty for none.",
            component=TextInput(
                custom_id=BANNER_INPUT,
                style=TextInputStyle.SHORT,
                required=False,
                max_length=MAX_BANNER_URL_LENGTH,
                value=stored.banner_url,
            ),
        )
        return Modal(custom_id=self.form_submit.custom_id(setting), title="Names and banner", components=[name, image])

    @Cog.component("clash-pick")
    async def pick_menu(self, interaction: ComponentInteraction, setting: str) -> None:
        """Store the channel, role or strategy chosen from a picker, and show the panel again."""
        guild_id = _manager(interaction)
        chosen = _setting(setting)
        values = interaction.values
        if chosen is Setting.PLACEMENT:
            if not values or values[0] not in PlacementStrategy:
                msg = "Pick one of the placement strategies."
                raise Refused(msg)
            changes = {"placement": PlacementStrategy(values[0])}
        elif chosen in PICKED_COLUMNS:
            changes = {PICKED_COLUMNS[chosen]: int(values[0]) if values else None}
        else:
            msg = "That setting isn't picked from a menu."
            raise Refused(msg)
        await self._store_and_show(interaction, guild_id, changes)

    @Cog.component("clash-back")
    async def back_button(self, interaction: ComponentInteraction) -> None:
        """Show the panel again, leaving the picker."""
        guild_id = _manager(interaction)
        await self._store_and_show(interaction, guild_id, {})

    @Cog.modal("clash-form")
    async def form_submit(self, interaction: ModalSubmitInteraction, setting: str) -> None:
        """Store the deadline, or the naming pattern and banner, a form was submitted with, and show the panel again."""
        guild_id = _manager(interaction)
        chosen = _setting(setting)
        values = interaction.values
        if chosen is Setting.DEADLINE:
            changes = {"deadline_hours_before": _hours(values.get(HOURS_INPUT, ""))}
        elif chosen is Setting.FORMAT:
            pattern = values.get(PATTERN_INPUT, "").strip() or DEFAULT_NAMING_PATTERN
            if not is_naming_pattern(pattern):
                msg = f"A naming pattern holds plain text, {{clash}} and {{n}}, up to {MAX_NAMING_PATTERN_LENGTH} characters."
                raise Refused(msg)
            changes = {"naming_pattern": pattern, "banner_url": _banner(values.get(BANNER_INPUT, ""))}
        else:
            msg = "That setting isn't changed with a form."
            raise Refused(msg)
        await self._store_and_show(interaction, guild_id, changes)

    async def _store_and_show(
        self,
        interaction: ComponentInteraction | ModalSubmitInteraction,
        guild_id: Snowflake,
        changes: Mapping[str, object],
    ) -> None:
        """Store ``changes`` for the guild, then replace the message ``interaction`` came from with the panel."""
        with Session(self.bind) as session:
            if changes:
                change_settings(session, guild_id, **changes)
                session.commit()
            panel = setup_panel(settings_of(session, guild_id), self.controls, next_day(session, utc_now()))
        await interaction.update(components=[panel])


def _hours(text: str) -> int | None:
    """Return the hours ``text`` asks for, ``None`` for none or ``0``; refuse a number out of range.

    Raises:
        Refused: ``text`` isn't a whole number of hours up to :data:`MAX_DEADLINE_HOURS`.

    """
    typed = text.strip()
    if not typed:
        return None
    if not typed.isdecimal() or int(typed) > MAX_DEADLINE_HOURS:
        msg = f"Enter a whole number of hours, up to {MAX_DEADLINE_HOURS}, or leave it empty."
        raise Refused(msg)
    return int(typed) or None


def _banner(text: str) -> str | None:
    """Return the banner address ``text`` holds, ``None`` for none; refuse one that isn't a ``https://`` link.

    Raises:
        Refused: ``text`` isn't a link starting with ``https://``.

    """
    typed = text.strip()
    if not typed:
        return None
    if not typed.startswith("https://") or len(typed) > MAX_BANNER_URL_LENGTH or " " in typed:
        msg = "The banner must be a link starting with https://."
        raise Refused(msg)
    return typed
