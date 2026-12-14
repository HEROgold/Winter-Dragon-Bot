"""Keeps the Clash days Riot lists, and has each guild that turned its schedule on announce them."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive
lazy from wd_discord.snowflake import Snowflake
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient, RiotUnavailable
lazy from winter_dragon.cogs.riot.settings import NeedsRiot

lazy from .announce import Announcer
lazy from .schedule import ScheduleSettings, guild_platforms, store_days
lazy from .settings import GuildClashSettings


if TYPE_CHECKING:
    lazy from collections.abc import Collection
    lazy from datetime import datetime

    lazy from winter_dragon.cogs.riot.routing import Platform


class ClashSchedule(NeedsRiot, Cog):
    """Asks Riot which Clashes are on for every guild that uses Clash, then has each guild with its schedule on announce them.

    Each guild gets the Clash days of the platforms its members play on; see :class:`~.announce.Announcer`.
    """

    @property
    def announcer(self) -> Announcer:
        """What posts and makes the guilds' Clashes."""
        return Announcer(self.bot.client, self.bind)

    def riot(self) -> RiotClient:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()

    @Cog.periodic(seconds=lambda: ScheduleSettings.check_hours * 3600)
    async def check_schedule(self) -> None:
        """Fetch the Clash days of every platform a scheduled guild's members play on, then announce them."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one check as of ``now``: fetch days for every guild that uses Clash, announce in those with a schedule."""
        with Session(self.bind) as session:
            using = [
                row
                for row in session.exec(alive(GuildClashSettings))
                if row.schedule_enabled or row.registration_enabled or row.tracking_enabled
            ]
            scheduled = {row.id for row in using if row.schedule_enabled}
            guilds = [Snowflake(row.id) for row in using]
        platforms = {guild_id: await guild_platforms(self.bot.client, self.bind, guild_id) for guild_id in guilds}
        await self.fetch_days(set().union(*platforms.values()))
        for guild_id, wanted in platforms.items():
            if int(guild_id) in scheduled:
                await self.announcer.announce(guild_id, wanted, now)

    async def fetch_days(self, platforms: Collection[Platform]) -> None:
        """Ask Riot for each platform's Clashes and store their days; a platform Riot can't answer keeps its stored days."""
        if not platforms:
            return
        async with self.riot() as riot:
            for platform in sorted(platforms):
                listed = await riot.clash_tournaments(platform)
                if isinstance(listed, RiotUnavailable):
                    self.logger.warning(t"Could not read the {platform} Clash schedule: {listed}")
                    continue
                with Session(self.bind) as session:
                    store_days(session, platform, listed)
                    session.commit()
