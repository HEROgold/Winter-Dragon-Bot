"""The registration board: one message per Clash listing each day's teams, who confirmed, and the buttons to answer."""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from wd_discord.components import ActionRow, Button, ButtonStyle, SelectOption, Separator, StringSelect

lazy from winter_dragon.ui import Tone, block, card

lazy from .cards import announcement, at_time, day_name, on_date, when
lazy from .registration import TEAM_SIZE, Confirmation, deadline_of
lazy from .schedule import CANCELLED_MARK
lazy from .settings import PlacementStrategy


if TYPE_CHECKING:
    lazy from collections.abc import Mapping, Sequence
    lazy from datetime import datetime

    lazy from wd_bot.components import ComponentHandler
    lazy from wd_discord.components import Container, MediaGallery, TextDisplay

    from .registration import ClashEntryPlayer, Listed
    from .schedule import Clash, ClashDay
    from .settings import GuildClashSettings


@dataclass(frozen=True)
class BoardControls:
    """The handlers behind the board's buttons; each carries the Clash day's ID."""

    join: ComponentHandler
    """Confirms a member their captain listed, or puts one in a team or the pool."""
    leave: ComponentHandler
    team: ComponentHandler
    """Enters a captain's team into the day."""
    take: ComponentHandler
    """Asks a captain which pool member to pick, with captains pick."""
    review: ComponentHandler
    """Opens an organiser's panel for a proposed placement."""


@dataclass(frozen=True)
class ReviewControls:
    """The handlers behind an organiser's approval panel."""

    first: ComponentHandler
    """Picks the first member of a swap."""
    second: ComponentHandler
    """Picks the member to swap the first with; it carries the first member's ID."""
    approve: ComponentHandler


@dataclass(frozen=True)
class DayListing:
    """One Clash day of the board: its entries, and the Riot ID each member plays on."""

    day: ClashDay
    listed: Sequence[Listed]
    riot_ids: Mapping[int, str]
    pool: Sequence[int] = ()
    """The members in the pool that no team has taken: waiting for the draw, or on the bench once it is done."""
    drawn: bool = False
    """Whether the day's pool was drawn, which turns the pool into the bench."""
    awaiting: bool = False
    """Whether the draw only proposed a placement that no organiser approved yet."""
    results: Sequence[str] = ()
    """How each of the guild's teams fared in Riot's brackets of the day, once there were games."""


def _player_line(player: ClashEntryPlayer, riot_ids: Mapping[int, str]) -> str:
    line = f"<@{player.user_id}> {_answer(player, riot_ids.get(player.user_id))}"
    return f"{line} (in the client)" if player.in_client else line


def _answer(player: ClashEntryPlayer, playing: str | None) -> str:
    """Return what ``player`` answered; ``playing`` is the Riot ID they play on."""
    if player.confirmation is Confirmation.CONFIRMED:
        return "Confirmed" if playing is None else f"plays {playing}"
    if player.confirmation is Confirmation.PROPOSED:
        return "Proposed" if playing is None else f"Proposed, plays {playing}"
    return "Waiting for an answer"


def _team_lines(each: Listed, shown: DayListing) -> list[str]:
    """Return the team's name with how many confirmed, then each listed member."""
    lines = [f"**{each.team.name}** ({len(each.confirmed)} of {TEAM_SIZE} confirmed)"]
    lines.extend(_player_line(player, shown.riot_ids) for player in each.players)
    if len(each.confirmed) > TEAM_SIZE:
        lines.append(f"{len(each.confirmed)} joined for {TEAM_SIZE} spots. The five are chosen at the deadline.")
    if shown.drawn and each.open_spots:
        spots = "1 open spot" if each.open_spots == 1 else f"{each.open_spots} open spots"
        lines.append(f"{spots}. Find more players in the League client.")
    return lines


def _day_block(clash: Clash, shown: DayListing, settings: GuildClashSettings, *, answers: bool = True) -> TextDisplay:
    """Return the day's times, its teams and who is in no team; a part with nothing in it is left out."""
    day = shown.day
    name = day_name(clash, day, settings)
    if day.cancelled:
        return block(f"### ~~{name}~~ {CANCELLED_MARK}")
    lock_in = f"Lock-in opens {at_time(day.lock_in_at, settings)}"
    if answers:
        lock_in = f"{lock_in} · Answer by {on_date(deadline_of(day, settings), settings)}"
    parts = ["\n".join((f"### {name}", f"Starts {when(day.starts_at, settings)}", lock_in))]
    if shown.listed:
        parts.append("**Teams**\n" + "\n".join(line for each in shown.listed for line in _team_lines(each, shown)))
    if shown.awaiting:
        parts.append("The placement is proposed and waiting for an organiser to approve it.")
    if shown.pool:
        heading = "Bench" if shown.drawn else "Looking for a team"
        parts.append(f"**{heading}**\n" + ", ".join(f"<@{user_id}>" for user_id in shown.pool))
    if shown.results:
        parts.append("\n".join(shown.results))
    return block("\n\n".join(parts))


def _buttons(controls: BoardControls, shown: DayListing, settings: GuildClashSettings) -> list[ActionRow]:
    day_id = shown.day.id or 0
    rows = [
        ActionRow(
            components=[
                Button(style=ButtonStyle.PRIMARY, label="Join", custom_id=controls.join.custom_id(day_id)),
                Button(style=ButtonStyle.SECONDARY, label="Leave", custom_id=controls.leave.custom_id(day_id)),
                Button(style=ButtonStyle.PRIMARY, label="Join as team", custom_id=controls.team.custom_id(day_id)),
            ],
        ),
    ]
    extra: list[Button] = []
    if settings.placement is PlacementStrategy.CAPTAINS_PICK:
        extra.append(Button(style=ButtonStyle.PRIMARY, label="Pick a player", custom_id=controls.take.custom_id(day_id)))
    if shown.awaiting:
        extra.append(Button(style=ButtonStyle.SECONDARY, label="Review placement", custom_id=controls.review.custom_id(day_id)))
    if extra:
        rows.append(ActionRow(components=extra))
    return rows


def review_panel(  # noqa: PLR0913 - the day with its clash, how the guild shows it, who can move, and what is picked
    clash: Clash,
    shown: DayListing,
    settings: GuildClashSettings,
    controls: ReviewControls,
    names: Mapping[int, str],
    movable: Sequence[int],
    *,
    first: int | None = None,
) -> Container:
    """Return the organiser's panel: the proposal, a menu to move members, and a button to approve it.

    Without ``first`` the menu picks the first member of a swap; with it, the member to swap them with.
    """
    day_id = shown.day.id or 0
    options = [
        SelectOption(label=names.get(user_id, f"Member {user_id}")[:100], value=str(user_id))
        for user_id in movable
        if user_id != first
    ][:25]
    if first is None:
        menu = StringSelect(custom_id=controls.first.custom_id(day_id), options=options, placeholder="Pick a member to move")
        intro = "Pick a member to move, then who to swap them with. Approve confirms everyone proposed."
    else:
        placeholder = f"Swap {names.get(first, f'member {first}')} with"
        menu = StringSelect(custom_id=controls.second.custom_id(day_id, first), options=options, placeholder=placeholder)
        intro = "Pick who takes their place."
    approve = Button(style=ButtonStyle.SUCCESS, label="Approve", custom_id=controls.approve.custom_id(day_id))
    return card(
        Tone.ACT,
        block("## Proposed placement", intro),
        _day_block(clash, shown, settings),
        ActionRow(components=[menu]),
        ActionRow(components=[approve]),
    )


def registration_board(  # noqa: PLR0913 - the Clash with each day's listing, how the guild shows it, and where buttons go
    clash: Clash,
    days: Sequence[DayListing],
    settings: GuildClashSettings,
    controls: BoardControls,
    now: datetime,
    *,
    show_region: bool,
    answers: bool = True,
) -> Container:
    """Return the board of ``clash``: each day with its teams and members, and buttons while the day is still to come.

    ``show_region`` names the platform in the title, for a guild with Clashes on more than one.
    """
    region = f" ({clash.platform.label})" if show_region else ""
    if clash.cancelled:
        intro = ["Every day of this Clash is cancelled."]
    elif answers:
        intro = [
            "Press Join to play, or Join as team to enter your team.",
            "Added by your captain? Join to confirm, Leave to decline.",
        ]
    else:
        intro = ["Team formation is open in the League client."]
    body: list[TextDisplay | MediaGallery | ActionRow | Separator] = [
        *announcement(clash, settings),
        block(f"## {clash.title}{region}", *intro),
    ]
    for shown in days:
        body.append(Separator())
        body.append(_day_block(clash, shown, settings, answers=answers))
        if answers and not shown.day.cancelled and shown.day.starts_at > now:
            body.extend(_buttons(controls, shown, settings))
    return card(Tone.STOP if clash.cancelled else Tone.ACT, *body)


def reminder_card(
    clash: Clash,
    day: ClashDay,
    settings: GuildClashSettings,
    ready: Sequence[str],
    short: Sequence[str],
) -> Container:
    """Return the reminder posted before lock-in opens: who leads the teams that are ready, and the ones that are short."""
    lines = [f"## {day_name(clash, day, settings)}", f"Lock-in opens {when(day.lock_in_at, settings)}."]
    if ready:
        lines.append("Ready: " + ", ".join(ready))
    if short:
        lines.append("Still short, join the team in the client: " + ", ".join(short))
    return card(Tone.ACT, block(*lines))
