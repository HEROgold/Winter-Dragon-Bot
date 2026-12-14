"""The messages Clash shows: the setup panel and the pickers its Change buttons open."""

lazy from dataclasses import dataclass
lazy from datetime import UTC
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING

lazy from wd_discord.components import (
    ActionRow,
    Button,
    ButtonStyle,
    ChannelSelect,
    MediaGallery,
    MediaGalleryItem,
    RoleSelect,
    Section,
    SelectDefault,
    SelectDefaultType,
    SelectOption,
    StringSelect,
    UnfurledMediaItem,
)
lazy from wd_discord.permissions import ChannelType
lazy from wd_discord.resources.guild.scheduled_event import MAX_EVENT_NAME_LENGTH
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.ui import Mark, Tone, block, card

lazy from .schedule import CANCELLED_MARK, DAY_NUMBER, ClashState, clash_title
lazy from .settings import PlacementRule, PlacementStrategy, clash_day_name


if TYPE_CHECKING:
    lazy from collections.abc import Sequence
    lazy from datetime import datetime

    lazy from wd_bot.components import ComponentHandler
    lazy from wd_discord.components import Container, TextDisplay

    lazy from .schedule import Clash, ClashDay
    lazy from .settings import GuildClashSettings


class Setting(StrEnum):
    """One setting of the setup panel; it's part of its Change button's custom ID."""

    SCHEDULE = "schedule"
    REGISTRATION = "registration"
    TRACKING = "tracking"
    CHANNEL = "channel"
    ORGANISER = "organiser"
    PING = "ping"
    PLACEMENT = "placement"
    RULES = "rules"
    DEADLINE = "deadline"
    TIMESTAMPS = "timestamps"
    FORMAT = "format"

    @property
    def toggled_column(self) -> str | None:
        """The settings flag a Change button flips; ``None`` when the button asks for a value first."""
        match self:
            case Setting.SCHEDULE:
                return "schedule_enabled"
            case Setting.REGISTRATION:
                return "registration_enabled"
            case Setting.TRACKING:
                return "tracking_enabled"
            case Setting.TIMESTAMPS:
                return "timestamps"
            case _:
                return None


@dataclass(frozen=True)
class SetupControls:
    """The handlers behind the setup panel's buttons and menus."""

    change: ComponentHandler
    """A setting's Change button: flips a toggle, or opens that setting's picker or form."""
    pick: ComponentHandler
    """The menu of a picker; it carries the setting it picks."""
    back: ComponentHandler
    """The picker's Back button, which shows the panel again."""


def _on(enabled: bool) -> str:  # noqa: FBT001 - a flag read straight from a settings column
    return "On" if enabled else "Off"


def _channel(channel_id: int | None) -> str:
    return "Not set" if channel_id is None else f"<#{channel_id}>"


def _role(role_id: int | None) -> str:
    return "Not set" if role_id is None else f"<@&{role_id}>"


def _deadline(hours: int | None) -> str:
    if hours is None:
        return "When lock-in opens"
    return f"{hours} hour{'' if hours == 1 else 's'} before lock-in opens"


def _banner(url: str | None) -> str:
    return "none" if url is None else url


def _row(
    controls: SetupControls,
    setting: Setting,
    title: str,
    *lines: str,
    label: str = "Change",
    style: ButtonStyle = ButtonStyle.SECONDARY,
) -> Section:
    button = Button(style=style, label=label, custom_id=controls.change.custom_id(setting))
    return Section(components=[block(f"**{title}**", *lines)], accessory=button)


def _toggle(controls: SetupControls, setting: Setting, title: str, enabled: bool, about: str) -> Section:  # noqa: FBT001 - a flag read straight from a settings column
    label, style = ("Turn off", ButtonStyle.SECONDARY) if enabled else ("Turn on", ButtonStyle.SUCCESS)
    return _row(controls, setting, title, f"{_on(enabled)}. {about}", label=label, style=style)


def when(moment: datetime, settings: GuildClashSettings) -> str:
    """Return ``moment`` as the guild shows times: a Discord timestamp, or plain UTC text when it turned timestamps off."""
    if settings.timestamps:
        stamp = int(moment.timestamp())
        return f"<t:{stamp}:F> (<t:{stamp}:R>)"
    return moment.astimezone(UTC).strftime("%a %d %b %H:%M UTC")


def next_clash_line(day: ClashDay | None, settings: GuildClashSettings) -> str:
    """Return the line telling which Clash day the bot found next, or that it found none."""
    if day is None:
        return "No Clash found yet. The bot reads Riot's schedule for the servers your members' linked accounts play on."
    name = clash_day_name(settings.naming_pattern, clash_title(day.name_key), _day_number(day))
    return f"Next Clash found: **{name}** on {day.platform.label}, starts {when(day.starts_at, settings)}."


def setup_panel(settings: GuildClashSettings, controls: SetupControls, next_day: ClashDay | None = None) -> Container:
    """Return the setup panel: each setting with its value and a button to change it, and the next Clash found."""
    return card(
        Tone.ACT,
        block("## Clash settings", "Each part of Clash is turned on separately.", next_clash_line(next_day, settings)),
        _toggle(
            controls,
            Setting.SCHEDULE,
            "Schedule",
            settings.schedule_enabled,
            "Posts each Clash and makes a Discord event for each day.",
        ),
        _toggle(
            controls,
            Setting.REGISTRATION,
            "Registration",
            settings.registration_enabled,
            "A board where teams and players confirm each day.",
        ),
        _toggle(
            controls,
            Setting.TRACKING,
            "Tracking",
            settings.tracking_enabled,
            "Follows linked members' Clash teams in the client.",
        ),
        _row(controls, Setting.CHANNEL, "Clash channel", _channel(settings.channel_id)),
        _row(
            controls,
            Setting.ORGANISER,
            "Organiser role",
            _role(settings.organiser_role_id),
            "Besides members who may manage the server.",
        ),
        _row(controls, Setting.PING, "Ping role", _role(settings.ping_role_id), "Pinged when a Clash week starts."),
        _row(controls, Setting.PLACEMENT, "Placement", settings.placement.label, settings.placement.description),
        _row(
            controls,
            Setting.RULES,
            "Placement rules",
            *(f"{rule.label}: {_on(settings.rule_on(rule))}" for rule in PlacementRule),
        ),
        _row(controls, Setting.DEADLINE, "Confirmation deadline", _deadline(settings.deadline_hours_before)),
        _toggle(
            controls,
            Setting.TIMESTAMPS,
            "Timestamps",
            settings.timestamps,
            "Times show in each reader's time zone; off shows UTC.",
        ),
        _row(
            controls,
            Setting.FORMAT,
            "Names and banner",
            f"Pattern: `{settings.naming_pattern}`",
            f"Banner: {_banner(settings.banner_url)}",
        ),
    )


def _defaults(role_or_channel_id: int | None, kind: SelectDefaultType) -> list[SelectDefault] | None:
    if role_or_channel_id is None:
        return None
    return [SelectDefault(id=Snowflake(role_or_channel_id), type=kind)]


def picker(setting: Setting, settings: GuildClashSettings, controls: SetupControls) -> Container:
    """Return the card that asks for ``setting``'s new value with a menu, and a Back button.

    Raises:
        ValueError: ``setting`` isn't one that a menu picks.

    """
    custom_id = controls.pick.custom_id(setting)
    match setting:
        case Setting.CHANNEL:
            title = "Clash channel"
            menu = ChannelSelect(
                custom_id=custom_id,
                channel_types=[ChannelType.GUILD_TEXT, ChannelType.GUILD_ANNOUNCEMENT],
                placeholder="Choose the channel Clash posts go to",
                default_values=_defaults(settings.channel_id, SelectDefaultType.CHANNEL),
                min_values=0,
                max_values=1,
            )
        case Setting.ORGANISER:
            title = "Organiser role"
            menu = RoleSelect(
                custom_id=custom_id,
                placeholder="Choose the Clash organiser role",
                default_values=_defaults(settings.organiser_role_id, SelectDefaultType.ROLE),
                min_values=0,
                max_values=1,
            )
        case Setting.PING:
            title = "Ping role"
            menu = RoleSelect(
                custom_id=custom_id,
                placeholder="Choose the role pinged when a Clash week starts",
                default_values=_defaults(settings.ping_role_id, SelectDefaultType.ROLE),
                min_values=0,
                max_values=1,
            )
        case Setting.PLACEMENT:
            title = "Placement"
            options = [
                SelectOption(
                    label=strategy.label,
                    value=strategy.value,
                    description=strategy.description,
                    default=strategy is settings.placement,
                )
                for strategy in PlacementStrategy
            ]
            menu = StringSelect(custom_id=custom_id, options=options, placeholder="Choose how members are placed")
        case Setting.RULES:
            title = "Placement rules"
            options = [
                SelectOption(
                    label=rule.label[:100],
                    value=rule.value,
                    description=rule.description[:100],
                    default=settings.rule_on(rule),
                )
                for rule in PlacementRule
            ]
            menu = StringSelect(
                custom_id=custom_id,
                options=options,
                placeholder="Choose the rules the draw follows",
                min_values=0,
                max_values=len(options),
            )
        case _:
            msg = f"{setting} isn't picked from a menu."
            raise ValueError(msg)
    prompt = {
        Setting.PLACEMENT: "Pick one.",
        Setting.RULES: "Pick every rule the draw follows. Members are always placed within their region.",
    }.get(setting, "Pick one, or clear the choice to unset it.")
    back = Button(style=ButtonStyle.SECONDARY, label="Back", custom_id=controls.back.custom_id())
    return card(Tone.ACT, block(f"## {title}", prompt), ActionRow(components=[menu]), ActionRow(components=[back]))


def _day_number(day: ClashDay) -> int:
    """Return the number of ``day`` in Riot's key for it, ``1`` when the key has none."""
    found = DAY_NUMBER.search(day.name_key_secondary)
    return int(found.group()) if found else 1


def day_name(clash: Clash, day: ClashDay, settings: GuildClashSettings) -> str:
    """Return the name the guild's naming pattern gives ``day`` of ``clash``."""
    return clash_day_name(settings.naming_pattern, clash.title, clash.number_of(day))


def event_name(name: str, *, cancelled: bool) -> str:
    """Return ``name`` as a Discord event is called, cut to Discord's limit; a cancelled day's starts with its mark."""
    shown = f"{CANCELLED_MARK}: {name}" if cancelled else name
    return shown[:MAX_EVENT_NAME_LENGTH]


def _day_block(clash: Clash, day: ClashDay, settings: GuildClashSettings) -> TextDisplay:
    name = day_name(clash, day, settings)
    if day.cancelled:
        return block(f"~~**{name}**~~ {CANCELLED_MARK}")
    return block(f"**{name}**", f"Lock-in opens {when(day.lock_in_at, settings)}", f"Starts {when(day.starts_at, settings)}")


def clash_post(clash: Clash, settings: GuildClashSettings, *, show_region: bool) -> Container:
    """Return the message announcing ``clash``: its name, banner, and each day with its lock-in and start.

    ``show_region`` names the platform in the title, for a guild with members on more than one.
    """
    region = f" ({clash.platform.label})" if show_region else ""
    body: list[TextDisplay | MediaGallery] = []
    if settings.ping_role_id is not None and not clash.cancelled:
        body.append(block(f"<@&{settings.ping_role_id}>"))
    if settings.banner_url is not None:
        body.append(MediaGallery(items=[MediaGalleryItem(media=UnfurledMediaItem(url=settings.banner_url))]))
    intro = "Every day of this Clash is cancelled." if clash.cancelled else "Team formation is open in the League client."
    body.append(block(f"## {clash.title}{region}", intro))
    body.extend(_day_block(clash, day, settings) for day in clash.days)
    return card(Tone.STOP if clash.cancelled else Tone.ACT, *body)


@dataclass(frozen=True)
class ScheduleEntry:
    """One Clash of the schedule list, with where it is and whether the guild skips it."""

    clash: Clash
    state: ClashState
    skipped: bool


def _entry_block(entry: ScheduleEntry, settings: GuildClashSettings, *, show_region: bool) -> TextDisplay:
    clash = entry.clash
    mark = {ClashState.DONE: Mark.DONE, ClashState.NOW: Mark.HERE, ClashState.UPCOMING: Mark.NEXT}[entry.state]
    region = f" ({clash.platform.label})" if show_region else ""
    if entry.skipped:
        head = f"{mark} ~~**{clash.title}{region}**~~ Skipped"
    elif clash.cancelled:
        head = f"{mark} **{clash.title}{region}** {CANCELLED_MARK}"
    else:
        head = f"{mark} **{clash.title}{region}**" + (" is on now" if entry.state is ClashState.NOW else "")
    days = [
        f"~~{day_name(clash, day, settings)}~~ {CANCELLED_MARK}"
        if day.cancelled
        else f"{day_name(clash, day, settings)}: {when(day.starts_at, settings)}"
        for day in clash.days
    ]
    return block(head, *days)


def schedule_card(
    entries: Sequence[ScheduleEntry],
    settings: GuildClashSettings,
    skip: ComponentHandler,
    *,
    organiser: bool,
    linked: bool = True,
) -> Container:
    """Return the list of the season's Clashes: done ones, the one on now, and the ones to come.

    An organiser gets a Skip button on each upcoming Clash, and Restore on one already skipped. With no Clash to list,
    the card says why: ``linked`` tells whether any member here linked a Riot account, which names the servers to read.
    """
    if not entries:
        why = (
            "Riot lists no Clash on your members' servers right now."
            if linked
            else "No member here linked a Riot account, so the bot doesn't know which server to read. Link one with "
            "/clash link."
        )
        return card(Tone.WAIT, block("## Clash schedule", f"No Clash found yet. {why}"))
    show_region = len({entry.clash.platform for entry in entries}) > 1
    body: list[TextDisplay | Section] = [block("## Clash schedule")]
    for entry in entries:
        shown = _entry_block(entry, settings, show_region=show_region)
        if organiser and entry.state is ClashState.UPCOMING:
            label, style = ("Restore", ButtonStyle.SUCCESS) if entry.skipped else ("Skip", ButtonStyle.SECONDARY)
            button = Button(style=style, label=label, custom_id=skip.custom_id(entry.clash.first.id or 0))
            body.append(Section(components=[shown], accessory=button))
        else:
            body.append(shown)
    return card(Tone.WAIT, *body)
