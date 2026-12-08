"""Tracking: following members' Clash teams in the League client, and reminding captains before lock-in.

clash-v1 tells which Riot team an account is on and who else is on it. It shows no ready or lock-in state, so a team
counts as ready when five of its members are on the Riot team.
"""

lazy from dataclasses import dataclass
lazy from datetime import timedelta
lazy from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import BigInteger
from sqlmodel import Field, Session
from wd_db.extension.lifecycle import LifecycleModel, Ownership, Through
lazy from wd_db.extension.lifecycle import alive, upsert
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.cogs.riot.client import RiotUnavailable
lazy from winter_dragon.cogs.team.models import TeamOrigin
lazy from winter_dragon.cogs.team.service import create_temporary_teams
lazy from winter_dragon.config import CogConfig

from .brackets import has_bracket
from .pool import pool_member
from .registration import TEAM_SIZE, ClashEntry, ClashEntryPlayer, ClashRegistration, Confirmation, listed_on


if TYPE_CHECKING:
    lazy from collections.abc import Mapping, Sequence
    lazy from datetime import datetime

    lazy from winter_dragon.cogs.riot.api import ClashTeam
    lazy from winter_dragon.cogs.riot.client import RiotApi
    lazy from winter_dragon.cogs.riot.linking import LinkedAccount

    from .registration import Listed
    from .schedule import Clash, ClashDay


class TrackingSettings:
    """Settings for following Clash teams in the client, in the ``cogs.ini`` section."""

    poll_minutes = CogConfig(10)
    """Minutes between two rounds of asking Riot who is on which Clash team."""
    max_lookups = CogConfig(60)
    """The most accounts one round asks Riot about, so a round stays under the key's rate limit."""
    reminder_minutes = CogConfig(60)
    """How many minutes before lock-in opens the captains are reminded."""


class ClashReminder(LifecycleModel, table=True):
    """Marks that a guild's lock-in reminder for one Clash day was posted, so it is posted once."""

    ownership: ClassVar[Ownership] = Ownership(through=Through("registration_id", ClashRegistration))
    natural_key: ClassVar[tuple[str, ...]] = ("registration_id", "day_id")

    registration_id: int = Field(foreign_key="clashregistration.id", index=True)
    day_id: int = Field(foreign_key="clashday.id", index=True)
    channel_id: int = Field(sa_type=BigInteger, default=0)


async def poll(riot: RiotApi, accounts: Sequence[LinkedAccount], limit: int) -> dict[str, ClashTeam]:
    """Ask Riot which Clash team each of the first ``limit`` ``accounts`` is on; return the teams by account PUUID.

    An account with no team, and one Riot can't answer for, are left out.
    """
    teams: dict[str, ClashTeam] = {}
    known: dict[tuple[str, str], ClashTeam | None] = {}
    for account in accounts[:limit]:
        players = await riot.clash_players(account.platform, account.puuid)
        if isinstance(players, RiotUnavailable):
            continue
        for player in players:
            if player.team_id is None:
                continue
            key = (account.platform, player.team_id)
            if key not in known:
                found = await riot.clash_team(account.platform, player.team_id)
                known[key] = None if isinstance(found, RiotUnavailable) else found
            team = known[key]
            if team is not None:
                teams[account.puuid] = team
    return teams


@dataclass
class _Seen:
    """Who the guild knows on one Riot Clash team of one day."""

    team: ClashTeam
    members: list[LinkedAccount]


def _seen_on(day: ClashDay, polled: Mapping[str, ClashTeam], accounts: Mapping[str, LinkedAccount]) -> dict[str, _Seen]:
    seen: dict[str, _Seen] = {}
    for puuid, team in polled.items():
        if team.tournament_id == day.riot_id and puuid in accounts:
            seen.setdefault(team.id, _Seen(team, [])).members.append(accounts[puuid])
    return seen


def apply_client(
    session: Session,
    registration: ClashRegistration,
    clash: Clash,
    polled: Mapping[str, ClashTeam],
    accounts: Mapping[str, LinkedAccount],
) -> bool:
    """Mark who is on the Riot team of each day and enter Riot teams nobody registered; return whether anything changed.

    ``accounts`` are the linked accounts that were asked, by PUUID. A Riot team nobody registered is shown when two or
    more of its members are linked guild members, or one of them joined the pool.
    """
    by_id = {account.id: account for account in accounts.values()}
    by_user: dict[int, list[LinkedAccount]] = {}
    for account in accounts.values():
        by_user.setdefault(account.user_id, []).append(account)
    changed = False
    for day in clash.days:
        if has_bracket(session, registration, day):
            continue
        seen = _seen_on(day, polled, accounts)
        on_team = {account.puuid for found in seen.values() for account in found.members}
        listed = listed_on(session, registration, day)
        for each in listed:
            for player in each.players:
                chosen = by_id.get(player.account_id)
                playing = [chosen] if chosen is not None else by_user.get(player.user_id, [])
                if not playing:
                    continue
                now_in = any(account.puuid in on_team for account in playing)
                if player.in_client != now_in:
                    player.in_client = now_in
                    session.add(player)
                    changed = True
        listed_users = {player.user_id for each in listed for player in each.players}
        for found in seen.values():
            fresh = [account for account in found.members if account.user_id not in listed_users]
            if len(fresh) == len(found.members) and _worth_showing(session, registration, day, fresh):
                _enter_client_first(session, registration, day, found, fresh)
                listed_users.update(account.user_id for account in fresh)
                changed = True
    return changed


def _worth_showing(session: Session, registration: ClashRegistration, day: ClashDay, members: Sequence[LinkedAccount]) -> bool:
    if len(members) >= 2:  # noqa: PLR2004 - the rule: two linked guild members
        return True
    return any(pool_member(session, registration, day, account.user_id) is not None for account in members)


def _enter_client_first(
    session: Session,
    registration: ClashRegistration,
    day: ClashDay,
    found: _Seen,
    members: Sequence[LinkedAccount],
) -> None:
    [team] = create_temporary_teams(session, [[Snowflake(account.user_id) for account in members]], TeamOrigin.CLIENT_FIRST)
    team.name = found.team.name or team.name
    session.add(team)
    session.flush()
    entry = upsert(session, ClashEntry(registration_id=registration.id or 0, day_id=day.id or 0, team_id=team.id or 0))
    session.flush()
    for account in members:
        upsert(
            session,
            ClashEntryPlayer(
                entry_id=entry.id or 0,
                user_id=account.user_id,
                confirmation=Confirmation.CONFIRMED,
                account_id=account.id,
                in_client=True,
            ),
        )


def is_ready(each: Listed) -> bool:
    """Whether the team has all five places taken by players on the Riot team."""
    return sum(player.in_client for player in each.players if player.confirmation is not Confirmation.DECLINED) >= TEAM_SIZE


def reminder_due(day: ClashDay, now: datetime) -> bool:
    """Whether ``now`` is within the reminder window before ``day``'s lock-in, which is before its start."""
    return day.lock_in_at - timedelta(minutes=TrackingSettings.reminder_minutes) <= now < day.starts_at


def reminded(session: Session, registration: ClashRegistration, day: ClashDay) -> bool:
    """Whether the reminder for ``day`` was posted."""
    found = session.exec(
        alive(ClashReminder).where(ClashReminder.registration_id == registration.id, ClashReminder.day_id == day.id),
    )
    return found.first() is not None


def mark_reminded(session: Session, registration: ClashRegistration, day: ClashDay, channel_id: int) -> None:
    """Remember that the reminder for ``day`` was posted."""
    upsert(session, ClashReminder(registration_id=registration.id or 0, day_id=day.id or 0, channel_id=channel_id))


def reminder_lines(session: Session, registration: ClashRegistration, day: ClashDay) -> tuple[list[str], list[str]]:
    """Return who to name in the reminder of ``day``: the captains of ready teams, then those of short teams.

    A team without a captain is named by its first member. A short team also says how many players are on the Riot team.
    """
    ready: list[str] = []
    short: list[str] = []
    for each in listed_on(session, registration, day):
        who = each.team.captain_id or next((player.user_id for player in each.players), None)
        if who is None:
            continue
        here = sum(player.in_client for player in each.players if player.confirmation is not Confirmation.DECLINED)
        if is_ready(each):
            ready.append(f"<@{who}> ({each.team.name})")
        else:
            short.append(f"<@{who}> ({each.team.name}, {here}/{TEAM_SIZE} in the client)")
    return ready, short
