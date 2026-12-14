"""Collects the pair results of linked members from the games Riot lists, a few accounts at a time."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session, col
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive

lazy from winter_dragon.cogs.riot.client import RiotClient
lazy from winter_dragon.cogs.riot.linking import LinkedAccount
lazy from winter_dragon.cogs.riot.settings import NeedsRiot

from .brackets import Budget
from .pairs import PairSettings, collect_pairs, collect_ranks, opted_out, store_pairs, store_ranks


if TYPE_CHECKING:
    lazy from collections.abc import Sequence

    lazy from winter_dragon.cogs.riot.client import RiotApi


class ClashPlayerData(NeedsRiot, Cog):
    """Keeps the pair results of every linked member who didn't opt out.

    Each round reads the game lists of the next few members, so a round stays under the key's rate limit and every
    member gets a turn. A pair's totals are those of the list read last.
    """

    cursor: int = 0

    def riot(self) -> RiotApi:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()  # ty: ignore[invalid-explicit-return]

    @Cog.periodic(seconds=lambda: PairSettings.check_hours * 3600)
    async def check_pairs(self) -> None:
        """Collect one round of pair results."""
        await self.check()

    async def check(self) -> None:
        """Run one round."""
        with Session(self.bind) as session:
            skipped = opted_out(session)
            accounts = list(session.exec(alive(LinkedAccount).order_by(col(LinkedAccount.user_id), col(LinkedAccount.id))))
            session.expunge_all()
        members = sorted({account.user_id for account in accounts} - skipped)
        if not members:
            return
        reading = self._next_members(members)
        async with self.riot() as riot:
            found = await collect_pairs(riot, accounts, Budget(PairSettings.max_lookups), skipped, reading)
            ranks = await collect_ranks(riot, accounts, Budget(PairSettings.max_lookups), reading - skipped)
        with Session(self.bind) as session:
            changed = store_pairs(session, found)
            if store_ranks(session, ranks) or changed:
                session.commit()

    def _next_members(self, members: Sequence[int]) -> set[int]:
        """Return the members whose turn it is, and move on to the ones after them."""
        count = min(PairSettings.members_per_round, len(members))
        start = self.cursor % len(members)
        self.cursor = (start + count) % len(members)
        return {members[(start + offset) % len(members)] for offset in range(count)}
