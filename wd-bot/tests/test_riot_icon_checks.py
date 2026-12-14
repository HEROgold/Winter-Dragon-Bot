"""Unit tests: the bot checks open icon challenges itself, on their schedule, and links the account once it shows (no network)."""

import random
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.testing import detached_cog

from winter_dragon.cogs.riot.cog import IconChecks
from winter_dragon.cogs.riot.linking import (
    IconChallenge,
    ProvenBy,
    linked_accounts,
    open_challenges,
    pending_notices,
    start_challenge,
)
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from sqlalchemy import Engine


NOW = datetime(2026, 12, 14, 21, 25, tzinfo=UTC)
MEMBER = 42
PUUID = "a" * 78


@pytest.fixture
def riot() -> FakeRiotClient:
    fake = FakeRiotClient()
    fake.add_account(PUUID, RiotId("Frost", "EUW"), Platform.EUW1, icon=5)
    return fake


async def _challenge(engine: Engine, riot: FakeRiotClient) -> IconChallenge:
    with Session(engine) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        session.commit()
        session.refresh(challenge)
        session.expunge(challenge)
    return challenge


def _cog(engine: Engine, riot: FakeRiotClient) -> IconChecks:
    cog = detached_cog(IconChecks, engine=engine)
    cog.riot = lambda: riot  # type: ignore[method-assign]
    return cog


async def test_the_bot_links_the_account_at_the_first_check_due_after_the_icon_is_set(
    engine: Engine,
    riot: FakeRiotClient,
) -> None:
    challenge = await _challenge(engine, riot)
    riot.set_icon(PUUID, challenge.icon_id)
    cog = _cog(engine, riot)

    assert await cog.check_due(NOW, NOW + timedelta(seconds=10)) == 0

    assert await cog.check_due(NOW + timedelta(seconds=10), NOW + timedelta(seconds=25)) == 1
    with Session(engine) as session:
        assert [account.proven_by for account in linked_accounts(session, MEMBER)] == [ProvenBy.ICON_CHALLENGE]
        assert [notice.user_id for notice in pending_notices(session)] == [MEMBER]
        assert list(open_challenges(session, MEMBER, NOW)) == []


async def test_a_challenge_whose_icon_is_not_set_stays_open_after_a_check(engine: Engine, riot: FakeRiotClient) -> None:
    await _challenge(engine, riot)
    cog = _cog(engine, riot)

    assert await cog.check_due(NOW, NOW + timedelta(seconds=25)) == 1

    with Session(engine) as session:
        assert list(linked_accounts(session, MEMBER)) == []
        assert len(list(open_challenges(session, MEMBER, NOW))) == 1


async def test_riot_being_down_leaves_the_challenge_for_the_next_check(engine: Engine, riot: FakeRiotClient) -> None:
    challenge = await _challenge(engine, riot)
    riot.set_icon(PUUID, challenge.icon_id)
    riot.down = True
    cog = _cog(engine, riot)

    await cog.check_due(NOW, NOW + timedelta(seconds=25))
    riot.down = False
    await cog.check_due(NOW + timedelta(seconds=25), NOW + timedelta(seconds=45))

    with Session(engine) as session:
        assert len(list(linked_accounts(session, MEMBER))) == 1
