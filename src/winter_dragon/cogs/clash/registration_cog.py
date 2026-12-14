"""The registration board's cog: posts boards, applies the deadline, and answers the board's buttons."""

lazy from typing import TYPE_CHECKING

lazy from sqlalchemy import or_
lazy from sqlmodel import Session, col
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive, alive_by_id
lazy from wd_discord import ComponentInteraction  # noqa: TC002 - wd_bot reads the handler's interaction type at runtime
lazy from wd_discord.components import ActionRow, SelectOption, StringSelect
lazy from wd_discord.snowflake import Snowflake
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.linking import LinkedAccount
lazy from winter_dragon.cogs.riot.settings import NeedsRiot
lazy from winter_dragon.cogs.team.models import Team

from .registrar import Registrar
lazy from .board import BoardControls, ReviewControls, review_panel
lazy from .cog import is_organiser
lazy from .placement import approve, movable, open_entry_of, swap, take, waiting
lazy from .pool import is_in_team, join_pool, leave_pool, pool_member
lazy from .registration import (
    ClashRegistration,
    Confirmation,
    accounts_in,
    captained_teams,
    confirm,
    decline,
    enter,
    leave,
    listing_of,
    registration_of,
    require_answerable,
)
lazy from .schedule import ClashDay, clash_of, guild_platforms
lazy from .settings import GuildClashSettings, settings_of


if TYPE_CHECKING:
    lazy from datetime import datetime

    lazy from wd_discord import AnyInteraction
    lazy from wd_discord.components import Container

    from .schedule import Clash

CHECK_MINUTES = 15
"""Minutes between checks that post boards and apply deadlines."""
MAX_MENU_OPTIONS = 25
"""The most options Discord shows in one menu."""


def _asker(interaction: AnyInteraction) -> Snowflake:
    """Return who pressed the button, refusing when Discord didn't say."""
    user = interaction.user
    if user is None:
        msg = "Discord didn't say who pressed that button."
        raise Refused(msg)
    return user.id


class ClashRegistrations(NeedsRiot, Cog):
    """The registration boards of the guilds that turned registration on.

    The board of a Clash is posted once and edited whenever an entry or an answer changes; see
    :class:`~.registrar.Registrar`. Clash days come from :class:`~.schedule_cog.ClashSchedule`.
    """

    @classmethod
    def board_controls(cls) -> BoardControls:
        """Return the handlers behind the board's buttons."""
        return BoardControls(
            enter=cls.enter_button,
            pool=cls.pool_button,
            confirm=cls.confirm_button,
            decline=cls.decline_button,
            leave=cls.leave_button,
            take=cls.take_button,
            review=cls.review_button,
        )

    @property
    def controls(self) -> BoardControls:
        """The handlers behind the board's buttons."""
        return self.board_controls()

    @property
    def review_controls(self) -> ReviewControls:
        """The handlers behind an organiser's approval panel."""
        return ReviewControls(first=self.swap_first, second=self.swap_second, approve=self.approve_button)

    @property
    def registrar(self) -> Registrar:
        """What posts and edits the boards."""
        return Registrar(self.bot.client, self.bind, self.controls)

    @Cog.periodic(seconds=CHECK_MINUTES * 60)
    async def check_boards(self) -> None:
        """Post and update the boards of every guild that turned registration on."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one check as of ``now``."""
        with Session(self.bind) as session:
            guilds = [
                Snowflake(row.id)
                for row in session.exec(
                    alive(GuildClashSettings).where(
                        or_(col(GuildClashSettings.registration_enabled), col(GuildClashSettings.tracking_enabled)),
                    ),
                )
            ]
        for guild_id in guilds:
            platforms = await guild_platforms(self.bot.client, self.bind, guild_id)
            await self.registrar.run(guild_id, platforms, now)

    def _day(self, interaction: AnyInteraction, day_id: str) -> tuple[Snowflake, Clash, ClashDay, GuildClashSettings]:
        """Return the guild, Clash, day and settings the button for day ``day_id`` was clicked in; refuse when it is gone."""
        guild = interaction.guild
        if guild is None:
            msg = "Clash registration only works in a server."
            raise Refused(msg)
        with Session(self.bind) as session:
            clash = clash_of(session, int(day_id)) if day_id.isdecimal() else None
            registration = None if clash is None else registration_of(session, guild.id, clash)
            if clash is None or registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            day = next(each for each in clash.days if each.id == int(day_id))
            settings = settings_of(session, guild.id)
            session.expunge_all()
        return guild.id, clash, day, settings

    @Cog.component("clash-enter")
    async def enter_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Offer a captain their lasting teams to enter into the day."""
        _, _, day, settings = self._day(interaction, day_id)
        require_answerable(day, settings, utc_now())
        with Session(self.bind) as session:
            teams = captained_teams(session, _asker(interaction))
        if not teams:
            msg = "You don't captain a lasting team. Create one with /team create."
            raise Refused(msg)
        options = [SelectOption(label=team.name[:100], value=str(team.id)) for team in teams[:MAX_MENU_OPTIONS]]
        menu = StringSelect(custom_id=self.enter_pick.custom_id(day_id), options=options, placeholder="Choose a team")
        await interaction.respond("Which team do you enter?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-enter-pick")
    async def enter_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Enter the picked team into the day, listing its members for an answer."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        values = interaction.values
        team_id = int(values[0]) if values and values[0].isdecimal() else None
        with Session(self.bind) as session:
            team = alive_by_id(session, Team, team_id)
            registration = registration_of(session, guild_id, clash)
            if team is None or registration is None:
                msg = "That team is gone."
                raise Refused(msg)
            enter(session, registration, day, team, _asker(interaction), settings, utc_now())
            session.commit()
            name = team.name
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond(f"Entered **{name}**. Its members confirm on the board.", ephemeral=True)

    @Cog.component("clash-confirm")
    async def confirm_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Confirm the member for the day, asking which account they play on when they linked several in its region."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        now = utc_now()
        require_answerable(day, settings, now)
        user_id = _asker(interaction)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            listing_of(session, registration or ClashRegistration.model_construct(), day, user_id)
            accounts = accounts_in(session, user_id, day.platform)
        if not accounts:
            msg = f"Link a Riot account on {day.platform.label} first, with /clash link."
            raise Refused(msg)
        if len(accounts) == 1:
            await self._confirm(interaction, guild_id, clash, day, accounts[0].id or 0)
            return
        options = [
            SelectOption(label=str(account.riot_id)[:100], value=str(account.id)) for account in accounts[:MAX_MENU_OPTIONS]
        ]
        menu = StringSelect(custom_id=self.account_pick.custom_id(day_id), options=options, placeholder="Choose your account")
        await interaction.respond("Which account do you play on?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-account")
    async def account_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Confirm the member for the day with the account they picked."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        values = interaction.values
        if not values or not values[0].isdecimal():
            msg = "Pick one of your accounts."
            raise Refused(msg)
        await self._confirm(interaction, guild_id, clash, day, int(values[0]))

    async def _confirm(
        self,
        interaction: ComponentInteraction,
        guild_id: Snowflake,
        clash: Clash,
        day: ClashDay,
        account_id: int,
    ) -> None:
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            registration = registration_of(session, guild_id, clash)
            account = alive_by_id(session, LinkedAccount, account_id)
            if registration is None or account is None:
                msg = "That account is gone."
                raise Refused(msg)
            _, player = listing_of(session, registration, day, _asker(interaction))
            confirm(session, player, day, account, settings, utc_now())
            session.commit()
            playing = str(account.riot_id)
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond(f"You're confirmed, playing on {playing}.", ephemeral=True)

    @Cog.component("clash-pool")
    async def pool_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Put a member without a team in the day's pool, asking which account they play on when they linked several."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        now = utc_now()
        require_answerable(day, settings, now)
        user_id = _asker(interaction)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is not None and is_in_team(session, registration, day, int(user_id)):
                msg = "You're already in a team for that Clash day."
                raise Refused(msg)
            accounts = accounts_in(session, user_id, day.platform)
        if not accounts:
            msg = f"Link a Riot account on {day.platform.label} first, with /clash link."
            raise Refused(msg)
        if len(accounts) == 1:
            await self._join_pool(interaction, guild_id, clash, day, accounts[0].id or 0)
            return
        options = [
            SelectOption(label=str(account.riot_id)[:100], value=str(account.id)) for account in accounts[:MAX_MENU_OPTIONS]
        ]
        menu = StringSelect(custom_id=self.pool_pick.custom_id(day_id), options=options, placeholder="Choose your account")
        await interaction.respond("Which account do you play on?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-pool-pick")
    async def pool_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Put the member in the day's pool with the account they picked."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        values = interaction.values
        if not values or not values[0].isdecimal():
            msg = "Pick one of your accounts."
            raise Refused(msg)
        await self._join_pool(interaction, guild_id, clash, day, int(values[0]))

    async def _join_pool(
        self,
        interaction: ComponentInteraction,
        guild_id: Snowflake,
        clash: Clash,
        day: ClashDay,
        account_id: int,
    ) -> None:
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            registration = registration_of(session, guild_id, clash)
            account = alive_by_id(session, LinkedAccount, account_id)
            user_id = _asker(interaction)
            if (
                registration is None
                or account is None
                or account.user_id != int(user_id)
                or account.platform is not day.platform
            ):
                msg = f"Link a Riot account on {day.platform.label} first, with /clash link."
                raise Refused(msg)
            join_pool(session, registration, day, int(user_id), account_id, settings, utc_now())
            session.commit()
            playing = str(account.riot_id)
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond(
            f"You're in the pool, playing on {playing}. The draw places you at the deadline.",
            ephemeral=True,
        )

    @Cog.component("clash-decline")
    async def decline_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Mark the member as not playing the day; the board shows it without pinging anyone."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            _, player = listing_of(session, registration or ClashRegistration.model_construct(), day, _asker(interaction))
            decline(session, player)
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("You're marked as not playing that day.", ephemeral=True)

    @Cog.component("clash-leave")
    async def leave_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Take the member out of their team's entry or the pool for the day, which opens their spot."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        user_id = _asker(interaction)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            pooled = pool_member(session, registration, day, int(user_id))
            if pooled is not None and not is_in_team(session, registration, day, int(user_id)):
                leave_pool(session, pooled)
            else:
                listed, player = listing_of(session, registration, day, user_id)
                leave(session, listed, player)
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("You left that day. Your spot is open.", ephemeral=True)

    def _organiser(self, interaction: ComponentInteraction, settings: GuildClashSettings) -> None:
        if not is_organiser(interaction, settings):
            msg = "Only organisers can do that."
            raise Refused(msg)

    def _panel(  # noqa: PLR0913 - the day with its Clash and settings, and who is picked to swap
        self,
        session: Session,
        guild_id: Snowflake,
        clash: Clash,
        day: ClashDay,
        settings: GuildClashSettings,
        first: int | None = None,
    ) -> Container:
        registration = registration_of(session, guild_id, clash)
        if registration is None:
            msg = "That Clash has no registration here any more."
            raise Refused(msg)
        shown = self.registrar.day_listing(session, registration, day)
        names = {user_id: shown.riot_ids.get(user_id, f"Member {user_id}") for user_id in movable(session, registration, day)}
        return review_panel(clash, shown, settings, self.review_controls, names, list(names), first=first)

    @Cog.component("clash-review")
    async def review_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Show an organiser the proposed placement for the day, with the controls to change and approve it."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        self._organiser(interaction, settings)
        with Session(self.bind) as session:
            panel = self._panel(session, guild_id, clash, day, settings)
        await interaction.respond(components=[panel], ephemeral=True)

    @Cog.component("clash-swap-first")
    async def swap_first(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Take the first member of a swap, and ask who to swap them with."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        self._organiser(interaction, settings)
        values = interaction.values
        if not values or not values[0].isdecimal():
            msg = "Pick a member to move."
            raise Refused(msg)
        with Session(self.bind) as session:
            panel = self._panel(session, guild_id, clash, day, settings, first=int(values[0]))
        await interaction.update(components=[panel])

    @Cog.component("clash-swap-second")
    async def swap_second(self, interaction: ComponentInteraction, day_id: str, first: str) -> None:
        """Swap the two picked members' places in the proposal, and show the panel again."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        self._organiser(interaction, settings)
        values = interaction.values
        if not values or not values[0].isdecimal() or not first.isdecimal():
            msg = "Pick who takes their place."
            raise Refused(msg)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            swap(session, registration, day, int(first), int(values[0]))
            session.commit()
            panel = self._panel(session, guild_id, clash, day, settings)
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.update(components=[panel])

    @Cog.component("clash-approve")
    async def approve_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Approve the proposed placement: everyone proposed is confirmed."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        self._organiser(interaction, settings)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            approve(session, registration, day)
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("The placement is approved.", ephemeral=True)

    @Cog.component("clash-take")
    async def take_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Offer a captain with an open spot the members waiting in the pool."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            open_entry_of(session, registration, day, int(_asker(interaction)))
            ids = self.registrar.day_listing(session, registration, day).riot_ids
            pool = [
                (member.user_id, ids.get(member.user_id, f"Member {member.user_id}"))
                for member in waiting(session, registration, day)
            ]
        if not pool:
            msg = "Nobody is waiting in the pool."
            raise Refused(msg)
        options = [SelectOption(label=name[:100], value=str(user_id)) for user_id, name in pool[:MAX_MENU_OPTIONS]]
        menu = StringSelect(custom_id=self.take_pick.custom_id(day_id), options=options, placeholder="Choose a player")
        await interaction.respond("Who do you pick?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-take-pick")
    async def take_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Place the picked pool member in the captain's open spot."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        values = interaction.values
        if not values or not values[0].isdecimal():
            msg = "Pick a player."
            raise Refused(msg)
        with Session(self.bind) as session:
            registration = registration_of(session, guild_id, clash)
            if registration is None:
                msg = "That Clash has no registration here any more."
                raise Refused(msg)
            take(session, registration, day, int(_asker(interaction)), int(values[0]), settings, utc_now())
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("They're in your team.", ephemeral=True)


__all__ = ["ClashRegistrations", "Confirmation"]
