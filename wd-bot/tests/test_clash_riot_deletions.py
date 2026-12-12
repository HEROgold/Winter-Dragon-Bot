"""Unit tests: acting on a list of account identifiers Riot forwards from its users' deletion requests (no network)."""

import logging
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session, select
from wd_db.extension.lifecycle import DELETED_MEMBER, alive

from winter_dragon.cogs.clash.pairs import OfficialRank, PairQueue, PairResult
from winter_dragon.cogs.clash.registration import ClashEntryPlayer
from winter_dragon.cogs.clash.riot_deletions import RiotDeletions, parse_identifiers
from winter_dragon.cogs.clash.testing import CAPTAIN, DAY_ONE, SECOND, THIRD, link, puuid_of
from winter_dragon.cogs.riot.linking import LinkedAccount


if TYPE_CHECKING:
    from sqlalchemy import Engine

UNKNOWN = "nobody".ljust(78, "x")


def _stored(engine: Engine, model: type) -> list:
    with Session(engine) as session:
        return list(session.exec(select(model)))


def _world(engine: Engine) -> None:
    for user in (CAPTAIN, SECOND, THIRD):
        link(engine, user)
    with Session(engine) as session:
        session.add(PairResult(user_a=CAPTAIN, user_b=SECOND, queue=PairQueue.SOLO_DUO, games=3, wins=2))
        session.add(PairResult(user_a=SECOND, user_b=THIRD, queue=PairQueue.SOLO_DUO, games=1, wins=1))
        session.add(OfficialRank(user_id=CAPTAIN, tier="GOLD", division="II"))
        session.add(OfficialRank(user_id=SECOND, tier="IRON", division="IV"))
        session.commit()


def test_identifiers_are_read_from_lines_commas_and_spaces() -> None:
    assert parse_identifiers(f"aaa, bbb\nccc  ddd;\n\n aaa") == {"aaa", "bbb", "ccc", "ddd"}


def test_matching_linked_accounts_are_purged_and_the_rest_are_kept(engine: Engine) -> None:
    _world(engine)

    report = RiotDeletions(engine).purge({puuid_of(CAPTAIN), UNKNOWN}, DAY_ONE)

    assert (report.accounts, report.members, report.unknown) == (1, 1, 1)
    assert [row.user_id for row in _stored(engine, LinkedAccount)] == [SECOND, THIRD]


def test_the_data_collected_for_them_goes_and_pair_results_are_anonymised_on_their_side(engine: Engine) -> None:
    _world(engine)

    RiotDeletions(engine).purge({puuid_of(CAPTAIN)}, DAY_ONE)

    assert [row.user_id for row in _stored(engine, OfficialRank)] == [SECOND]
    pairs = {(row.user_a, row.user_b): row.games for row in _stored(engine, PairResult)}
    assert pairs == {(DELETED_MEMBER, SECOND): 3, (SECOND, THIRD): 1}


def test_a_pair_result_the_other_member_already_deleted_is_removed(engine: Engine) -> None:
    _world(engine)
    with Session(engine) as session:
        [pair] = [row for row in session.exec(alive(PairResult)) if row.user_b == SECOND and row.user_a == CAPTAIN]
        pair.user_b = DELETED_MEMBER
        session.add(pair)
        session.commit()

    RiotDeletions(engine).purge({puuid_of(CAPTAIN)}, DAY_ONE)

    with Session(engine) as session:
        assert {(row.user_a, row.user_b) for row in session.exec(alive(PairResult))} == {(SECOND, THIRD)}


def test_a_registration_that_named_the_account_no_longer_points_at_it(engine: Engine) -> None:
    _world(engine)
    with Session(engine) as session:
        [account] = [row for row in session.exec(alive(LinkedAccount)) if row.user_id == CAPTAIN]
        session.add(ClashEntryPlayer(entry_id=1, user_id=CAPTAIN, account_id=account.id))
        session.commit()

    RiotDeletions(engine).purge({puuid_of(CAPTAIN)}, DAY_ONE)

    [player] = _stored(engine, ClashEntryPlayer)
    assert player.account_id is None


def test_an_unknown_list_changes_nothing(engine: Engine) -> None:
    _world(engine)

    report = RiotDeletions(engine).purge({UNKNOWN}, DAY_ONE)

    assert (report.accounts, report.members, report.unknown) == (0, 0, 1)
    assert len(_stored(engine, LinkedAccount)) == 3
    assert len(_stored(engine, PairResult)) == 2


def test_the_log_counts_and_names_no_identifier(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    _world(engine)

    with caplog.at_level(logging.INFO):
        RiotDeletions(engine).purge({puuid_of(CAPTAIN), UNKNOWN}, DAY_ONE)

    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "1 linked account" in text
    assert puuid_of(CAPTAIN) not in text
    assert UNKNOWN not in text
    assert str(CAPTAIN) not in text
