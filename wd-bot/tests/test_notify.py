"""Unit tests: notifications between processes, on a database that has none (sqlite), where they fall back to waiting."""

from typing import TYPE_CHECKING

from sqlmodel import Session

from winter_dragon.notify import Listener, notify


if TYPE_CHECKING:
    from sqlalchemy import Engine


async def test_on_sqlite_notify_does_nothing_and_a_listener_only_waits(engine: Engine) -> None:
    with Session(engine) as session:
        notify(session, "riot_linked")
        session.commit()

    assert await Listener(engine, "riot_linked").wait(0) is False
