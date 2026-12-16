"""The thread under a Clash's board, where the bot tells teams what concerns them without filling the channel."""

lazy from typing import TYPE_CHECKING

lazy from herogold.log import LoggerMixin
lazy from wd_discord import is_network_error
lazy from wd_discord.errors import ApiResponseError
lazy from wd_discord.resources.channel import ThreadArchiveMinutes


if TYPE_CHECKING:
    lazy from collections.abc import Sequence

    lazy from wd_discord.client import Client
    lazy from wd_discord.components import ActionRow

    lazy from .registration import ClashRegistration

REASON = "Clash registration"
"""The audit log reason of starting a board's thread."""


class BoardThread(LoggerMixin):
    """Writes in the thread of one board, which the first message starts.

    A message's thread has the message's own ID, so nothing has to be remembered about it. Where the bot can't start or
    write in a thread, it replies to the board in the channel.
    """

    def __init__(self, client: Client, registration: ClashRegistration, title: str) -> None:
        """Write through ``client`` under the board of ``registration``, in a thread called ``title``."""
        self.client = client
        self.board = client.channels.partial(registration.channel_id).message(registration.message_id)
        self.thread = client.channels.partial(registration.message_id)
        self.title = title

    async def say(self, content: str, components: Sequence[ActionRow] = ()) -> None:
        """Write ``content`` in the thread, with ``components`` under it; a failure is logged."""
        shown = list(components) or None
        sent = await self.thread.send(content, components=shown)
        if isinstance(sent, ApiResponseError) and sent.unknown_resource:
            started = await self.board.start_thread(self.title, auto_archive=ThreadArchiveMinutes.WEEK, reason=REASON)
            sent = started if is_network_error(started) else await started.send(content, components=shown)
        if is_network_error(sent):
            sent = await self.board.reply(content, components=shown)
        if is_network_error(sent):
            self.logger.warning(t"Could not write under the {self.title} board {self.board.id}: {sent}")
