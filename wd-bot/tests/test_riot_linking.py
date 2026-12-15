"""Unit tests: linking a Riot account through the Discord connection or the icon challenge, on sqlite (no network)."""

import random
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session, SQLModel, select
from wd_db.extension.lifecycle import alive
from wd_discord.entities.user import UserConnection
from wd_discord.resources.user.connection import Connection
from wd_discord.testing import RecordingClient
from wd_errors import Refused

from winter_dragon.cogs.riot.linking import (
    IconChallenge,
    LinkedAccount,
    LinkingSettings,
    ProvenBy,
    check_challenge,
    check_times,
    connected_accounts,
    end_trust,
    icon_name,
    link,
    link_trusted,
    linked_accounts,
    pending_notices,
    purge_expired_challenges,
    start_challenge,
    trust_until,
    trusted_until,
    unlink,
)
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient


if TYPE_CHECKING:
    from sqlalchemy import Engine


NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
MEMBER = 42
OTHER = 7
PUUID = "a" * 78
SECOND = "b" * 78


@pytest.fixture(autouse=True)
def ten_minute_challenges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the challenge window these tests count with, whatever the local ``cogs.ini`` holds."""
    monkeypatch.setattr(LinkingSettings, "challenge_minutes", 10)


@pytest.fixture
def bind(engine: Engine) -> Engine:
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def riot() -> FakeRiotClient:
    fake = FakeRiotClient()
    fake.add_account(PUUID, RiotId("Frost", "EUW"), Platform.EUW1, icon=5)
    fake.add_account(SECOND, RiotId("Byte", "NA1"), Platform.NA1, icon=0)
    return fake


def _connection(service: str, account_id: str, name: str, *, verified: bool = True, revoked: bool = False) -> UserConnection:
    model = Connection(
        id=account_id,
        name=name,
        type=service,
        verified=verified,
        revoked=revoked,
        friend_sync=False,
        show_activity=True,
        two_way_link=False,
        visibility=1,
    )
    return UserConnection(RecordingClient(), model)


# --- Discord connection -----------------------------------------------------------------------------------------------


async def test_a_puuid_connection_is_read_by_id(riot: FakeRiotClient) -> None:
    found = await connected_accounts(riot, [_connection("riotgames", PUUID, "whatever")])
    assert [(account.puuid, account.riot_id, account.platform) for account in found] == [
        (PUUID, RiotId("Frost", "EUW"), Platform.EUW1),
    ]


async def test_a_riot_id_connection_is_resolved_by_name(riot: FakeRiotClient) -> None:
    found = await connected_accounts(riot, [_connection("riotgames", "12345", "Byte#NA1")])
    assert [account.puuid for account in found] == [SECOND]


async def test_only_verified_riot_connections_count(riot: FakeRiotClient) -> None:
    connections = [
        _connection("steam", PUUID, "Frost#EUW"),
        _connection("riotgames", PUUID, "Frost#EUW", verified=False),
        _connection("riotgames", PUUID, "Frost#EUW", revoked=True),
        _connection("riotgames", "unknown", "Nobody#0000"),
    ]
    assert await connected_accounts(riot, connections) == []


async def test_connections_refuse_when_riot_is_down() -> None:
    with pytest.raises(Refused):
        await connected_accounts(FakeRiotClient(down=True), [_connection("riotgames", PUUID, "Frost#EUW")])


# --- Linked accounts --------------------------------------------------------------------------------------------------


async def test_linking_stores_the_account_and_how_it_was_proven(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        [stored] = linked_accounts(session, MEMBER)
        assert (stored.puuid, stored.riot_id, stored.platform, stored.proven_by) == (
            PUUID,
            RiotId("Frost", "EUW"),
            Platform.EUW1,
            ProvenBy.DISCORD_CONNECTION,
        )


async def test_every_link_leaves_a_notice_for_the_bot_to_tell_the_member(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        [notice] = pending_notices(session)
        assert (notice.user_id, notice.riot_id, notice.proven_by) == (
            MEMBER,
            RiotId("Frost", "EUW"),
            ProvenBy.DISCORD_CONNECTION,
        )


async def test_two_members_may_link_the_same_account(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        link(session, OTHER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        assert len(list(linked_accounts(session, MEMBER))) == 1
        assert len(list(linked_accounts(session, OTHER))) == 1


async def test_linking_again_refreshes_the_riot_id(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    riot.rename(PUUID, RiotId("Renamed", "EUW"))
    [renamed] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        link(session, MEMBER, renamed, ProvenBy.ICON_CHALLENGE)
        session.commit()
        [stored] = linked_accounts(session, MEMBER)
        assert stored.riot_id == RiotId("Renamed", "EUW")
        assert stored.proven_by is ProvenBy.ICON_CHALLENGE


async def test_unlinking_removes_only_the_members_own_account(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        mine = link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        theirs = link(session, OTHER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        assert not unlink(session, MEMBER, theirs.id)
        assert unlink(session, MEMBER, mine.id)
        session.commit()
        assert list(linked_accounts(session, MEMBER)) == []
        assert len(list(linked_accounts(session, OTHER))) == 1


async def test_unlinked_account_can_be_linked_again(bind: Engine, riot: FakeRiotClient) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        row = link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        unlink(session, MEMBER, row.id)
        session.commit()
        link(session, MEMBER, account, ProvenBy.ICON_CHALLENGE)
        session.commit()
        assert [stored.proven_by for stored in linked_accounts(session, MEMBER)] == [ProvenBy.ICON_CHALLENGE]


# --- Icon challenge ---------------------------------------------------------------------------------------------------


async def test_a_challenge_asks_for_another_starter_icon(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        for seed in range(20):
            challenge = await start_challenge(session, riot, MEMBER, RiotId("frost", "euw"), NOW, random.Random(seed))
            assert challenge.icon_id in range(29)
            assert challenge.icon_id != 5
        assert challenge.expires_at == NOW + timedelta(minutes=10)
        assert challenge.puuid == PUUID
        assert len(session.exec(select(IconChallenge)).all()) == 1


@pytest.mark.parametrize(
    ("icon_id", "name"),
    [(0, "Blue Minion Bruiser Icon"), (5, "Blue Super Minion Icon"), (28, "Tibbers Icon"), (29, "icon 29")],
)
def test_a_starter_icon_goes_by_its_client_name(icon_id: int, name: str) -> None:
    assert icon_name(icon_id) == name


OWNER = 9


async def test_while_trust_is_on_a_typed_riot_id_links_without_an_icon(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        trust_until(session, NOW + timedelta(hours=2), OWNER)
        assert trusted_until(session, NOW) == NOW + timedelta(hours=2)

        linked = await link_trusted(session, riot, MEMBER, RiotId("frost", "euw"), now=NOW)
        session.commit()

        assert (linked.puuid, linked.riot_id, linked.proven_by) == (PUUID, RiotId("Frost", "EUW"), ProvenBy.TRUSTED)
        assert ProvenBy.TRUSTED.label == "Trusted Riot ID"
        assert session.exec(select(IconChallenge)).all() == []
        assert trusted_until(session, NOW + timedelta(hours=2)) is None


async def test_trust_can_be_ended_early_and_refuses_after(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        trust_until(session, NOW + timedelta(hours=2), OWNER)
        end_trust(session)
        assert trusted_until(session, NOW) is None
        with pytest.raises(Refused, match="icon"):
            await link_trusted(session, riot, MEMBER, RiotId("Frost", "EUW"), now=NOW)


@pytest.mark.parametrize(
    ("riot_id", "message"), [(RiotId("Nobody", "0000"), "No Riot account"), (RiotId("Frost", "EUW"), "already linked")]
)
async def test_a_trusted_link_refuses_what_a_challenge_refuses(
    bind: Engine,
    riot: FakeRiotClient,
    riot_id: RiotId,
    message: str,
) -> None:
    with Session(bind) as session:
        trust_until(session, NOW + timedelta(hours=2), OWNER)
        await link_trusted(session, riot, MEMBER, RiotId("Frost", "EUW"), now=NOW)
        with pytest.raises(Refused, match=message):
            await link_trusted(session, riot, MEMBER, riot_id, now=NOW)


async def test_a_challenge_is_checked_five_times_over_the_span_then_every_few_minutes(
    bind: Engine,
    riot: FakeRiotClient,
) -> None:
    with Session(bind) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
    span, late = LinkingSettings.check_span_seconds, LinkingSettings.late_check_seconds
    window = LinkingSettings.challenge_minutes * 60

    seconds = [(when - NOW).total_seconds() for when in check_times(challenge)]

    assert seconds[:5] == [span / 16, span / 8, span / 4, span / 2, span]
    assert seconds[5:] == [span + late * step for step in range(1, 10) if span + late * step < window]


async def test_a_passed_challenge_links_the_account(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        riot.set_icon(PUUID, challenge.icon_id)
        linked = await check_challenge(session, riot, MEMBER, challenge.id, NOW + timedelta(minutes=9))
        session.commit()
        assert (linked.puuid, linked.proven_by) == (PUUID, ProvenBy.ICON_CHALLENGE)
        assert session.exec(select(IconChallenge)).all() == []


async def test_a_failed_challenge_can_be_retried(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        with pytest.raises(Refused, match="still"):
            await check_challenge(session, riot, MEMBER, challenge.id, NOW + timedelta(minutes=1))
        riot.set_icon(PUUID, challenge.icon_id)
        await check_challenge(session, riot, MEMBER, challenge.id, NOW + timedelta(minutes=2))
        assert len(list(linked_accounts(session, MEMBER))) == 1


async def test_an_expired_challenge_refuses_and_is_purged(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        riot.set_icon(PUUID, challenge.icon_id)
        with pytest.raises(Refused, match="expired"):
            await check_challenge(session, riot, MEMBER, challenge.id, NOW + timedelta(minutes=11))
        session.commit()
    with Session(bind) as session:
        assert session.exec(select(IconChallenge)).all() == []
        assert list(linked_accounts(session, MEMBER)) == []


async def test_someone_elses_challenge_is_refused(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        challenge = await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        riot.set_icon(PUUID, challenge.icon_id)
        with pytest.raises(Refused):
            await check_challenge(session, riot, OTHER, challenge.id, NOW)


async def test_starting_again_replaces_the_open_challenge(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        later = await start_challenge(
            session,
            riot,
            MEMBER,
            RiotId("Frost", "EUW"),
            NOW + timedelta(minutes=5),
            random.Random(2),
        )
        session.commit()
        assert [row.id for row in session.exec(alive(IconChallenge))] == [later.id]
        assert later.expires_at == NOW + timedelta(minutes=15)


@pytest.mark.parametrize(
    ("riot_id", "message"),
    [(RiotId("Nobody", "0000"), "No Riot account"), (RiotId("Frost", "EUW"), "already linked")],
)
async def test_a_challenge_refuses(bind: Engine, riot: FakeRiotClient, riot_id: RiotId, message: str) -> None:
    [account] = await connected_accounts(riot, [_connection("riotgames", PUUID, "x")])
    with Session(bind) as session:
        link(session, MEMBER, account, ProvenBy.DISCORD_CONNECTION)
        session.commit()
        with pytest.raises(Refused, match=message):
            await start_challenge(session, riot, MEMBER, riot_id, NOW, random.Random(1))


async def test_expired_challenges_are_purged(bind: Engine, riot: FakeRiotClient) -> None:
    with Session(bind) as session:
        await start_challenge(session, riot, MEMBER, RiotId("Frost", "EUW"), NOW, random.Random(1))
        await start_challenge(session, riot, OTHER, RiotId("Byte", "NA1"), NOW + timedelta(minutes=5), random.Random(1))
        session.commit()
        assert purge_expired_challenges(session, NOW + timedelta(minutes=12)) == 1
        session.commit()
        assert [row.user_id for row in session.exec(select(IconChallenge))] == [OTHER]


def test_linked_account_is_a_riot_accounts_entry() -> None:
    from winter_dragon.data_categories import DataCategory  # noqa: PLC0415 - checked after the models registered

    assert DataCategory.of(LinkedAccount) == "Riot accounts"
