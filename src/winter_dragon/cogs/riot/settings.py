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
    requests_per_second = CogConfig(20)
    """How many requests the key allows per second on one route; Riot's personal keys allow 20."""
    requests_per_two_minutes = CogConfig(100)
    """How many requests the key allows per two minutes on one route; Riot's personal keys allow 100."""
    max_retry_wait = CogConfig(30)
    """Seconds the client waits when Riot asks it to retry after a 429; a longer wait fails the call instead."""


def riot_ready() -> bool:
    """Whether the bot has a Riot API key; without one the features that ask Riot are hidden."""
    return bool(RiotSettings.api_key)


class NeedsRiot:
    """Mixed into a cog that asks Riot, so the cog is only loaded once the bot has a Riot API key."""

    @classmethod
    def available(cls) -> bool:
        """Whether the bot has a Riot API key."""
        return riot_ready()
