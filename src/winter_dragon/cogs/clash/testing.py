"""Test setup shared by the Clash tests: a stored Clash, linked members, teams, and button presses.

Nothing here talks to Discord or Riot; the tests give it a recording client.
"""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlmodel import Session
from wd_db.extension.lifecycle import alive
from wd_discord.components import ComponentType
from wd_discord.resources.user import User
from wd_discord.snowflake import Snowflake
from wd_discord.testing import RecordingClient, user_json

from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import ClashDay, store_days
from winter_dragon.cogs.clash.settings import Posting, change_settings
from winter_dragon.cogs.riot.api import ClashPhase, ClashTournament
from winter_dragon.cogs.riot.linking import LinkedAccount, ProvenBy
from winter_dragon.cogs.riot.routing import Platform
from winter_dragon.cogs.team.models import Team, TeamKind, TeamOrigin
from winter_dragon.cogs.team.service import create_team, join


if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from sqlalchemy import Engine
    from wd_discord import ComponentInteraction
    from wd_discord.permissions import Permissions

GUILD = 77
CHANNEL = 20
BOARD_MESSAGE = 900
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DAY_ONE = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
DAY_TWO = datetime(2026, 12, 6, 17, 0, tzinfo=UTC)
LOCK_IN_ONE = DAY_ONE - timedelta(hours=1)
CAPTAIN, SECOND, THIRD = 3, 4, 5
"""The members of the test team: its captain first."""


def tournament(riot_id: int, day: str, start: datetime) -> ClashTournament:
    """Return Riot's Clash tournament ``riot_id``, the Worlds Clash day ``day``, that starts at ``start``."""
    phase = ClashPhase(id=riot_id, registration_time=start - timedelta(hours=1), start_time=start, cancelled=False)
    return ClashTournament(id=riot_id, theme_id=3, name_key="worlds", name_key_secondary=day, schedule=[phase])


def asker(user_id: int) -> User:
    """Return the Discord user ``user_id``, as the one who presses a button."""
    return User.model_validate(user_json(id=str(user_id), username=f"user{user_id}"))


def link(engine: Engine, user_id: int, platform: Platform = Platform.EUW1, name: str = "Player") -> int:
    """Link a Riot account of ``user_id`` on ``platform``, going by ``name``; return its ID."""
    account = LinkedAccount(
        user_id=user_id,
        puuid=f"{user_id}{name}{platform}".ljust(78, "x"),
        game_name=name,
        tag_line="EUW",
        platform=platform,
        proven_by=ProvenBy.ICON_CHALLENGE,
    )
    with Session(engine) as session:
        session.add(account)
        session.commit()
        return account.id or 0


def enable(engine: Engine, **changes: object) -> None:
    """Turn registration on for the test guild, with its Clash channel set, and apply ``changes`` to its settings."""
    with Session(engine) as session:
        change_settings(session, Snowflake(GUILD), **{"posting": Posting.REGISTRATION, "channel_id": CHANNEL} | changes)
        session.commit()


def store_world_days(engine: Engine) -> tuple[int, int]:
    """Store the two days of the test Worlds Clash on EUW; return their IDs, first day first."""
    with Session(engine) as session:
        store_days(session, Platform.EUW1, [tournament(101, "day_1", DAY_ONE), tournament(102, "day_2", DAY_TWO)])
        session.commit()
        first, second = sorted(session.exec(alive(ClashDay)), key=lambda day: day.starts_at)
        return first.id or 0, second.id or 0


def make_team(engine: Engine, *members: int) -> int:
    """Create a lasting team led by the first of ``members``, and join the others to it; return its ID."""
    with Session(engine) as session:
        team = create_team(session, "Zeri Mains", asker(members[0]).id)
        for member in members[1:]:
            join(session, team, asker(member).id)
        session.commit()
        return team.id or 0


def nested(components: list[dict[str, Any]]) -> Generator[dict[str, Any]]:
    """Yield every component of ``components``, and the ones inside them."""
    for component in components:
        yield component
        yield from nested(component.get("components", []))
        if "accessory" in component:
            yield from nested([component["accessory"]])


def texts(components: list[dict[str, Any]]) -> str:
    """Return the text of every text display in ``components``."""
    return "\n".join(each["content"] for each in nested(components) if each["type"] == ComponentType.TEXT_DISPLAY)


def labels(components: list[dict[str, Any]]) -> list[str]:
    """Return the label of every button in ``components``."""
    return [each["label"] for each in nested(components) if each["type"] == ComponentType.BUTTON]


async def posted(cog: ClashRegistrations, at: datetime = NOW) -> None:
    """Run one registration check as of ``at``."""
    await cog.check(at)


def board_text(client: RecordingClient) -> str:
    """Return the text of the board as the bot last sent or edited it."""
    edits = client.requests_to("PATCH", f"/channels/{CHANNEL}/messages/{BOARD_MESSAGE}")
    shown = edits[-1] if edits else client.requests_to("POST", f"/channels/{CHANNEL}/messages")[-1]
    return texts(shown.json["components"][0]["components"])


def refusal(client: RecordingClient) -> str:
    """Return what the bot last told the member: a refusal is an ephemeral reply."""
    return client.interaction_responses()[-1]["data"]["content"]


async def click(  # noqa: PLR0913 - the cog, what is pressed, who presses it and on which day, with picked values and rights
    cog: ClashRegistrations,
    handler: Any,  # noqa: ANN401 - a component handler of the cog
    make: Callable[..., ComponentInteraction],
    user_id: int,
    day: int,
    values: list[str] | None = None,
    *,
    permissions: Permissions | None = None,
    params: tuple[str, ...] = (),
) -> None:
    """Have the member ``user_id`` press the button, or pick from the menu, ``handler`` of the day ``day``.

    ``params`` follow the day in the handler's custom ID; ``permissions`` are the member's in the guild.
    """
    interaction = make(f"clash:{day}", user=asker(user_id), guild_id=GUILD, values=values, permissions=permissions)
    await handler.invoke(cog, interaction, [str(day), *params])


async def entered(
    engine: Engine,
    cog: ClashRegistrations,
    make: Callable[..., ComponentInteraction],
    day: int,
    *members: int,
) -> int:
    """Post the board, then have the first of ``members`` enter a new team of them into ``day``; return the team's ID.

    Entering confirms the captain when they linked an account in the day's region.
    """
    team = make_team(engine, *members)
    await posted(cog)
    await click(cog, ClashRegistrations.team_pick, make, members[0], day, [str(team)])
    return team


def seed_history(engine: Engine, user_id: int, *played: bool) -> None:
    """Give ``user_id`` an earlier Clash week for each of ``played``, oldest first.

    ``True`` is a week they played in a team, ``False`` a week they were in the pool and benched.
    """
    from winter_dragon.cogs.clash.pool import ClashDraw, ClashPoolMember  # noqa: PLC0415
    from winter_dragon.cogs.clash.registration import (  # noqa: PLC0415
        ClashEntry,
        ClashEntryPlayer,
        ClashRegistration,
        Confirmation,
    )

    with Session(engine) as session:
        for index, played_that_week in enumerate(played):
            start = DAY_ONE - timedelta(days=7 * (len(played) - index))
            [day] = store_days(session, Platform.EUW1, [tournament(900 + user_id * 10 + index, "day_1", start)])
            session.flush()
            registration = ClashRegistration(
                guild_id=GUILD,
                first_day_id=day.id or 0,
                channel_id=CHANNEL,
                message_id=800 + index,
            )
            session.add(registration)
            session.flush()
            session.add(ClashDraw(registration_id=registration.id or 0, day_id=day.id or 0))
            if played_that_week:
                team = Team(name="Earlier", kind=TeamKind.LASTING, origin=TeamOrigin.CREATED)
                session.add(team)
                session.flush()
                entry = ClashEntry(registration_id=registration.id or 0, day_id=day.id or 0, team_id=team.id or 0)
                session.add(entry)
                session.flush()
                session.add(
                    ClashEntryPlayer(entry_id=entry.id or 0, user_id=user_id, confirmation=Confirmation.CONFIRMED),
                )
            else:
                session.add(ClashPoolMember(registration_id=registration.id or 0, day_id=day.id or 0, user_id=user_id))
        session.commit()


def thread_texts(client: RecordingClient) -> list[str]:
    """Return what the bot wrote in the board's thread, oldest first."""
    return [sent.json["content"] for sent in client.requests_to("POST", f"/channels/{BOARD_MESSAGE}/messages")]


def menu_options(client: RecordingClient) -> dict[str, str]:
    """Return the options of the menu the bot last showed the member, label by value."""
    shown = client.interaction_responses()[-1]["data"].get("components", [])
    return {option["value"]: option["label"] for each in nested(shown) for option in each.get("options", [])}


def puuid_of(user_id: int, platform: Platform = Platform.EUW1, name: str = "Player") -> str:
    """Return the PUUID that :func:`link` gives the account of ``user_id`` going by ``name``."""
    return f"{user_id}{name}{platform}".ljust(78, "x")
