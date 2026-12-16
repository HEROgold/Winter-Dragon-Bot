"""A team's five spots while members still join: who may be benched, and a captain giving up the spot they keep.

Every function takes an open session and leaves committing to the caller.
"""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from wd_db.extension.lifecycle import upsert
lazy from wd_errors import Refused

lazy from .pool import ClashGaveUp, by_priority, weeks_waited
lazy from .registration import TEAM_SIZE, leave, listing_of, require_answerable


if TYPE_CHECKING:
    lazy from collections.abc import Sequence
    lazy from datetime import datetime

    lazy from sqlmodel import Session

    lazy from .registration import ClashRegistration, Listed
    lazy from .schedule import ClashDay
    lazy from .settings import GuildClashSettings


@dataclass(frozen=True)
class Crowd:
    """How many members a team lists for a day, and who of them gets no spot if everyone accepts."""

    size: int
    at_risk: Sequence[int]

    def __str__(self) -> str:
        """Return the sentence that says so, mentioning who may be benched; empty while everyone has a spot."""
        if not self.at_risk:
            return ""
        return f"{self.size} players for {TEAM_SIZE} spots. {mentions(self.at_risk)} may be benched."


def mentions(user_ids: Sequence[int]) -> str:
    """Return the members ``user_ids`` as mentions in a sentence: ``@A, @B and @C``."""
    shown = [f"<@{user_id}>" for user_id in user_ids]
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


def crowd_of(session: Session, each: Listed, day: ClashDay, settings: GuildClashSettings) -> Crowd:
    """Return how crowded the entry ``each`` gets on ``day`` if everyone it lists accepts."""
    ranked = by_priority(session, each, each.players, day, settings)
    return Crowd(len(ranked), [player.user_id for player in ranked[TEAM_SIZE:]])


def outwaited_captain(session: Session, each: Listed, day: ClashDay, settings: GuildClashSettings) -> int | None:
    """Return the captain of ``each`` when five others who confirmed sat out longer, so only being captain keeps their spot."""
    captain_id = each.team.captain_id
    waited = weeks_waited(session, settings, day, [player.user_id for player in each.confirmed])
    if captain_id is None or captain_id not in waited:
        return None
    ahead = sum(weeks > waited[captain_id] for weeks in waited.values())
    return captain_id if ahead >= TEAM_SIZE else None


def give_up_spot(  # noqa: PLR0913 - who gives up the spot in which team on which day, and the clock
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    team_id: int,
    user_id: int,
    settings: GuildClashSettings,
    now: datetime,
) -> str:
    """Take the captain ``user_id`` out of their team's entry, which counts as sitting the day out; return the team's name.

    Raises:
        Refused: they aren't the captain with a spot in that team, or the day is called off or past its deadline.

    """
    require_answerable(day, settings, now)
    listing = listing_of(session, registration, day, user_id)
    if listing is None or listing[0].team.id != team_id or listing[0].team.captain_id != user_id:
        msg = "Only the team's captain can give up their spot, while they have one."
        raise Refused(msg)
    leave(session, *listing)
    upsert(session, ClashGaveUp(registration_id=registration.id or 0, day_id=day.id or 0, user_id=user_id))
    return listing[0].team.name
