"""The /clash command group; for now, /clash link opens the dashboard page where members link Riot accounts."""

lazy from typing import TYPE_CHECKING

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog, GroupCog
lazy from wd_discord.components import ActionRow, Button, ButtonStyle
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.linking import LinkingSettings, purge_expired_challenges
lazy from winter_dragon.config import Settings


if TYPE_CHECKING:
    lazy from wd_discord import CommandInteraction


LINKING_PAGE = "/profile/riot"
"""The dashboard's Riot accounts page."""
LINK_MESSAGE = (
    "Link your Riot account on the dashboard, through the Riot connection on your Discord profile or with a profile "
    "icon. Linking opts you in to Winter Dragon collecting the account's Clash and ranked data; to opt out, unlink it "
    "there or delete its data on Your data."
)


class Clash(GroupCog, name="clash", description="League of Legends Clash"):
    """Cog for League of Legends Clash."""

    @Cog.command(name="link", description="Link your Riot account on the dashboard")
    async def link(self, interaction: CommandInteraction) -> None:
        """Reply with a button that opens the dashboard's Riot accounts page."""
        dashboard = str(Settings.dashboard_url).rstrip("/")
        if not dashboard.startswith(("https://", "http://")):
            msg = "The dashboard isn't set up, so Riot accounts can't be linked yet."
            raise Refused(msg)
        button = Button(style=ButtonStyle.LINK, label="Link a Riot account", url=f"{dashboard}{LINKING_PAGE}")
        await interaction.respond(LINK_MESSAGE, components=[ActionRow(components=[button])], ephemeral=True)

    @Cog.periodic(seconds=lambda: LinkingSettings.challenge_minutes * 60)
    async def purge_challenges(self) -> None:
        """Delete expired icon challenges for good, every :attr:`LinkingSettings.challenge_minutes` minutes."""
        with Session(self.engine) as session:
            purge_expired_challenges(session, utc_now())
            session.commit()
