"""Riot forwards its users' deletion requests as lists of account identifiers; this purges what the bot holds for them.

Riot identifies an account by its PUUID. For each identifier of a linked account, the bot deletes the account and what it
collected for the member: their official rank, and their side of every pair result, which keeps living for the other
member as the privacy rules say. The bot can't tell which of a member's accounts a pair result came from, so a member
who has other accounts loses these too. A registration that named the account stops pointing at it.
"""

from dataclasses import dataclass
lazy import re
lazy from typing import TYPE_CHECKING

lazy from herogold.log import LoggerMixin
lazy from sqlmodel import Session, col, select, update
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.cogs.privacy.domain import category_rows, hide_member_rows, purge_rows
lazy from winter_dragon.cogs.riot.linking import IconChallenge, LinkedAccount

from .pairs import OfficialRank, PairResult
from .pool import ClashPoolMember
from .registration import ClashEntryPlayer


if TYPE_CHECKING:
    lazy from collections.abc import Collection
    lazy from datetime import datetime

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_db.extension.lifecycle import LifecycleModel

CLASH_DATA = "Clash player data"
"""The data page's name of the feature that collects pair results and ranks."""
SEPARATORS = re.compile(r"[\s,;]+")


def parse_identifiers(text: str) -> set[str]:
    """Return the identifiers in ``text``, which Riot's list separates by lines, spaces, commas or semicolons."""
    return {part for part in SEPARATORS.split(text) if part}


@dataclass(frozen=True)
class DeletionReport:
    """What acting on a list of identifiers did; it names no identifier."""

    given: int
    """How many different identifiers the list held."""
    accounts: int
    """How many linked accounts matched and were purged."""
    members: int
    """How many members those accounts belonged to."""
    unknown: int
    """How many identifiers matched no linked account."""


class RiotDeletions(LoggerMixin):
    """Purges the accounts Riot's deletion requests name, and what the bot collected for their members."""

    def __init__(self, bind: Engine | Connection) -> None:
        """Purge from the database ``bind``."""
        self.bind = bind

    def purge(self, identifiers: Collection[str], now: datetime) -> DeletionReport:
        """Purge every linked account whose PUUID is in ``identifiers``, and the data collected for it; return the counts."""
        wanted = set(identifiers)
        with Session(self.bind) as session:
            accounts = list(session.exec(select(LinkedAccount).where(col(LinkedAccount.puuid).in_(wanted))))
            challenges = list(session.exec(select(IconChallenge).where(col(IconChallenge.puuid).in_(wanted))))
            matched = {account.puuid for account in accounts} | {challenge.puuid for challenge in challenges}
            self._forget(session, [account.id for account in accounts if account.id is not None])
            session.commit()
            known = {(account.user_id, account.id or 0) for account in accounts if account.deleted_at is None}
            gone = [account.id for account in accounts if account.deleted_at is not None and account.id is not None]
            users = {account.user_id for account in accounts} | {challenge.user_id for challenge in challenges}
            fresh: dict[int, dict[type[LifecycleModel], set[int]]] = {
                user: {
                    LinkedAccount: {account_id for owner, account_id in known if owner == user},
                    IconChallenge: {challenge.id or 0 for challenge in challenges if challenge.user_id == user},
                }
                for user in users
            }
        purge_rows(self.bind, LinkedAccount, gone)
        for user, chosen in fresh.items():
            chosen.update(self._collected_for(user))
            hide_member_rows(self.bind, Snowflake(user), chosen, now, delete_now=True)  # type: ignore[arg-type]
        report = DeletionReport(len(wanted), len(accounts), len(users), len(wanted - matched))
        self.logger.info(
            t"Riot deletion requests purged {report.accounts} linked accounts of {report.members} members; "
            t"{report.unknown} of {report.given} identifiers matched none",
        )
        return report

    def _forget(self, session: Session, account_ids: Collection[int]) -> None:
        """Make the registrations that name the accounts ``account_ids`` stop pointing at them."""
        for model in (ClashEntryPlayer, ClashPoolMember):
            session.exec(update(model).where(col(model.account_id).in_(account_ids)).values(account_id=None))

    def _collected_for(self, user_id: int) -> dict[type[LifecycleModel], set[int]]:
        """Return the pair results and rank the bot collected for the member ``user_id``; their opt-out is kept."""
        rows = category_rows(self.bind, Snowflake(user_id), {CLASH_DATA})
        return {model: ids for model, ids in rows.items() if model in (PairResult, OfficialRank)}
