"""Wake one process from another through Postgres ``LISTEN``/``NOTIFY``.

The dashboard and the bot run apart and share only the database. A writer calls :func:`notify` inside the transaction
that stores the news, so Postgres announces it once that commits; a reader holds a :class:`Listener` and waits on it
between sweeps of what was stored. A notification only says "look now": readers still read the rows, so one missed
while a reader was down is found at its next sweep. On another database, such as tests' sqlite, nothing is announced
and a listener only waits.
"""

from dataclasses import dataclass, field
lazy import asyncio
lazy import sys
lazy from typing import TYPE_CHECKING

lazy import psycopg
lazy from psycopg import sql
lazy from sqlalchemy import text


if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlmodel import Session


POSTGRES = "postgresql"
"""The dialect name of the databases that announce notifications."""


def notify(session: Session, channel: str) -> None:
    """Announce on ``channel`` once ``session``'s transaction commits; nothing on a database other than Postgres."""
    if session.get_bind().dialect.name == POSTGRES:
        session.connection().execute(text("SELECT pg_notify(:channel, '')"), {"channel": channel})


@dataclass
class Listener:
    """Waits for notifications on ``channel`` over a connection of its own to ``engine``'s database.

    The connection opens on the first :meth:`wait` and stays open, so no notification falls between two waits. Close it
    with :meth:`aclose`.
    """

    engine: Engine
    channel: str
    _connection: psycopg.AsyncConnection | None = field(default=None, init=False, repr=False)

    async def wait(self, seconds: float) -> bool:
        """Wait up to ``seconds`` for a notification; return whether one came.

        Raises:
            psycopg.OperationalError: the database can't be reached; the next call connects again.

        """
        if not self._can_listen():
            await asyncio.sleep(seconds)
            return False
        connection = await self._connect()
        try:
            async for _ in connection.notifies(timeout=seconds, stop_after=1):
                return True
        except psycopg.OperationalError:
            await self.aclose()
            raise
        return False

    def _can_listen(self) -> bool:
        """Whether this listener can hear notifications: on Postgres, from an event loop psycopg runs on.

        psycopg's async mode can't run on Windows' default proactor loop, so there the listener only waits.
        """
        if self.engine.dialect.name != POSTGRES:
            return False
        if sys.platform == "win32":
            return not isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop)
        return True

    async def _connect(self) -> psycopg.AsyncConnection:
        """Return the open connection, opening it and listening on the channel first when there is none."""
        if self._connection is not None and not self._connection.closed:
            return self._connection
        address = self.engine.url.set(drivername=POSTGRES).render_as_string(hide_password=False)
        connection = await psycopg.AsyncConnection.connect(address, autocommit=True)
        await connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(self.channel)))
        self._connection = connection
        return connection

    async def aclose(self) -> None:
        """Close the connection, if one is open."""
        connection, self._connection = self._connection, None
        if connection is not None:
            await connection.close()
