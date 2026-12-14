"""Ask Riot's API about accounts, ranks, Clash and games.

:class:`RiotApi` is what features depend on; :class:`RiotClient` asks Riot, and
:class:`~winter_dragon.cogs.riot.testing.FakeRiotClient` answers from memory in tests. Every call returns
:class:`RiotUnavailable` when Riot can't be asked or answers something unexpected, and ``None`` (or an empty list)
when Riot doesn't know what was asked for. Calls go to the platform or regional route their endpoint needs.
"""

lazy from typing import TYPE_CHECKING, Protocol, Self
lazy from urllib.parse import quote

from pydantic import TypeAdapter
lazy from herogold.errors import with_known_exception
lazy from herogold.log import LoggerMixin
lazy from httpxyz import AsyncClient, RequestError
lazy from pydantic import ValidationError
lazy from wd_errors import BaseError

# The adapters below are built when the module loads, so these imports can't be lazy.
from winter_dragon.cogs.riot.api import (
    Account,
    ActiveRegion,
    ClashPlayer,
    ClashTeam,
    ClashTournament,
    LeagueEntry,
    Match,
    Summoner,
)
lazy from winter_dragon.cogs.riot.routing import Platform, RegionalRoute
lazy from winter_dragon.cogs.riot.settings import RiotSettings


if TYPE_CHECKING:
    from datetime import datetime

    from winter_dragon.cogs.riot.routing import Puuid, RiotId


NOT_FOUND = 404
"""The status Riot answers for an account, team or game it doesn't know."""
KEY_REFUSED = frozenset({401, 403})
"""The statuses Riot answers when it doesn't accept the API key: unknown, expired or replaced."""
LOL = "lol"
"""The game account-v1's region endpoint is asked about."""
KEY_HEADER = "X-Riot-Token"
"""The header Riot reads the API key from."""

ACCOUNT = TypeAdapter(Account)
ACTIVE_REGION = TypeAdapter(ActiveRegion)
SUMMONER = TypeAdapter(Summoner)
LEAGUE_ENTRIES = TypeAdapter(list[LeagueEntry])
CLASH_TOURNAMENTS = TypeAdapter(list[ClashTournament])
CLASH_PLAYERS = TypeAdapter(list[ClashPlayer])
CLASH_TEAM = TypeAdapter(ClashTeam)
MATCH_IDS = TypeAdapter(list[str])
MATCH = TypeAdapter(Match)


class RiotUnavailable(BaseError):  # noqa: N818 - reads as the outcome callers branch on
    """Riot couldn't be asked, refused, or answered something unexpected; the message says which, for the user."""


class RiotApi(Protocol):
    """The Riot API calls features make; :class:`RiotClient` sends them, the fake client answers them in tests.

    Use it as an async context manager, so whatever it holds open is closed after.
    """

    async def __aenter__(self) -> Self:
        """Open what the calls need, returning the client."""
        ...

    async def __aexit__(self, *_exc: object) -> None:
        """Close what :meth:`__aenter__` opened."""
        ...

    async def account_by_riot_id(self, riot_id: RiotId) -> Account | RiotUnavailable | None:
        """account-v1: the account going by ``riot_id`` now; ``None`` when no account does."""
        ...

    async def account_by_puuid(self, puuid: Puuid) -> Account | RiotUnavailable | None:
        """account-v1: the account ``puuid`` with its current Riot ID; ``None`` when Riot doesn't know it."""
        ...

    async def active_platform(self, puuid: Puuid) -> Platform | RiotUnavailable | None:
        """account-v1: the platform ``puuid`` last played League on; ``None`` when it never did, or Riot names another."""
        ...

    async def summoner(self, platform: Platform, puuid: Puuid) -> Summoner | RiotUnavailable | None:
        """summoner-v4: the League profile of ``puuid`` on ``platform``, with its profile icon."""
        ...

    async def league_entries(self, platform: Platform, puuid: Puuid) -> list[LeagueEntry] | RiotUnavailable:
        """league-v4: the official rank of ``puuid`` in each ranked queue it played on ``platform``."""
        ...

    async def clash_tournaments(self, platform: Platform) -> list[ClashTournament] | RiotUnavailable:
        """clash-v1: the active and upcoming Clashes on ``platform``."""
        ...

    async def clash_players(self, platform: Platform, puuid: Puuid) -> list[ClashPlayer] | RiotUnavailable:
        """clash-v1: the Clash teams ``puuid`` is on, on ``platform``."""
        ...

    async def clash_team(self, platform: Platform, team_id: str) -> ClashTeam | RiotUnavailable | None:
        """clash-v1: the Clash team ``team_id`` on ``platform``."""
        ...

    async def match_ids(  # noqa: PLR0913 - one parameter per match-v5 filter
        self,
        platform: Platform,
        puuid: Puuid,
        *,
        queue: int | None = None,
        start: int = 0,
        count: int = 20,
        start_time: datetime | None = None,
    ) -> list[str] | RiotUnavailable:
        """match-v5: the IDs of the latest games of ``puuid``, newest first; filtered by ``queue`` and ``start_time``."""
        ...

    async def match(self, platform: Platform, match_id: str) -> Match | RiotUnavailable | None:
        """match-v5: the game ``match_id``, played on ``platform``."""
        ...


class RiotClient(LoggerMixin):
    """Asks Riot's API; use as ``async with RiotClient() as riot``."""

    def __init__(
        self,
        http: AsyncClient | None = None,
        *,
        api_key: str | None = None,
        account_route: RegionalRoute | None = None,
    ) -> None:
        """Ask through ``http``, or through a client of its own (closed on exit) when not given.

        ``api_key`` and ``account_route`` default to :attr:`RiotSettings.api_key` and :attr:`RiotSettings.account_route`.
        """
        self._owns_http = http is None
        self.http = http or AsyncClient(timeout=RiotSettings.request_timeout)
        self.api_key = RiotSettings.api_key if api_key is None else api_key
        self.account_route = account_route or RegionalRoute(RiotSettings.account_route)

    async def __aenter__(self) -> Self:
        """Enter the context, returning the client."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Close the HTTP client, if it's this object's own."""
        if self._owns_http:
            await self.http.aclose()

    async def _get[T](self, url: str, answer: TypeAdapter[T], params: dict[str, str] | None = None) -> T | None:
        """Return Riot's answer at ``url`` as ``answer``; ``None`` on 404.

        Raises:
            RiotUnavailable: no key is set, the request failed, or Riot answered an error or something unexpected.

        """
        if not self.api_key:
            msg = "The bot has no Riot API key set up."
            raise RiotUnavailable(msg)
        try:
            response = await self.http.get(url, params=params, headers={KEY_HEADER: self.api_key})
        except RequestError as error:
            self.logger.warning(t"Riot request failed: {error!r}")
            msg = "Riot can't be reached right now."
            raise RiotUnavailable(msg) from error
        if response.status_code == NOT_FOUND:
            return None
        if response.status_code in KEY_REFUSED:
            # Retrying can't help: the key expired or was replaced, and only the bot's owner can renew it.
            self.logger.error(t"Riot refused the API key with {response.status_code} for {response.url.path}: {response.text}")
            msg = "Riot refused Winter Dragon's API key, so this can't work until the bot's owner renews the key."
            raise RiotUnavailable(msg)
        if response.is_error:
            self.logger.warning(t"Riot answered {response.status_code} for {response.url.path}")
            msg = "Riot isn't answering right now. Try again in a minute."
            raise RiotUnavailable(msg)
        try:
            return answer.validate_json(response.content)
        except ValidationError as error:
            self.logger.warning(t"Unexpected answer from Riot for {response.url.path}: {error!r}")
            msg = "Riot answered something unexpected."
            raise RiotUnavailable(msg) from error

    async def _get_list[T](self, url: str, answer: TypeAdapter[list[T]], params: dict[str, str] | None = None) -> list[T]:
        """Return Riot's list at ``url``; empty on 404. Raises as :meth:`_get` does."""
        return await self._get(url, answer, params) or []

    @with_known_exception(RiotUnavailable)
    async def account_by_riot_id(self, riot_id: RiotId) -> Account | None:
        """account-v1: the account going by ``riot_id`` now; ``None`` when no account does."""
        path = f"/riot/account/v1/accounts/by-riot-id/{quote(riot_id.game_name, safe='')}/{quote(riot_id.tag_line, safe='')}"
        return await self._get(f"{self.account_route.host}{path}", ACCOUNT)

    @with_known_exception(RiotUnavailable)
    async def account_by_puuid(self, puuid: Puuid) -> Account | None:
        """account-v1: the account ``puuid`` with its current Riot ID; ``None`` when Riot doesn't know it."""
        return await self._get(f"{self.account_route.host}/riot/account/v1/accounts/by-puuid/{puuid}", ACCOUNT)

    @with_known_exception(RiotUnavailable)
    async def active_platform(self, puuid: Puuid) -> Platform | None:
        """account-v1: the platform ``puuid`` last played League on; ``None`` when it never did, or Riot names another."""
        url = f"{self.account_route.host}/riot/account/v1/region/by-game/{LOL}/by-puuid/{puuid}"
        region = await self._get(url, ACTIVE_REGION)
        return None if region is None else Platform.parse(region.region)

    @with_known_exception(RiotUnavailable)
    async def summoner(self, platform: Platform, puuid: Puuid) -> Summoner | None:
        """summoner-v4: the League profile of ``puuid`` on ``platform``, with its profile icon."""
        return await self._get(f"{platform.host}/lol/summoner/v4/summoners/by-puuid/{puuid}", SUMMONER)

    @with_known_exception(RiotUnavailable)
    async def league_entries(self, platform: Platform, puuid: Puuid) -> list[LeagueEntry]:
        """league-v4: the official rank of ``puuid`` in each ranked queue it played on ``platform``."""
        url = f"{platform.host}/lol/league/v4/entries/by-puuid/{puuid}"
        return await self._get_list(url, LEAGUE_ENTRIES)

    @with_known_exception(RiotUnavailable)
    async def clash_tournaments(self, platform: Platform) -> list[ClashTournament]:
        """clash-v1: the active and upcoming Clashes on ``platform``."""
        return await self._get_list(f"{platform.host}/lol/clash/v1/tournaments", CLASH_TOURNAMENTS)

    @with_known_exception(RiotUnavailable)
    async def clash_players(self, platform: Platform, puuid: Puuid) -> list[ClashPlayer]:
        """clash-v1: the Clash teams ``puuid`` is on, on ``platform``."""
        url = f"{platform.host}/lol/clash/v1/players/by-puuid/{puuid}"
        return await self._get_list(url, CLASH_PLAYERS)

    @with_known_exception(RiotUnavailable)
    async def clash_team(self, platform: Platform, team_id: str) -> ClashTeam | None:
        """clash-v1: the Clash team ``team_id`` on ``platform``."""
        return await self._get(f"{platform.host}/lol/clash/v1/teams/{quote(team_id, safe='')}", CLASH_TEAM)

    @with_known_exception(RiotUnavailable)
    async def match_ids(  # noqa: PLR0913 - one parameter per match-v5 filter
        self,
        platform: Platform,
        puuid: Puuid,
        *,
        queue: int | None = None,
        start: int = 0,
        count: int = 20,
        start_time: datetime | None = None,
    ) -> list[str]:
        """match-v5: the IDs of the latest games of ``puuid``, newest first; filtered by ``queue`` and ``start_time``."""
        params = {"start": str(start), "count": str(count)}
        if queue is not None:
            params["queue"] = str(queue)
        if start_time is not None:
            params["startTime"] = str(int(start_time.timestamp()))
        url = f"{platform.match_route.host}/lol/match/v5/matches/by-puuid/{puuid}/ids"
        return await self._get_list(url, MATCH_IDS, params)

    @with_known_exception(RiotUnavailable)
    async def match(self, platform: Platform, match_id: str) -> Match | None:
        """match-v5: the game ``match_id``, played on ``platform``."""
        url = f"{platform.match_route.host}/lol/match/v5/matches/{quote(match_id, safe='')}"
        return await self._get(url, MATCH)
