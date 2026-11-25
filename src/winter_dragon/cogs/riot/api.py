"""The parts of Riot's API answers the bot reads, named as Riot's DTOs are (https://developer.riotgames.com/apis).

Fields are snake_case here and camelCase in Riot's JSON. Unknown fields are ignored, so a field Riot adds breaks nothing.
"""

# pydantic resolves field annotations when the models are defined, so these imports can't be lazy.
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from winter_dragon.cogs.riot.routing import Puuid, RiotId


class RiotModel(BaseModel):
    """A part of a Riot API answer."""

    model_config = ConfigDict(extra="ignore", frozen=True, alias_generator=to_camel, validate_by_name=True)


class Account(RiotModel):
    """account-v1's ``AccountDto``: a Riot account and its current Riot ID."""

    puuid: Puuid
    game_name: str = ""
    tag_line: str = ""

    @property
    def riot_id(self) -> RiotId:
        """The account's current Riot ID."""
        return RiotId(self.game_name, self.tag_line)


class ActiveRegion(RiotModel):
    """account-v1's ``AccountRegionDTO``: the platform an account last played a game on."""

    puuid: Puuid
    game: str
    region: str


class Summoner(RiotModel):
    """summoner-v4's ``SummonerDTO``: an account's League of Legends profile on one platform."""

    puuid: Puuid
    profile_icon_id: int
    summoner_level: int = 0


class LeagueEntry(RiotModel):
    """league-v4's ``LeagueEntryDTO``: an account's official rank in one ranked queue."""

    queue_type: str
    tier: str = ""
    rank: str = ""
    league_points: int = 0
    wins: int = 0
    losses: int = 0


class ClashPhase(RiotModel):
    """clash-v1's ``TournamentPhaseDto``: one Clash day."""

    id: int
    registration_time: datetime
    """When lock-in opens; Riot sends epoch milliseconds."""
    start_time: datetime
    cancelled: bool = False


class ClashTournament(RiotModel):
    """clash-v1's ``TournamentDto``: one Clash, with its days."""

    id: int
    theme_id: int = 0
    name_key: str = ""
    name_key_secondary: str = ""
    schedule: list[ClashPhase] = Field(default_factory=list[ClashPhase])


class ClashPlayer(RiotModel):
    """clash-v1's ``PlayerDto``: an account's place on a Clash team."""

    puuid: Puuid
    team_id: str | None = None
    position: str = ""
    role: str = ""


class ClashTeam(RiotModel):
    """clash-v1's ``TeamDto``: a Clash team, as the client shows it."""

    id: str
    tournament_id: int
    name: str = ""
    abbreviation: str = ""
    tier: int = 0
    players: list[ClashPlayer] = Field(default_factory=list[ClashPlayer])


class MatchMetadata(RiotModel):
    """match-v5's ``MetadataDto``."""

    match_id: str
    participants: list[Puuid] = Field(default_factory=list[Puuid])


class Participant(RiotModel):
    """match-v5's ``ParticipantDto``: one player's game; only the fields the bot reads so far."""

    puuid: Puuid
    team_id: int = 0
    win: bool = False
    champion_name: str = ""
    team_position: str = ""
    kills: int = 0
    deaths: int = 0
    assists: int = 0


class MatchInfo(RiotModel):
    """match-v5's ``InfoDto``."""

    game_creation: datetime
    game_duration: int = 0
    queue_id: int = 0
    participants: list[Participant] = Field(default_factory=list[Participant])


class Match(RiotModel):
    """match-v5's ``MatchDto``: one game."""

    metadata: MatchMetadata
    info: MatchInfo
