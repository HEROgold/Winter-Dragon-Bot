"""Unit tests: what the bot traces in Sentry, how often, and the REST spans inside a transaction."""

from typing import TYPE_CHECKING, Any

import pytest
import sentry_sdk
from httpxyz import AsyncClient, MockTransport, Request, Response
from sentry_sdk.integrations.logging import LoggingIntegration
from wd_config.discord import RateLimit
from wd_config.sentry import SentrySettings
from wd_discord import Client, Token
from wd_discord.route import Route
from wd_discord.sentry import Sentry, TraceOp, httpx_integrations, traces_sampler, transaction
from wd_discord.telemetry import Telemetry, Timing


if TYPE_CHECKING:
    from collections.abc import Generator

    from sentry_sdk._types import SpanJSON


@pytest.fixture
def rates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SentrySettings, "traces_sample_rate", 0.5)
    monkeypatch.setattr(SentrySettings, "listener_traces_sample_rate", 0.01)


@pytest.fixture
def traced() -> Generator[list[SpanJSON]]:
    """Collect the spans Sentry would send in finishing order, every one sampled."""
    spans: list[SpanJSON] = []

    def keep(span: SpanJSON, _hint: object) -> SpanJSON:
        spans.append(span)
        return span

    scope = sentry_sdk.get_global_scope()
    previous = scope.client
    scope.set_client(
        sentry_sdk.Client(
            dsn="https://key@sentry.example/1",
            traces_sample_rate=1.0,
            before_send_span=keep,
            disabled_integrations=list(httpx_integrations()),
        ),
    )
    yield spans
    scope.set_client(previous)


@pytest.mark.usefixtures("rates")
@pytest.mark.parametrize(
    ("op", "rate"),
    [(TraceOp.INTERACTION, 0.5), (TraceOp.PERIODIC, 0.5), (TraceOp.LISTENER, 0.01), ("http.server", 0.5)],
)
def test_listeners_are_sampled_at_their_own_rate(op: str, rate: float) -> None:
    assert traces_sampler({"transaction_context": {"op": op}}) == rate


@pytest.mark.usefixtures("rates")
@pytest.mark.parametrize("parent", [True, False])
def test_a_continued_trace_follows_its_parent(*, parent: bool) -> None:
    assert traces_sampler({"parent_sampled": parent, "transaction_context": {"op": TraceOp.LISTENER}}) == float(parent)


def test_a_route_shape_names_its_parameters_instead_of_their_values() -> None:
    channel_id, token = 5, "secret"

    assert Route(t"/channels/{channel_id}/messages").shape == "/channels/{channel_id}/messages"
    assert Route(t"/interactions/{channel_id}/{token}/callback").shape == "/interactions/{channel_id}/{token}/callback"


async def test_a_rest_call_is_a_span_of_the_transaction(traced: list[SpanJSON]) -> None:
    async def answer(request: Request) -> Response:
        return Response(404 if "missing" in request.url.path else 200, json={"code": 10003, "message": "Unknown"})

    client = Client(Token("token"))
    client._client = AsyncClient(base_url=client.base_url, transport=MockTransport(answer))  # noqa: SLF001 - swap the transport
    channel_id, other = 5, "missing"

    with transaction(TraceOp.INTERACTION, "/ping"):
        await client.get(t"/channels/{channel_id}")
        await client.get(t"/channels/{other}")

    *rest, root = traced
    assert (root["name"], root["is_segment"], root["attributes"]["sentry.op"]) == ("/ping", True, "discord.interaction")
    spans = [
        (span["attributes"]["sentry.op"], span["name"], span["status"], span["parent_span_id"] == root["span_id"])
        for span in rest
    ]
    # Discord's 404 is an answer, not a failure of the call.
    assert spans == [
        ("http.client", "GET /channels/{channel_id}", "ok", True),
        ("http.client", "GET /channels/{other}", "ok", True),
    ]
    assert [span["attributes"]["http.response.status_code"] for span in rest] == [200, 404]
    assert [span["attributes"]["http.request.method"] for span in rest] == ["GET", "GET"]


async def test_a_call_that_exhausts_its_rate_limit_retries_is_an_error_span(
    traced: list[SpanJSON],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def always_limited(_: Request) -> Response:
        return Response(429, json={"retry_after": 0, "global": False, "message": "slow down"})

    monkeypatch.setattr(RateLimit, "max_retries", 1)
    client = Client(Token("token"))
    client._client = AsyncClient(base_url=client.base_url, transport=MockTransport(always_limited))  # noqa: SLF001 - swap the transport
    channel_id = 5

    with transaction(TraceOp.INTERACTION, "/ping"):
        await client.get(t"/channels/{channel_id}")

    assert [(span["name"], span["status"]) for span in traced] == [
        ("GET /channels/{channel_id}", "error"),
        ("/ping", "ok"),
    ]


def test_attributes_set_in_one_transaction_stay_out_of_the_next(traced: list[SpanJSON]) -> None:
    with transaction(TraceOp.LISTENER, "first") as first:
        first.set_attribute("discord.event", "MESSAGE_CREATE")
        sentry_sdk.set_attribute("leaky", "yes")
    with transaction(TraceOp.LISTENER, "second"):
        pass

    first_span, second_span = traced
    assert first_span["attributes"]["discord.event"] == "MESSAGE_CREATE"
    assert first_span["attributes"]["leaky"] == "yes"
    assert "leaky" not in second_span["attributes"]


def test_sentry_leaves_the_httpx_integrations_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """They would trace each REST call under its full URL, interaction tokens included."""
    seen: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))
    monkeypatch.setattr(sentry_sdk, "set_user", lambda _: None)

    Sentry()

    assert {type(integration).__name__ for integration in seen["disabled_integrations"]} == {
        "HttpxIntegration",
        "Httpx2Integration",
    }
    assert seen["traces_sampler"] is traces_sampler


def test_sentry_init_uses_only_options_sentry_3_knows(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))
    monkeypatch.setattr(sentry_sdk, "set_user", lambda _: None)

    Sentry()

    assert seen["data_collection"] == {"user_info": True}
    assert not {"send_default_pii", "_experiments", "before_send_transaction"} & seen.keys()


def test_stdlib_log_records_still_reach_sentry_as_logs() -> None:
    """Sentry 3 dropped ``enable_logs``; only an explicit LoggingIntegration forwards stdlib records."""
    import logging

    sent: list[str] = []
    scope = sentry_sdk.get_global_scope()
    previous = scope.client
    sentry_sdk.init(
        dsn="https://key@sentry.example/1",
        integrations=[LoggingIntegration()],
        before_send_log=lambda log, _hint: sent.append(log["body"]) or log,
    )
    try:
        logging.getLogger("wd_test_logs").warning("forwarded")
        sentry_sdk.flush()
    finally:
        scope.set_client(previous)

    assert sent == ["forwarded"]


def test_sentry_init_enables_the_logging_integration(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))
    monkeypatch.setattr(sentry_sdk, "set_user", lambda _: None)

    Sentry()

    assert [type(integration) for integration in seen["integrations"]] == [LoggingIntegration]


@pytest.mark.usefixtures("rates")
def test_the_real_sampling_context_still_tells_listeners_from_interactions(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sentry 3 builds the context from the span's attributes; ``traces_sampler`` must still find the op in it."""
    monkeypatch.setattr(SentrySettings, "listener_traces_sample_rate", 0.0)
    monkeypatch.setattr(SentrySettings, "traces_sample_rate", 1.0)
    sent: list[str] = []
    scope = sentry_sdk.get_global_scope()
    previous = scope.client
    scope.set_client(
        sentry_sdk.Client(
            dsn="https://key@sentry.example/1",
            traces_sampler=traces_sampler,
            before_send_span=lambda span, _hint: sent.append(span["name"]) or span,
        ),
    )
    try:
        with transaction(TraceOp.LISTENER, "listener"):
            pass
        with transaction(TraceOp.INTERACTION, "interaction"):
            pass
    finally:
        scope.set_client(previous)

    assert sent == ["interaction"]


@pytest.mark.parametrize("rate", [0.0, 1.0])
def test_profiling_follows_sentry_ini_during_transactions_only(monkeypatch: pytest.MonkeyPatch, rate: float) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(SentrySettings, "profile_session_sample_rate", rate)
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))
    monkeypatch.setattr(sentry_sdk, "set_user", lambda _: None)

    Sentry()

    assert (seen["profile_session_sample_rate"], seen["profile_lifecycle"]) == (rate, "trace")


@pytest.fixture
def reported() -> Generator[list[Timing]]:
    """Collect the timings :class:`Telemetry` reports."""
    timings: list[Timing] = []
    Telemetry.subscribe(timings=timings.append)
    yield timings
    Telemetry.timing_observers.remove(timings.append)


@pytest.mark.usefixtures("traced")
async def test_transactions_and_rest_calls_report_their_timings(reported: list[Timing]) -> None:
    client = Client(Token("token"))
    client._client = AsyncClient(base_url=client.base_url, transport=MockTransport(lambda _: Response(204)))  # noqa: SLF001 - swap the transport
    channel_id = 5

    with transaction(TraceOp.INTERACTION, "/ping"):
        await client.delete(t"/channels/{channel_id}")
    with pytest.raises(RuntimeError), transaction(TraceOp.PERIODIC, "Cog.task"):
        raise RuntimeError

    assert [(timing.kind, timing.name, timing.outcome) for timing in reported] == [
        ("http.client", "DELETE /channels/{channel_id}", "204"),
        ("discord.interaction", "/ping", "ok"),
        ("task.periodic", "Cog.task", "error"),
    ]
