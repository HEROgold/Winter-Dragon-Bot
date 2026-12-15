"""Unit tests: the dashboard's Riot accounts page, linking through Discord or an icon challenge, on sqlite (no network)."""

import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlmodel import Session, SQLModel, select
from wd_bot.application import ApplicationId
from wd_discord.entities.user import UserConnection
from wd_discord.resources.user import User
from wd_discord.resources.user.connection import Connection
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, user_json

from winter_dragon.cogs import import_cogs
from winter_dragon.cogs.riot.linking import (
    IconChallenge,
    LinkedAccount,
    LinkingSettings,
    ProvenBy,
    icon_name,
    link,
    linked_accounts,
    trust_until,
)
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.testing import FakeRiotClient
from winter_dragon.web import auth
from winter_dragon.web.app import create_app
from winter_dragon.web.discord_oauth import Connected, Granted
from winter_dragon.web.profile_pages import riot as riot_page


if TYPE_CHECKING:
    from sqlalchemy import Engine


NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
MEMBER_ID = 42
USER = User.model_validate(user_json(id=str(MEMBER_ID), username="frostbyte", global_name="Frost"))
PUUID = "a" * 78
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')
PAGE = "/profile/riot"


@pytest.fixture(autouse=True)
def ten_minute_challenges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the challenge window these tests count with, whatever the local ``cogs.ini`` holds."""
    monkeypatch.setattr(LinkingSettings, "challenge_minutes", 10)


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


class Clock:
    """The time the riot page reads as now; tests move it on."""

    now = NOW


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> type[Clock]:
    monkeypatch.setattr(riot_page, "utc_now", lambda: Clock.now)
    Clock.now = NOW
    return Clock


@pytest.fixture
def member(bind: Engine, riot: FakeRiotClient, clock: type[Clock], monkeypatch: pytest.MonkeyPatch) -> TestClient:  # noqa: ARG001 - the clock is fixed for every request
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


@pytest.mark.usefixtures("no_riot_key")
def test_without_a_riot_api_key_the_riot_page_is_gone(member: TestClient) -> None:
    assert member.get(PAGE).status_code == 404
    assert member.get(f"{PAGE}/discord", follow_redirects=False).status_code == 404
    assert f'href="{PAGE}"' not in member.get("/profile/reminders").text


@pytest.mark.usefixtures("no_riot_key")
def test_without_a_riot_api_key_the_landing_page_leaves_clash_out(member: TestClient) -> None:
    page = member.get("/").text

    assert "/commands/clash/" not in page
    assert "/commands/reminder/" in page


def test_with_a_riot_api_key_the_riot_page_and_clash_show(member: TestClient) -> None:
    assert member.get(PAGE).status_code == 200
    assert f'href="{PAGE}"' in member.get("/profile/reminders").text
    assert "/commands/clash/" in member.get("/").text


def _csrf(browser: TestClient) -> str:
    match = CSRF.search(browser.get(PAGE).text)
    assert match is not None
    return match.group(1)


def _connection(account_id: str, name: str, service: str = "riotgames") -> UserConnection:
    model = Connection(
        id=account_id,
        name=name,
        type=service,
        verified=True,
        friend_sync=False,
        show_activity=True,
        two_way_link=False,
        visibility=1,
    )
    return UserConnection(RecordingClient(), model)


def _share(browser: TestClient, monkeypatch: pytest.MonkeyPatch, *connections: UserConnection, user_id: int = MEMBER_ID) -> str:
    """Go through the Discord round trip, Discord answering with ``connections``; return the page it lands on."""

    async def read(code: str, path: str) -> Connected | None:
        assert path == riot_page.CALLBACK_PATH
        return Connected(Snowflake(user_id), connections) if code == "shared" else None

    monkeypatch.setattr(riot_page, "read_connections", read)
    to_discord = browser.get(f"{PAGE}/discord", follow_redirects=False)
    state = parse_qs(urlsplit(to_discord.headers["location"]).query)["state"][0]
    return browser.get(f"{PAGE}/discord/callback?code=shared&state={state}").text


def _linked(bind: Engine) -> list[tuple[str, ProvenBy]]:
    with Session(bind) as session:
        return [(row.puuid, row.proven_by) for row in linked_accounts(session, MEMBER_ID)]


# --- The page ---------------------------------------------------------------------------------------------------------


def test_the_page_needs_sign_in(bind: Engine, riot: FakeRiotClient) -> None:
    browser = TestClient(create_app(bind=bind, session_secret="test-secret", riot=riot))
    assert browser.get(PAGE, follow_redirects=False).status_code == 303


def test_the_page_offers_both_ways_and_says_what_linking_means(member: TestClient) -> None:
    page = member.get(PAGE).text
    assert "Link with Discord" in page
    assert 'name="riot_id"' in page
    assert "opts you in" in page
    assert "To opt out" in page


LINK_METHOD = re.compile(r'<input[^>]*name="link-method"[^>]*>')
METHOD_VALUE = re.compile(r'value="([^"]+)"')


def _methods(page: str) -> tuple[list[str], str]:
    """Return the link switch's choices and the one that is picked."""
    choices = [(match.group(1), "checked" in tag) for tag in LINK_METHOD.findall(page) if (match := METHOD_VALUE.search(tag))]
    [picked] = [value for value, checked in choices if checked]
    return [value for value, _ in choices], picked


def test_the_page_is_one_card_with_opting_out_first_and_consent_last(member: TestClient) -> None:
    page = member.get(PAGE).text

    assert page.count('class="panel') == 1
    accounts, link, consent = (page.index(heading) for heading in (">Your accounts<", ">Link an account<", ">Before you link<"))
    assert accounts < page.index("Turn collection off") < link < consent


def test_both_ways_to_link_share_one_switch_on_discord_first(member: TestClient) -> None:
    page = member.get(PAGE).text

    assert _methods(page) == (["discord", "riot-id"], "discord")
    assert page.count(">Link an account<") == 1


def test_an_open_challenge_or_a_riot_id_error_opens_the_riot_id_way(member: TestClient) -> None:
    refused = member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "no tag"}).text
    assert _methods(refused)[1] == "riot-id"

    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "frost#euw"})

    assert _methods(member.get(PAGE).text)[1] == "riot-id"


def test_accounts_found_through_discord_open_the_discord_way(member: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    page = _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"))

    assert _methods(page)[1] == "discord"


def test_discord_is_asked_for_connections(member: TestClient) -> None:
    location = member.get(f"{PAGE}/discord", follow_redirects=False).headers["location"]
    query = parse_qs(urlsplit(location).query)
    assert query["scope"] == ["identify connections"]
    assert query["redirect_uri"][0].endswith("/profile/riot/discord/callback")
    assert query["prompt"] == ["consent"]


# --- Discord connection -----------------------------------------------------------------------------------------------


def test_a_riot_connection_is_offered_and_linked(member: TestClient, bind: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    page = _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"), _connection("x", "y", service="steam"))
    assert f'name="puuid" value="{PUUID}"' in page
    assert "Frost#EUW (EUW)" in page

    member.post(f"{PAGE}/discord/link", data={"csrf_token": _csrf(member), "puuid": [PUUID]})

    assert _linked(bind) == [(PUUID, ProvenBy.DISCORD_CONNECTION)]
    page = member.get(PAGE).text
    assert "Frost#EUW" in page
    assert "Discord connection" in page


def test_unticked_or_unfound_accounts_are_not_linked(member: TestClient, bind: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"))
    member.post(f"{PAGE}/discord/link", data={"csrf_token": _csrf(member), "puuid": ["b" * 78]})
    assert _linked(bind) == []


def test_without_a_riot_connection_the_page_says_how_to_add_one(member: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    page = _share(member, monkeypatch, _connection("x", "y", service="steam"))
    assert "no verified Riot Games connection" in page
    assert "Try again" in page
    assert 'name="riot_id"' in page


def test_a_stale_callback_is_refused(member: TestClient) -> None:
    page = member.get(f"{PAGE}/discord/callback?code=shared&state=forged").text
    assert "cancelled" in page


def test_another_discord_accounts_connections_are_refused(
    member: TestClient,
    bind: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"), user_id=99)
    assert "another Discord account" in page
    assert f'value="{PUUID}"' not in page
    member.post(f"{PAGE}/discord/link", data={"csrf_token": _csrf(member), "puuid": [PUUID]})
    assert _linked(bind) == []


# --- Icon challenge ---------------------------------------------------------------------------------------------------


def _challenge(bind: Engine) -> IconChallenge:
    with Session(bind) as session:
        return session.exec(select(IconChallenge)).one()


def test_an_icon_challenge_links_the_account(member: TestClient, bind: Engine, riot: FakeRiotClient) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "frost#euw"})
    challenge = _challenge(bind)
    page = member.get(PAGE).text
    assert f"set your profile icon to {escape(icon_name(challenge.icon_id))}" in page

    riot.set_icon(PUUID, challenge.icon_id)
    member.post(f"{PAGE}/challenge/{challenge.id}/check", data={"csrf_token": _csrf(member)})

    assert _linked(bind) == [(PUUID, ProvenBy.ICON_CHALLENGE)]
    assert "Profile icon" in member.get(PAGE).text


STATUS = f"{PAGE}/challenge/status?puuid={PUUID}"


def test_an_open_challenge_polls_its_status_while_the_bot_checks(member: TestClient) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "Frost#EUW"})

    page = member.get(PAGE).text

    assert f'hx-get="{STATUS}"' in page
    assert 'hx-trigger="every 5s"' in page
    assert "Winter Dragon checks for you" in page


def test_the_status_waits_then_sends_the_browser_to_a_success_box(
    member: TestClient,
    bind: Engine,
    riot: FakeRiotClient,
) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "Frost#EUW"})
    challenge = _challenge(bind)
    assert member.get(STATUS).status_code == 204

    riot.set_icon(PUUID, challenge.icon_id)
    with Session(bind) as session:
        linked = link(session, MEMBER_ID, challenge.connected, ProvenBy.ICON_CHALLENGE)
        session.delete(session.get(IconChallenge, challenge.id))
        session.commit()
        linked_id = linked.id

    answer = member.get(STATUS)
    assert answer.headers["HX-Redirect"] == f"{PAGE}/linked/{linked_id}"
    page = member.get(f"{PAGE}/linked/{linked_id}").text
    assert 'class="field-success"' in page
    assert "Linked Frost#EUW" in page


def test_a_gone_challenge_reloads_the_page(member: TestClient, bind: Engine, clock: type[Clock]) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "Frost#EUW"})
    clock.now = NOW + timedelta(minutes=16)

    assert member.get(STATUS).headers["HX-Refresh"] == "true"


def test_while_trust_is_on_a_typed_riot_id_links_at_once(member: TestClient, bind: Engine) -> None:
    with Session(bind) as session:
        trust_until(session, NOW + timedelta(hours=2), 9)
        session.commit()
    assert "trusts typed Riot IDs" in member.get(PAGE).text

    page = member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "frost#euw"}).text

    assert _linked(bind) == [(PUUID, ProvenBy.TRUSTED)]
    assert "Linked Frost#EUW" in page
    with Session(bind) as session:
        assert session.exec(select(IconChallenge)).all() == []


def test_someone_elses_link_shows_no_success_box(member: TestClient) -> None:
    assert 'class="field-success"' not in member.get(f"{PAGE}/linked/999").text


def test_a_failed_check_says_why(member: TestClient, bind: Engine) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "Frost#EUW"})
    challenge = _challenge(bind)
    answer = member.post(f"{PAGE}/challenge/{challenge.id}/check", data={"csrf_token": _csrf(member)})
    assert answer.status_code == 422
    assert "still wears another icon" in answer.text
    assert f"Set {escape(icon_name(challenge.icon_id))}" in answer.text
    assert _linked(bind) == []


def test_an_expired_challenge_is_refused(member: TestClient, bind: Engine, riot: FakeRiotClient, clock: type[Clock]) -> None:
    member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": "Frost#EUW"})
    challenge = _challenge(bind)
    riot.set_icon(PUUID, challenge.icon_id)
    clock.now = NOW + timedelta(minutes=11)
    answer = member.post(f"{PAGE}/challenge/{challenge.id}/check", data={"csrf_token": _csrf(member)})
    assert "expired" in answer.text
    assert _linked(bind) == []


@pytest.mark.parametrize(("riot_id", "message"), [("no tag", "Name#TAG"), ("Nobody#0000", "No Riot account goes by")])
def test_a_challenge_for_a_bad_riot_id_is_refused(member: TestClient, bind: Engine, riot_id: str, message: str) -> None:
    answer = member.post(f"{PAGE}/challenge", data={"csrf_token": _csrf(member), "riot_id": riot_id})
    assert answer.status_code == 422
    assert message in answer.text
    with Session(bind) as session:
        assert session.exec(select(IconChallenge)).all() == []


# --- Unlinking --------------------------------------------------------------------------------------------------------


def test_unlinking_removes_the_account(member: TestClient, bind: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"))
    member.post(f"{PAGE}/discord/link", data={"csrf_token": _csrf(member), "puuid": [PUUID]})
    with Session(bind) as session:
        linked_id = session.exec(select(LinkedAccount)).one().id

    member.post(f"{PAGE}/{linked_id}/unlink", data={"csrf_token": _csrf(member)})

    assert _linked(bind) == []
    assert "No Riot accounts linked yet." in member.get(PAGE).text


def test_the_member_turns_the_collection_of_their_pair_results_off_and_on(member: TestClient, bind: Engine) -> None:
    from winter_dragon.cogs.clash.pairs import opted_out  # noqa: PLC0415

    assert "Turn collection off" in member.get(PAGE).text

    member.post(f"{PAGE}/collection/off", data={"csrf_token": _csrf(member)})

    with Session(bind) as session:
        assert opted_out(session) == {MEMBER_ID}
    assert "Turn collection on" in member.get(PAGE).text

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

    _share(member, monkeypatch, _connection(PUUID, "Frost#EUW"))
    member.post(f"{PAGE}/discord/link", data={"csrf_token": _csrf(member), "puuid": [PUUID]})
    monkeypatch.setattr(ApplicationOwners, "value", frozenset({Snowflake(MEMBER_ID)}))
    token = _csrf(member)

    answer = member.post("/bot/riot-deletions", data={"csrf_token": token, "identifiers": f"{PUUID}\nunknown-one"})

    assert "Purged 1 linked account of 1 member." in answer.text
    assert "1 of 2 identifiers matched no linked account." in answer.text
    assert PUUID not in answer.text
    assert _linked(bind) == []
