"""Cards: one dashboard page per Discord user, channel, role or guild, linked to from reference links.

Who may open a card, and what it shows, is decided by :class:`winter_dragon.web.card_access.CardAccess`; these routes
only start it and render its answer. The guilds the viewer shares with the bot come from sign-in (ADR 0006); when they
are missing or stale, the card sends the viewer through a silent sign-in and back.
"""

lazy from typing import TYPE_CHECKING
lazy from urllib.parse import quote

from fastapi import APIRouter, Depends
lazy from fastapi import Request, status
lazy from starlette.responses import Response
lazy from wd_discord.snowflake import Snowflake

lazy from winter_dragon.web.accounts import SignedIn, session_id, signed_in
lazy from winter_dragon.web.card_access import Card, CardAccess, Refusal
lazy from winter_dragon.web.responses import Database, render, see_other


if TYPE_CHECKING:
    from sqlalchemy import Engine

    from winter_dragon.web.accounts import Account
    from winter_dragon.web.discord_lookup import DiscordLookup


router = APIRouter(prefix="/cards", dependencies=[Depends(signed_in)])

LOGIN_PATH = "/auth/discord/login"


def _notice(request: Request, status_code: int, message: str) -> Response:
    """Render the page that stands in for a card that can't be shown."""
    return render(request, "cards/notice.html", status_code=status_code, message=message)


def _open(request: Request, account: Account, bind: Engine) -> CardAccess | Response:
    """Return the viewer's card access, or the response to give instead: a silent sign-in when the guilds are stale."""
    lookup: DiscordLookup | None = request.app.state.lookup
    if lookup is None:
        return _notice(
            request,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Cards need the bot's Discord token, which this dashboard doesn't have.",
        )
    guilds = request.app.state.shared_guilds.current(session_id(request))
    if guilds is None:
        return see_other(f"{LOGIN_PATH}?next={quote(request.url.path)}")
    return CardAccess(lookup, guilds, account.id, bind)


def _show(request: Request, outcome: Card | Refusal) -> Response:
    """Render the card, or the notice that stands in for it."""
    if isinstance(outcome, Refusal):
        return _notice(request, outcome.status_code, outcome.message)
    return render(request, "cards/card.html", card=outcome)


@router.get("/user/{user_id}")
async def user_card(request: Request, user_id: int, account: SignedIn, bind: Database) -> Response:
    """Show a user's card."""
    if isinstance((access := _open(request, account, bind)), Response):
        return access
    return _show(request, await access.user(Snowflake(user_id)))


@router.get("/guild/{guild_id}")
async def guild_card(request: Request, guild_id: int, account: SignedIn, bind: Database) -> Response:
    """Show a guild's card."""
    if isinstance((access := _open(request, account, bind)), Response):
        return access
    return _show(request, await access.guild(Snowflake(guild_id)))


@router.get("/role/{guild_id}/{role_id}")
async def role_card(request: Request, guild_id: int, role_id: int, account: SignedIn, bind: Database) -> Response:
    """Show a role's card."""
    if isinstance((access := _open(request, account, bind)), Response):
        return access
    return _show(request, await access.role(Snowflake(guild_id), Snowflake(role_id)))


@router.get("/channel/{channel_id}")
async def channel_card(request: Request, channel_id: int, account: SignedIn, bind: Database) -> Response:
    """Show a channel's card."""
    if isinstance((access := _open(request, account, bind)), Response):
        return access
    return _show(request, await access.channel(Snowflake(channel_id)))
