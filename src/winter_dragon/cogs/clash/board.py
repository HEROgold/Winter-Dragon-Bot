"""The registration board: one message per Clash listing each day's teams, who confirmed, and the buttons to answer."""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from wd_discord.components import ActionRow, Button, ButtonStyle, SelectOption, StringSelect

lazy from winter_dragon.ui import Tone, block, card

lazy from .cards import announcement, day_name, when
lazy from .registration import Confirmation, deadline_of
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

    enter: ComponentHandler
    """Asks a captain which team to enter into the day."""
    pool: ComponentHandler
    """Puts a member without a team in the day's pool."""
    confirm: ComponentHandler
    decline: ComponentHandler
    leave: ComponentHandler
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
    """One Clash day of the board: its entries, and the Riot ID each confirmed member plays on."""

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
    line = _answer_line(player, riot_ids)
    return f"{line} (in the client)" if player.in_client and player.confirmation is not Confirmation.DECLINED else line


def _answer_line(player: ClashEntryPlayer, riot_ids: Mapping[int, str]) -> str:
    mention = f"<@{player.user_id}>"
    match player.confirmation:
        case Confirmation.CONFIRMED:
            playing = riot_ids.get(player.user_id)
            return f"{mention} Confirmed" + (f", plays {playing}" if playing else "")
        case Confirmation.PROPOSED:
            playing = riot_ids.get(player.user_id)
            return f"{mention} Proposed" + (f", plays {playing}" if playing else "")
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
        f"Lock-in opens {when(day.lock_in_at, settings)}.",
        f"Starts {when(day.starts_at, settings)}. Answer by {when(deadline_of(day, settings), settings)}.",
    ]
    if not shown.listed:
        lines.append("No teams yet.")
    for each in shown.listed:
        lines.append(f"**{each.team.name}**")
        lines.extend(_player_line(player, shown.riot_ids) for player in each.players)
        if each.open_spots:
            lines.append(f"Open spots: {each.open_spots}")
    if shown.awaiting:
        lines.append("The placement is proposed and waiting for an organiser to approve it.")
    if shown.pool:
        who = ", ".join(_pool_member(user_id, shown.riot_ids) for user_id in shown.pool)
        lines.append(f"{'Bench' if shown.drawn else 'Pool'}: {who}")
    lines.extend(shown.results)
    return block(*lines)


def _pool_member(user_id: int, riot_ids: Mapping[int, str]) -> str:
    playing = riot_ids.get(user_id)
    return f"<@{user_id}>" + (f" plays {playing}" if playing else "")


def _buttons(controls: BoardControls, shown: DayListing, settings: GuildClashSettings) -> list[ActionRow]:
    day_id = shown.day.id or 0
    rows = [
        ActionRow(
            components=[
                Button(style=ButtonStyle.PRIMARY, label="Enter a team", custom_id=controls.enter.custom_id(day_id)),
                Button(style=ButtonStyle.PRIMARY, label="Join the pool", custom_id=controls.pool.custom_id(day_id)),
                Button(style=ButtonStyle.SUCCESS, label="Confirm", custom_id=controls.confirm.custom_id(day_id)),
                Button(style=ButtonStyle.DANGER, label="Decline", custom_id=controls.decline.custom_id(day_id)),
                Button(style=ButtonStyle.SECONDARY, label="Leave", custom_id=controls.leave.custom_id(day_id)),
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
    intro = (
        "Captains enter a team for each day. Everyone listed confirms with the account they play on."
        if answers
        else "Team formation is open in the League client."
    )
    body: list[TextDisplay | MediaGallery | ActionRow] = [
        *announcement(clash, settings),
        block(f"## {clash.title}{region}", intro),
    ]
    for shown in days:
        body.append(_day_block(clash, shown, settings))
        if answers and not shown.day.cancelled and shown.day.starts_at > now:
            body.extend(_buttons(controls, shown, settings))
    return card(Tone.ACT, *body)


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
