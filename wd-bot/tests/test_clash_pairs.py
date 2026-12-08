"""Unit tests: pair results from games linked members played together, their opt-out and their deletion (no network)."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_db.extension.lifecycle import DELETED_MEMBER, alive
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient

from winter_dragon.cogs.clash.brackets import Budget
from winter_dragon.cogs.clash.pairs import (
    CollectionOptOut,
    PairQueue,
    PairResult,
    PairSettings,
    collect_pairs,
    opt_in,
    opt_out,
    store_pairs,
)
from winter_dragon.cogs.clash.pairs_cog import ClashPlayerData
from winter_dragon.cogs.clash.testing import CAPTAIN, DAY_ONE, SECOND, THIRD, link, puuid_of
from winter_dragon.cogs.privacy.domain import hide_member_data
from winter_dragon.cogs.riot.api import Match, MatchInfo, MatchMetadata, Participant
from winter_dragon.cogs.riot.linking import LinkedAccount
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from sqlalchemy import Engine

    from winter_dragon.cogs.riot.routing import Platform

SOLO = 420
FLEX = 440
CLASH = 700
STRANGER = "stranger".ljust(78, "x")


class AskedRiot(FakeRiotClient):
    """A fake Riot that remembers which queues it was asked for, in order."""

    asked: list[int | None]

    async def match_ids(self, platform: Platform, puuid: str, **filters: object) -> list[str]:  # type: ignore[override]
        """Remember the queue, then answer."""
        if not hasattr(self, "asked"):
            self.asked = []
        self.asked.append(filters.get("queue"))  # type: ignore[arg-type]
        return await super().match_ids(platform, puuid, **filters)  # type: ignore[return-value,arg-type]


def _game(riot: FakeRiotClient, match_id: str, queue: int, blue: list[str], red: list[str], *, blue_won: bool) -> None:
    participants = [Participant(puuid=puuid, team_id=100, win=blue_won) for puuid in blue]
    participants += [Participant(puuid=puuid, team_id=200, win=not blue_won) for puuid in red]
    riot.matches[match_id] = Match(
        metadata=MatchMetadata(match_id=match_id, participants=[each.puuid for each in participants]),
        info=MatchInfo(game_creation=DAY_ONE - timedelta(days=1), queue_id=queue, participants=participants),
    )


def _accounts(engine: Engine, *users: int) -> list[LinkedAccount]:
    for user in users:
        link(engine, user)
    with Session(engine) as session:
        return list(session.exec(alive(LinkedAccount)))


def _results(engine: Engine) -> dict[tuple[int, int, PairQueue], tuple[int, int]]:
    with Session(engine) as session:
        return {(row.user_a, row.user_b, row.queue): (row.games, row.wins) for row in session.exec(alive(PairResult))}


async def _collect(engine: Engine, riot: FakeRiotClient, accounts: list[LinkedAccount], limit: int = 100) -> None:
    found = await collect_pairs(riot, accounts, Budget(limit), set())
    with Session(engine) as session:
        store_pairs(session, found)
        session.commit()


async def test_games_two_members_won_and_lost_together_are_counted_per_queue(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    us = [puuid_of(CAPTAIN), puuid_of(SECOND)]
    _game(riot, "A", SOLO, us, [STRANGER], blue_won=True)
    _game(riot, "B", SOLO, us, [STRANGER], blue_won=False)
    _game(riot, "C", FLEX, us, [STRANGER], blue_won=True)

    await _collect(engine, riot, accounts)

    low, high = sorted((CAPTAIN, SECOND))
    assert _results(engine) == {
        (low, high, PairQueue.SOLO_DUO): (2, 1),
        (low, high, PairQueue.FLEX): (1, 1),
    }


async def test_members_on_opposite_sides_or_with_a_stranger_make_no_pair(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN)], [puuid_of(SECOND)], blue_won=True)
    _game(riot, "B", SOLO, [puuid_of(CAPTAIN), STRANGER], [puuid_of(SECOND)], blue_won=True)

    await _collect(engine, riot, accounts)

    assert _results(engine) == {}


async def test_a_second_collection_replaces_the_totals_instead_of_adding(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN), puuid_of(SECOND)], [STRANGER], blue_won=True)

    await _collect(engine, riot, accounts)
    await _collect(engine, riot, accounts)

    low, high = sorted((CAPTAIN, SECOND))
    assert _results(engine) == {(low, high, PairQueue.SOLO_DUO): (1, 1)}


def test_a_pair_result_holds_no_match_account_or_time() -> None:
    own = {"user_a", "user_b", "queue", "games", "wins"}
    lifecycle = {"id", "created_at", "updated_at", "deleted_at"}

    assert set(PairResult.model_fields) == own | lifecycle


async def test_clash_games_come_first_then_ranked_fives_flex_and_solo(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(PairSettings, "ranked_5s_queue", 42)
    accounts = _accounts(engine, CAPTAIN)
    riot = AskedRiot()

    await _collect(engine, riot, accounts)

    assert riot.asked == [700, 720, 42, FLEX, SOLO]


async def test_ranked_fives_are_skipped_until_their_queue_is_configured(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN)
    riot = AskedRiot()

    await _collect(engine, riot, accounts)

    assert riot.asked == [700, 720, FLEX, SOLO]


async def test_a_round_asks_riot_no_more_than_its_budget(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN, SECOND, THIRD)
    riot = AskedRiot()

    await _collect(engine, riot, accounts, limit=4)

    assert len(riot.asked) == 4


async def test_a_member_who_opted_out_is_not_collected(engine: Engine, discord_client: RecordingClient) -> None:
    _accounts(engine, CAPTAIN, SECOND)
    riot = AskedRiot()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN), puuid_of(SECOND)], [STRANGER], blue_won=True)
    with Session(engine) as session:
        opt_out(session, SECOND)
        session.commit()
    cog = detached_cog(ClashPlayerData, engine=engine, client=discord_client)
    cog.riot = lambda: riot  # type: ignore[method-assign]

    await cog.check()

    assert _results(engine) == {}
    assert riot.asked
    with Session(engine) as session:
        opt_in(session, SECOND)
        session.commit()
        assert list(session.exec(alive(CollectionOptOut))) == []
    await cog.check()
    assert len(_results(engine)) == 1


async def test_one_member_deleting_a_pair_anonymises_their_side_and_both_removes_it(engine: Engine) -> None:
    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN), puuid_of(SECOND)], [STRANGER], blue_won=True)
    await _collect(engine, riot, accounts)
    low, high = sorted((CAPTAIN, SECOND))

    hide_member_data(engine, Snowflake(low), DAY_ONE)

    assert _results(engine) == {(DELETED_MEMBER, high, PairQueue.SOLO_DUO): (1, 1)}

    hide_member_data(engine, Snowflake(high), DAY_ONE)

    assert _results(engine) == {}


async def test_each_round_reads_the_next_members_so_everyone_gets_a_turn(
    engine: Engine,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(PairSettings, "members_per_round", 1)
    _accounts(engine, CAPTAIN, SECOND)
    riot = AskedRiot()
    cog = detached_cog(ClashPlayerData, engine=engine, client=discord_client)
    cog.riot = lambda: riot  # type: ignore[method-assign]

    await cog.check()
    first = len(riot.asked)
    await cog.check()

    assert first == 4  # one member: Clash on both queues, Flex and Solo/Duo
    assert len(riot.asked) == 8


async def test_the_data_page_says_deleting_pair_results_does_not_stop_collection_and_links_to_the_toggle(
    engine: Engine,
) -> None:
    from winter_dragon.web.records import record_groups  # noqa: PLC0415

    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN), puuid_of(SECOND)], [STRANGER], blue_won=True)
    await _collect(engine, riot, accounts)

    [group] = [group for group in record_groups(engine, Snowflake(CAPTAIN)) if group.name == "Clash player data"]

    assert "doesn't stop the collection" in group.note
    assert group.link == "/profile/riot"


async def test_deleting_a_chosen_pair_result_follows_the_same_rule(engine: Engine) -> None:
    from winter_dragon.cogs.privacy.domain import hide_member_rows  # noqa: PLC0415

    accounts = _accounts(engine, CAPTAIN, SECOND)
    riot = FakeRiotClient()
    _game(riot, "A", SOLO, [puuid_of(CAPTAIN), puuid_of(SECOND)], [STRANGER], blue_won=True)
    await _collect(engine, riot, accounts)
    low, high = sorted((CAPTAIN, SECOND))
    with Session(engine) as session:
        [row] = session.exec(alive(PairResult))
        chosen = {PairResult: {row.id}}

    hide_member_rows(engine, Snowflake(low), chosen, DAY_ONE)  # type: ignore[arg-type]

    assert _results(engine) == {(DELETED_MEMBER, high, PairQueue.SOLO_DUO): (1, 1)}

    hide_member_rows(engine, Snowflake(high), chosen, DAY_ONE)  # type: ignore[arg-type]

    assert _results(engine) == {}


async def test_the_best_official_rank_of_a_member_is_kept_and_nothing_is_computed_from_it(
    engine: Engine,
    discord_client: RecordingClient,
) -> None:
    from winter_dragon.cogs.clash.pairs import OfficialRank  # noqa: PLC0415
    from winter_dragon.cogs.riot.api import LeagueEntry  # noqa: PLC0415

    _accounts(engine, CAPTAIN)
    riot = FakeRiotClient()
    riot.league[puuid_of(CAPTAIN)] = [
        LeagueEntry(queue_type="RANKED_FLEX_SR", tier="SILVER", rank="I"),
        LeagueEntry(queue_type="RANKED_SOLO_5x5", tier="GOLD", rank="III"),
    ]
    cog = detached_cog(ClashPlayerData, engine=engine, client=discord_client)
    cog.riot = lambda: riot  # type: ignore[method-assign]

    await cog.check()

    with Session(engine) as session:
        [row] = session.exec(alive(OfficialRank))
    assert (row.user_id, row.tier, row.division) == (CAPTAIN, "GOLD", "III")
    assert set(OfficialRank.model_fields) == {"user_id", "tier", "division", "id", "created_at", "updated_at", "deleted_at"}


async def test_a_member_who_opted_out_has_no_rank_read(engine: Engine, discord_client: RecordingClient) -> None:
    from winter_dragon.cogs.clash.pairs import OfficialRank  # noqa: PLC0415
    from winter_dragon.cogs.riot.api import LeagueEntry  # noqa: PLC0415

    _accounts(engine, CAPTAIN)
    riot = FakeRiotClient()
    riot.league[puuid_of(CAPTAIN)] = [LeagueEntry(queue_type="RANKED_SOLO_5x5", tier="GOLD", rank="III")]
    with Session(engine) as session:
        opt_out(session, CAPTAIN)
        session.commit()
    cog = detached_cog(ClashPlayerData, engine=engine, client=discord_client)
    cog.riot = lambda: riot  # type: ignore[method-assign]

    await cog.check()

    with Session(engine) as session:
        assert list(session.exec(alive(OfficialRank))) == []
