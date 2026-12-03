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
