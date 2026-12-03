"""Background upkeep of the Riot linking tables, which the bot runs whatever feature uses them."""

lazy from sqlmodel import Session
lazy from wd_bot.cogs import Cog
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.riot.linking import LinkingSettings, purge_expired_challenges


class RiotAccounts(Cog):
    """Deletes expired icon challenges for good, every :attr:`LinkingSettings.challenge_minutes` minutes."""

    @Cog.periodic(seconds=lambda: LinkingSettings.challenge_minutes * 60)
    async def purge_challenges(self) -> None:
        """Delete the icon challenges that expired."""
        with Session(self.engine) as session:
            purge_expired_challenges(session, utc_now())
            session.commit()
