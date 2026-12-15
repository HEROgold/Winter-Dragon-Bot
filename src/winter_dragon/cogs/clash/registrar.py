"""Posts a guild's registration boards, edits them as entries change, and applies the confirmation deadline."""

lazy from typing import TYPE_CHECKING

lazy from herogold.log import LoggerMixin
lazy from sqlmodel import Session
lazy from wd_db.extension.lifecycle import alive, create_or_restore
lazy from wd_discord import is_network_error

from .brackets import results_of
from .pool import draw_due, is_drawn, placed_user_ids, pool_of
lazy from .board import DayListing, registration_board
lazy from .placement import awaiting_approval
lazy from .registration import ClashRegistration, apply_deadline, listed_on, registration_of, riot_ids_of
lazy from .schedule import clash_of, digest, open_clashes, post_of
lazy from .settings import Posting, settings_of


if TYPE_CHECKING:
    lazy from collections.abc import Collection
    lazy from datetime import datetime

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_discord.client import Client
    lazy from wd_discord.components import Container
    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.routing import Platform

    from .board import BoardControls
    from .schedule import Clash, ClashDay
    from .settings import GuildClashSettings


class Registrar(LoggerMixin):
    """Keeps a guild's registration boards: one message per Clash, posted once and edited when what it shows changes.

    A cancelled Clash gets no board, and neither does one the guild posted as a schedule.
    """

    def __init__(self, client: Client, bind: Engine | Connection, controls: BoardControls) -> None:
        """Post through ``client``, keeping what it posted in the database ``bind``; buttons use ``controls``."""
        self.client = client
        self.bind = bind
        self.controls = controls

    async def run(self, guild_id: Snowflake, platforms: Collection[Platform], now: datetime) -> None:
        """Post a board for each new Clash of a guild that wants one, apply deadlines, and edit changed boards."""
        with Session(self.bind) as session:
            clashes = [clash for clash in open_clashes(session, platforms, now) if not clash.cancelled]
            session.expunge_all()
        regions = len({clash.platform for clash in clashes}) > 1
        for clash in clashes:
            with Session(self.bind) as session:
                settings = settings_of(session, guild_id)
                registration = registration_of(session, guild_id, clash)
                wanted = settings.posts_board and post_of(session, guild_id, clash) is None
                if registration is not None:
                    changed = apply_deadline(session, registration, clash.days, settings, now)
                    changed = draw_due(session, registration, clash.days, settings, now) or changed
                    if changed:
                        session.commit()
            if registration is not None:
                await self.refresh(guild_id, clash, now, show_region=regions)
            elif wanted:
                await self._post(guild_id, settings, clash, now, show_region=regions)

    def _view(  # noqa: PLR0913 - the Clash with its registration, and how the guild shows it
        self,
        session: Session,
        settings: GuildClashSettings,
        clash: Clash,
        registration: ClashRegistration | None,
        now: datetime,
        *,
        show_region: bool,
    ) -> Container:
        days = [self.day_listing(session, registration, day) for day in clash.days]
        return registration_board(
            clash,
            days,
            settings,
            self.controls,
            now,
            show_region=show_region,
            answers=settings.posting is Posting.REGISTRATION if registration is None else registration.takes_answers,
        )

    def day_listing(self, session: Session, registration: ClashRegistration | None, day: ClashDay) -> DayListing:
        """Return what the board shows for ``day``: its entries, pool or bench, and who plays on which account."""
        if registration is None:
            return DayListing(day, [], {})
        listed = listed_on(session, registration, day)
        placed = placed_user_ids(session, registration, day)
        pooled = [member for member in pool_of(session, registration, day) if member.user_id not in placed]
        players = [*(player for each in listed for player in each.players), *pooled]
        return DayListing(
            day,
            listed,
            riot_ids_of(session, players),
            [member.user_id for member in pooled],
            drawn=is_drawn(session, registration, day),
            awaiting=awaiting_approval(session, registration, day),
            results=results_of(session, registration, day),
        )

    async def _post(
        self,
        guild_id: Snowflake,
        settings: GuildClashSettings,
        clash: Clash,
        now: datetime,
        *,
        show_region: bool,
    ) -> None:
        """Send the board of ``clash`` to the guild's Clash channel and remember it; a guild without a channel has none."""
        if settings.channel_id is None:
            return
        with Session(self.bind) as session:
            board = self._view(session, settings, clash, None, now, show_region=show_region)
        sent = await self.client.channels.partial(settings.channel_id).send(components=[board])
        if is_network_error(sent):
            self.logger.warning(t"Could not post the {clash.title} registration board in guild {guild_id}: {sent}")
            return
        record = ClashRegistration(
            guild_id=int(guild_id),
            first_day_id=clash.first.id or 0,
            channel_id=settings.channel_id,
            message_id=int(sent.id),
            signature=digest(board.model_dump_json(exclude_none=True)),
            takes_answers=settings.posting is Posting.REGISTRATION,
        )
        with Session(self.bind) as session:
            create_or_restore(session, record)
            session.commit()

    async def refresh(self, guild_id: Snowflake, clash: Clash, now: datetime, *, show_region: bool | None = None) -> None:
        """Edit the guild's board of ``clash`` when what it shows changed; a Clash without a board is left alone."""
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                return
            regions = self._regions(session, guild_id, now) if show_region is None else show_region
            board = self._view(session, settings, clash, registration, now, show_region=regions)
            session.expunge_all()
        signature = digest(board.model_dump_json(exclude_none=True))
        if signature == registration.signature:
            return
        message = self.client.channels.partial(registration.channel_id).message(registration.message_id)
        edited = await message.edit(components=[board])
        if is_network_error(edited):
            self.logger.warning(t"Could not edit the {clash.title} registration board in guild {guild_id}: {edited}")
            return
        with Session(self.bind) as session:
            stored = registration_of(session, guild_id, clash)
            if stored is not None:
                stored.signature = signature
                session.add(stored)
                session.commit()

    def _regions(self, session: Session, guild_id: Snowflake, now: datetime) -> bool:
        """Whether the guild's boards of Clashes that aren't over are on more than one platform."""
        platforms = set()
        for registration in session.exec(alive(ClashRegistration).where(ClashRegistration.guild_id == int(guild_id))):
            clash = clash_of(session, registration.first_day_id)
            if clash is not None and clash.ends_at > now:
                platforms.add(clash.platform)
        return len(platforms) > 1
