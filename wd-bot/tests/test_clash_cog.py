"""Unit tests: /clash link, which points a member at the dashboard's Riot accounts page (no network)."""

from typing import TYPE_CHECKING

import pytest
from wd_bot.testing import detached_cog

from winter_dragon.cogs.clash.cog import Clash
from winter_dragon.config import Settings


if TYPE_CHECKING:
    from conftest import InteractionFactory
    from wd_discord.testing import RecordingClient


async def test_link_replies_with_a_button_to_the_linking_page(
    make_interaction: InteractionFactory,
    discord_client: RecordingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Settings, "dashboard_url", "https://dragon.example/")

    await Clash.link.invoke(detached_cog(Clash), make_interaction("link"), [])

    [response] = discord_client.interaction_responses()
    data = response["data"]
    assert data["flags"] == 64
    assert "opts you in" in data["content"]
    [row] = data["components"]
    [button] = row["components"]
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
    assert "dashboard" in str(response["data"])
    assert "components" not in response["data"]
