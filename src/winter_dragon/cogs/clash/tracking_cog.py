"""Follows the members of guilds that turned tracking on through Riot's Clash API, and reminds captains before lock-in."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session, col
lazy from wd_bot.application import ApplicationId
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive
lazy from wd_discord import is_network_error
lazy from wd_discord.snowflake import Snowflake
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.client import RiotClient
lazy from winter_dragon.cogs.riot.settings import NeedsRiot

from .brackets import Budget, collect_games, finish_over, group_games, is_followed, is_over, players_of, sync_brackets
from .tracking import (
    TrackingSettings,
    apply_client,
    mark_reminded,
    poll,
    reminded,
    reminder_due,
    reminder_lines,
)
lazy from .board import reminder_card
lazy from .pool import pool_of
lazy from .registrar import Registrar
lazy from .registration import listed_on, registration_of
lazy from .registration_cog import ClashRegistrations
lazy from .schedule import guild_member_accounts, is_skipped, open_clashes
lazy from .settings import GuildClashSettings, settings_of


if TYPE_CHECKING:
    lazy from datetime import datetime

    lazy from wd_discord.components import Container

    lazy from winter_dragon.cogs.riot.client import RiotApi
    lazy from winter_dragon.cogs.riot.linking import LinkedAccount

    from .schedule import Clash


class ClashTracking(NeedsRiot, Cog):
    """Marks who is on their Clash team in the client, enters teams made in the client first, and sends the reminder.

    Boards come from :class:`~.registration_cog.ClashRegistrations`; this only changes the boards that exist.
    """

    def riot(self) -> RiotApi:
        """Return the client the bot asks Riot with; tests replace it with a fake."""
        return RiotClient()  # ty: ignore[invalid-explicit-return]

    @property
    def registrar(self) -> Registrar:
        """What edits the boards."""
        return Registrar(self.bot.client, self.bind, ClashRegistrations.board_controls())

    @Cog.periodic(seconds=lambda: TrackingSettings.poll_minutes * 60)
    async def check_tracking(self) -> None:
        """Follow the Clash teams of every guild with tracking on."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one round as of ``now``."""
        with Session(self.bind) as session:
            guilds = [
                Snowflake(row.id)
                for row in session.exec(alive(GuildClashSettings).where(col(GuildClashSettings.tracking_enabled)))
            ]
        for guild_id in guilds:
            await self._guild(guild_id, now)

    async def _guild(self, guild_id: Snowflake, now: datetime) -> None:
        accounts = await guild_member_accounts(self.bot.client, self.bind, guild_id)
        with Session(self.bind) as session:
            clashes = [
                clash
                for clash in open_clashes(session, {account.platform for account in accounts}, now)
                if not clash.cancelled
                and not is_skipped(session, guild_id, clash)
                and registration_of(session, guild_id, clash)
            ]
            session.expunge_all()
        async with self.riot() as riot:
            for clash in clashes:
                await self._clash(
                    riot,
                    guild_id,
                    clash,
                    [account for account in accounts if account.platform is clash.platform],
                    now,
                )

    async def _clash(
        self,
        riot: RiotApi,
        guild_id: Snowflake,
        clash: Clash,
        accounts: list[LinkedAccount],
        now: datetime,
    ) -> None:
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                return
            registered = {
                player.account_id
                for day in clash.days
                for each in listed_on(session, registration, day)
                for player in each.players
            } | {member.account_id for day in clash.days for member in pool_of(session, registration, day)}
        ordered = sorted(accounts, key=lambda account: account.id not in registered)
        polled = await poll(riot, ordered, TrackingSettings.max_lookups)
        asked = {account.puuid: account for account in ordered[: TrackingSettings.max_lookups]}
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is not None and apply_client(session, registration, clash, polled, asked):
                session.commit()
        await self._brackets(riot, guild_id, clash, accounts, now)
        await self.registrar.refresh(guild_id, clash, now)
        await self._remind(guild_id, clash, now)

    async def _brackets(
        self,
        riot: RiotApi,
        guild_id: Snowflake,
        clash: Clash,
        accounts: list[LinkedAccount],
        now: datetime,
    ) -> None:
        """Rebuild Riot's brackets of the days that are on as tournaments, and finish them once the day is over."""
        by_puuid = {account.puuid: account for account in accounts}
        for day in clash.days:
            with Session(self.bind) as session:
                registration = registration_of(session, guild_id, clash)
                if registration is None or not is_followed(session, registration, day, now):
                    continue
                users = players_of(session, registration, day)
            budget = Budget(TrackingSettings.max_lookups)
            playing = [account for account in accounts if account.user_id in users]
            found = group_games(await collect_games(riot, day, playing, budget))
            with Session(self.bind) as session:
                registration = registration_of(session, guild_id, clash)
                if registration is None:
                    continue
                changed = bool(found) and sync_brackets(
                    session,
                    registration,
                    clash,
                    day,
                    found,
                    by_puuid,
                    int(ApplicationId.get()),
                )
                if is_over(day, now):
                    changed = finish_over(session, registration, day) or changed
                if changed:
                    session.commit()

    async def _remind(self, guild_id: Snowflake, clash: Clash, now: datetime) -> None:
        for day in clash.days:
            if day.cancelled or not reminder_due(day, now):
                continue
            with Session(self.bind) as session:
                settings = settings_of(session, guild_id)
                registration = registration_of(session, guild_id, clash)
                if registration is None or settings.channel_id is None or reminded(session, registration, day):
                    continue
                ready, short = reminder_lines(session, registration, day)
                session.expunge_all()
            if not ready and not short:
                continue
            sent = await self.client_send(settings.channel_id, reminder_card(clash, day, settings, ready, short))
            if sent:
                with Session(self.bind) as session:
                    stored = registration_of(session, guild_id, clash)
                    if stored is not None:
                        mark_reminded(session, stored, day, settings.channel_id)
                        session.commit()

    async def client_send(self, channel_id: int, card: Container) -> bool:
        """Send ``card`` to the channel; return whether Discord took it."""
        sent = await self.bot.client.channels.partial(channel_id).send(components=[card])
        return not is_network_error(sent)
