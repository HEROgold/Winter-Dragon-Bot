"""Settings for the Riot API client, in its ``cogs.ini`` section."""

lazy from winter_dragon.config import CogConfig


class RiotSettings:
    """The bot's Riot API key, and how it talks to Riot."""

    api_key = CogConfig("")
    """The production API key of app 908502 (https://developer.riotgames.com/app/908502/info); empty sends nothing."""
    account_route = CogConfig("europe")
    """The regional route account-v1 is asked on (``americas``, ``asia`` or ``europe``); any of them knows every account."""
    request_timeout = CogConfig(10.0)
    """Seconds a request to Riot may take before it counts as failed."""


def riot_ready() -> bool:
    """Whether the bot has a Riot API key; without one the features that ask Riot are hidden."""
    return bool(RiotSettings.api_key)


class NeedsRiot:
    """Mixed into a cog that asks Riot, so the cog is only loaded once the bot has a Riot API key."""

    @classmethod
    def available(cls) -> bool:
        """Whether the bot has a Riot API key."""
        return riot_ready()
