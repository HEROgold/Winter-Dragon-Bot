"""An account a user connected to Discord (https://docs.discord.com/developers/resources/user#connection-object)."""

from wd_discord.models import DiscordModel


class Connection(DiscordModel):
    """One item of ``GET /users/@me/connections``; needs the ``connections`` OAuth2 scope."""

    id: str
    """ID of the connection account."""
    name: str
    """The username of the connection account."""
    type: str
    """The service of this connection, such as ``riotgames`` or ``steam``; kept as a string so new services validate."""
    revoked: bool = False
    """Whether the connection is revoked."""
    verified: bool
    """Whether the connection is verified."""
    friend_sync: bool
    """Whether friend sync is enabled for this connection."""
    show_activity: bool
    """Whether activities related to this connection will be shown in presence updates."""
    two_way_link: bool
    """Whether this connection has a corresponding third party OAuth2 token."""
    visibility: int
    """Visibility of this connection: 0 visible only to the user, 1 visible to everyone."""
