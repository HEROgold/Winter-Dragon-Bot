"""Keeps the Clash days Riot lists, and has each guild that turned its schedule on announce them."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive
lazy from wd_discord.snowflake import Snowflake
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient
lazy from winter_dragon.cogs.riot.settings import NeedsRiot

lazy from .announce import Announcer
lazy from .schedule import ScheduleSettings, fetch_days, guild_platforms
lazy from .settings import GuildClashSettings


if TYPE_CHECKING:
    lazy from datetime import datetime

    lazy from winter_dragon.cogs.riot.client import RiotApi


class ClashSchedule(NeedsRiot, Cog):
    """Asks Riot which Clashes are on for every guild that uses Clash, then has each guild with its schedule on announce them.

    Each guild gets the Clash days of the platforms its members play on; see :class:`~.announce.Announcer`.
    """

    @property
    def announcer(self) -> Announcer:
        """What posts and makes the guilds' Clashes."""
        return Announcer(self.bot.client, self.bind)

    def riot(self) -> RiotApi:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()  # ty: ignore[invalid-explicit-return]

    @Cog.periodic(seconds=lambda: ScheduleSettings.tick_minutes * 60)
    async def check_schedule(self) -> None:
        """Fetch the Clash days of the platforms a Clash guild's members play on, when stale, then announce them."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one check as of ``now``: fetch stale days for every guild that uses Clash, announce in those with a schedule.

        A platform is stale when it was never read, or not within :attr:`ScheduleSettings.check_hours`; so a member
        linking an account on a new platform brings its Clashes at the next check.
        """
        with Session(self.bind) as session:
            using = [
                row
                for row in session.exec(alive(GuildClashSettings))
                if row.schedule_enabled or row.registration_enabled or row.tracking_enabled
            ]
            scheduled = {row.id for row in using if row.schedule_enabled}
            guilds = [Snowflake(row.id) for row in using]
        platforms = {guild_id: await guild_platforms(self.bot.client, self.bind, guild_id) for guild_id in guilds}
        failed = await fetch_days(self.bind, self.riot, set().union(*platforms.values()), now)
        for platform, why in failed.items():
            self.logger.warning(t"Could not read the {platform} Clash schedule: {why}")
        for guild_id, wanted in platforms.items():
            if int(guild_id) in scheduled:
                await self.announcer.announce(guild_id, wanted, now)
