"""The messages Clash shows: the setup panel and the pickers its Change buttons open."""

lazy from dataclasses import dataclass
lazy from enum import StrEnum
lazy from typing import TYPE_CHECKING

lazy from wd_discord.components import (
    ActionRow,
    Button,
    ButtonStyle,
    ChannelSelect,
    RoleSelect,
    Section,
    SelectDefault,
    SelectDefaultType,
    SelectOption,
    StringSelect,
)
lazy from wd_discord.permissions import ChannelType
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.ui import Tone, block, card

lazy from .settings import PlacementStrategy


if TYPE_CHECKING:
    lazy from wd_bot.components import ComponentHandler
    lazy from wd_discord.components import Container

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


def setup_panel(settings: GuildClashSettings, controls: SetupControls) -> Container:
    """Return the setup panel: each setting with its value and a button to change it."""
    return card(
        Tone.ACT,
        block("## Clash settings", "Each part of Clash is turned on separately."),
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
        case _:
            msg = f"{setting} isn't picked from a menu."
            raise ValueError(msg)
    prompt = "Pick one." if setting is Setting.PLACEMENT else "Pick one, or clear the choice to unset it."
    back = Button(style=ButtonStyle.SECONDARY, label="Back", custom_id=controls.back.custom_id())
    return card(Tone.ACT, block(f"## {title}", prompt), ActionRow(components=[menu]), ActionRow(components=[back]))
