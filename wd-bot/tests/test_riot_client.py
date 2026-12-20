"""Unit tests: the Riot API client's routing, parsing and failures, and the fake client tests use instead (no network)."""

from typing import TYPE_CHECKING

import httpxyz
import pytest

from winter_dragon.cogs.riot.client import RateLimit, RiotApi, RiotClient, RiotUnavailable
from winter_dragon.cogs.riot.routing import Platform, RegionalRoute, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from collections.abc import Callable


PUUID = "p" * 78
KEY = "RGAPI-test"


def _client(respond: Callable[[httpxyz.Request], httpxyz.Response], *, key: str = KEY) -> RiotClient:
    return RiotClient(httpxyz.AsyncClient(transport=httpxyz.MockTransport(respond)), api_key=key)


def _answer(status: int = 200, json: object = None) -> tuple[list[httpxyz.Request], RiotClient]:
    seen: list[httpxyz.Request] = []

    def respond(request: httpxyz.Request) -> httpxyz.Response:
        seen.append(request)
        return httpxyz.Response(status, json=json)

    return seen, _client(respond)


async def test_account_by_riot_id_asks_the_account_route_with_the_key() -> None:
    seen, client = _answer(json={"puuid": PUUID, "gameName": "Winter Dragon", "tagLine": "EUW"})
    async with client:
        account = await client.account_by_riot_id(RiotId("Winter Dragon", "EUW"))
    assert not isinstance(account, RiotUnavailable)
    assert account is not None
    assert (account.puuid, account.riot_id) == (PUUID, RiotId("Winter Dragon", "EUW"))
    assert seen[0].url.host == "europe.api.riotgames.com"
    assert seen[0].url.raw_path == b"/riot/account/v1/accounts/by-riot-id/Winter%20Dragon/EUW"
    assert seen[0].headers["X-Riot-Token"] == KEY


async def test_unknown_account_is_none() -> None:
    _, client = _answer(404, {"status": {"status_code": 404}})
    async with client:
        assert await client.account_by_riot_id(RiotId("nobody", "0000")) is None


@pytest.mark.parametrize(
    "answer",
    [
        httpxyz.Response(503),
        httpxyz.Response(429),
        httpxyz.Response(200, json={"unexpected": True}),
        httpxyz.ConnectError("down"),
    ],
)
async def test_a_failed_request_is_a_value(answer: httpxyz.Response | Exception) -> None:
    def respond(_: httpxyz.Request) -> httpxyz.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    async with _client(respond) as client:
        assert isinstance(await client.account_by_puuid(PUUID), RiotUnavailable)


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refused_key_says_the_owner_must_renew_it_and_logs_an_error(
    status: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, client = _answer(status, {"status": {"message": "Unknown apikey", "status_code": status}})

    async with client:
        refused = await client.account_by_puuid(PUUID)

    assert isinstance(refused, RiotUnavailable)
    assert "Riot refused Winter Dragon's API key" in str(refused)
    assert "Try again" not in str(refused)
    assert any(record.levelname == "ERROR" and "key" in record.getMessage() for record in caplog.records)


async def test_a_busy_riot_still_asks_to_try_again() -> None:
    _, client = _answer(503)

    async with client:
        busy = await client.account_by_puuid(PUUID)

    assert isinstance(busy, RiotUnavailable)
    assert "Try again in a minute" in str(busy)


async def test_without_a_key_nothing_is_sent() -> None:
    seen: list[httpxyz.Request] = []

    def respond(request: httpxyz.Request) -> httpxyz.Response:
        seen.append(request)
        return httpxyz.Response(200, json={})

    async with _client(respond, key="") as client:
        assert isinstance(await client.summoner(Platform.EUW1, PUUID), RiotUnavailable)
    assert seen == []


async def test_active_platform_reads_the_region() -> None:
    seen, client = _answer(json={"puuid": PUUID, "game": "lol", "region": "EUW1"})
    async with client:
        assert await client.active_platform(PUUID) is Platform.EUW1
    assert seen[0].url.path == f"/riot/account/v1/region/by-game/lol/by-puuid/{PUUID}"


async def test_summoner_asks_the_platform_host() -> None:
    seen, client = _answer(json={"puuid": PUUID, "profileIconId": 7, "summonerLevel": 300, "revisionDate": 1})
    async with client:
        summoner = await client.summoner(Platform.NA1, PUUID)
    assert not isinstance(summoner, RiotUnavailable)
    assert summoner is not None
    assert summoner.profile_icon_id == 7
    assert seen[0].url.host == "na1.api.riotgames.com"


async def test_match_ids_go_to_the_match_route() -> None:
    seen, client = _answer(json=["OC1_1", "OC1_2"])
    async with client:
        ids = await client.match_ids(Platform.OC1, PUUID, queue=700, count=2)
    assert ids == ["OC1_1", "OC1_2"]
    assert seen[0].url.host == "sea.api.riotgames.com"
    assert seen[0].url.params["queue"] == "700"
    assert seen[0].url.params["count"] == "2"


async def test_match_parses_participants() -> None:
    match = {
        "metadata": {"matchId": "EUW1_9", "participants": [PUUID]},
        "info": {
            "gameCreation": 1,
            "gameDuration": 1800,
            "queueId": 700,
            "participants": [{"puuid": PUUID, "teamId": 100, "win": True, "championName": "Ahri", "teamPosition": "MIDDLE"}],
        },
    }
    _, client = _answer(json=match)
    async with client:
        found = await client.match(Platform.EUW1, "EUW1_9")
    assert not isinstance(found, RiotUnavailable)
    assert found is not None
    assert found.info.queue_id == 700
    assert found.info.participants[0].win


async def test_league_entries_and_clash() -> None:
    entry = {"queueType": "RANKED_SOLO_5x5", "tier": "GOLD", "rank": "II", "leaguePoints": 40, "wins": 10, "losses": 8}
    tournament = {
        "id": 5,
        "themeId": 1,
        "nameKey": "worlds",
        "nameKeySecondary": "day_2",
        "schedule": [{"id": 9, "registrationTime": 1700000000000, "startTime": 1700003600000, "cancelled": False}],
    }
    answers = {
        "/lol/league/v4/entries/by-puuid/": [entry],
        "/lol/clash/v1/tournaments": [tournament],
        "/lol/clash/v1/players/by-puuid/": [{"puuid": PUUID, "teamId": "t1", "position": "FILL", "role": "CAPTAIN"}],
        "/lol/clash/v1/teams/": {"id": "t1", "tournamentId": 5, "name": "Dragons", "abbreviation": "WD", "tier": 2},
    }

    def respond(request: httpxyz.Request) -> httpxyz.Response:
        body = next(answer for prefix, answer in answers.items() if request.url.path.startswith(prefix))
        return httpxyz.Response(200, json=body)

    async with _client(respond) as client:
        entries = await client.league_entries(Platform.EUW1, PUUID)
        tournaments = await client.clash_tournaments(Platform.EUW1)
        players = await client.clash_players(Platform.EUW1, PUUID)
        team = await client.clash_team(Platform.EUW1, "t1")
    assert not isinstance(entries, RiotUnavailable)
    assert [entry.tier for entry in entries] == ["GOLD"]
    assert not isinstance(tournaments, RiotUnavailable)
    assert tournaments[0].schedule[0].registration_time.year == 2023
    assert not isinstance(players, RiotUnavailable)
    assert players[0].team_id == "t1"
    assert not isinstance(team, RiotUnavailable)
    assert team is not None
    assert team.name == "Dragons"


@pytest.mark.parametrize(
    ("platform", "route"),
    [
        (Platform.EUW1, RegionalRoute.EUROPE),
        (Platform.KR, RegionalRoute.ASIA),
        (Platform.BR1, RegionalRoute.AMERICAS),
        (Platform.VN2, RegionalRoute.SEA),
    ],
)
def test_platform_match_route(platform: Platform, route: RegionalRoute) -> None:
    assert platform.match_route is route


def test_every_platform_has_a_route_and_label() -> None:
    for platform in Platform:
        assert isinstance(platform.match_route, RegionalRoute)
        assert platform.label


@pytest.mark.parametrize(
    ("text", "riot_id"),
    [("Name#EUW", RiotId("Name", "EUW")), (" Two Words # 1234 ", RiotId("Two Words", "1234"))],
)
def test_riot_id_parses(text: str, riot_id: RiotId) -> None:
    assert RiotId.parse(text) == riot_id


@pytest.mark.parametrize("text", ["Name", "#EUW", "Name#", "a#b#c", f"{'x' * 17}#EUW", "Name#toolong"])
def test_riot_id_rejects_malformed(text: str) -> None:
    assert RiotId.parse(text) is None


async def test_fake_client_answers_what_it_was_given() -> None:
    fake = FakeRiotClient()
    fake.add_account(PUUID, RiotId("Fake", "EUW"), Platform.EUW1, icon=3)
    client: RiotApi = fake
    account = await client.account_by_riot_id(RiotId("fake", "euw"))
    assert account is not None
    assert not isinstance(account, RiotUnavailable)
    assert account.puuid == PUUID
    assert await client.active_platform(PUUID) is Platform.EUW1
    summoner = await client.summoner(Platform.EUW1, PUUID)
    assert summoner is not None
    assert not isinstance(summoner, RiotUnavailable)
    assert summoner.profile_icon_id == 3
    fake.set_icon(PUUID, 12)
    summoner = await client.summoner(Platform.EUW1, PUUID)
    assert summoner is not None
    assert not isinstance(summoner, RiotUnavailable)
    assert summoner.profile_icon_id == 12
    assert await client.account_by_puuid("unknown") is None


async def test_fake_client_can_be_down() -> None:
    fake = FakeRiotClient(down=True)
    assert isinstance(await fake.account_by_puuid(PUUID), RiotUnavailable)


class _Time:
    """A clock the tests move by sleeping."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


async def test_requests_over_the_keys_limit_wait_for_the_window_to_pass() -> None:
    time = _Time()
    limit = RateLimit(((2, 1.0), (3, 10.0)), clock=time.clock, sleep=time.sleep)

    for _ in range(4):
        await limit.wait("europe")

    assert time.slept == [1.0, 9.0]
    assert time.now == 10.0


async def test_each_route_has_its_own_limit() -> None:
    time = _Time()
    limit = RateLimit(((1, 5.0),), clock=time.clock, sleep=time.sleep)

    await limit.wait("europe")
    await limit.wait("euw1")

    assert time.slept == []


def _limited(answers: list[httpxyz.Response], time: _Time) -> tuple[list[httpxyz.Request], RiotClient]:
    seen: list[httpxyz.Request] = []

    def respond(request: httpxyz.Request) -> httpxyz.Response:
        seen.append(request)
        return answers.pop(0)

    http = httpxyz.AsyncClient(transport=httpxyz.MockTransport(respond))
    return seen, RiotClient(http, api_key=KEY, limit=RateLimit(((100, 120.0),), clock=time.clock, sleep=time.sleep))


async def test_a_429_is_waited_out_once_and_asked_again() -> None:
    time = _Time()
    account = {"puuid": PUUID, "gameName": "A", "tagLine": "B"}
    seen, client = _limited([httpxyz.Response(429, headers={"Retry-After": "3"}), httpxyz.Response(200, json=account)], time)

    async with client:
        found = await client.account_by_puuid(PUUID)

    assert not isinstance(found, RiotUnavailable)
    assert found is not None
    assert len(seen) == 2
    assert time.slept == [3.0]


async def test_a_429_that_asks_for_a_long_wait_is_not_waited_out() -> None:
    time = _Time()
    seen, client = _limited([httpxyz.Response(429, headers={"Retry-After": "600"})], time)

    async with client:
        assert isinstance(await client.account_by_puuid(PUUID), RiotUnavailable)

    assert len(seen) == 1
    assert time.slept == []


async def test_a_second_429_is_unavailable() -> None:
    time = _Time()
    seen, client = _limited([httpxyz.Response(429, headers={"Retry-After": "1"})] * 2, time)

    async with client:
        assert isinstance(await client.account_by_puuid(PUUID), RiotUnavailable)

    assert len(seen) == 2
