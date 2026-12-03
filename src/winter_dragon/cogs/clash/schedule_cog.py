"""Keeps the Clash days Riot lists, and posts them and makes their Discord events in each guild that turned its schedule on."""

lazy from datetime import timedelta
lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive
lazy from wd_discord import is_network_error
lazy from wd_discord.client import is_gone
lazy from wd_discord.resources.guild import GuildScheduledEventParams, ScheduledEventParams, ScheduledEventStatus
lazy from wd_discord.snowflake import Snowflake
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient, RiotUnavailable
lazy from winter_dragon.cogs.riot.linking import LinkedAccount

lazy from .cards import clash_post, day_name, event_name
lazy from .schedule import (
    ClashPost,
    ScheduledEventLink,
    ScheduleSettings,
    digest,
    event_of,
    open_clashes,
    post_of,
    store_days,
)
lazy from .settings import GuildClashSettings, settings_of


if TYPE_CHECKING:
    lazy from collections.abc import Collection
    lazy from datetime import datetime

    lazy from winter_dragon.cogs.riot.routing import Platform

    from .schedule import Clash, ClashDay


REASON = "Clash schedule"
"""The audit log reason of what the schedule does in a guild."""


class ClashSchedule(Cog):
    """Asks Riot which Clashes are on, then announces them in the guilds that turned their schedule on.

    Each guild gets its members' platforms' Clash days: one post per Clash in its Clash channel, and one Discord event
    per day. A post and an event are made once and edited after: the post when what it shows changes, the event when its
    day is cancelled.
    """

    def riot(self) -> RiotClient:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()

    @Cog.periodic(seconds=lambda: ScheduleSettings.check_hours * 3600)
    async def check_schedule(self) -> None:
        """Fetch the Clash days of every platform a scheduled guild's members play on, then announce them."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one check as of ``now``."""
        with Session(self.bind) as session:
            guilds = [
                Snowflake(row.id) for row in session.exec(alive(GuildClashSettings).where(GuildClashSettings.schedule_enabled))
            ]
        platforms = {guild_id: await self.platforms_of(guild_id) for guild_id in guilds}
        await self.fetch_days(set().union(*platforms.values()))
        for guild_id, wanted in platforms.items():
            await self.announce(guild_id, wanted, now)

    async def platforms_of(self, guild_id: Snowflake) -> set[Platform]:
        """Return the platforms the linked accounts of the guild's members play on."""
        with Session(self.bind) as session:
            accounts = list(session.exec(alive(LinkedAccount)))
        guild = self.bot.client.guilds.partial(guild_id)
        platforms: set[Platform] = set()
        for user_id in sorted({account.user_id for account in accounts}):
            member = await guild.member(user_id).fetch(reuse_response=True)
            if not is_network_error(member):
                platforms.update(account.platform for account in accounts if account.user_id == user_id)
        return platforms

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

    async def announce(self, guild_id: Snowflake, platforms: Collection[Platform], now: datetime) -> None:
        """Post each Clash the guild's platforms have and make an event for each of its days, as of ``now``."""
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            session.expunge_all()
            clashes = open_clashes(session, platforms, now)
            session.expunge_all()
        regions = len({clash.platform for clash in clashes}) > 1
        for clash in clashes:
            link = await self._post(guild_id, settings, clash, show_region=regions)
            for day in clash.days:
                await self._event(guild_id, settings, clash, day, link, now)

    async def _post(self, guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, *, show_region: bool) -> str | None:
        """Send or edit the guild's post of ``clash``; return a link to it, or ``None`` when the guild has none."""
        with Session(self.bind) as session:
            post = post_of(session, guild_id, clash)
            session.expunge_all()
        if post is None and (settings.channel_id is None or clash.cancelled):
            return None
        shown = clash_post(clash, settings, show_region=show_region)
        signature = digest(shown.model_dump_json(exclude_none=True))
        if post is None:
            sent = await self.bot.client.channels.partial(settings.channel_id or 0).send(components=[shown])
            if is_network_error(sent):
                self.logger.warning(t"Could not post {clash.title} in guild {guild_id}: {sent}")
                return None
            channel_id, message_id = settings.channel_id or 0, int(sent.id)
            record = ClashPost(
                guild_id=int(guild_id),
                first_day_id=clash.first.id or 0,
                channel_id=channel_id,
                message_id=message_id,
                signature=signature,
            )
            with Session(self.bind) as session:
                session.add(record)
                session.commit()
            return _link(guild_id, channel_id, message_id)
        if post.signature != signature:
            message = self.bot.client.channels.partial(post.channel_id).message(post.message_id)
            edited = await message.edit(components=[shown])
            if is_network_error(edited):
                self.logger.warning(t"Could not edit the {clash.title} post in guild {guild_id}: {edited}")
            else:
                with Session(self.bind) as session:
                    stored = post_of(session, guild_id, clash)
                    if stored is not None:
                        stored.signature = signature
                        session.add(stored)
                        session.commit()
        return _link(guild_id, post.channel_id, post.message_id)

    async def _event(  # noqa: PLR0913 - the guild, its settings and the day with the clash and post it belongs to
        self,
        guild_id: Snowflake,
        settings: GuildClashSettings,
        clash: Clash,
        day: ClashDay,
        post_link: str | None,
        now: datetime,
    ) -> None:
        """Make the guild's Discord event for ``day``, or cancel it when the day was cancelled."""
        with Session(self.bind) as session:
            link = event_of(session, guild_id, day)
            session.expunge_all()
        guild = self.bot.client.guilds.partial(guild_id)
        name = day_name(clash, day, settings)
        if link is None:
            if day.cancelled or day.starts_at <= now:
                return
            about = f"{name}. Team lock-in opens at {day.lock_in_at:%H:%M} UTC."
            params = GuildScheduledEventParams(
                name=event_name(name, cancelled=False),
                description=about if post_link is None else f"{about} Sign up: {post_link}",
                scheduled_start_time=day.starts_at,
                scheduled_end_time=day.starts_at + timedelta(hours=ScheduleSettings.event_hours),
                location=ScheduleSettings.location,
            )
            created = await guild.create_scheduled_event(params, reason=REASON)
            if is_network_error(created):
                self.logger.warning(t"Could not make the event of {name} in guild {guild_id}: {created}")
                return
            with Session(self.bind) as session:
                session.add(ScheduledEventLink(guild_id=int(guild_id), day_id=day.id or 0, event_id=int(created.id)))
                session.commit()
        elif day.cancelled and not link.closed:
            params = ScheduledEventParams(name=event_name(name, cancelled=True), status=ScheduledEventStatus.CANCELED)
            cancelled = await guild.scheduled_event(link.event_id).edit(params, reason=REASON)
            if not is_gone(cancelled):
                self.logger.warning(t"Could not cancel the event of {name} in guild {guild_id}: {cancelled}")
                return
            with Session(self.bind) as session:
                stored = event_of(session, guild_id, day)
                if stored is not None:
                    stored.closed = True
                    session.add(stored)
                    session.commit()


def _link(guild_id: Snowflake, channel_id: int, message_id: int) -> str:
    """Return the address of a message, for someone to open it from a Discord event."""
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"
