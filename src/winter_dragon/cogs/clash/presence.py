"""Whether a Clash's message is still in Discord: a Clash whose message was deleted is abandoned, until it is reposted.

Everything the bot does for an abandoned Clash stops, and its Discord events are deleted. Its answers are kept, and it
changes nobody's bench count. Reposting sends the message again and takes up the Clash where it stopped.
"""

lazy from dataclasses import dataclass
lazy from typing import TYPE_CHECKING

lazy from herogold.log import LoggerMixin
lazy from sqlmodel import Session, col
lazy from wd_db.extension.lifecycle import alive, soft_delete
lazy from wd_discord.client import is_gone
lazy from wd_discord.errors import ApiResponseError
lazy from wd_discord.snowflake import Snowflake
lazy from wd_errors import Refused

lazy from .registration import ClashRegistration, is_abandoned, registration_of, stored_registration
lazy from .schedule import ClashPost, clash_of, post_of, stored_post
lazy from .settings import Posting, settings_of


if TYPE_CHECKING:
    lazy from collections.abc import Collection
    lazy from datetime import datetime

    lazy from sqlalchemy import Connection, Engine
    lazy from wd_discord.client import Client

    lazy from .announce import Announcer
    lazy from .registrar import Registrar
    lazy from .schedule import Clash


REASON = "Clash reposted"
"""The audit log reason of removing the message a Clash was posted as before."""


def posted_clashes(session: Session, guild_id: Snowflake, now: datetime) -> list[Clash]:
    """Return the Clashes the guild has or had a message about and that aren't over at ``now``, earliest first."""
    rows = (
        *session.exec(alive(ClashRegistration).where(ClashRegistration.guild_id == int(guild_id))),
        *session.exec(alive(ClashPost).where(ClashPost.guild_id == int(guild_id))),
    )
    found = [clash_of(session, day_id) for day_id in {row.first_day_id for row in rows}]
    return sorted(
        (clash for clash in found if clash is not None and clash.ends_at > now),
        key=lambda clash: clash.first.starts_at,
    )


def abandon(session: Session, message_ids: Collection[int], now: datetime) -> list[tuple[Snowflake, Clash]]:
    """Mark what was posted as ``message_ids`` abandoned; return the Clashes that stopped, each with its guild.

    A Clash that is over at ``now`` is left as it is, so tidying up old messages changes nobody's bench count.
    """
    stopped: list[tuple[Snowflake, Clash]] = []
    for model in (ClashRegistration, ClashPost):
        for row in session.exec(alive(model).where(col(model.message_id).in_(message_ids), ~col(model.abandoned))):
            clash = clash_of(session, row.first_day_id)
            if clash is None or clash.ends_at <= now:
                continue
            guild_id = Snowflake(row.guild_id)
            row.abandoned = True
            session.add(row)
            post = stored_post(session, guild_id, clash)
            if model is ClashRegistration and post is not None:
                post.abandoned = True
                session.add(post)
            session.flush()
            if is_abandoned(session, guild_id, clash):
                stopped.append((guild_id, clash))
    return stopped


@dataclass
class ClashPresence(LoggerMixin):
    """Abandons the Clashes whose message was deleted, and posts them again when asked."""

    client: Client
    bind: Engine | Connection
    announcer: Announcer
    """What sends a Clash's plain post and keeps its Discord events."""

    async def check(self, guild_id: Snowflake, now: datetime) -> None:
        """Abandon each of the guild's Clashes whose message is gone, as one deleted while the bot was offline is.

        A message the bot can't read for another reason, such as a lost permission, abandons nothing.
        """
        with Session(self.bind) as session:
            clashes = posted_clashes(session, guild_id, now)
            messages = [
                (each.channel_id, each.message_id)
                for clash in clashes
                for each in (registration_of(session, guild_id, clash), post_of(session, guild_id, clash))
                if each is not None
            ]
            abandoned = [clash for clash in clashes if is_abandoned(session, guild_id, clash)]
            session.expunge_all()
        for clash in abandoned:
            await self.announcer.remove_events(guild_id, clash)
        gone = set()
        for channel_id, message_id in messages:
            found = await self.client.channels.partial(channel_id).message(message_id).fetch()
            if isinstance(found, ApiResponseError) and found.unknown_resource:
                gone.add(message_id)
        await self.messages_deleted(gone, now)

    async def messages_deleted(self, message_ids: Collection[int], now: datetime) -> None:
        """Abandon the Clashes that aren't over yet and whose message is among ``message_ids``.

        Deleting a board abandons its Clash, also when an older plain post is still there.
        """
        if not message_ids:
            return
        with Session(self.bind, expire_on_commit=False) as session:
            stopped = abandon(session, message_ids, now)
            session.commit()
            session.expunge_all()
        for guild_id, clash in stopped:
            self.logger.info(t"The {clash.title} message in guild {guild_id} was deleted, so that Clash is abandoned")
            await self.announcer.remove_events(guild_id, clash)

    def repostable(self, guild_id: Snowflake, now: datetime) -> list[Clash]:
        """Return the Clashes the guild can repost: those it had a message about that aren't over or cancelled.

        Raises:
            Refused: there are none, the guild posts nothing about Clashes, or it set no channel for them.

        """
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            clashes = [clash for clash in posted_clashes(session, guild_id, now) if not clash.cancelled]
            session.expunge_all()
        if not clashes:
            msg = "There is no posted Clash to repost. The bot posts the next one by itself once Riot lists it."
            raise Refused(msg)
        if settings.posting is Posting.OFF and not settings.posts_board:
            msg = "Turn on Clash posts first, so the bot knows what to post."
            raise Refused(msg)
        if settings.channel_id is None:
            msg = "Set a Clash channel first, so the bot knows where to post."
            raise Refused(msg)
        return clashes

    async def repost(self, registrar: Registrar, guild_id: Snowflake, clash: Clash, now: datetime) -> str:
        """Send the message of ``clash`` again, with the guild's settings of now, and remove the earlier one.

        An abandoned Clash resumes: its answers show on the new board, and its missing events are made again. Without
        registration in the settings the plain schedule is sent, and the answers are kept for a later repost.

        Returns:
            What to tell whoever asked.

        Raises:
            Refused: Discord didn't take the new message; nothing has changed then.

        """
        with Session(self.bind) as session:
            settings = settings_of(session, guild_id)
            stored = (stored_registration(session, guild_id, clash), stored_post(session, guild_id, clash))
            earlier = [(each.channel_id, each.message_id) for each in stored if each is not None]
            session.expunge_all()
        if settings.posts_board:
            sent = await registrar.send(guild_id, settings, clash, now)
        else:
            sent = await self.announcer.send(guild_id, settings, clash, show_region=False) is not None
        if not sent:
            msg = f"I couldn't send it in <#{settings.channel_id}>. Check that I may send messages there."
            raise Refused(msg)
        with Session(self.bind) as session:
            post, registration = stored_post(session, guild_id, clash), stored_registration(session, guild_id, clash)
            if settings.posts_board and post is not None:
                soft_delete(session, post)
            elif not settings.posts_board and registration is not None:
                registration.abandoned = True
                session.add(registration)
            session.commit()
        for channel_id, message_id in earlier:
            deleted = await self.client.channels.partial(channel_id).message(message_id).delete(reason=REASON)
            if not is_gone(deleted):
                self.logger.warning(t"Could not delete the earlier {clash.title} message in guild {guild_id}: {deleted}")
        await self.announcer.announce_clash(guild_id, settings, clash, now, show_region=False, relink=True)
        kept = " Everyone's answers are still on it." if settings.posting is Posting.REGISTRATION else ""
        return f"Reposted **{clash.title}** in <#{settings.channel_id}>.{kept}"
