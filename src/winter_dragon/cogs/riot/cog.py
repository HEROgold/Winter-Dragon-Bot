"""Background upkeep of the Riot linking tables, which the bot runs whatever feature uses them."""

from datetime import datetime, timedelta
lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient
lazy from winter_dragon.cogs.riot.linking import (
    LinkingSettings,
    check_challenge,
    due_challenges,
    purge_expired_challenges,
)
lazy from winter_dragon.cogs.riot.settings import NeedsRiot


if TYPE_CHECKING:
    lazy from winter_dragon.cogs.riot.client import RiotApi


class IconChecks(NeedsRiot, Cog):
    """Checks open icon challenges on their schedule, and links each account once it wears its icon.

    Members don't press Check: the dashboard page waits for the link, and the bot answers a recent /clash link.
    """

    checked_until: datetime | None = None
    """The end of the last tick's window; checks due after it belong to the next tick."""

    def riot(self) -> RiotApi:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()  # ty: ignore[invalid-explicit-return]

    @Cog.periodic(seconds=lambda: LinkingSettings.tick_seconds)
    async def check_challenges(self) -> None:
        """Check the challenges with a check due since the last tick."""
        now = utc_now()
        since = self.checked_until or now - timedelta(seconds=LinkingSettings.tick_seconds)
        self.checked_until = now
        await self.check_due(since, now)

    async def check_due(self, since: datetime, now: datetime) -> int:
        """Check every open challenge with a check due after ``since`` up to ``now``; return how many were checked.

        A challenge whose account wears its icon is linked, which leaves a notice for the member. One that doesn't yet,
        or that Riot couldn't be asked about, waits for its next check.
        """
        with Session(self.bind) as session:
            due = due_challenges(session, since, now)
            session.expunge_all()
        if not due:
            return 0
        async with self.riot() as riot:
            for challenge in due:
                with Session(self.bind) as session:
                    try:
                        await check_challenge(session, riot, challenge.user_id, challenge.id, now)
                    except Refused as refused:
                        self.logger.debug(t"Challenge {challenge.id} not passed yet: {refused.message}")
                    session.commit()
        return len(due)


class RiotAccounts(Cog):
    """Deletes expired icon challenges for good, every :attr:`LinkingSettings.challenge_minutes` minutes."""

    @Cog.periodic(seconds=lambda: LinkingSettings.challenge_minutes * 60)
    async def purge_challenges(self) -> None:
        """Delete the icon challenges that expired."""
        with Session(self.engine) as session:
            purge_expired_challenges(session, utc_now())
            session.commit()
