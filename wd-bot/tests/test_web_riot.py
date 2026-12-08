"""Unit tests: the dashboard's Riot accounts page, linking by Riot ID, on sqlite (no network)."""

import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, select
from wd_bot.application import ApplicationId
from wd_discord.resources.user import User
from wd_discord.snowflake import Snowflake
from wd_discord.testing import user_json

from winter_dragon.cogs import import_cogs
from winter_dragon.cogs.riot.linking import LinkedAccount, linked_accounts
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient
from winter_dragon.web import auth
from winter_dragon.web.app import create_app
from winter_dragon.web.discord_oauth import Granted


if TYPE_CHECKING:
    from sqlalchemy import Engine


MEMBER_ID = 42
USER = User.model_validate(user_json(id=str(MEMBER_ID), username="frostbyte", global_name="Frost"))
PUUID = "a" * 78
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')
PAGE = "/profile/riot"


@pytest.fixture
def bind(engine: Engine) -> Engine:
    import_cogs()
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def riot() -> FakeRiotClient:
    fake = FakeRiotClient()
    fake.add_account(PUUID, RiotId("Frost", "EUW"), Platform.EUW1, icon=5)
    return fake


@pytest.fixture
def member(bind: Engine, riot: FakeRiotClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return a browser signed in as :data:`USER`, on a dashboard asking ``riot``."""
    monkeypatch.setattr(ApplicationId, "value", Snowflake(2))
    browser = TestClient(create_app(bind=bind, session_secret="test-secret", riot=riot))

    async def granted(code: str) -> Granted | None:
        return Granted(USER, frozenset()) if code == "granted" else None

    monkeypatch.setattr(auth, "signed_in_user", granted)
    login = browser.get("/auth/discord/login", follow_redirects=False)
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    browser.get(f"/auth/discord/callback?code=granted&state={state}", follow_redirects=False)
    return browser


def _csrf(browser: TestClient) -> str:
    match = CSRF.search(browser.get(PAGE).text)
    assert match is not None
    return match.group(1)


def _linked(bind: Engine) -> list[str]:
    with Session(bind) as session:
        return [row.puuid for row in linked_accounts(session, MEMBER_ID)]


# --- The page ---------------------------------------------------------------------------------------------------------


def test_the_page_needs_sign_in(bind: Engine, riot: FakeRiotClient) -> None:
    browser = TestClient(create_app(bind=bind, session_secret="test-secret", riot=riot))
    assert browser.get(PAGE, follow_redirects=False).status_code == 303


def test_the_page_says_what_linking_means(member: TestClient) -> None:
    page = member.get(PAGE).text
    assert "Link an account" in page
    assert "opts you in" in page
    assert "To opt out" in page
    assert "doesn't check that the account is yours" in page


def _link(member: TestClient, riot_id: str) -> object:
    return member.post(f"{PAGE}/link", data={"csrf_token": _csrf(member), "riot_id": riot_id})


def test_a_typed_riot_id_links_the_account(member: TestClient, bind: Engine) -> None:
    _link(member, "frost#euw")

    assert _linked(bind) == [PUUID]
    assert "Frost#EUW" in member.get(PAGE).text


@pytest.mark.parametrize(("riot_id", "message"), [("no tag", "Name#TAG"), ("Nobody#0000", "No Riot account goes by")])
def test_a_bad_riot_id_is_refused_and_kept_in_the_form(member: TestClient, bind: Engine, riot_id: str, message: str) -> None:
    answer = _link(member, riot_id)
    assert answer.status_code == 422  # type: ignore[attr-defined]
    assert message in answer.text  # type: ignore[attr-defined]
    assert f'value="{riot_id}"' in answer.text  # type: ignore[attr-defined]
    assert _linked(bind) == []


# --- Unlinking --------------------------------------------------------------------------------------------------------


def test_unlinking_removes_the_account(member: TestClient, bind: Engine) -> None:
    _link(member, "Frost#EUW")
    with Session(bind) as session:
        linked_id = session.exec(select(LinkedAccount)).one().id

    member.post(f"{PAGE}/{linked_id}/unlink", data={"csrf_token": _csrf(member)})

    assert _linked(bind) == []
    assert "No Riot accounts linked yet." in member.get(PAGE).text


def test_the_member_turns_the_collection_of_their_pair_results_off_and_on(member: TestClient, bind: Engine) -> None:
    from winter_dragon.cogs.clash.pairs import opted_out  # noqa: PLC0415

    assert "Collection is on." in member.get(PAGE).text

    member.post(f"{PAGE}/collection/off", data={"csrf_token": _csrf(member)})

    with Session(bind) as session:
        assert opted_out(session) == {MEMBER_ID}
    assert "Collection is off for you." in member.get(PAGE).text

    member.post(f"{PAGE}/collection/on", data={"csrf_token": _csrf(member)})

    with Session(bind) as session:
        assert opted_out(session) == set()


def test_only_owners_open_the_riot_deletion_page(member: TestClient) -> None:
    assert member.get("/bot/riot-deletions").status_code == 403
    assert member.post("/bot/riot-deletions", data={"csrf_token": _csrf(member), "identifiers": PUUID}).status_code == 403


def test_an_owner_pastes_the_identifiers_and_the_linked_accounts_go(
    member: TestClient,
    bind: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wd_bot.application import ApplicationOwners  # noqa: PLC0415

    _link(member, "Frost#EUW")
    monkeypatch.setattr(ApplicationOwners, "value", frozenset({Snowflake(MEMBER_ID)}))
    token = _csrf(member)

    answer = member.post("/bot/riot-deletions", data={"csrf_token": token, "identifiers": f"{PUUID}\nunknown-one"})

    assert "Purged 1 linked account of 1 member." in answer.text
    assert "1 of 2 identifiers matched no linked account." in answer.text
    assert PUUID not in answer.text
    assert _linked(bind) == []
