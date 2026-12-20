"""Posts a guild's Clashes and makes their Discord events, edits them as days change, and takes them back."""

lazy from datetime import timedelta
lazy from typing import TYPE_CHECKING

lazy from herogold.log import LoggerMixin
lazy from sqlmodel import Session
lazy from wd_db.extension.lifecycle import create_or_restore, soft_delete, upsert
lazy from wd_discord import is_network_error
lazy from wd_discord.client import is_gone
lazy from wd_discord.resources.guild import GuildScheduledEventParams, ScheduledEventParams, ScheduledEventStatus

lazy from .cards import clash_post, day_name, event_name
lazy from .registration import is_abandoned, registration_of
lazy from .schedule import (
    ClashPost,
    ScheduledEventLink,
    ScheduleSettings,
    digest,
    event_of,
    fetch_days,
    guild_platforms,
    open_clashes,
    post_of,
)
lazy from .settings import GuildClashSettings, Posting, settings_of


if TYPE_CHECKING:
    lazy from collections.abc import Callable, Collection
    lazy from datetime import datetime

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_discord.client import Client
    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.client import RiotApi
    lazy from winter_dragon.cogs.riot.routing import Platform

    from .schedule import Clash, ClashDay


REASON = "Clash schedule"
"""The audit log reason of what the schedule does in a guild."""


class Announcer(LoggerMixin):
    """Announces Clashes in guilds: one post per Clash in the guild's Clash channel, and one Discord event per day.

    A Clash with a registration board gets no post of its own; its events link to the board.

    A post and an event are made once and edited after: the post when what it shows changes, the event when its day is
    cancelled.
    """

    def __init__(self, client: Client, bind: Engine | Connection) -> None:
        """Announce through ``client``, keeping what it made in the database ``bind``."""
        self.client = client
        self.bind = bind

    async def announce(self, guild_id: Snowflake, platforms: Collection[Platform], now: datetime) -> None:
        """Post each Clash the guild's platforms have and make an event for each of its days, as of ``now``."""
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            session.expunge_all()
            clashes = open_clashes(session, platforms, now)
            session.expunge_all()
        regions = len({clash.platform for clash in clashes}) > 1
        for clash in clashes:
            await self.announce_clash(guild_id, settings, clash, now, show_region=regions)

    async def announce_now(self, riot: Callable[[], RiotApi], guild_id: Snowflake, now: datetime) -> None:
        """Read the Clashes of the guild's platforms from Riot, whatever was read lately, then announce them.

        When Riot can't answer a platform, its stored days are announced.
        """
        platforms = await guild_platforms(self.client, self.bind, guild_id)
        for platform, why in (await fetch_days(self.bind, riot, platforms, now, force=True)).items():
            self.logger.warning(t"Could not read the {platform} Clash schedule: {why}")
        await self.announce(guild_id, platforms, now)

    async def announce_clash(  # noqa: PLR0913 - the guild with its settings, the Clash, and how to show it
        self,
        guild_id: Snowflake,
        settings: GuildClashSettings,
        clash: Clash,
        now: datetime,
        *,
        show_region: bool,
        relink: bool = False,
    ) -> None:
        """Post ``clash`` and make an event for each of its days, as of ``now``; an abandoned Clash is left alone.

        With ``relink`` the events made before are pointed to the Clash's message too, as it was sent anew.
        """
        with Session(self.bind) as session:
            if is_abandoned(session, guild_id, clash):
                return
            board = registration_of(session, guild_id, clash)
            posted = post_of(session, guild_id, clash) is not None
            session.expunge_all()
        about: str | None = None
        if posted or (settings.posting is Posting.SCHEDULE and board is None and not settings.posts_board):
            address = await self._post(guild_id, settings, clash, show_region=show_region)
            about = None if address is None else f"Details: {address}"
        if board is not None:
            link = "Sign up" if board.takes_answers else "Details"
            about = f"{link}: {message_address(guild_id, board.channel_id, board.message_id)}"
        elif about is None and settings.posts_board and settings.channel_id is not None and not clash.cancelled:
            # The registrar posts the board at its next check; the events wait for it, so they can link to it.
            return
        wanted = settings.posting is not Posting.OFF or posted or (board is not None and board.takes_answers)
        for day in clash.days:
            if relink:
                await self._relink(guild_id, settings, clash, day, about, now)
            await self._event(guild_id, settings, clash, day, about, now, wanted=wanted)

    async def _relink(  # noqa: PLR0913 - the guild, its settings and the day with the clash and message it belongs to
        self,
        guild_id: Snowflake,
        settings: GuildClashSettings,
        clash: Clash,
        day: ClashDay,
        more: str | None,
        now: datetime,
    ) -> None:
        """End the description of the event of ``day`` with ``more``; forget an event someone deleted, so it is made again."""
        with Session(self.bind) as session:
            link = event_of(session, guild_id, day)
            session.expunge_all()
        if link is None or link.closed or day.cancelled or day.starts_at <= now:
            return
        name = day_name(clash, day, settings)
        event = self.client.guilds.partial(guild_id).scheduled_event(link.event_id)
        edited = await event.edit(ScheduledEventParams(description=_about(name, day, more)), reason=REASON)
        if not is_network_error(edited):
            return
        if not is_gone(edited):
            self.logger.warning(t"Could not change the event of {name} in guild {guild_id}: {edited}")
            return
        self._forget(guild_id, day)

    async def remove_events(self, guild_id: Snowflake, clash: Clash) -> None:
        """Delete the guild's events of ``clash``; one Discord won't delete is kept, for a next try."""
        for day in clash.days:
            with Session(self.bind) as session:
                link = event_of(session, guild_id, day)
                session.expunge_all()
            if link is None or link.closed:
                continue
            deleted = await self.client.guilds.partial(guild_id).scheduled_event(link.event_id).delete(reason=REASON)
            if is_gone(deleted):
                self._forget(guild_id, day)
            else:
                self.logger.warning(t"Could not delete the event of {clash.title} in guild {guild_id}: {deleted}")

    def _forget(self, guild_id: Snowflake, day: ClashDay) -> None:
        """Drop the link to the event of ``day``, so a new event can be made."""
        with Session(self.bind) as session:
            link = event_of(session, guild_id, day)
            if link is not None:
                soft_delete(session, link)
                session.commit()

    async def _post(self, guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, *, show_region: bool) -> str | None:
        """Send or edit the guild's post of ``clash``; return a link to it, or ``None`` when the guild has none."""
        with Session(self.bind) as session:
            post = post_of(session, guild_id, clash)
            session.expunge_all()
        if post is None and (settings.channel_id is None or clash.cancelled):
            return None
        if post is None:
            return await self.send(guild_id, settings, clash, show_region=show_region)
        shown = clash_post(clash, settings, show_region=show_region)
        signature = digest(shown.model_dump_json(exclude_none=True))
        if post.signature != signature:
            message = self.client.channels.partial(post.channel_id).message(post.message_id)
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
        return message_address(guild_id, post.channel_id, post.message_id)

    async def send(self, guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, *, show_region: bool) -> str | None:
        """Send a new post of ``clash`` and remember it in place of an earlier one.

        Return a link to it, or ``None`` when the guild has no Clash channel or Discord refused the post.
        """
        if settings.channel_id is None:
            return None
        shown = clash_post(clash, settings, show_region=show_region)
        sent = await self.client.channels.partial(settings.channel_id).send(components=[shown])
        if is_network_error(sent):
            self.logger.warning(t"Could not post {clash.title} in guild {guild_id}: {sent}")
            return None
        record = ClashPost(
            guild_id=int(guild_id),
            first_day_id=clash.first.id or 0,
            channel_id=settings.channel_id,
            message_id=int(sent.id),
            signature=digest(shown.model_dump_json(exclude_none=True)),
        )
        with Session(self.bind) as session:
            upsert(session, record)
            session.commit()
        return message_address(guild_id, settings.channel_id, int(sent.id))

    async def _event(  # noqa: PLR0913 - the guild, its settings and the day with the clash and post it belongs to
        self,
        guild_id: Snowflake,
        settings: GuildClashSettings,
        clash: Clash,
        day: ClashDay,
        more: str | None,
        now: datetime,
        *,
        wanted: bool,
    ) -> None:
        """Make the guild's Discord event for ``day``, ending its description with ``more``; cancel it with its day.

        Without ``wanted`` no event is made, but one made before is still cancelled.
        """
        with Session(self.bind) as session:
            link = event_of(session, guild_id, day)
            session.expunge_all()
        guild = self.client.guilds.partial(guild_id)
        name = day_name(clash, day, settings)
        if link is None:
            if not wanted or day.cancelled or day.starts_at <= now:
                return
            params = GuildScheduledEventParams(
                name=event_name(name, cancelled=False),
                description=_about(name, day, more),
                scheduled_start_time=day.starts_at,
                scheduled_end_time=day.starts_at + timedelta(hours=ScheduleSettings.event_hours),
                location=ScheduleSettings.location,
            )
            created = await guild.create_scheduled_event(params, reason=REASON)
            if is_network_error(created):
                self.logger.warning(t"Could not make the event of {name} in guild {guild_id}: {created}")
                return
            with Session(self.bind) as session:
                link = ScheduledEventLink(guild_id=int(guild_id), day_id=day.id or 0, event_id=int(created.id))
                create_or_restore(session, link)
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


def _about(name: str, day: ClashDay, more: str | None) -> str:
    """Return the description of the event of ``day``, which goes by ``name``, ending with ``more``."""
    about = f"{name}. Team lock-in opens at {day.lock_in_at:%H:%M} UTC."
    return about if more is None else f"{about} {more}"


def message_address(guild_id: Snowflake, channel_id: int, message_id: int) -> str:
    """Return the address of a message, for someone to open it from a Discord event."""
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"
