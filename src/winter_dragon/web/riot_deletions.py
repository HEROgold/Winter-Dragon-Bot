"""The owners' page for Riot's deletion requests: paste the list of account identifiers Riot sent, and the bot purges them."""

lazy from typing import Annotated

from fastapi import APIRouter, Depends, Form
lazy from fastapi import Request
lazy from starlette.responses import Response  # noqa: TC002 - FastAPI resolves route annotations at runtime
lazy from wd_types.clock import utc_now

lazy from winter_dragon.cogs.clash.riot_deletions import RiotDeletions, parse_identifiers
lazy from winter_dragon.web.accounts import BotOwner, checked_csrf
lazy from winter_dragon.web.responses import Database, render


router = APIRouter()
PATH = "/bot/riot-deletions"
"""The page's URL."""


@router.get(PATH)
def riot_deletions_page(request: Request, _: BotOwner) -> Response:
    """Show the form that takes the list of identifiers."""
    return render(request, "bot/riot_deletions.html", report=None)


@router.post(PATH, dependencies=[Depends(checked_csrf)])
def purge_riot_identifiers(
    request: Request,
    _: BotOwner,
    bind: Database,
    identifiers: Annotated[str, Form()] = "",
) -> Response:
    """Purge the linked accounts the list names, and show how many matched; the page repeats no identifier."""
    report = RiotDeletions(bind).purge(parse_identifiers(identifiers), utc_now())
    return render(request, "bot/riot_deletions.html", report=report)
