"""The registration board's cog: posts boards, applies the deadline, and answers the board's buttons."""

lazy from dataclasses import dataclass, field
lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_db.extension.lifecycle import alive_by_id
lazy from wd_discord import (
    ComponentInteraction,
    EventName,
)
lazy from wd_discord.components import ActionRow, Button, ButtonStyle, SelectOption, StringSelect
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.settings import NeedsRiot
lazy from winter_dragon.cogs.team.models import Team
lazy from winter_dragon.ui import unpinged

from .registrar import Registrar
lazy from .announce import Announcer
lazy from .board import BoardControls, ReviewControls, review_panel
lazy from .cards import day_name
lazy from .cog import is_organiser
lazy from .joining import enter, join_team, leave_day
lazy from .placement import approve, movable, open_entry_of, swap, take, waiting
lazy from .pool import fill_open_spots, join_pool
lazy from .presence import ClashPresence
lazy from .registration import (
    TEAM_SIZE,
    ClashRegistration,
    Confirmation,
    accounts_in,
    captained_teams,
    guilds_using_clash,
    lasting_teams,
    listing_of,
    registration_of,
    require_answerable,
)
lazy from .schedule import ClashDay, clash_of, guild_platforms
lazy from .settings import GuildClashSettings, PlacementStrategy, settings_of
lazy from .spots import crowd_of, give_up_spot, mentions, outwaited_captain
lazy from .thread import BoardThread


if TYPE_CHECKING:
    lazy from collections.abc import Sequence
    lazy from datetime import datetime

    lazy from wd_discord import AnyInteraction, MessageDelete, MessageDeleteBulk
    lazy from wd_discord.components import Container
    lazy from wd_discord.snowflake import Snowflake

    lazy from winter_dragon.cogs.riot.linking import LinkedAccount

    from .schedule import Clash

CHECK_MINUTES = 15
"""Minutes between checks that post boards and apply deadlines."""
MAX_MENU_OPTIONS = 25
"""The most options Discord shows in one menu."""
ANY_TEAM = "any"
"""What a member picks instead of a team's ID to be placed into any team."""


def _asker(interaction: AnyInteraction) -> Snowflake:
    """Return who pressed the button, refusing when Discord didn't say."""
    user = interaction.user
    if user is None:
        msg = "Discord didn't say who pressed that button."
        raise Refused(msg)
    return user.id


def _linked_accounts(session: Session, user_id: Snowflake, day: ClashDay) -> list[LinkedAccount]:
    """Return the accounts ``user_id`` linked in the region of ``day``; refuse when there are none."""
    accounts = accounts_in(session, user_id, day.platform)
    if not accounts:
        msg = f"Link a Riot account on {day.platform.label} first, with /clash link."
        raise Refused(msg)
    return accounts


def _picked(interaction: ComponentInteraction, why: str, words: Sequence[str] = ()) -> str:
    """Return the one value picked from a menu: an ID, or one of ``words``; refuse with ``why`` for anything else."""
    values = interaction.values
    if not values or not (values[0].isdecimal() or values[0] in words):
        raise Refused(why)
    return values[0]


def _placed_how(settings: GuildClashSettings) -> str:
    """Return how a member who joined without a team gets one."""
    if settings.placement is PlacementStrategy.CAPTAINS_PICK:
        return "A captain can pick you for their team."
    return "You will automatically be placed into a team."


@dataclass
class ThreadNews:
    """What a click means for others: lines for the board's thread, and a warning for the member who clicked."""

    lines: list[tuple[str, Sequence[ActionRow]]] = field(default_factory=list)
    """Each line with the buttons under it."""
    warning: str = ""


class ClashRegistrations(NeedsRiot, Cog):
    """The registration boards of the guilds that use Clash.

    The board of a Clash is posted once and edited whenever an entry or an answer changes; see
    :class:`~.registrar.Registrar`. Clash days come from :class:`~.schedule_cog.ClashSchedule`.
    """

    @classmethod
    def board_controls(cls) -> BoardControls:
        """Return the handlers behind the board's buttons."""
        return BoardControls(
            join=cls.join_button,
            leave=cls.leave_button,
            team=cls.team_button,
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

    @property
    def presence(self) -> ClashPresence:
        """What abandons the Clashes whose message was deleted."""
        return ClashPresence(self.bot.client, self.bind, Announcer(self.bot.client, self.bind))

    @Cog.listener(EventName.MESSAGE_DELETE)
    async def on_message_delete(self, event: MessageDelete) -> None:
        """Abandon the Clash whose message was deleted."""
        await self.presence.messages_deleted({int(event.message.id)}, utc_now())

    @Cog.listener(EventName.MESSAGE_DELETE_BULK)
    async def on_messages_delete(self, event: MessageDeleteBulk) -> None:
        """Abandon the Clashes whose messages were deleted together with others."""
        await self.presence.messages_deleted({int(message.id) for message in event.messages}, utc_now())

    @Cog.periodic(seconds=CHECK_MINUTES * 60)
    async def check_boards(self) -> None:
        """Post and update the boards of every guild that uses Clash."""
        await self.check(utc_now())

    async def check(self, now: datetime) -> None:
        """Run one check as of ``now``."""
        with Session(self.bind) as session:
            guilds = guilds_using_clash(session, now)
        for guild_id in guilds:
            await self.presence.check(guild_id, now)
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

    def _registration(self, session: Session, guild_id: Snowflake, clash: Clash) -> ClashRegistration:
        """Return the guild's registration of ``clash``; refuse when it is gone."""
        registration = registration_of(session, guild_id, clash)
        if registration is None:
            msg = "That Clash has no registration here any more."
            raise Refused(msg)
        return registration

    @Cog.component("clash-join")
    async def join_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Confirm a member for the day: in the team that lists them, in one they pick, or in any team."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        require_answerable(day, settings, utc_now())
        user_id = _asker(interaction)
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            _linked_accounts(session, user_id, day)
            listing = listing_of(session, registration, day, int(user_id))
            teams = lasting_teams(session, user_id) if listing is None else []
            options = [SelectOption(label=team.name[:100], value=str(team.id)) for team in teams[: MAX_MENU_OPTIONS - 1]]
            target = ANY_TEAM if listing is None else str(listing[0].team.id)
        if not options:
            await self._play(interaction, day_id, target)
            return
        options.append(SelectOption(label="Any team", value=ANY_TEAM, description=_placed_how(settings)))
        menu = StringSelect(custom_id=self.join_pick.custom_id(day_id), options=options, placeholder="Choose a team")
        await interaction.respond("Which team do you play with?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-join-pick")
    async def join_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Confirm the member in the team they picked, or in any team."""
        picked = _picked(interaction, "Pick a team.", words=(ANY_TEAM,))
        await self._play(interaction, day_id, picked)

    @Cog.component("clash-account")
    async def account_pick(self, interaction: ComponentInteraction, day_id: str, target: str) -> None:
        """Confirm the member in ``target``, a team or any team, with the account they picked."""
        account_id = int(_picked(interaction, "Pick one of your accounts."))
        await self._play(interaction, day_id, target, account_id)

    async def _play(
        self,
        interaction: ComponentInteraction,
        day_id: str,
        target: str,
        account_id: int | None = None,
    ) -> None:
        """Confirm the member in ``target``, asking for their account first when they linked several in the day's region."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        user_id, now = _asker(interaction), utc_now()
        news = ThreadNews()
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            accounts = _linked_accounts(session, user_id, day)
            chosen = accounts if account_id is None else [each for each in accounts if each.id == account_id]
            if not chosen:
                msg = "That account is gone."
                raise Refused(msg)
            if len(chosen) > 1:
                menu = self._account_menu(chosen, day_id, target)
                await interaction.respond("Which account do you play on?", components=[menu], ephemeral=True)
                return
            [account] = chosen
            if target == ANY_TEAM:
                join_pool(session, registration, day, int(user_id), account.id or 0, settings, now)
                told = f"You're in, playing on {account.riot_id}. {_placed_how(settings)}"
            else:
                team = alive_by_id(session, Team, int(target))
                if team is None:
                    msg = "That team is gone."
                    raise Refused(msg)
                before = listing_of(session, registration, day, int(user_id))
                join_team(session, registration, day, team, account, settings, now)
                told = f"You're confirmed for **{team.name}**, playing on {account.riot_id}."
                session.flush()
                news = self._joined(session, registration, clash, day, settings, int(user_id), new=before is None)
                if news.warning:
                    told = f"{told} {news.warning}"
            session.commit()
        await self.registrar.refresh(guild_id, clash, now)
        await interaction.respond(told, ephemeral=True)
        await self._tell(guild_id, clash, news)

    def _joined(  # noqa: PLR0913 - the day and its rules, and who joined it
        self,
        session: Session,
        registration: ClashRegistration,
        clash: Clash,
        day: ClashDay,
        settings: GuildClashSettings,
        user_id: int,
        *,
        new: bool,
    ) -> ThreadNews:
        """Return what ``user_id`` confirming in a team means for its five spots; ``new`` when the team didn't list them yet."""
        listing = listing_of(session, registration, day, user_id)
        if listing is None:
            return ThreadNews()
        each, _ = listing
        team, crowd = f"**{unpinged(each.team.name)}**", crowd_of(session, each, day, settings)
        news = ThreadNews()
        if user_id in crowd.at_risk:
            news.warning = (
                f"Heads-up: if everyone accepts, {team} has {crowd.size} players for {TEAM_SIZE} spots and you may be benched."
            )
        elif new and crowd.at_risk:
            news.lines.append((f"<@{user_id}> joined {team} for {day_name(clash, day, settings)}. {crowd}", ()))
        captain_id = outwaited_captain(session, each, day, settings)
        if captain_id is not None and not each.entry.captain_asked:
            each.entry.captain_asked = True
            session.add(each.entry)
            label = "Give up my spot"
            custom_id = self.give_up_button.custom_id(day.id or 0, each.team.id or 0)
            button = Button(style=ButtonStyle.SECONDARY, label=label, custom_id=custom_id)
            text = (
                f"<@{captain_id}>, {len(each.confirmed)} people joined {team} for {TEAM_SIZE} spots, "
                "and the others have sat out longer. You keep your spot unless you give it up."
            )
            news.lines.append((text, (ActionRow(components=[button]),)))
        return news

    async def _tell(self, guild_id: Snowflake, clash: Clash, news: ThreadNews) -> None:
        """Write the lines of ``news`` in the board's thread."""
        if not news.lines:
            return
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            session.expunge_all()
        thread = BoardThread(self.bot.client, registration, clash.title)
        for text, components in news.lines:
            await thread.say(text, components)

    @Cog.component("clash-give-up")
    async def give_up_button(self, interaction: ComponentInteraction, day_id: str, team_id: str) -> None:
        """Take the captain who was asked out of their team's five, which counts as sitting the day out."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        user_id, now = int(_asker(interaction)), utc_now()
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            name = give_up_spot(session, registration, day, int(team_id), user_id, settings, now)
            session.commit()
        await interaction.update(f"<@{user_id}> gave up their spot in **{unpinged(name)}**.", components=[])
        await self.registrar.refresh(guild_id, clash, now)

    def _account_menu(self, accounts: Sequence[LinkedAccount], day_id: str, target: str) -> ActionRow:
        """Return the menu that asks which of ``accounts`` the member plays on in ``target``."""
        options = [
            SelectOption(label=str(account.riot_id)[:100], value=str(account.id)) for account in accounts[:MAX_MENU_OPTIONS]
        ]
        custom_id = self.account_pick.custom_id(day_id, target)
        return ActionRow(components=[StringSelect(custom_id=custom_id, options=options, placeholder="Choose your account")])

    @Cog.component("clash-leave")
    async def leave_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Take the member out of the day: their team's entry, which opens their spot, or the pool."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        now = utc_now()
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            listed = leave_day(session, registration, day, _asker(interaction), now)
            session.flush()
            news = ThreadNews()
            for filled in fill_open_spots(session, registration, day, settings):
                team = f"**{unpinged(filled.listed.team.name)}** for {day_name(clash, day, settings)}"
                news.lines.append((f"A spot opened in {team}. <@{filled.user_id}> takes it.", ()))
            told = (
                "You left that day." if listed is None else f"You left that day. Your spot in **{listed.team.name}** is open."
            )
            session.commit()
        await self.registrar.refresh(guild_id, clash, now)
        await interaction.respond(told, ephemeral=True)
        await self._tell(guild_id, clash, news)

    @Cog.component("clash-team")
    async def team_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Enter the captain's team into the day, asking which when they lead several."""
        _, _, day, settings = self._day(interaction, day_id)
        require_answerable(day, settings, utc_now())
        with Session(self.bind) as session:
            teams = captained_teams(session, _asker(interaction))
        if not teams:
            msg = "You don't captain a lasting team. Create one with /team create."
            raise Refused(msg)
        if len(teams) == 1:
            await self._enter(interaction, day_id, teams[0].id or 0)
            return
        options = [SelectOption(label=team.name[:100], value=str(team.id)) for team in teams[:MAX_MENU_OPTIONS]]
        menu = StringSelect(custom_id=self.team_pick.custom_id(day_id), options=options, placeholder="Choose a team")
        await interaction.respond("Which team do you enter?", components=[ActionRow(components=[menu])], ephemeral=True)

    @Cog.component("clash-team-pick")
    async def team_pick(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Enter the picked team into the day."""
        await self._enter(interaction, day_id, int(_picked(interaction, "Pick a team.")))

    async def _enter(self, interaction: ComponentInteraction, day_id: str, team_id: int) -> None:
        """Enter the captain's team: confirm the captain, list the other members for an answer."""
        guild_id, clash, day, settings = self._day(interaction, day_id)
        user_id, now = _asker(interaction), utc_now()
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            team = alive_by_id(session, Team, team_id)
            if team is None:
                msg = "That team is gone."
                raise Refused(msg)
            entered = enter(session, registration, day, team, user_id, settings, now)
            accounts = accounts_in(session, user_id, day.platform)
            if len(accounts) == 1:
                join_team(session, registration, day, team, accounts[0], settings, now)
            session.flush()
            news = ThreadNews()
            listing = listing_of(session, registration, day, int(user_id))
            if entered.asked and listing is not None:
                everyone = mentions([player.user_id for player in listing[0].players])
                text = (
                    f"**{unpinged(team.name)}** plays {day_name(clash, day, settings)}: {everyone}. "
                    "Press Join on the board to confirm, or Leave to decline."
                )
                crowd = str(crowd_of(session, listing[0], day, settings))
                news.lines.append((f"{text} {crowd}".rstrip(), ()))
            session.commit()
            told = [f"Entered **{team.name}**."]
            if entered.asked:
                told.append(f"Still to answer, with Join or Leave: {mentions(entered.asked)}.")
            if not accounts:
                told.append(
                    f"You aren't confirmed yet. Link a Riot account on {day.platform.label} with /clash link, then press Join.",
                )
            menu = self._account_menu(accounts, day_id, str(team_id)) if len(accounts) > 1 else None
        await self.registrar.refresh(guild_id, clash, now)
        if menu is None:
            await interaction.respond(" ".join(told), ephemeral=True)
        else:
            told.append("Which account do you play on?")
            await interaction.respond(" ".join(told), components=[menu], ephemeral=True)
        await self._tell(guild_id, clash, news)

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
        registration = self._registration(session, guild_id, clash)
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
        picked = int(_picked(interaction, "Pick a member to move."))
        with Session(self.bind) as session:
            panel = self._panel(session, guild_id, clash, day, settings, first=picked)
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
            registration = self._registration(session, guild_id, clash)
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
            registration = self._registration(session, guild_id, clash)
            approve(session, registration, day)
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("The placement is approved.", ephemeral=True)

    @Cog.component("clash-take")
    async def take_button(self, interaction: ComponentInteraction, day_id: str) -> None:
        """Offer a captain with an open spot the members waiting in the pool."""
        guild_id, clash, day, _ = self._day(interaction, day_id)
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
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
        picked = int(_picked(interaction, "Pick a player."))
        with Session(self.bind) as session:
            registration = self._registration(session, guild_id, clash)
            take(session, registration, day, int(_asker(interaction)), picked, settings, utc_now())
            session.commit()
        await self.registrar.refresh(guild_id, clash, utc_now())
        await interaction.respond("They're in your team.", ephemeral=True)


__all__ = ["ClashRegistrations", "Confirmation"]
