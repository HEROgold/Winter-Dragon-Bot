"""A :class:`~winter_dragon.cogs.riot.client.RiotApi` that answers from memory, so no test calls Riot.

Load it with what Riot would know, then hand it to the code under test::

    riot = FakeRiotClient()
    riot.add_account(puuid, RiotId("Name", "EUW"), Platform.EUW1, icon=3)
    riot.set_icon(puuid, 12)  # the player changed their icon in the client
"""

from dataclasses import dataclass, field
lazy from typing import TYPE_CHECKING, Self

lazy from winter_dragon.cogs.riot.api import Account, Summoner
lazy from winter_dragon.cogs.riot.client import RiotUnavailable


if TYPE_CHECKING:
    from datetime import datetime

    from winter_dragon.cogs.riot.api import ClashPlayer, ClashTeam, ClashTournament, LeagueEntry, Match
    from winter_dragon.cogs.riot.routing import Platform, Puuid, RiotId


@dataclass
class FakeAccount:
    """One account the fake knows: the account as account-v1 answers it, the platform it plays on, and its icon."""

    account: Account
    platform: Platform
    icon: int = 0


@dataclass
class FakeRiotClient:
    """Answers Riot API calls from what it was loaded with; with ``down`` set, every call is :class:`RiotUnavailable`."""

    down: bool = False
    accounts: dict[Puuid, FakeAccount] = field(default_factory=dict)
    league: dict[Puuid, list[LeagueEntry]] = field(default_factory=dict)
    tournaments: dict[Platform, list[ClashTournament]] = field(default_factory=dict)
    clash_players_by_puuid: dict[Puuid, list[ClashPlayer]] = field(default_factory=dict)
    teams: dict[str, ClashTeam] = field(default_factory=dict)
    matches: dict[str, Match] = field(default_factory=dict)

    def add_account(self, puuid: Puuid, riot_id: RiotId, platform: Platform, *, icon: int = 0) -> None:
        """Know the account ``puuid``, going by ``riot_id`` and playing on ``platform`` with profile icon ``icon``."""
        account = Account(puuid=puuid, game_name=riot_id.game_name, tag_line=riot_id.tag_line)
        self.accounts[puuid] = FakeAccount(account, platform, icon)

    def set_icon(self, puuid: Puuid, icon: int) -> None:
        """Change the profile icon of the account ``puuid``, as its player does in the client."""
        self.accounts[puuid].icon = icon

    def rename(self, puuid: Puuid, riot_id: RiotId) -> None:
        """Change the Riot ID of the account ``puuid``."""
        known = self.accounts[puuid]
        known.account = known.account.model_copy(update={"game_name": riot_id.game_name, "tag_line": riot_id.tag_line})

    async def __aenter__(self) -> Self:
        """Enter the context, as :class:`~winter_dragon.cogs.riot.client.RiotClient` does; the fake holds nothing."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Leave the context; the fake has nothing to close."""

    def _unavailable(self) -> RiotUnavailable | None:
        return RiotUnavailable("Riot is down in this test.") if self.down else None

    def _account(self, puuid: Puuid) -> Account | None:
        known = self.accounts.get(puuid)
        return None if known is None else known.account

    async def account_by_riot_id(self, riot_id: RiotId) -> Account | RiotUnavailable | None:
        """Return the known account going by ``riot_id``, in any case."""
        found = next((puuid for puuid, known in self.accounts.items() if known.account.riot_id.matches(riot_id)), None)
        return self._unavailable() or (None if found is None else self._account(found))

    async def account_by_puuid(self, puuid: Puuid) -> Account | RiotUnavailable | None:
        """Return the known account ``puuid``."""
        return self._unavailable() or self._account(puuid)

    async def active_platform(self, puuid: Puuid) -> Platform | RiotUnavailable | None:
        """Return the platform the known account ``puuid`` plays on."""
        known = self.accounts.get(puuid)
        return self._unavailable() or (None if known is None else known.platform)

    async def summoner(self, platform: Platform, puuid: Puuid) -> Summoner | RiotUnavailable | None:
        """Return the known account's profile, when it plays on ``platform``."""
        unavailable = self._unavailable()
        if unavailable is not None:
            return unavailable
        known = self.accounts.get(puuid)
        if known is None or known.platform is not platform:
            return None
        return Summoner(puuid=puuid, profile_icon_id=known.icon)

    async def league_entries(self, platform: Platform, puuid: Puuid) -> list[LeagueEntry] | RiotUnavailable:  # noqa: ARG002 - the fake files entries by PUUID alone
        """Return the entries loaded for ``puuid``."""
        return self._unavailable() or list(self.league.get(puuid, []))

    async def clash_tournaments(self, platform: Platform) -> list[ClashTournament] | RiotUnavailable:
        """Return the Clashes loaded for ``platform``."""
        return self._unavailable() or list(self.tournaments.get(platform, []))

    async def clash_players(self, platform: Platform, puuid: Puuid) -> list[ClashPlayer] | RiotUnavailable:  # noqa: ARG002 - the fake files players by PUUID alone
        """Return the Clash team places loaded for ``puuid``."""
        return self._unavailable() or list(self.clash_players_by_puuid.get(puuid, []))

    async def clash_team(self, platform: Platform, team_id: str) -> ClashTeam | RiotUnavailable | None:  # noqa: ARG002 - the fake files teams by ID alone
        """Return the Clash team loaded as ``team_id``."""
        return self._unavailable() or self.teams.get(team_id)

    async def match_ids(  # noqa: PLR0913 - mirrors RiotApi.match_ids
        self,
        platform: Platform,  # noqa: ARG002 - the fake files games by ID alone
        puuid: Puuid,
        *,
        queue: int | None = None,
        start: int = 0,
        count: int = 20,
        start_time: datetime | None = None,
    ) -> list[str] | RiotUnavailable:
        """Return the IDs of the loaded games ``puuid`` played, newest first, filtered as match-v5 filters them."""
        unavailable = self._unavailable()
        if unavailable is not None:
            return unavailable
        games = sorted(
            (
                match
                for match in self.matches.values()
                if puuid in match.metadata.participants
                and (queue is None or match.info.queue_id == queue)
                and (start_time is None or match.info.game_creation >= start_time)
            ),
            key=lambda match: match.info.game_creation,
            reverse=True,
        )
        return [match.metadata.match_id for match in games[start : start + count]]

    async def match(self, platform: Platform, match_id: str) -> Match | RiotUnavailable | None:  # noqa: ARG002 - the fake files games by ID alone
        """Return the game loaded as ``match_id``."""
        return self._unavailable() or self.matches.get(match_id)
