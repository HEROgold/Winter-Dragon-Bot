"""Signing in with Discord: the OAuth2 authorization code grant, used only to learn who is signing in.

The access token is revoked as soon as the user and their guilds are known; the dashboard keeps nothing but the
signed-in account in its session cookie (https://docs.discord.com/developers/topics/oauth2#authorization-code-grant).
The guilds are only used to decide which cards the member may open, and live in memory (ADR 0006).
"""

from dataclasses import dataclass
lazy from typing import TYPE_CHECKING
lazy from urllib.parse import urlencode

from wd_discord.authenticate import URL
lazy from wd_bot.application import ApplicationId
lazy from wd_config.discord import URLS
lazy from wd_discord import Client, Token, TokenType, is_network_error
lazy from wd_discord.authenticate import client_credentials
lazy from wd_discord.log import get_logger
lazy from wd_discord.oauth import OAuthScopes, exchange_code, revoke_token

lazy from winter_dragon.web.settings import DashboardSettings


if TYPE_CHECKING:
    from wd_discord.entities.user import UserConnection
    from wd_discord.resources.user.user import User
    from wd_discord.snowflake import Snowflake


CALLBACK_PATH = "/auth/discord/callback"
"""Where Discord sends the browser back to after the user authorizes the dashboard."""

SCOPES = f"{OAuthScopes.IDENTIFY} {OAuthScopes.GUILDS}"
"""What the dashboard asks for: who the member is, and which guilds they are in."""

CONNECTIONS_SCOPES = f"{OAuthScopes.IDENTIFY} {OAuthScopes.CONNECTIONS}"
"""What linking a Riot account through Discord asks for: who the member is, and the accounts they connected."""

logger = get_logger(__name__)


@dataclass(frozen=True)
class Granted:
    """What signing in learned: the member, and every guild they are in (empty if Discord wouldn't say)."""

    user: User
    guild_ids: frozenset[Snowflake]


@dataclass(frozen=True)
class Connected:
    """What reading a member's connections learned: who granted it, and the accounts they connected to Discord."""

    user_id: Snowflake
    connections: tuple[UserConnection, ...]


def redirect_uri() -> URL:
    """Return the callback URL Discord redirects to, under :attr:`DashboardSettings.public_url`."""
    return URL(f"{DashboardSettings.public_url.rstrip('/')}{CALLBACK_PATH}")


def authorization_url(state: str, *, silent: bool = True) -> URL:
    """Return the Discord page asking the user to sign in, which sends ``state`` back to the callback.

    A ``silent`` request (``prompt=none``) skips the consent page for a member who already approved the dashboard, and
    comes back with an error otherwise.
    """
    return _authorize(state, SCOPES, redirect_uri(), prompt="none" if silent else "consent")


def _authorize(state: str, scopes: str, redirect: URL, *, prompt: str) -> URL:
    """Return the Discord page asking the user to grant ``scopes``, which sends ``state`` back to ``redirect``."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": ApplicationId.get(),
            "scope": scopes,
            "state": state,
            "redirect_uri": redirect,
            "prompt": prompt,
        },
    )
    return URL(f"{URLS().oauth2_authorize}?{query}")


def connections_redirect_uri(path: str) -> URL:
    """Return the callback URL at ``path`` under :attr:`DashboardSettings.public_url`, for reading connections."""
    return URL(f"{DashboardSettings.public_url.rstrip('/')}{path}")


def connections_authorization_url(state: str, path: str) -> URL:
    """Return the Discord page asking the member to share their connections, which sends ``state`` back to ``path``.

    Always shows the consent page, so the member sees that the dashboard asks for their connections.
    """
    return _authorize(state, CONNECTIONS_SCOPES, connections_redirect_uri(path), prompt="consent")


async def read_connections(code: str, path: str) -> Connected | None:
    """Return who authorized ``code`` at the callback ``path`` and the accounts they connected; ``None`` when Discord refused.

    Exchanges ``code`` for an access token, reads the user and their connections, then revokes the token at once, as
    signing in does (ADR 0006); the token is never stored.
    """
    credentials = client_credentials(ApplicationId.get(), Token(DashboardSettings.client_secret))
    async with Client(credentials, token_type=TokenType.BASIC) as application:
        granted = await exchange_code(application, code, connections_redirect_uri(path))
        if is_network_error(granted):
            logger.warning(t"Discord refused the OAuth2 code exchange for connections: {granted}")
            return None
        async with Client(granted.access_token, token_type=TokenType.BEARER) as user:
            me = await user.users.me()
            connections = await user.users.connections()
        await revoke_token(application, granted.access_token)
    if is_network_error(me) or is_network_error(connections):
        logger.warning(t"Couldn't read the connections of a member: {me if is_network_error(me) else connections}")
        return None
    return Connected(me.id, tuple(connections))


async def signed_in_user(code: str) -> Granted | None:
    """Return the Discord user who authorized the dashboard with ``code``, and their guilds; ``None`` when Discord refused it.

    Exchanges ``code`` for an access token, reads the user it belongs to and their guilds, then revokes the token.
    A failure to list the guilds still signs the member in, with no guilds.
    """
    credentials = client_credentials(ApplicationId.get(), Token(DashboardSettings.client_secret))
    async with Client(credentials, token_type=TokenType.BASIC) as application:
        granted = await exchange_code(application, code, redirect_uri())
        if is_network_error(granted):
            logger.warning(t"Discord refused the OAuth2 code exchange: {granted}")
            return None
        async with Client(granted.access_token, token_type=TokenType.BEARER) as user:
            me = await user.users.me()
            guilds = await user.users.guilds()
        await revoke_token(application, granted.access_token)
    if is_network_error(me):
        return None
    if is_network_error(guilds):
        logger.warning(t"Couldn't read the guilds of {me.id} while signing in: {guilds}")
        return Granted(me.model, frozenset())
    return Granted(me.model, frozenset(guild.id for guild in guilds))
