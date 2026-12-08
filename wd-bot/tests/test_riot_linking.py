"""Unit tests: linking a Riot account by its Riot ID, on sqlite (no network)."""

from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session, SQLModel
from wd_errors import Refused

from winter_dragon.cogs.riot.linking import LinkedAccount, link_riot_id, linked_accounts, unlink
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from sqlalchemy import Engine


MEMBER = 42
OTHER = 7
PUUID = "a" * 78
FROST = RiotId("Frost", "EUW")


@pytest.fixture
def bind(engine: Engine) -> Engine:
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def riot() -> FakeRiotClient:
    fake = FakeRiotClient()
    fake.add_account(PUUID, FROST, Platform.EUW1, icon=5)
    return fake


async def test_a_typed_riot_id_links_the_account_without_any_proof(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        await link_riot_id(session, riot, MEMBER, RiotId("frost", "euw"))
        session.commit()
        [stored] = linked_accounts(session, MEMBER)
        assert (stored.puuid, stored.riot_id, stored.platform) == (PUUID, FROST, Platform.EUW1)


async def test_two_members_may_link_the_same_account(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        await link_riot_id(session, riot, MEMBER, FROST)
        await link_riot_id(session, riot, OTHER, FROST)
        session.commit()
        assert len(list(linked_accounts(session, MEMBER))) == 1
        assert len(list(linked_accounts(session, OTHER))) == 1


async def test_linking_again_refreshes_the_riot_id(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        await link_riot_id(session, riot, MEMBER, FROST)
        riot.rename(PUUID, RiotId("Renamed", "EUW"))
        await link_riot_id(session, riot, MEMBER, RiotId("Renamed", "EUW"))
        session.commit()
        [stored] = linked_accounts(session, MEMBER)
        assert stored.riot_id == RiotId("Renamed", "EUW")


@pytest.mark.parametrize("riot_id", [RiotId("Nobody", "0000")])
async def test_an_unknown_riot_id_is_refused(bind: Engine, riot: FakeRiotClient, riot_id: RiotId) -> None:
    with Session(bind) as session, pytest.raises(Refused, match="No Riot account"):
        await link_riot_id(session, riot, MEMBER, riot_id)


async def test_an_account_that_never_played_league_is_refused(bind: Engine, riot: FakeRiotClient) -> None:
    async def never_played(_puuid: str) -> None:
        return None

    riot.active_platform = never_played  # type: ignore[method-assign]
    with Session(bind) as session, pytest.raises(Refused, match="hasn't played"):
        await link_riot_id(session, riot, MEMBER, FROST)


async def test_linking_refuses_when_riot_is_down(bind: Engine) -> None:
    with Session(bind) as session, pytest.raises(Refused):
        await link_riot_id(session, FakeRiotClient(down=True), MEMBER, FROST)


async def test_unlinking_removes_only_the_members_own_account(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        mine = await link_riot_id(session, riot, MEMBER, FROST)
        theirs = await link_riot_id(session, riot, OTHER, FROST)
        session.commit()
        assert not unlink(session, MEMBER, theirs.id)
        assert unlink(session, MEMBER, mine.id)
        session.commit()
        assert list(linked_accounts(session, MEMBER)) == []
        assert len(list(linked_accounts(session, OTHER))) == 1


async def test_an_unlinked_account_can_be_linked_again(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        row = await link_riot_id(session, riot, MEMBER, FROST)
        session.commit()
        unlink(session, MEMBER, row.id)
        session.commit()
        await link_riot_id(session, riot, MEMBER, FROST)
        session.commit()
        assert len(list(linked_accounts(session, MEMBER))) == 1


def test_linked_account_is_a_riot_accounts_entry() -> None:
    from winter_dragon.data_categories import DataCategory  # noqa: PLC0415 - checked after the models registered

    assert DataCategory.of(LinkedAccount) == "Riot accounts"
