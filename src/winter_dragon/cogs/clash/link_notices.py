"""Telling members about the Riot accounts they linked, as a follow-up to their /clash link.

Every link leaves a :class:`~winter_dragon.cogs.riot.linking.LinkNotice`, wherever it was made. The bot reads the
pending ones; a member who ran /clash link within :data:`FOLLOW_UP_MINUTES` hears it there. The bot never DMs, so
anyone else sees the link only on the dashboard.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
lazy from typing import TYPE_CHECKING

lazy from winter_dragon.config import CogConfig
lazy from winter_dragon.ui import Tone, block, card


if TYPE_CHECKING:
    lazy from wd_discord import CommandInteraction
    lazy from wd_discord.components import Container

    lazy from winter_dragon.cogs.riot.linking import LinkNotice


FOLLOW_UP_MINUTES = 14
"""Minutes after /clash link that the bot follows up on it; Discord keeps an interaction's token for 15."""


class NoticeSettings:
    """Settings for telling members about their links, in their ``cogs.ini`` section."""

    sweep_seconds = CogConfig(60)
    """Most seconds between reads of pending notices; on Postgres a new link wakes the bot sooner."""


@dataclass(frozen=True)
class LinkCommand:
    """A member's /clash link, which the bot can follow up on for a while."""

    interaction: CommandInteraction
    at: datetime

    def answerable(self, now: datetime) -> bool:
        """Whether Discord still takes a follow-up to it at ``now``."""
        return now - self.at < timedelta(minutes=FOLLOW_UP_MINUTES)


def linked_card(notice: LinkNotice) -> Container:
    """Return the card telling the member which account they linked, where it plays and how they proved it."""
    text = (
        f"You linked **{notice.riot_id}** ({notice.platform.label}), proven by {notice.proven_by.label.lower()}. "
        "Clash and Ranked tracking follow it now."
    )
    return card(Tone.WAIT, block("## Riot account linked", text))
