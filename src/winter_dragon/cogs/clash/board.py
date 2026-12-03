"""The registration board: one message per Clash listing each day's teams, who confirmed, and the buttons to answer."""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from wd_discord.components import ActionRow, Button, ButtonStyle

lazy from winter_dragon.ui import Tone, block, card

lazy from .cards import day_name, when
lazy from .registration import Confirmation, deadline_of
lazy from .schedule import CANCELLED_MARK


if TYPE_CHECKING:
    lazy from collections.abc import Mapping, Sequence
    lazy from datetime import datetime

    lazy from wd_bot.components import ComponentHandler
    lazy from wd_discord.components import Container, TextDisplay

    from .registration import ClashEntryPlayer, Listed
    from .schedule import Clash, ClashDay
    from .settings import GuildClashSettings


@dataclass(frozen=True)
class BoardControls:
    """The handlers behind the board's buttons; each carries the Clash day's ID."""

    enter: ComponentHandler
    """Asks a captain which team to enter into the day."""
    pool: ComponentHandler
    """Puts a member without a team in the day's pool."""
    confirm: ComponentHandler
    decline: ComponentHandler
    leave: ComponentHandler


@dataclass(frozen=True)
class DayListing:
    """One Clash day of the board: its entries, and the Riot ID each confirmed member plays on."""

    day: ClashDay
    listed: Sequence[Listed]
    riot_ids: Mapping[int, str]
    pool: Sequence[int] = ()
    """The members in the pool that no team has taken: waiting for the draw, or on the bench once it is done."""
    drawn: bool = False
    """Whether the day's pool was drawn, which turns the pool into the bench."""


def _player_line(player: ClashEntryPlayer, riot_ids: Mapping[int, str]) -> str:
    mention = f"<@{player.user_id}>"
    match player.confirmation:
        case Confirmation.CONFIRMED:
            playing = riot_ids.get(player.user_id)
            return f"{mention} Confirmed" + (f", plays {playing}" if playing else "")
        case Confirmation.DECLINED:
            return f"~~{mention}~~ Declined"
        case Confirmation.PENDING:
            return f"{mention} Waiting for an answer"


def _day_block(
    clash: Clash,
    shown: DayListing,
    settings: GuildClashSettings,
) -> TextDisplay:
    day = shown.day
    name = day_name(clash, day, settings)
    if day.cancelled:
        return block(f"~~**{name}**~~ {CANCELLED_MARK}")
    lines = [
        f"**{name}**",
        f"Starts {when(day.starts_at, settings)}. Answer by {when(deadline_of(day, settings), settings)}.",
    ]
    if not shown.listed:
        lines.append("No teams yet.")
    for each in shown.listed:
        lines.append(f"**{each.team.name}**")
        lines.extend(_player_line(player, shown.riot_ids) for player in each.players)
        if each.open_spots:
            lines.append(f"Open spots: {each.open_spots}")
    if shown.pool:
        who = ", ".join(_pool_member(user_id, shown.riot_ids) for user_id in shown.pool)
        lines.append(f"{'Bench' if shown.drawn else 'Pool'}: {who}")
    return block(*lines)


def _pool_member(user_id: int, riot_ids: Mapping[int, str]) -> str:
    playing = riot_ids.get(user_id)
    return f"<@{user_id}>" + (f" plays {playing}" if playing else "")


def _buttons(controls: BoardControls, day: ClashDay) -> ActionRow:
    day_id = day.id or 0
    return ActionRow(
        components=[
            Button(style=ButtonStyle.PRIMARY, label="Enter a team", custom_id=controls.enter.custom_id(day_id)),
            Button(style=ButtonStyle.PRIMARY, label="Join the pool", custom_id=controls.pool.custom_id(day_id)),
            Button(style=ButtonStyle.SUCCESS, label="Confirm", custom_id=controls.confirm.custom_id(day_id)),
            Button(style=ButtonStyle.DANGER, label="Decline", custom_id=controls.decline.custom_id(day_id)),
            Button(style=ButtonStyle.SECONDARY, label="Leave", custom_id=controls.leave.custom_id(day_id)),
        ],
    )


def registration_board(  # noqa: PLR0913 - the Clash with each day's listing, how the guild shows it, and where buttons go
    clash: Clash,
    days: Sequence[DayListing],
    settings: GuildClashSettings,
    controls: BoardControls,
    now: datetime,
    *,
    show_region: bool,
) -> Container:
    """Return the board of ``clash``: each day with its teams and members, and buttons while the day is still to come.

    ``show_region`` names the platform in the title, for a guild with Clashes on more than one.
    """
    region = f" ({clash.platform.label})" if show_region else ""
    body: list[TextDisplay | ActionRow] = [
        block(
            f"## {clash.title}{region}",
            "Captains enter a team for each day. Everyone listed confirms with the account they play on.",
        ),
    ]
    for shown in days:
        body.append(_day_block(clash, shown, settings))
        if not shown.day.cancelled and shown.day.starts_at > now:
            body.append(_buttons(controls, shown.day))
    return card(Tone.ACT, *body)
