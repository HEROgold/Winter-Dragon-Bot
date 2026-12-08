"""The Profile's Riot accounts page: link a Riot account by its Riot ID, unlink one, and turn pair-result collection off."""

lazy from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Form
lazy from fastapi import Request, status
lazy from sqlmodel import Session
lazy from starlette.responses import Response  # noqa: TC002 - FastAPI resolves route annotations at runtime
lazy from wd_errors import Refused

lazy from winter_dragon.cogs.clash.pairs import opt_in, opt_out, opted_out
lazy from winter_dragon.cogs.riot.client import RiotApi
lazy from winter_dragon.cogs.riot.linking import LINKING_PAGE, LinkedAccount, link_riot_id, linked_accounts, unlink
lazy from winter_dragon.cogs.riot.routing import RiotId
lazy from winter_dragon.web.accounts import SignedIn, checked_csrf
lazy from winter_dragon.web.profile import ProfileContext, has_rows, profile_page, render_profile_page
lazy from winter_dragon.web.profile import router as profile_router
lazy from winter_dragon.web.responses import Database, see_other


if TYPE_CHECKING:
    from sqlalchemy import Engine

    from winter_dragon.web.accounts import Account


router = APIRouter()
PATH = LINKING_PAGE
"""The page's URL."""
SLUG = PATH.removeprefix(f"{profile_router.prefix}/")
"""The page's path segment under the Profile."""


def riot_api(request: Request) -> RiotApi:
    """Return the Riot API the app was created with; a FastAPI dependency."""
    return request.app.state.riot


Riot = Annotated[RiotApi, Depends(riot_api)]
"""The Riot API the app was created with, as a route parameter's annotation."""


def _context(bind: Engine, user_id: int, *, error: str | None = None, riot_id: str = "") -> dict[str, object]:
    """Return the template context of the Riot accounts page for the member ``user_id``."""
    with Session(bind) as session:
        linked = list(linked_accounts(session, user_id))
        collecting = user_id not in opted_out(session)
    return {"linked": linked, "collecting": collecting, "error": error, "riot_id": riot_id}


@profile_page(slug=SLUG, title="Riot accounts", template="profile/riot.html", router=router, used=has_rows(LinkedAccount))
def riot_accounts(context: ProfileContext) -> dict[str, object]:
    """Return the page's context: the member's linked accounts."""
    return _context(context.bind, int(context.member_id))


def _refused(request: Request, account: Account, bind: Engine, message: str, riot_id: str) -> Response:
    """Render the page with ``message`` above the form, which keeps the typed ``riot_id``."""
    context = _context(bind, int(account.id), error=message, riot_id=riot_id)
    return render_profile_page(request, SLUG, context, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


@router.post("/link", dependencies=[Depends(checked_csrf)])
async def link_account(
    request: Request,
    account: SignedIn,
    bind: Database,
    riot: Riot,
    riot_id: Annotated[str, Form()] = "",
) -> Response:
    """Link the account going by the typed Riot ID, or say why not."""
    parsed = RiotId.parse(riot_id)
    if parsed is None:
        return _refused(request, account, bind, "Type your Riot ID as Name#TAG.", riot_id)
    with Session(bind) as session:
        try:
            await link_riot_id(session, riot, int(account.id), parsed)
        except Refused as refused:
            return _refused(request, account, bind, refused.message, riot_id)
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
