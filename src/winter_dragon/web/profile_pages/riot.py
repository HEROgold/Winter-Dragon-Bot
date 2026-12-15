"""The Profile's Riot accounts page: link a Riot account through Discord or an icon challenge, and unlink one.

Linking through Discord is a second OAuth2 round trip, apart from signing in, that asks for the ``connections`` scope.
Its callback, ``/profile/riot/discord/callback`` under the dashboard's public URL, must be one of the application's
OAuth2 redirects in the Discord developer portal. The accounts it finds wait in the session until the member picks
which to link.
"""

from dataclasses import dataclass
lazy import secrets
lazy from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Form
from pydantic import TypeAdapter
lazy from fastapi import Request, status
lazy from fastapi.responses import RedirectResponse
lazy from sqlmodel import Session
lazy from starlette.responses import Response  # noqa: TC002 - FastAPI resolves route annotations at runtime
lazy from wd_errors import Refused
lazy from wd_types.clock import utc_now

# FOUND is built when the module loads, so ConnectedAccount can't be lazy.
from winter_dragon.cogs.riot.linking import ConnectedAccount
lazy from winter_dragon.cogs.clash.pairs import opt_in, opt_out, opted_out
lazy from winter_dragon.cogs.riot.client import RiotApi
lazy from winter_dragon.cogs.riot.linking import (
    LINKING_PAGE,
    LinkedAccount,
    LinkingSettings,
    ProvenBy,
    check_challenge,
    connected_accounts,
    icon_name,
    link,
    linked_accounts,
    open_challenges,
    purge_expired_challenges,
    start_challenge,
    unlink,
)
lazy from winter_dragon.cogs.riot.routing import RiotId
lazy from winter_dragon.cogs.riot.settings import riot_ready
lazy from winter_dragon.web.accounts import SignedIn, checked_csrf, visitor_zone
lazy from winter_dragon.web.discord_oauth import connections_authorization_url, read_connections
lazy from winter_dragon.web.profile import ProfileContext, has_rows, profile_page, render_profile_page
lazy from winter_dragon.web.profile import router as profile_router
lazy from winter_dragon.web.responses import Database, render, see_other


if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy import Engine
    from zoneinfo import ZoneInfo

    from winter_dragon.cogs.riot.linking import IconChallenge
    from winter_dragon.web.accounts import Account


router = APIRouter()
PATH = LINKING_PAGE
"""The page's URL."""
SLUG = PATH.removeprefix(f"{profile_router.prefix}/")
"""The page's path segment under the Profile."""
DISCORD_PATH = f"{PATH}/discord"
"""Where Link with Discord starts."""
CALLBACK_PATH = f"{DISCORD_PATH}/callback"
"""Where Discord sends the browser back to after the member shared their connections."""
STATE_KEY = "riot_oauth_state"
"""The session key holding the OAuth2 ``state`` of a connections request in progress."""
FOUND_KEY = "riot_found"
"""The session key holding the accounts read from the member's Riot connections, until they pick which to link."""
FOUND = TypeAdapter(list[ConnectedAccount])
"""Reads and writes the accounts kept under :data:`FOUND_KEY`."""
CONNECTIONS_HELP = "https://support.discord.com/hc/en-us/articles/8063233404823"
"""Discord's help page on connecting accounts to a Discord profile."""


def riot_api(request: Request) -> RiotApi:
    """Return the Riot API the app was created with; a FastAPI dependency."""
    return request.app.state.riot


Riot = Annotated[RiotApi, Depends(riot_api)]
"""The Riot API the app was created with, as a route parameter's annotation."""


@dataclass(frozen=True)
class ChallengeRow:
    """One open icon challenge on the page, with its expiry in the visitor's zone."""

    challenge: IconChallenge
    zone: ZoneInfo

    @property
    def expires(self) -> datetime:
        """When the challenge expires, in the visitor's zone."""
        return self.challenge.expires_at.astimezone(self.zone)

    @property
    def icon_url(self) -> str:
        """The picture of the icon to set, from Riot's Data Dragon."""
        return LinkingSettings.icon_url.format(icon=self.challenge.icon_id)

    @property
    def icon_name(self) -> str:
        """The name the League client shows for the icon to set."""
        return icon_name(self.challenge.icon_id)


def _found(request: Request) -> list[ConnectedAccount]:
    """Return the accounts waiting in the session to be linked."""
    return FOUND.validate_python(request.session.get(FOUND_KEY) or [])


def _remember_found(request: Request, found: list[ConnectedAccount]) -> None:
    """Keep ``found`` in the session, for the member to pick from."""
    request.session[FOUND_KEY] = FOUND.dump_python(found, mode="json")


def _context(  # noqa: PLR0913 - the page context takes the form's state as well as the member's
    bind: Engine,
    user_id: int,
    zone: ZoneInfo,
    now: datetime,
    *,
    found: list[ConnectedAccount] | None = None,
    error: str | None = None,
    riot_id: str = "",
) -> dict[str, object]:
    """Return the template context of the Riot accounts page for the member ``user_id``."""
    with Session(bind) as session:
        linked = list(linked_accounts(session, user_id))
        challenges = [ChallengeRow(row, zone) for row in open_challenges(session, user_id, now)]
        collecting = user_id not in opted_out(session)
    linked_puuids = {row.puuid for row in linked}
    # The Riot ID side opens while a challenge waits or the typed ID was refused; accounts found through Discord win.
    riot_id_first = found is None and bool(challenges or riot_id)
    return {
        "link_method": "riot-id" if riot_id_first else "discord",
        "linked": linked,
        "collecting": collecting,
        "challenges": challenges,
        "found": None if found is None else [account for account in found if account.puuid not in linked_puuids],
        "error": error,
        "riot_id": riot_id,
        "discord_path": DISCORD_PATH,
        "connections_help": CONNECTIONS_HELP,
        "challenge_minutes": LinkingSettings.challenge_minutes,
    }


@profile_page(
    slug=SLUG,
    title="Riot accounts",
    template="profile/riot.html",
    router=router,
    used=has_rows(LinkedAccount),
    available=riot_ready,
)
def riot_accounts(context: ProfileContext) -> dict[str, object]:
    """Return the page's context: the member's linked accounts and open icon challenges."""
    return _context(context.bind, int(context.member_id), context.zone, utc_now())


def _respond(  # noqa: PLR0913 - the form's state is part of what's rendered
    request: Request,
    account: Account,
    bind: Engine,
    *,
    found: list[ConnectedAccount] | None = None,
    error: str | None = None,
    riot_id: str = "",
    status_code: int = status.HTTP_200_OK,
) -> Response:
    """Render the Riot accounts page, with accounts found through Discord or an error when given."""
    context = _context(bind, int(account.id), visitor_zone(request), utc_now(), found=found, error=error, riot_id=riot_id)
    return render_profile_page(request, SLUG, context, status_code=status_code)


@router.get("/discord")
def to_discord(request: Request, _: SignedIn) -> Response:
    """Send the member to Discord to share their connections."""
    state = request.session[STATE_KEY] = secrets.token_urlsafe(32)
    return RedirectResponse(connections_authorization_url(state, CALLBACK_PATH), status_code=status.HTTP_302_FOUND)


@router.get("/discord/callback")
async def from_discord(  # noqa: PLR0913 - the callback's query parameters
    request: Request,
    account: SignedIn,
    bind: Database,
    riot: Riot,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> Response:
    """Read the Riot connections of the member who granted ``code``, and show the accounts behind them to pick from."""
    expected = request.session.pop(STATE_KEY, None)
    if error is not None or code is None or state is None or expected is None or not secrets.compare_digest(state, expected):
        return _respond(request, account, bind, error="Sharing your connections was cancelled, or took too long. Try again.")
    connected = await read_connections(code, CALLBACK_PATH)
    if connected is None:
        message = "Discord didn't share your connections. Try again in a moment."
        return render(request, "error.html", status_code=status.HTTP_502_BAD_GATEWAY, message=message)
    if int(connected.user_id) != int(account.id):
        message = "You shared the connections of another Discord account. Sign in to Discord as yourself and try again."
        return _respond(request, account, bind, error=message, status_code=status.HTTP_403_FORBIDDEN)
    try:
        found = await connected_accounts(riot, connected.connections)
    except Refused as refused:
        return _respond(request, account, bind, error=refused.message, status_code=status.HTTP_502_BAD_GATEWAY)
    _remember_found(request, found)
    return _respond(request, account, bind, found=found)


@router.post("/discord/link", dependencies=[Depends(checked_csrf)])
def link_found(
    request: Request,
    account: SignedIn,
    bind: Database,
    puuid: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """Link the ticked accounts among those found through Discord; others are ignored."""
    picked = set(puuid or [])
    found = _found(request)
    request.session.pop(FOUND_KEY, None)
    with Session(bind) as session:
        for connected in found:
            if connected.puuid in picked:
                link(session, int(account.id), connected, ProvenBy.DISCORD_CONNECTION)
        session.commit()
    return see_other(PATH)


@router.post("/challenge", dependencies=[Depends(checked_csrf)])
async def new_challenge(
    request: Request,
    account: SignedIn,
    bind: Database,
    riot: Riot,
    riot_id: Annotated[str, Form()] = "",
) -> Response:
    """Open an icon challenge for the account going by the typed Riot ID."""
    parsed = RiotId.parse(riot_id)
    if parsed is None:
        message = "Type your Riot ID as Name#TAG."
        return _respond(
            request,
            account,
            bind,
            error=message,
            riot_id=riot_id,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    now = utc_now()
    with Session(bind) as session:
        purge_expired_challenges(session, now)
        try:
            await start_challenge(session, riot, int(account.id), parsed, now)
        except Refused as refused:
            session.commit()
            return _respond(
                request,
                account,
                bind,
                error=refused.message,
                riot_id=riot_id,
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        session.commit()
    return see_other(PATH)


@router.post("/challenge/{challenge_id}/check", dependencies=[Depends(checked_csrf)])
async def check_icon(
    request: Request,
    challenge_id: int,
    account: SignedIn,
    bind: Database,
    riot: Riot,
) -> Response:
    """Link the challenge's account if it wears the challenge's icon now, or say why not."""
    with Session(bind) as session:
        try:
            await check_challenge(session, riot, int(account.id), challenge_id, utc_now())
        except Refused as refused:
            session.commit()
            return _respond(request, account, bind, error=refused.message, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)
        session.commit()
    return see_other(PATH)


@router.post("/{linked_id}/unlink", dependencies=[Depends(checked_csrf)])
def unlink_account(linked_id: int, account: SignedIn, bind: Database) -> Response:
    """Unlink the member's linked account ``linked_id``; someone else's, or one already gone, is left be."""
    with Session(bind) as session:
        unlink(session, int(account.id), linked_id)
        session.commit()
    return see_other(PATH)


@router.post("/collection/{choice}", dependencies=[Depends(checked_csrf)])
def choose_collection(choice: str, account: SignedIn, bind: Database) -> Response:
    """Turn the collection of the member's pair results off (``off``) or on (``on``); any other choice is left be."""
    with Session(bind) as session:
        if choice == "off":
            opt_out(session, int(account.id))
        elif choice == "on":
            opt_in(session, int(account.id))
        session.commit()
    return see_other(PATH)
