"""The /clash command group: linking Riot accounts, and the settings panel a guild's Clash is run from."""

from datetime import timedelta
from typing import Annotated
lazy from functools import cached_property
lazy from typing import TYPE_CHECKING, override

from wd_bot.commands import Describe, Range
lazy from sqlmodel import Session
lazy from wd_bot.checks import is_owner, member_has
lazy from wd_bot.cogs import Cog, GroupCog
lazy from wd_db.extension.lifecycle import soft_delete

# Command resolves handler annotations from module globals at runtime, so the interactions must be available here.
lazy from wd_discord import (
    CommandInteraction,
    ComponentInteraction,
    GuildCommandInteraction,
    ModalSubmitInteraction,
    is_network_error,
)
lazy from wd_discord.components import ActionRow, Button, ButtonStyle, Label, Modal, TextInput, TextInputStyle
lazy from wd_discord.interactions import InteractionContextType
lazy from wd_discord.permissions import Permissions
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient
lazy from winter_dragon.cogs.riot.linking import (
    LINKED_CHANNEL,
    LINKING_PAGE,
    LinkNotice,
    end_trust,
    pending_notices,
    trust_until,
)
lazy from winter_dragon.cogs.riot.settings import NeedsRiot
lazy from winter_dragon.config import Settings
lazy from winter_dragon.notify import Listener
lazy from winter_dragon.ui import Tone, block, card

lazy from .announce import Announcer
lazy from .cards import ScheduleEntry, Setting, SetupControls, picker, schedule_card, setup_panel
lazy from .link_notices import LinkCommand, NoticeSettings, linked_card
lazy from .schedule import (
    ClashState,
    clash_of,
    fetch_days,
    guild_platforms,
    is_skipped,
    next_day,
    season,
    skip,
    state_of,
    unskip,
)
lazy from .settings import (
    DEFAULT_NAMING_PATTERN,
    MAX_BANNER_URL_LENGTH,
    MAX_DEADLINE_HOURS,
    MAX_NAMING_PATTERN_LENGTH,
    PlacementRule,
    PlacementStrategy,
    change_settings,
    is_naming_pattern,
    settings_of,
)


if TYPE_CHECKING:
    lazy from collections.abc import Mapping
    lazy from datetime import datetime

    lazy from wd_discord import AnyInteraction
    lazy from wd_discord.components import Container
    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.client import RiotApi

    lazy from .settings import GuildClashSettings


YOUR_DATA_PAGE = "/me"
"""The dashboard page that lists and deletes what the bot stores about a member."""
LINK_MESSAGE = (
    "Linking allows Winter Dragon to collect the account's Clash and ranked data; to opt out, unlink it or delete the "
    "data on [Your data](<{your_data}>)."
)
"""The /clash link card's text, above its button; it says what linking consents to and links where to opt out.

The ``<>`` around the address keep Discord from previewing the page.
"""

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


def is_organiser(interaction: AnyInteraction, settings: GuildClashSettings) -> bool:
    """Whether the member behind ``interaction`` organises Clash: they may manage the server, or hold the organiser role."""
    if member_has(interaction, Permissions.MANAGE_GUILD):
        return True
    member, role_id = interaction.member, settings.organiser_role_id
    return member is not None and role_id is not None and any(int(role.id) == role_id for role in member.roles)


def _setting(name: str) -> Setting:
    """Return the setting called ``name``, as a Change button carries it; refuse when it names none."""
    if name not in Setting:
        msg = "That setting is gone."
        raise Refused(msg)
    return Setting(name)


class Clash(NeedsRiot, GroupCog, name="clash", description="League of Legends Clash"):
    """Cog for League of Legends Clash."""

    @property
    def controls(self) -> SetupControls:
        """The handlers behind the setup panel's buttons and menus."""
        return SetupControls(change=self.change_button, pick=self.pick_menu, back=self.back_button)

    @Cog.command(name="link", description="Link your Riot account on the dashboard")
    async def link(self, interaction: CommandInteraction) -> None:
        """Reply with a card whose button opens the dashboard's Riot accounts page."""
        dashboard = str(Settings.dashboard_url).rstrip("/")
        if not dashboard.startswith(("https://", "http://")):
            msg = "The bot's owner hasn't set the dashboard's address yet, so Riot accounts can't be linked."
            raise Refused(msg)
        button = Button(style=ButtonStyle.LINK, label="Link a Riot account", url=f"{dashboard}{LINKING_PAGE}")
        text = LINK_MESSAGE.format(your_data=f"{dashboard}{YOUR_DATA_PAGE}")
        shown = card(Tone.ACT, block("## Link your Riot account", text), ActionRow(components=[button]))
        await interaction.respond(components=[shown], ephemeral=True)
        if interaction.user is not None:
            self.link_commands[int(interaction.user.id)] = LinkCommand(interaction, utc_now())

    @Cog.command(name="trust", description="Link typed Riot IDs without an icon, for some hours (bot owners only)")
    async def trust(
        self,
        interaction: CommandInteraction,
        hours: Annotated[int, Describe("Hours to trust typed Riot IDs; 0 ends it now"), Range(min_value=0, max_value=72)],
    ) -> None:
        """Let typed Riot IDs link at once for ``hours``, or end that now with 0; only the bot's owners may.

        Accounts linked meanwhile are marked as trusted, not proven, so they can be found and revoked later.
        """
        user = interaction.user
        if user is None or not await is_owner(self.bot.client, user.id):
            msg = "Only the bot's owners can do that."
            raise Refused(msg)
        now = utc_now()
        with Session(self.bind) as session:
            if hours:
                ends_at = now + timedelta(hours=hours)
                trust_until(session, ends_at, int(user.id))
                stamp = int(ends_at.timestamp())
                text = f"Typed Riot IDs link at once, with no profile icon, until <t:{stamp}:F> (<t:{stamp}:R>)."
            else:
                end_trust(session)
                text = "Typed Riot IDs need a profile icon again."
            session.commit()
        await interaction.respond(components=[card(Tone.WAIT, block("## Riot ID trust", text))], ephemeral=True)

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

    @Cog.command(
        name="schedule",
        description="List the Clashes the bot knows; organisers can skip one",
        contexts=[InteractionContextType.GUILD],
    )
    async def schedule(self, interaction: GuildCommandInteraction) -> None:
        """Show the season's Clashes, each done, on now or to come; an organiser can skip one that is to come."""
        await interaction.defer(ephemeral=True)
        shown = await self._schedule(interaction, interaction.guild_id)
        await interaction.followup(components=[shown], ephemeral=True)

    @cached_property
    def link_commands(self) -> dict[int, LinkCommand]:
        """Each member's latest /clash link, by user ID, to follow up on with the accounts they link."""
        return {}

    @cached_property
    def link_listener(self) -> Listener:
        """Wakes the cog when the dashboard links an account."""
        return Listener(self.engine, LINKED_CHANNEL)

    @Cog.periodic(seconds=lambda: NoticeSettings.sweep_seconds)
    async def tell_links(self) -> float:
        """Tell members about their new links, then wait for the next one or :attr:`NoticeSettings.sweep_seconds`."""
        await self.send_link_notices(utc_now())
        await self.link_listener.wait(NoticeSettings.sweep_seconds)
        return 0

    @override
    async def unload(self) -> None:
        """Close the listener's connection, then unload as any cog does."""
        await self.link_listener.aclose()
        await super().unload()

    async def send_link_notices(self, now: datetime) -> int:
        """Tell each member about the accounts they linked; return how many notices were settled.

        A notice is settled once tried, so one nobody can be told about isn't retried every sweep.
        """
        with Session(self.bind) as session:
            pending = list(pending_notices(session))
            session.expunge_all()
        for notice in pending:
            await self._tell(notice, now)
            with Session(self.bind) as session:
                stored = session.get(LinkNotice, notice.id)
                if stored is not None:
                    soft_delete(session, stored)
                    session.commit()
        return len(pending)

    async def _tell(self, notice: LinkNotice, now: datetime) -> None:
        """Follow up on the member's /clash link with ``notice`` while Discord allows it; never DM.

        Without a /clash link to answer, the dashboard's confirmation is the member's only notice.
        """
        command = self.link_commands.get(notice.user_id)
        if command is None or not command.answerable(now):
            self.logger.info(t"No /clash link of {notice.user_id} to answer; their link shows on the dashboard only")
            return
        sent = await command.interaction.followup(components=[linked_card(notice)], ephemeral=True)
        if is_network_error(sent):
            self.logger.warning(t"Could not tell {notice.user_id} they linked a Riot account: {sent}")

    def riot(self) -> RiotApi:
        """Return the client the cog asks Riot with; tests replace it with a fake."""
        return RiotClient()  # ty: ignore[invalid-explicit-return]

    async def _schedule(self, interaction: AnyInteraction, guild_id: Snowflake) -> Container:
        """Return the schedule card for the guild: its platforms' Clashes, with skip buttons for an organiser.

        Platforms whose Clashes weren't read from Riot lately are read first, so a newly linked server shows at once.
        """
        platforms = await guild_platforms(self.bot.client, self.bind, guild_id)
        now = utc_now()
        failed = await fetch_days(self.bind, self.riot, platforms, now)
        for platform, why in failed.items():
            self.logger.warning(t"Could not read the {platform} Clash schedule: {why}")
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            entries = [
                ScheduleEntry(clash, state_of(clash, now), is_skipped(session, guild_id, clash))
                for clash in season(session, platforms, now)
            ]
            organiser = is_organiser(interaction, settings)
            return schedule_card(entries, settings, self.skip_button, organiser=organiser, linked=bool(platforms))

    @Cog.component("clash-skip")
    async def skip_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Skip the Clash the button names, or take its skip back; only organisers may, and only before it begins."""
        guild = interaction.guild
        if guild is None:
            msg = "Clash can only be run in a server."
            raise Refused(msg)
        guild_id = guild.id
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            if not is_organiser(interaction, settings):
                msg = "Only organisers can skip a Clash."
                raise Refused(msg)
            clash = clash_of(session, int(day_id)) if day_id.isdecimal() else None
            if clash is None:
                msg = "That Clash is gone."
                raise Refused(msg)
            if state_of(clash, utc_now()) is not ClashState.UPCOMING:
                msg = "That Clash has begun, so it can't be skipped now."
                raise Refused(msg)
            skipping = not is_skipped(session, guild_id, clash)
            session.expunge_all()
        await interaction.defer_update()
        announcer = Announcer(self.bot.client, self.bind)
        with Session(self.bind) as session:
            if skipping:
                skip(session, guild_id, clash)
            else:
                unskip(session, guild_id, clash)
            session.commit()
        if skipping:
            await announcer.retract(guild_id, clash)
        elif settings.schedule_enabled:
            await announcer.announce(guild_id, await guild_platforms(self.bot.client, self.bind, guild_id), utc_now())
        await interaction.update(components=[await self._schedule(interaction, guild_id)])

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
        elif chosen is Setting.RULES:
            changes = {rule.column: rule.value in values for rule in PlacementRule}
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
