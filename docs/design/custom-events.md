# Design: custom events on herogold's event bus (#516)

!!! warning "Not built yet"
    This page is the agreed plan for #516. It needs the first herogold release after 7.0.0, because
    `herogold.events` ([HeroPy#157](https://github.com/HEROgold/HeroPy/pull/157)) is merged but not released.

## Summary

A cog can announce something that happened, and any other cog can listen for it, without either one looking up the
other. The listener uses the same `@Cog.listener` decorator as a gateway event:

```python
@dataclass(frozen=True)
class VoiceChannelMade(EventData):
    guild_id: Snowflake
    channel_id: Snowflake


class AutoChannel(GroupCog):
    async def make_channel(self) -> None:
        ...
        self.bot.events.publish(VoiceChannelMade(guild_id, channel_id))


class ModLog(Cog):
    @Cog.listener(VoiceChannelMade)
    async def on_voice_channel_made(self, event: VoiceChannelMade) -> None: ...
```

The same bus class replaces `Telemetry`, the publish and subscribe code that wd-discord maintains by hand today.

Out of scope: moving gateway events onto the bus, keeping events across a restart (#211), and events between the bot
and the dashboard, which run in separate processes and use Postgres `NOTIFY`.

### Why Winter Dragon and not dispyre

| | Winter Dragon | dispyre |
|---|---|---|
| Needs it | #516 asks for a bus, and `Telemetry` is a small one already | `handlers` and `tracers` are passed to the constructor, and no issue asks for a bus |
| Dependency | Already depends on herogold | Has no runtime dependencies |
| Python | 3.15 | 3.11 and newer, while herogold needs 3.12 ([dispyre#16](https://github.com/HEROgold/dispyre/issues/16)) |
| Sync or async | `Telemetry` is sync, and cog listeners start as tasks from a sync call | Awaits each handler, which the sync bus can't do |

Look at dispyre again when it drops Python 3.11 and herogold's bus supports async consumers.

## Modules

```mermaid
classDiagram
    class EventBus {
        <<herogold>>
        +subscribe(event: type~Data~, consumer: Consumer~Data~) None
        +unsubscribe(event: type~Data~, consumer: Consumer~Data~) None
        +publish(data: EventData) Iterable~None~ | ExceptionGroup
    }
    class LoggedEventBus {
        <<wd_types.events>>
        +publish(data: EventData) Iterable~None~ | ExceptionGroup
    }
    class telemetry {
        <<wd_discord.telemetry>>
        +bus: LoggedEventBus
        +Timing(kind, name, seconds, outcome)
        +EventReceived(name)
    }
    class metrics {
        <<winter_dragon.metrics>>
        +observe(timing: Timing) None
        +count_event(event: EventReceived) None
    }
    class Client {
        <<wd_discord.client>>
        +delete(route) None
    }
    class EventListeners {
        <<wd_bot.events>>
        +register(cog: Cog) None
        +unregister(cog: Cog) None
    }
    class Bot {
        <<wd_bot.bot>>
        +events: LoggedEventBus
        +add_cog(cog: Cog) None
        +remove_cog(cog: Cog) set~Scope~
        +start_listener(handler: Listener, data: EventData) None
    }
    class Cog {
        <<wd_bot.cogs>>
        +listener(event: EventName | type~EventData~)
        +on_event(event: EventData) None
    }
    class DispatchGuard {
        <<wd_bot.guard>>
        +run(handler: str, call: Callable) bool
    }
    EventBus <|-- LoggedEventBus
    telemetry --> LoggedEventBus
    metrics --> telemetry
    Client --> telemetry
    Bot --> LoggedEventBus
    Bot --> EventListeners
    Bot --> DispatchGuard
    EventListeners --> LoggedEventBus
    EventListeners --> Cog
    note for LoggedEventBus "Logs the ExceptionGroup that publish returns,<br>so a caller that ignores it hides nothing."
    note for Bot "One bus per bot, never herogold's default_bus.<br>Publish from the event loop's thread."
    style LoggedEventBus fill:#e3f1e6,stroke:#2f7d3c
    style EventListeners fill:#e3f1e6,stroke:#2f7d3c
    style telemetry fill:#fdf0d5,stroke:#b7791f
    style metrics fill:#fdf0d5,stroke:#b7791f
    style Bot fill:#fdf0d5,stroke:#b7791f
    style Cog fill:#fdf0d5,stroke:#b7791f
```

Green modules are new. Yellow modules change. The rest exist and stay as they are.
`on_event` stands for any method tagged with `@Cog.listener(SomeEvent)`.

### Rules

- **Use a frozen dataclass per event.** It subclasses `EventData`. Listening to a base class hears its subclasses too.
- **Define event classes in a module without a cog.** Hot reload runs a cog's module again, which makes a new class with
  the same name. Listeners in other modules would still wait for the old class.
- **Publish after the commit.** A listener may read the database, and a rollback can't take an event back.
- **Tag cog methods with `@Cog.listener`, not herogold's `@subscribe`.** `@subscribe` starts when the object is built, so
  it would also hear events for a cog that is never added. It takes a bus when the class is defined, before a `Bot`
  exists, and it rejects `async def`.

## Scenarios

1. **A cog announces an event.** Every cog listening to that class or a base class of it gets the event in its own task.
2. **Nobody listens.** The event is dropped without an error or a log line.
3. **A listener raises or refuses.** `DispatchGuard` logs it. The other listeners and the publisher carry on.
4. **A sync consumer raises.** The bus logs the failure. The other consumers and the publisher carry on.
5. **A cog is reloaded or removed.** The old cog stops listening before the new one starts, so nothing arrives twice.
6. **A REST call reports its timing.** Prometheus records it. A failing consumer is logged and doesn't break the call.

## Interactions

### 1. A cog announces an event

```mermaid
sequenceDiagram
    participant Publisher as Cog (AutoChannel)
    participant Bus as LoggedEventBus
    participant Bot
    participant Guard as DispatchGuard
    participant Listener as Cog (ModLog)
    Publisher->>Bus: publish(data)
    loop each listener of the class or a base class
        Bus->>Bot: start_listener(handler, data)
        Note over Bot: starts a task
    end
    Bus-->>Publisher: one None per listener
    Bot->>Guard: run(handler, call)
    Guard->>Listener: on_event(event)
```

### 2. Nobody listens

```mermaid
sequenceDiagram
    participant Publisher as Cog (AutoChannel)
    participant Bus as LoggedEventBus
    Publisher->>Bus: publish(data)
    Note over Bus: no consumer matches
    Bus-->>Publisher: empty
```

### 3. A listener raises or refuses

```mermaid
sequenceDiagram
    participant Publisher as Cog (AutoChannel)
    participant Bus as LoggedEventBus
    participant Bot
    participant Guard as DispatchGuard
    participant Listener as Cog (ModLog)
    Publisher->>Bus: publish(data)
    Bus->>Bot: start_listener(handler, data)
    Bus-->>Publisher: one None per listener
    Bot->>Guard: run(handler, call)
    Guard->>Listener: on_event(event)
    Listener-->>Guard: raises
    Note over Guard: logs the refusal or the traceback
    Guard-->>Bot: False, or True for a refusal
```

### 4. A sync consumer raises

```mermaid
sequenceDiagram
    participant Publisher as Cog (AutoChannel)
    participant Bus as LoggedEventBus
    participant Consumer as sync consumer
    participant Bot
    Publisher->>Bus: publish(data)
    Bus->>Consumer: consumer(data)
    Consumer-->>Bus: raises
    Bus->>Bot: start_listener(handler, data)
    Note over Bus: logs the ExceptionGroup
    Bus-->>Publisher: ExceptionGroup, returned and not raised
```

### 5. A cog is reloaded or removed

```mermaid
sequenceDiagram
    participant Loader as ExtensionLoader
    participant Bot
    participant Listeners as EventListeners
    participant Bus as LoggedEventBus
    Loader->>Bot: remove_cog(cog)
    Bot->>Listeners: unregister(cog)
    Listeners->>Bus: unsubscribe(event, consumer)
    opt reload
        Loader->>Bot: add_cog(cog)
        Bot->>Listeners: register(cog)
        Listeners->>Bus: subscribe(event, consumer)
    end
```

### 6. A REST call reports its timing

```mermaid
sequenceDiagram
    participant Caller
    participant Client
    participant Bus as LoggedEventBus (telemetry.bus)
    participant Metrics as metrics
    Note over Bus,Metrics: subscribed once with subscribe(Timing, observe)
    Caller->>Client: delete(route)
    Client->>Bus: publish(Timing)
    Bus->>Metrics: observe(timing)
    opt observe raises
        Note over Bus: logs the ExceptionGroup
    end
    Client-->>Caller: the call's own result
```

## Logic

### EventListeners.register

```mermaid
flowchart TD
    A[Next listener method of the cog] --> B{Tagged with an EventData class?}
    B -- "no, a gateway event name" --> C[Left to HandlerRegistry, as today]
    B -- yes --> D[Subscribe a consumer that calls start_listener]
    D --> E[Remember the consumer, so unregister can remove it]
```

The other modules pass calls through or always do the same steps, so they have no flowchart.

## Answers to the questions in #516

- **Is fire and forget acceptable?** Yes. A publisher that needs an answer has to know who gives it, and then a direct
  call is clearer. Failures still reach the log.
- **How do custom events declare themselves to `/modlog events`?** Only events that subclass `ModLogEvent` reach the mod
  log, and each of those classes names its member of the `ModLogKind` enum. `/modlog events` already lists that enum. The
  kind has to be a member, because the stored events and each guild's overrides keep it in a column of that type.
- **How does this relate to #211?** Custom events live in memory, like gateway events do now, so a restart loses the
  ones in progress. If #211 is picked up, its queue can replace the task that `start_listener` creates.

## Decisions

1. **`ModLogEvent` replaces the `ModLogClient` descriptor of #528.** A cog records a mod-log event by publishing it, and
   the mod log is the first user of the bus.
2. **`LoggedEventBus` lives in wd-types.** wd-discord and wd-bot both need it, and wd-types is the package below both.
   This gives wd-types its first dependency, herogold.
3. **Cog events use herogold's bus.** `HandlerRegistry` could do the routing in a few lines, but it would then need its
   own code for base classes and sync consumers, which `Telemetry` needs too.

The base class of the first decision:

```python
@dataclass(frozen=True, kw_only=True)
class ModLogEvent(EventData):
    kind: ClassVar[ModLogKind]
    guild_id: Snowflake
    actor_id: Snowflake | None = None
    target_id: Snowflake | None = None
    reason: str | None = None
    detail: str | None = None
```

## Build order

1. **Upgrade herogold (#697).** Raise the version to the first release with `herogold.events`. The release also changes the ORM.
   All 1839 tests pass against HeroPy `898790d`, the commit that merged HeroPy#157.
2. **Move telemetry onto the bus (#698).** Add `LoggedEventBus`, and replace `Telemetry` with `telemetry.bus`. Covers scenarios
   4 and 6.
3. **Let cogs publish and listen (#699).** Add `Bot.events`, `EventListeners` and the `@Cog.listener` overload. Covers
   scenarios 1, 2, 3 and 5.
4. **Record custom events in the mod log (#528).** Add `ModLogEvent` and a mod-log listener for it. This step also needs
   the mod-log core (#518).

Each step needs the one before it.
