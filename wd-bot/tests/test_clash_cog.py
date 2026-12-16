"""Unit tests: /clash link and /clash setup (no network).

/clash link points a member at the dashboard's Riot accounts page; /clash setup is the settings panel.
"""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlmodel import Session
from wd_bot.testing import detached_cog
from wd_discord.errors import ApiResponseError, JsonErrorCode
from wd_discord.gateway.events import InteractionDataOption
from wd_discord.permissions import Permissions
from wd_discord.snowflake import Snowflake
from wd_discord.testing import message_json, user_json

import winter_dragon.cogs.clash.cog as clash_cog
from winter_dragon.cogs.clash.cards import Setting
from winter_dragon.cogs.clash.cog import Clash
from winter_dragon.cogs.clash.pairs_cog import ClashPlayerData
from winter_dragon.cogs.clash.registration_cog import ClashRegistrations
from winter_dragon.cogs.clash.schedule import store_days
from winter_dragon.cogs.clash.schedule_cog import ClashSchedule
from winter_dragon.cogs.clash.settings import GuildClashSettings, PlacementRule, PlacementStrategy, Posting, settings_of
from winter_dragon.cogs.clash.tracking_cog import ClashTracking
from winter_dragon.cogs.riot.api import ClashPhase, ClashTournament
from winter_dragon.cogs.riot.linking import ConnectedAccount, ProvenBy, link, pending_notices, trusted_until
from winter_dragon.cogs.riot.routing import Platform, RiotId
from winter_dragon.cogs.riot.settings import RiotSettings
from winter_dragon.config import Settings


if TYPE_CHECKING:
    from collections.abc import Generator

    from conftest import ComponentInteractionFactory, InteractionFactory, ModalSubmitFactory
    from sqlalchemy import Engine
    from wd_bot.cogs import Cog
    from wd_discord.testing import RecordingClient


def test_clash_has_no_schedule_command_or_skip_button() -> None:
    assert {command.name for command in Clash.commands()} == {"link", "setup", "trust"}
    assert "clash-skip" not in {component.prefix for component in Clash.components()}


async def test_link_replies_with_our_own_card_and_no_discord_preview(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "https://dragon.example/")

    await Clash.link.invoke(detached_cog(Clash), make_interaction("link"), [])

    data = _sent(discord_client)["data"]
    assert data["flags"] & 64, "only the member sees it"
    assert data["flags"] & (1 << 15), "a Components V2 card, which Discord never previews links in"
    assert not data.get("content")
    [container] = data["components"]
    assert container["type"] == 17
    text = _panel_text(discord_client)
    assert "Link your Riot account" in text
    assert (
        "Linking allows Winter Dragon to collect the account's Clash and ranked data; to opt out, unlink it or delete "
        "the data on [Your data](<https://dragon.example/me>)."
    ) in text
    [button] = [c for c in _nested(data["components"]) if c["type"] == 2]
    assert button["style"] == 5
    assert button["url"] == "https://dragon.example/profile/riot"


async def test_link_refuses_without_a_dashboard(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "")

    await Clash.link.invoke(detached_cog(Clash), make_interaction("link"), [])

    [response] = discord_client.interaction_responses()
    assert "The bot's owner hasn't set the dashboard's address" in str(response["data"])
    assert "components" not in response["data"]


LINKED = RiotId("Frost", "EUW")
NOTICE_NOW = datetime(2026, 12, 14, 21, 0, tzinfo=UTC)


def _member_links(engine: Engine, user_id: int) -> None:
    """Link an account to ``user_id`` as the dashboard does, which leaves a notice for the bot."""
    with Session(engine) as session:
        link(session, user_id, ConnectedAccount("p" * 78, LINKED, Platform.EUW1), ProvenBy.ICON_CHALLENGE)
        session.commit()


def _pending(engine: Engine) -> list[object]:
    with Session(engine) as session:
        return list(pending_notices(session))


def _texts(components: list[dict[str, object]]) -> str:
    return "\n".join(c["content"] for c in _nested(components) if c["type"] == 10)


async def test_a_link_is_told_as_a_follow_up_to_the_members_clash_link(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "https://dragon.example/")
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOTICE_NOW)
    cog = _cog(engine, discord_client)
    command = make_interaction("link")
    await Clash.link.invoke(cog, command, [])
    discord_client.reply("POST", "/webhooks/2/tok", message_json())
    _member_links(engine, int(command.user.id))

    assert await cog.send_link_notices(NOTICE_NOW + timedelta(minutes=6)) == 1

    [followup] = discord_client.requests_to("POST", "/webhooks/2/tok")
    assert followup.json["flags"] & 64, "only the member sees it"
    assert "You linked **Frost#EUW**" in _texts(followup.json["components"])
    assert _pending(engine) == []
    assert await cog.send_link_notices(NOTICE_NOW + timedelta(minutes=7)) == 0


@pytest.mark.parametrize("clash_link_minutes_ago", [None, 15])
async def test_a_link_without_a_recent_clash_link_is_never_dmed(
    clash_link_minutes_ago: int | None,
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "https://dragon.example/")
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOTICE_NOW)
    cog = _cog(engine, discord_client)
    if clash_link_minutes_ago is not None:
        await Clash.link.invoke(cog, make_interaction("link"), [])
    _member_links(engine, 3)
    sent_before = len(discord_client.sent)

    assert await cog.send_link_notices(NOTICE_NOW + timedelta(minutes=clash_link_minutes_ago or 0)) == 1

    assert discord_client.sent[sent_before:] == [], "no follow-up past the token, and no DM"
    assert _pending(engine) == [], "settled, so it isn't tried again every sweep"


async def test_a_follow_up_discord_refuses_is_not_retried_forever(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "https://dragon.example/")
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOTICE_NOW)
    cog = _cog(engine, discord_client)
    command = make_interaction("link")
    await Clash.link.invoke(cog, command, [])
    gone = ApiResponseError(code=JsonErrorCode.GENERAL_ERROR, message="Unknown Webhook", status=404)
    discord_client.fail("POST", "/webhooks/2/tok", gone)
    _member_links(engine, int(command.user.id))

    assert await cog.send_link_notices(NOTICE_NOW) == 1
    assert await cog.send_link_notices(NOTICE_NOW) == 0
    assert discord_client.requests_to("POST", "/users/@me/channels") == []


APPLICATION = {
    "id": "2",
    "name": "bot",
    "icon": None,
    "description": "",
    "bot_public": True,
    "bot_require_code_grant": False,
    "verify_key": "k",
    "team": None,
    "owner": user_json(username="asker"),
}
"""The bot's application, owned by the user ``make_interaction`` invokes as."""


def _trust_option(hours: int) -> InteractionDataOption:
    return InteractionDataOption(name="hours", type=4, value=hours)


def _trusted_until(engine: Engine) -> datetime | None:
    with Session(engine) as session:
        return trusted_until(session, NOTICE_NOW)


async def test_an_owner_trusts_typed_riot_ids_for_some_hours_and_ends_it(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(clash_cog, "utc_now", lambda: NOTICE_NOW)
    discord_client.reply("GET", "/applications/@me", APPLICATION)
    cog = _cog(engine, discord_client)

    await Clash.trust.invoke(cog, make_interaction("trust"), [_trust_option(3)])

    assert _trusted_until(engine) == NOTICE_NOW + timedelta(hours=3)
    assert f"<t:{int((NOTICE_NOW + timedelta(hours=3)).timestamp())}" in str(_sent(discord_client)["data"])

    await Clash.trust.invoke(cog, make_interaction("trust"), [_trust_option(0)])

    assert _trusted_until(engine) is None


async def test_only_an_owner_turns_trust_on(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    discord_client.reply("GET", "/applications/@me", {**APPLICATION, "owner": user_json(id="99", username="o")})

    await Clash.trust.invoke(_cog(engine, discord_client), make_interaction("trust"), [_trust_option(3)])

    assert _trusted_until(engine) is None
    assert "Only the bot's owners" in _sent(discord_client)["data"]["content"]


CLASH_COGS = [Clash, ClashSchedule, ClashRegistrations, ClashTracking, ClashPlayerData]


@pytest.mark.parametrize("cog", CLASH_COGS)
def test_clash_is_hidden_until_the_bot_has_a_riot_api_key(cog: type[Cog], monkeypatch: pytest.MonkeyPatch) -> None:
    assert cog.available()

    monkeypatch.setattr(RiotSettings, "api_key", "")

    assert not cog.available()


GUILD_ID = 77
MANAGER = Permissions.MANAGE_GUILD
SECTIONS = [
    "Clash posts",
    "Tracking",
    "Clash channel",
    "Organiser role",
    "Ping role",
    "Placement",
    "Placement rules",
    "Confirmation deadline",
    "Timestamps",
    "Names and banner",
]


def _cog(engine: Engine, client: RecordingClient) -> Clash:
    return detached_cog(Clash, engine=engine, client=client)


def _nested(components: list[dict[str, object]]) -> Generator[dict[str, object]]:
    """Yield every component of a message's JSON, nested ones included."""
    for component in components:
        yield component
        yield from _nested(component.get("components", []))
        if "accessory" in component:
            yield from _nested([component["accessory"]])


def _sent(client: RecordingClient) -> dict[str, object]:
    """Return the last interaction response."""
    return client.interaction_responses()[-1]


def _panel_text(client: RecordingClient) -> str:
    """Return every text the last response shows, one per line."""
    data = _sent(client)["data"]
    return "\n".join(c["content"] for c in _nested(data["components"]) if c["type"] == 10)


def _stored(engine: Engine) -> GuildClashSettings:
    with Session(engine) as session:
        stored = settings_of(session, Snowflake(GUILD_ID))
        session.expunge_all()
    return stored


def _button_for(client: RecordingClient, setting: str) -> dict[str, object]:
    """Return the Change button of ``setting`` in the last response."""
    return next(c for c in _nested(_sent(client)["data"]["components"]) if c.get("custom_id") == f"clash-set:{setting}")


async def test_setup_shows_every_setting_with_a_button_only_to_the_invoker(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    interaction = make_interaction("setup", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.setup.invoke(_cog(engine, discord_client), interaction, [])

    response = _sent(discord_client)
    assert response["data"]["flags"] & (1 << 6)
    text = _panel_text(discord_client)
    for title in SECTIONS:
        assert f"**{title}**" in text
    buttons = [c for c in _nested(response["data"]["components"]) if c["type"] == 2]
    assert [button["custom_id"] for button in buttons] == [
        *(f"clash-set:{setting.value}" for setting in Setting),
        "clash-repost",
    ]


async def test_setup_starts_with_everything_off_and_the_default_naming_pattern(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    interaction = make_interaction("setup", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.setup.invoke(_cog(engine, discord_client), interaction, [])

    text = _panel_text(discord_client)
    assert text.count("Off.") == 2
    assert "`{clash} Day {n}`" in text
    assert "Automatic draw" in text
    assert _button_for(discord_client, "tracking")["label"] == "Turn on"


async def test_only_members_who_may_manage_the_server_open_the_panel(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    interaction = make_interaction("setup", guild_id=GUILD_ID, permissions=Permissions.SEND_MESSAGES)

    await Clash.setup.invoke(_cog(engine, discord_client), interaction, [])

    assert "Manage Server" in _sent(discord_client)["data"]["content"]
    assert "components" not in _sent(discord_client)["data"]


async def test_what_the_bot_posts_is_picked_from_off_the_schedule_or_the_schedule_with_registration(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    assert _stored(engine).posting is Posting.OFF
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:posting", guild_id=GUILD_ID, permissions=MANAGER),
        ["posting"],
    )
    [menu] = [c for c in _nested(_sent(discord_client)["data"]["components"]) if c["type"] == 3]
    assert [option["label"] for option in menu["options"]] == ["Off", "Schedule", "Schedule + registration"]
    assert [option["value"] for option in menu["options"] if option.get("default")] == ["off"]

    pick = make_component_interaction("clash-pick:posting", guild_id=GUILD_ID, permissions=MANAGER, values=["registration"])
    await Clash.pick_menu.invoke(cog, pick, ["posting"])

    assert _stored(engine).posting is Posting.REGISTRATION
    assert "Schedule + registration" in _panel_text(discord_client)
    assert "next Clash" in _panel_text(discord_client)


async def test_tracking_toggles(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    click = make_component_interaction("clash-set:tracking", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.change_button.invoke(cog, click, ["tracking"])

    assert _stored(engine).tracking_enabled is True
    assert _sent(discord_client)["type"] == 7
    assert _button_for(discord_client, "tracking")["label"] == "Turn off"

    await Clash.change_button.invoke(cog, click, ["tracking"])

    assert _stored(engine).tracking_enabled is False


async def test_timestamps_start_on_and_toggle(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    assert _stored(engine).timestamps is True
    click = make_component_interaction("clash-set:timestamps", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.change_button.invoke(_cog(engine, discord_client), click, ["timestamps"])

    assert _stored(engine).timestamps is False
    assert "UTC" in _panel_text(discord_client)


@pytest.mark.parametrize(
    ("setting", "menu_type", "column"),
    [("channel", 8, "channel_id"), ("organiser", 6, "organiser_role_id"), ("ping", 6, "ping_role_id")],
)
async def test_channel_and_role_settings_open_a_menu_and_store_the_pick_and_clear_it(
    setting: str,
    menu_type: int,
    column: str,
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)

    await Clash.change_button.invoke(
        cog,
        make_component_interaction(f"clash-set:{setting}", guild_id=GUILD_ID, permissions=MANAGER),
        [setting],
    )

    [menu] = [c for c in _nested(_sent(discord_client)["data"]["components"]) if c["type"] == menu_type]
    assert menu["custom_id"] == f"clash-pick:{setting}"
    assert menu["min_values"] == 0

    pick = make_component_interaction(f"clash-pick:{setting}", guild_id=GUILD_ID, permissions=MANAGER, values=["555"])
    await Clash.pick_menu.invoke(cog, pick, [setting])

    assert getattr(_stored(engine), column) == 555
    assert f"{555}" in _panel_text(discord_client)

    clear = make_component_interaction(f"clash-pick:{setting}", guild_id=GUILD_ID, permissions=MANAGER, values=[])
    await Clash.pick_menu.invoke(cog, clear, [setting])

    assert getattr(_stored(engine), column) is None


async def test_the_picker_shows_the_current_choice_and_goes_back_to_the_panel(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    await Clash.pick_menu.invoke(
        cog,
        make_component_interaction("clash-pick:organiser", guild_id=GUILD_ID, permissions=MANAGER, values=["9"]),
        ["organiser"],
    )
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:organiser", guild_id=GUILD_ID, permissions=MANAGER),
        ["organiser"],
    )

    [menu] = [c for c in _nested(_sent(discord_client)["data"]["components"]) if c["type"] == 6]
    assert menu["default_values"] == [{"id": "9", "type": "role"}]

    await Clash.back_button.invoke(cog, make_component_interaction("clash-back", guild_id=GUILD_ID, permissions=MANAGER), [])

    assert "**Clash channel**" in _panel_text(discord_client)


async def test_placement_is_picked_from_the_three_strategies(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:placement", guild_id=GUILD_ID, permissions=MANAGER),
        ["placement"],
    )
    [menu] = [c for c in _nested(_sent(discord_client)["data"]["components"]) if c["type"] == 3]
    assert [option["value"] for option in menu["options"]] == ["automatic", "approval", "captains_pick"]
    assert [option["value"] for option in menu["options"] if option.get("default")] == ["automatic"]

    pick = make_component_interaction("clash-pick:placement", guild_id=GUILD_ID, permissions=MANAGER, values=["captains_pick"])
    await Clash.pick_menu.invoke(cog, pick, ["placement"])

    assert _stored(engine).placement is PlacementStrategy.CAPTAINS_PICK
    assert "Captains pick" in _panel_text(discord_client)

    bad = make_component_interaction("clash-pick:placement", guild_id=GUILD_ID, permissions=MANAGER, values=["lottery"])
    await Clash.pick_menu.invoke(cog, bad, ["placement"])

    assert _stored(engine).placement is PlacementStrategy.CAPTAINS_PICK


async def test_the_deadline_form_stores_hours_and_an_empty_one_goes_back_to_lock_in_opening(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    make_modal_submit: ModalSubmitFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:deadline", guild_id=GUILD_ID, permissions=MANAGER),
        ["deadline"],
    )
    assert _sent(discord_client)["type"] == 9

    submit = make_modal_submit("clash-form:deadline", {"hours": "6"}, guild_id=GUILD_ID, permissions=MANAGER)
    await Clash.form_submit.invoke(cog, submit, ["deadline"])
    assert _stored(engine).deadline_hours_before == 6
    assert "6 hours before lock-in opens" in _panel_text(discord_client)

    await Clash.form_submit.invoke(
        cog,
        make_modal_submit("clash-form:deadline", {"hours": ""}, guild_id=GUILD_ID, permissions=MANAGER),
        ["deadline"],
    )
    assert _stored(engine).deadline_hours_before is None
    assert "When lock-in opens" in _panel_text(discord_client)


@pytest.mark.parametrize("typed", ["soon", "-3", "169", "2.5"])
async def test_the_deadline_form_refuses_what_is_not_a_number_of_hours(
    typed: str,
    engine: Engine,
    make_modal_submit: ModalSubmitFactory,
    discord_client: RecordingClient,
) -> None:
    submit = make_modal_submit("clash-form:deadline", {"hours": typed}, guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.form_submit.invoke(_cog(engine, discord_client), submit, ["deadline"])

    assert "whole number of hours" in _sent(discord_client)["data"]["content"]
    assert _stored(engine).deadline_hours_before is None


async def test_the_format_form_stores_the_pattern_and_banner(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    make_modal_submit: ModalSubmitFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:format", guild_id=GUILD_ID, permissions=MANAGER),
        ["format"],
    )
    assert _sent(discord_client)["type"] == 9

    values = {"pattern": "{clash}, day {n}", "banner": "https://example.com/clash.png"}
    await Clash.form_submit.invoke(
        cog,
        make_modal_submit("clash-form:format", values, guild_id=GUILD_ID, permissions=MANAGER),
        ["format"],
    )

    stored = _stored(engine)
    assert (stored.naming_pattern, stored.banner_url) == ("{clash}, day {n}", "https://example.com/clash.png")
    assert "`{clash}, day {n}`" in _panel_text(discord_client)

    await Clash.form_submit.invoke(
        cog,
        make_modal_submit(
            "clash-form:format",
            {"pattern": "{clash} Day {n}", "banner": ""},
            guild_id=GUILD_ID,
            permissions=MANAGER,
        ),
        ["format"],
    )
    assert _stored(engine).banner_url is None


@pytest.mark.parametrize(
    "values",
    [
        {"pattern": "{clash} {day}", "banner": ""},
        {"pattern": "{clash", "banner": ""},
        {"pattern": "x" * 61, "banner": ""},
        {"pattern": "{clash} {n}", "banner": "http://example.com/a.png"},
        {"pattern": "{clash} {n}", "banner": "https://example.com/a b.png"},
    ],
)
async def test_the_format_form_refuses_an_unusable_pattern_or_banner(
    values: dict[str, str],
    engine: Engine,
    make_modal_submit: ModalSubmitFactory,
    discord_client: RecordingClient,
) -> None:
    submit = make_modal_submit("clash-form:format", values, guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.form_submit.invoke(_cog(engine, discord_client), submit, ["format"])

    assert "components" not in _sent(discord_client)["data"]
    stored = _stored(engine)
    assert (stored.naming_pattern, stored.banner_url) == ("{clash} Day {n}", None)


async def test_a_member_who_may_not_manage_the_server_changes_nothing(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    make_modal_submit: ModalSubmitFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    click = make_component_interaction("clash-set:schedule", guild_id=GUILD_ID, permissions=Permissions.SEND_MESSAGES)
    pick = make_component_interaction(
        "clash-pick:channel",
        guild_id=GUILD_ID,
        permissions=Permissions.SEND_MESSAGES,
        values=["5"],
    )
    form = make_modal_submit("clash-form:deadline", {"hours": "3"}, guild_id=GUILD_ID, permissions=Permissions.SEND_MESSAGES)

    await Clash.change_button.invoke(cog, click, ["schedule"])
    await Clash.pick_menu.invoke(cog, pick, ["channel"])
    await Clash.form_submit.invoke(cog, form, ["deadline"])

    stored = _stored(engine)
    assert (stored.posting, stored.channel_id, stored.deadline_hours_before) == (Posting.OFF, None, None)
    assert all("may manage the server" in response["data"]["content"] for response in discord_client.interaction_responses())


async def test_settings_are_kept_per_guild(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    click = make_component_interaction("clash-set:schedule", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.change_button.invoke(_cog(engine, discord_client), click, ["schedule"])

    with Session(engine) as session:
        assert settings_of(session, Snowflake(GUILD_ID + 1)).posting is Posting.OFF


async def test_the_panel_shows_the_next_clash_the_bot_found(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    opens = datetime.now(UTC) + timedelta(days=3)
    phase = ClashPhase(id=1, registration_time=opens - timedelta(hours=1), start_time=opens)
    with Session(engine) as session:
        store_days(
            session,
            Platform.EUW1,
            [ClashTournament(id=7, name_key="worlds", name_key_secondary="day_2", schedule=[phase])],
        )
        session.commit()
    interaction = make_interaction("setup", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.setup.invoke(_cog(engine, discord_client), interaction, [])

    text = _panel_text(discord_client)
    assert "Next Clash found: **Worlds Clash Day 2** on EUW" in text
    assert f"<t:{int(opens.timestamp())}:F>" in text


async def test_the_panel_says_when_no_clash_was_found(
    engine: Engine,
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
) -> None:
    interaction = make_interaction("setup", guild_id=GUILD_ID, permissions=MANAGER)

    await Clash.setup.invoke(_cog(engine, discord_client), interaction, [])

    assert "No Clash found yet" in _panel_text(discord_client)


async def test_the_placement_rules_start_on_and_are_picked_together_from_one_menu(
    engine: Engine,
    make_component_interaction: ComponentInteractionFactory,
    discord_client: RecordingClient,
) -> None:
    cog = _cog(engine, discord_client)
    await Clash.change_button.invoke(
        cog,
        make_component_interaction("clash-set:rules", guild_id=GUILD_ID, permissions=MANAGER),
        ["rules"],
    )
    [menu] = [c for c in _nested(_sent(discord_client)["data"]["components"]) if c["type"] == 3]
    assert [option["value"] for option in menu["options"]] == [rule.value for rule in PlacementRule]
    assert all(option["default"] for option in menu["options"])
    assert menu["min_values"] == 0

    pick = make_component_interaction("clash-pick:rules", guild_id=GUILD_ID, permissions=MANAGER, values=["bench_first"])
    await Clash.pick_menu.invoke(cog, pick, ["rules"])

    stored = _stored(engine)
    assert (stored.keep_teams, stored.bench_first) == (False, True)
    text = _panel_text(discord_client)
    assert "Keep a captain's confirmed members together: Off" in text
    assert "Place the member benched longest first: On" in text

    clear = make_component_interaction("clash-pick:rules", guild_id=GUILD_ID, permissions=MANAGER, values=[])
    await Clash.pick_menu.invoke(cog, clear, ["rules"])

    assert (_stored(engine).keep_teams, _stored(engine).bench_first) == (False, False)
