"""Sentry setup for the bot, the web dashboard and the client library, and the root spans the bot traces.

Reads :class:`~wd_config.sentry.SentrySettings`. Once :class:`Sentry` is constructed, the
unknown-field telemetry in :mod:`wd_discord.models` starts delivering events instead of being a no-op, and
:func:`transaction` starts sending traces.

Each interaction, listener call and periodic tick is one root span (:class:`TraceOp`); Sentry 3 has no transactions.
Inside one, every REST call is an ``http.client`` span named by its route shape
(:meth:`Client._send <wd_discord.client.Client._send>`) and every database query a ``db`` span (Sentry's SQLAlchemy
integration, on by default). Sentry's httpx integrations stay off: they would name each call by its full URL,
interaction tokens included.

With :attr:`~wd_config.sentry.SentrySettings.profile_session_sample_rate` above 0, sampled root spans are profiled.
"""

lazy import enum
lazy import time
lazy from contextlib import contextmanager
lazy from importlib import import_module
lazy from typing import TYPE_CHECKING, Any

lazy import sentry_sdk
lazy from sentry_sdk.integrations import DidNotEnable
lazy from sentry_sdk.integrations.logging import LoggingIntegration
lazy from wd_config.sentry import SentrySettings

lazy from wd_discord.telemetry import Telemetry, Timing


if TYPE_CHECKING:
    lazy from collections.abc import Generator

    lazy from sentry_sdk.integrations import Integration
    lazy from sentry_sdk.traces import Span


HTTPX_INTEGRATIONS = (
    ("sentry_sdk.integrations.httpx", "HttpxIntegration"),
    ("sentry_sdk.integrations.httpx2", "Httpx2Integration"),
)
"""Sentry's integrations for httpx, which httpxyz registers itself as; :class:`Sentry` keeps them off."""


class TraceOp(enum.StrEnum):
    """What a root span traces; Sentry groups and samples root spans by it."""

    INTERACTION = "discord.interaction"
    """A command, autocomplete, component or modal interaction, named after what it ran."""
    LISTENER = "discord.listener"
    """One listener's call for one gateway event; sampled at its own, lower rate."""
    PERIODIC = "task.periodic"
    """One tick of a cog's periodic task."""


def traces_sampler(context: dict[str, Any]) -> float:
    """Return the share of root spans like ``context`` to send: listeners at their own rate, the rest at the main one.

    A root span continuing a sampled (or dropped) trace follows it.
    """
    parent = context.get("parent_sampled")
    if parent is not None:
        return float(parent)
    op = context.get("transaction_context", {}).get("op")
    if op == TraceOp.LISTENER:
        return SentrySettings.listener_traces_sample_rate
    return SentrySettings.traces_sample_rate


def httpx_integrations() -> Generator[Integration]:
    """Yield each of :data:`HTTPX_INTEGRATIONS` that can load; one that can't wouldn't be enabled anyway."""
    for module, name in HTTPX_INTEGRATIONS:
        try:
            yield getattr(import_module(module), name)()
        except ImportError, DidNotEnable:
            continue


@contextmanager
def transaction(op: TraceOp, name: str) -> Generator[Span]:
    """Trace the block as one ``op`` root span named ``name``, in a scope of its own.

    Sentry 3 has no transactions. A span with no parent (``parent_span=None``) starts a trace segment, which Sentry
    groups and samples by its ``op``. The bot runs each interaction, listener and tick in its own task; the isolation
    scope keeps the attributes one sets from leaking into the next. How long it took goes to
    :class:`~wd_discord.telemetry.Telemetry` too, ``error`` when the block raised.
    """
    start = time.perf_counter()
    outcome = "error"
    try:
        with (
            sentry_sdk.isolation_scope(),
            sentry_sdk.start_span(name=name, parent_span=None, attributes={"sentry.op": op}) as traced,
        ):
            yield traced
        outcome = "ok"
    finally:
        Telemetry.timing(Timing(kind=op, name=name, seconds=time.perf_counter() - start, outcome=outcome))


class Sentry:
    """A class to handle Sentry setup."""

    def __init__(self) -> None:
        """Initialize Sentry."""
        sentry_sdk.init(
            environment=SentrySettings.environment.value,
            dsn=SentrySettings.resolved_dsn(),
            # Keep the user's IP (see set_user below); the other categories stay at Sentry's defaults.
            # https://docs.sentry.io/platforms/python/configuration/options/#data_collection lists them.
            data_collection={"user_info": True},
            # Sentry 3 forwards stdlib log records as Sentry logs only through an explicit LoggingIntegration; this
            # replaces the removed ``_experiments={"enable_logs": True}``.
            integrations=[LoggingIntegration()],
            traces_sampler=traces_sampler,
            # Profile only while a root span runs, in the share of processes sentry.ini asks for (none by
            # default): docs/dev/observability.md says when to turn it on.
            profile_session_sample_rate=SentrySettings.profile_session_sample_rate,
            profile_lifecycle="trace",
            # httpxyz is httpx underneath, so these would trace each REST call again under its full URL, interaction
            # tokens included. Client._send traces it under its route shape instead.
            disabled_integrations=list(httpx_integrations()),
        )
        sentry_sdk.set_user({"ip_address": "{{auto}}"})
