"""Where a Riot API call goes: platforms, regional routes, and the Riot ID players are known by.

Riot routes each endpoint either to a platform (the server an account plays on, such as ``euw1``) or to a regional
route (a cluster of platforms, such as ``europe``) (https://developer.riotgames.com/docs/lol#routing-values).
"""

from dataclasses import dataclass
from enum import StrEnum
lazy from typing import Self


type Puuid = str
"""Riot's permanent ID of an account: 78 characters, the same on every platform, never changing with the Riot ID."""

PUUID_LENGTH = 78
GAME_NAME_LENGTH = range(3, 17)
"""How long a game name may be (https://support-leagueoflegends.riotgames.com/hc/en-us/articles/360041788533)."""
TAG_LINE_LENGTH = range(3, 6)
"""How long a tag line may be (https://support-leagueoflegends.riotgames.com/hc/en-us/articles/360041788533)."""


def is_puuid(value: str) -> bool:
    """Whether ``value`` has the shape of a PUUID: 78 characters of letters, digits, ``-`` and ``_``."""
    return len(value) == PUUID_LENGTH and value.replace("-", "").replace("_", "").isalnum()


class RegionalRoute(StrEnum):
    """A cluster of platforms; account-v1 and match-v5 are routed to one."""

    AMERICAS = "americas"
    ASIA = "asia"
    EUROPE = "europe"
    SEA = "sea"
    """South-east Asia and Oceania; match-v5 only, account-v1 answers for these accounts on :attr:`ASIA`."""

    @property
    def host(self) -> str:
        """The route's API host."""
        return f"https://{self.value}.api.riotgames.com"


class Platform(StrEnum):
    """A League of Legends server; summoner-v4, league-v4 and clash-v1 are routed to the account's platform."""

    BR1 = "br1"
    EUN1 = "eun1"
    EUW1 = "euw1"
    JP1 = "jp1"
    KR = "kr"
    LA1 = "la1"
    LA2 = "la2"
    ME1 = "me1"
    NA1 = "na1"
    OC1 = "oc1"
    RU = "ru"
    SG2 = "sg2"
    TR1 = "tr1"
    TW2 = "tw2"
    VN2 = "vn2"

    @classmethod
    def parse(cls, value: str) -> Self | None:
        """Return the platform named ``value`` in any case, as account-v1's region endpoint gives it; ``None`` if unknown."""
        lowered = value.lower()
        return cls(lowered) if lowered in cls else None

    @property
    def host(self) -> str:
        """The platform's API host."""
        return f"https://{self.value}.api.riotgames.com"

    @property
    def match_route(self) -> RegionalRoute:
        """The regional route match-v5 answers this platform's games on."""
        return MATCH_ROUTES[self]

    @property
    def label(self) -> str:
        """The server's short name players know, such as ``EUW``."""
        return LABELS[self]


MATCH_ROUTES = {
    Platform.BR1: RegionalRoute.AMERICAS,
    Platform.LA1: RegionalRoute.AMERICAS,
    Platform.LA2: RegionalRoute.AMERICAS,
    Platform.NA1: RegionalRoute.AMERICAS,
    Platform.JP1: RegionalRoute.ASIA,
    Platform.KR: RegionalRoute.ASIA,
    Platform.EUN1: RegionalRoute.EUROPE,
    Platform.EUW1: RegionalRoute.EUROPE,
    Platform.ME1: RegionalRoute.EUROPE,
    Platform.RU: RegionalRoute.EUROPE,
    Platform.TR1: RegionalRoute.EUROPE,
    Platform.OC1: RegionalRoute.SEA,
    Platform.SG2: RegionalRoute.SEA,
    Platform.TW2: RegionalRoute.SEA,
    Platform.VN2: RegionalRoute.SEA,
}
"""match-v5's route per platform (https://developer.riotgames.com/apis#match-v5)."""

LABELS = {
    Platform.BR1: "BR",
    Platform.EUN1: "EUNE",
    Platform.EUW1: "EUW",
    Platform.JP1: "JP",
    Platform.KR: "KR",
    Platform.LA1: "LAN",
    Platform.LA2: "LAS",
    Platform.ME1: "ME",
    Platform.NA1: "NA",
    Platform.OC1: "OCE",
    Platform.RU: "RU",
    Platform.SG2: "SEA",
    Platform.TR1: "TR",
    Platform.TW2: "TW",
    Platform.VN2: "VN",
}


@dataclass(frozen=True)
class RiotId:
    """The name a player goes by, ``game_name#tag_line``; it can change, the PUUID can't."""

    game_name: str
    tag_line: str

    @classmethod
    def parse(cls, text: str) -> Self | None:
        """Return the Riot ID typed as ``Name#TAG``, or ``None`` when ``text`` isn't one."""
        game_name, hash_sign, tag_line = text.partition("#")
        game_name, tag_line = game_name.strip(), tag_line.strip()
        if not hash_sign or "#" in tag_line:
            return None
        if len(game_name) not in GAME_NAME_LENGTH or len(tag_line) not in TAG_LINE_LENGTH:
            return None
        return cls(game_name, tag_line)

    def matches(self, other: RiotId) -> bool:
        """Whether ``other`` names the same player; Riot IDs ignore case."""
        return self.game_name.casefold() == other.game_name.casefold() and self.tag_line.casefold() == other.tag_line.casefold()

    def __str__(self) -> str:
        """Return the Riot ID as players write it."""
        return f"{self.game_name}#{self.tag_line}"
