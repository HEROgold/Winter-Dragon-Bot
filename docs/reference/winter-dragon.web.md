<!-- GENERATED FILE - do not hand-edit. Regenerate with: uv run python scripts/generate_api_reference.py -->

# `winter_dragon.web` (winter-dragon)
The web dashboard: htmx and Jinja pages served by FastAPI, run with ``python -m winter_dragon.web``.

Public names only — open the file when you need a body. Index: [API reference](index.md).

## `winter_dragon.web.accounts` — `src/winter_dragon/web/accounts.py`
Who is signed in to the dashboard, kept in the signed session cookie, and the CSRF token their forms carry.

- module names: ACCOUNT_KEY, CSRF_KEY, SESSION_ID_KEY, NEXT_KEY, SILENT_KEY, STATE_KEY, CSRF_FIELD, ZONE_COOKIE,
  SignedIn, BotOwner
- `current_account(request: Request) -> Account | None` — Return the account signed in on ``request``, if any.
- `signed_in(request: Request) -> Account` — Return the signed-in account; the FastAPI dependency of every page that needs one.
- `is_bot_owner(account: Account | None) -> bool` — Whether ``account`` owns the bot, as :class:`~wd_bot.application.ApplicationOwners` read it at startup.
- `bot_owner(account: SignedIn) -> Account` — Return the signed-in account when it owns the bot; the FastAPI dependency of the owners' pages.
- `sign_in(request: Request, account: Account) -> None` — Start a fresh session for ``account``, dropping whatever the old one held.
- `session_id(request: Request) -> str | None` — Return the ID this session's shared guilds are filed under; ``None`` before signing in.
- `sign_out(request: Request) -> None` — End the session on ``request``.
- `csrf_token(request: Request) -> str` — Return the session's CSRF token, creating it on first use.
- `async checked_csrf(request: Request) -> None` — Refuse a state-changing request whose form doesn't carry the session's CSRF token; a FastAPI dependency.
- `visitor_zone(request: Request) -> ZoneInfo` — Return the time zone the visitor's browser reported, or UTC until it has.

### `class Account(BaseModel)`
The Discord user signed in to the dashboard: only what its pages show of them.

- fields: id: Snowflake, username: str, display_name: str, avatar_url: str | None
- attributes: model_config
- `@classmethod from_user(user: User) -> Self` — Return the account of the Discord ``user``.
- `@property initials -> str` — The first two letters of the display name, shown when there is no avatar.

### `class SignInRequired(Exception)`
A page that needs a signed-in account was opened without one.

## `winter_dragon.web.app` — `src/winter_dragon/web/app.py`
The dashboard's FastAPI app: its pages, the session cookie they share, and where a page that needs sign-in sends you.

- module names: SESSION_COOKIE
- `create_app(*, bind: Engine, session_secret: str, session_lifetime: timedelta=timedelta(days=14), https_only: bool=False, lookup: DiscordLookup | None=None, riot: RiotApi | None=None) -> FastAPI` — Return the dashboard on the database ``bind``, its session cookie signed with ``session_secret``.

## `winter_dragon.web.auth` — `src/winter_dragon/web/auth.py`
Signing in with Discord and out again; the callback sets the HttpOnly session cookie, never a token.

- module names: router, LOGIN_PATH, RETRY_ERRORS
- `login_url(return_to: str | None) -> str` — Return where to sign in, coming back to ``return_to`` after when it is a page of this site.
- `@router.get login(request: Request, next: str | None=None) -> Response` — Send the visitor to Discord to sign in, then back to ``next`` when that is a page of this site.
- `@router.get async callback(request: Request, code: str | None=None, state: str | None=None, error: str | None=None) -> Response` — Finish signing in with the ``code`` Discord sent back, if its ``state`` is the one this session asked for.
- `@router.post logout(request: Request) -> Response` — Sign out, and go back to the landing page.

## `winter_dragon.web.bot_status` — `src/winter_dragon/web/bot_status.py`
The owners' stats page: what the bot serves, from the latest snapshot it stored.

- module names: router, STALE_INTERVALS
- `@router.get bot_stats_page(request: Request, _: BotOwner, bind: Database) -> Response` — Show the bot's owners what it serves: the counts, each shard, uptime and version.

### `@dataclass class StatsView`
The latest snapshot, and whether it's too old to trust.

- fields: stats: BotStats | None, age: timedelta | None, stale: bool
- `@classmethod at(stats: BotStats | None, now: datetime, interval: float) -> StatsView` — Return the view of ``stats`` at ``now``, stale past :data:`STALE_INTERVALS` times ``interval`` seconds.

## `winter_dragon.web.card_access` — `src/winter_dragon/web/card_access.py`
Who may open which Card, and what each Card shows.

- module names: NO_SUCH_CARD

### `class Refusal(Enum)`
Why there is no card to show, with the HTTP status and the words that stand in for it.

- attributes: MISSING, UNANSWERED

### `@dataclass class CardFact`
One labelled line of a card.

- fields: label: str, value: str

### `@dataclass class Card`
What a card page shows: what the entity is called, its picture, facts, related cards and shared teams.

- fields: kind: ReferenceKind, title: str, image_url: str | None, facts: tuple[CardFact, ...], related: tuple[tuple[str,
  ReferenceLink], ...], teams: tuple[str, ...]

### `@dataclass class CardAccess`
The cards one viewer may open.

- fields: lookup: DiscordLookup, guilds: frozenset[Snowflake], viewer: Snowflake, bind: Engine
- `async user(subject: Snowflake) -> Card | Refusal` — Show a user: to themselves, to someone on a lasting team with them, and to anyone who shares a guild with them.
- `async guild(subject: Snowflake) -> Card | Refusal` — Show a guild the viewer shares with the bot.
- `async role(guild_id: Snowflake, role_id: Snowflake) -> Card | Refusal` — Show a role of a guild the viewer shares with the bot.
- `async channel(channel_id: Snowflake) -> Card | Refusal` — Show a channel of a guild the viewer shares with the bot, if the viewer could see it in Discord.

## `winter_dragon.web.cards` — `src/winter_dragon/web/cards.py`
Cards: one dashboard page per Discord user, channel, role or guild, linked to from reference links.

- module names: router
- `@router.get async user_card(request: Request, user_id: int, account: SignedIn, bind: Database) -> Response` — Show a user's card.
- `@router.get async guild_card(request: Request, guild_id: int, account: SignedIn, bind: Database) -> Response` — Show a guild's card.
- `@router.get async role_card(request: Request, guild_id: int, role_id: int, account: SignedIn, bind: Database) -> Response` — Show a role's card.
- `@router.get async channel_card(request: Request, channel_id: int, account: SignedIn, bind: Database) -> Response` — Show a channel's card.

## `winter_dragon.web.discord_lookup` — `src/winter_dragon/web/discord_lookup.py`
Asking Discord what a user, channel, role or guild is called, through a REST-only bot client with a short cache.

- module names: CACHE_LIFETIME, logger
- `named_user(fetched: Fetched[User]) -> Named` — Return what a user's name and picture are, for a reference link.
- `named_channel(fetched: Fetched[Channel]) -> Named` — Return what a channel is called and which guild it is in, for a reference link.
- `named_role(fetched: Fetched[Role]) -> Named` — Return what a role is called and which guild it is in, for a reference link.
- `named_guild(fetched: Fetched[Guild]) -> Named` — Return what a guild is called and its icon, for a reference link.

### `@dataclass class Fetched[T]`
The outcome of fetching one entity: its status, and the entity itself when found.

- fields: status: LookupStatus, entity: T | None
- `@classmethod failed(error: NetworkError) -> Self` — Return the outcome for a request that failed: unknown when Discord has no such thing, else unavailable.

### `class DiscordLookup`
The bot's REST client, and the names it has fetched; open it with ``async with`` before use.

- `@property client -> Client` — The open client; raises when the lookup wasn't opened.
- `async user(user_id: Snowflake) -> Fetched[User]` — Fetch a user.
- `async channel(channel_id: Snowflake) -> Fetched[Channel]` — Fetch a channel.
- `async guild(guild_id: Snowflake) -> Fetched[Guild]` — Fetch a guild, with its member counts.
- `async roles(guild_id: Snowflake) -> Fetched[list[Role]]` — Fetch every role of a guild.
- `async role(guild_id: Snowflake, role_id: Snowflake) -> Fetched[Role]` — Fetch a role of a guild; unknown when the guild has no such role.
- `async member(guild_id: Snowflake, user_id: Snowflake) -> Fetched[Member]` — Fetch a user's membership of a guild; unknown when they aren't in it.
- `async bot_guild_ids() -> frozenset[Snowflake] | None` — Return the IDs of every guild the bot is in, kept like any lookup; ``None`` when Discord couldn't say.
- `async users(ids: Iterable[Snowflake]) -> dict[Snowflake, Named]` — Return what Discord says about each of the users ``ids``, asking for them together.

## `winter_dragon.web.discord_oauth` — `src/winter_dragon/web/discord_oauth.py`
Signing in with Discord: the OAuth2 authorization code grant, used only to learn who is signing in.

- module names: CALLBACK_PATH, SCOPES, CONNECTIONS_SCOPES, logger
- `callback_url(path: str) -> URL` — Return the callback URL at ``path`` under :attr:`DashboardSettings.public_url`.
- `redirect_uri() -> URL` — Return the sign-in callback URL Discord redirects to.
- `authorization_url(state: str, *, silent: bool=True) -> URL` — Return the Discord page asking the user to sign in, which sends ``state`` back to the callback.
- `connections_authorization_url(state: str, path: str) -> URL` — Return the Discord page asking the member to share their connections, which sends ``state`` back to ``path``.
- `async read_connections(code: str, path: str) -> Connected | None` — Return who authorized ``code`` at the callback ``path``, and the accounts they connected; ``None`` on refusal.
- `async signed_in_user(code: str) -> Granted | None` — Return the Discord user who authorized the dashboard with ``code``, and their guilds; ``None`` when Discord refused it.

### `@dataclass class Granted`
What signing in learned: the member, and every guild they are in (empty if Discord wouldn't say).

- fields: user: User, guild_ids: frozenset[Snowflake]

### `@dataclass class Connected`
What reading a member's connections learned: who granted it, and the accounts they connected to Discord.

- fields: user_id: Snowflake, connections: tuple[UserConnection, ...]

## `winter_dragon.web.formatting` — `src/winter_dragon/web/formatting.py`
How the dashboard writes stored values for people: times in their zone, intervals and table names in words.

- `humanized_name(name: str) -> str` — Return a class or field name as words: ``TimedReminder`` is ``Timed reminder``, ``repeat_every`` ``Repeat every``.
- `plural(count: int, noun: str) -> str` — Return ``count`` with ``noun``, plural unless there's one: ``1 entry``, ``3 entries``, ``2 days``, ``2 reminders``.
- `every(interval: timedelta) -> str` — Return how often something repeating every ``interval`` happens: ``Every day``, ``Every 3 days``.
- `span(length: timedelta) -> str` — Return how long ``length`` is in its two largest units: ``3 days, 4 hours``, ``5 minutes``, ``42 seconds``.
- `day_label(day: date, today: date) -> str` — Return ``day`` as a heading on ``today``: ``Today``, ``Tomorrow``, or ``Tuesday 21 October`` (with any other year).
- `shown_value(value: object, zone: ZoneInfo) -> str` — Return a stored ``value`` as the data page shows it: times in ``zone``, intervals in words, nothing as a dash.

## `winter_dragon.web.legal` — `src/winter_dragon/web/legal.py`
The privacy policy and terms of service: public pages that cover the whole bot, linked from every page's footer.

- module names: ISSUES_URL, BACKUPS_KEPT, UPDATED, router
- `@router.get privacy(request: Request) -> Response` — Show the privacy policy: what the bot stores, why, who else sees it, and how to have it deleted.
- `@router.get terms(request: Request) -> Response` — Show the terms of service: the rules for using the bot and the dashboard.

## `winter_dragon.web.oauth` — `src/winter_dragon/web/oauth.py`
Placeholder pages for ``/oauth/login`` and ``/oauth/logout``, which are still being built; both show a maintenance page.

- module names: router
- `@router.get login(request: Request) -> Response` — Show the maintenance page until OAuth sign-in on this route is built.
- `@router.get logout(request: Request) -> Response` — Show the maintenance page until OAuth sign-out on this route is built.

## `winter_dragon.web.pages` — `src/winter_dragon/web/pages.py`
The landing page, and the data page: everything the bot stores about the signed-in member, and deleting it.

- module names: router
- `signposts(bind: Engine, member_id: Snowflake) -> Signposts` — Return what the signpost arms say for the member ``member_id``.
- `@router.get landing(request: Request, bind: Database) -> Response` — Show what the bot does, with the way in: signing in, or adding it to a server.
- `@router.get data_page(request: Request, account: SignedIn, bind: Database) -> Response` — Show everything the bot stores about the signed-in member, and the way to delete it.
- `@router.get record_rows(request: Request, key: str, account: SignedIn, bind: Database) -> Response` — Show the signed-in member's rows of the table ``key``, when its record is opened.
- `@router.post selection_confirm(request: Request, account: SignedIn, bind: Database, category: list[str] | None=None, row: list[str] | None=None) -> Response` — Show what deleting the ticked features and rows removes, and ask the member to confirm it.
- `@router.post delete_selection(request: Request, account: SignedIn, bind: Database, category: list[str] | None=None, row: list[str] | None=None, *, delete_now: bool=False) -> Response` — Hide the ticked features and rows of the member's data, by the rules of a deletion request.
- `@router.get hidden_rows(request: Request, key: str, account: SignedIn, bind: Database) -> Response` — Show the signed-in member's deleted rows of the table ``key`` they can still restore, when its record is opened.
- `@router.post restore_selection(request: Request, account: SignedIn, bind: Database, category: list[str] | None=None, row: list[str] | None=None) -> Response` — Bring back the ticked features and rows of what the member deleted, while they still can.
- `@router.get deletion_ask(request: Request, account: SignedIn, bind: Database) -> Response` — Show the deletion section as it first is: what deleting does, and the button to start.
- `@router.get deletion_confirm(request: Request, account: SignedIn, bind: Database) -> Response` — Ask the member to type their username, to confirm they mean to delete their data.
- `@router.post request_deletion(request: Request, account: SignedIn, bind: Database, confirm_name: str='') -> Response` — Hide all of the member's data for their deletion request, once they typed their username to confirm it.

### `@dataclass class DeletionProgress`
How far the member's latest deletion request got: each step done, with when.

- fields: steps: tuple[tuple[DeletionStep, datetime], ...]
- `@property pending -> bool` — Whether a request is in progress: their data is hidden, but not purged for good yet.
- `@property purge_due -> datetime | None` — When the data of a pending request is purged for good; ``None`` without one.

### `@dataclass class SelectionView`
What the confirmation of a partial deletion shows: what was ticked, and how much of each feature goes.

- fields: selection: Selection, summary: list[tuple[str, str]]

### `@dataclass class Signposts`
What the landing page's signpost arms say a signed-in member will find down each way.

- fields: reminders: str, records: str

## `winter_dragon.web.profile` — `src/winter_dragon/web/profile.py`
The Profile: a member's own pages, one per feature, across every guild.

- module names: logger, router, LAST_TAB_COOKIE, LAST_TAB_LIFETIME
- `type ContextBuilder = Callable[[ProfileContext], Mapping[str, object]]`
- `type UsedCheck = Callable[[Session, ProfileContext], bool]`
- `profile_page(*, slug: str, title: str, template: str, router: APIRouter | None=None, used: UsedCheck | None=None, available: Callable[[], bool] | None=None) -> Callable[[ContextBuilder], ContextBuilder]` — Register the decorated function as the context builder of a Profile page; return it unchanged.
- `profile_pages() -> list[ProfilePage]` — Return every registered page that is available, by title.
- `has_rows(model: type[LifecycleModel]) -> UsedCheck` — Return a ``used`` check that is true when the member owns a row of ``model``.
- `tabs(request: Request) -> dict[str, object]` — Return the tab bar's context: ``pages`` with the ones in use first, and ``unused``, the slugs of the others.
- `load_profile_pages() -> None` — Import every module in ``web/profile_pages/``, so each registers its page.
- `@router.get profile(request: Request) -> Response` — Reopen the Profile page the member last opened; without one, show the intro under the tab bar.
- `@router.get profile_page_view(request: Request, slug: str, account: Account, bind: Engine) -> Response` — Show the signed-in member's page ``slug`` of the Profile.
- `render_profile_page(request: Request, slug: str, context: Mapping[str, object], *, fragment: str | None=None, status_code: int=status.HTTP_200_OK) -> Response` — Render page ``slug`` with ``context`` plus ``pages`` and ``page`` (whose ``path`` builds its URLs).

### `@dataclass class ProfileContext`
What a Profile page reads to build itself: the database, the member whose Profile it is, and their time zone.

- fields: bind: Engine, member_id: Snowflake, zone: ZoneInfo, references: References

### `@dataclass class ProfilePage`
One feature's page in the Profile.

- fields: slug: str, title: str, template: str, context: ContextBuilder, router: APIRouter | None, used: UsedCheck |
  None, available: Callable[[], bool] | None
- `@property path -> str` — The URL the page is served at.

## `winter_dragon.web.profile_pages.fuel` — `src/winter_dragon/web/profile_pages/fuel.py`
The Profile's fuel page: an efficiency graph over time and a table of the member's refuels, newest first.

- module names: GRAPH_WIDTH, GRAPH_HEIGHT, GRAPH_PADDING
- `efficiency_graph(refuels: Sequence[CarFuels], units: FuelUnits) -> EfficiencyGraph | None` — Return the graph of ``refuels`` in ``units``, or ``None`` when none of them added fuel.
- `@profile_page fuel(context: ProfileContext) -> dict[str, object]` — Return the fuel page's context: the member's refuels, newest first, and their efficiency graph.

### `@dataclass class GraphPoint`
One refuel on the graph, in SVG coordinates.

- fields: x: float, y: float, label: str

### `@dataclass class EfficiencyGraph`
The efficiency of a member's refuels over time, ready to draw as an SVG line.

- fields: points: tuple[GraphPoint, ...], lowest: float, highest: float, first_day: datetime, last_day: datetime
- `@property line -> str` — The ``points`` attribute of the SVG polyline.

## `winter_dragon.web.profile_pages.hangman` — `src/winter_dragon/web/profile_pages/hangman.py`
The Profile's hangman page: games the member took part in, how many were won, and a history, newest first.

- `@profile_page hangman(context: ProfileContext) -> dict[str, object]` — Return the hangman page's context: the finished games the member took part in, newest first, and their counts.

### `@dataclass class FinishedGame`
One finished game the member took part in.

- fields: word: str, won: bool, wrong_guesses: tuple[str, ...], finished: datetime

## `winter_dragon.web.profile_pages.love` — `src/winter_dragon/web/profile_pages/love.py`
The Profile's love page: everyone the member has checked their compatibility with, highest percentage first.

- `@profile_page love(context: ProfileContext) -> dict[str, object]` — Return the love page's context: the member's checks with their percentage, highest first, then newest.

## `winter_dragon.web.profile_pages.reminders` — `src/winter_dragon/web/profile_pages/reminders.py`
The Profile's reminders page: a member's reminders by day, and adding or removing one, as ``/reminder`` does in Discord.

- module names: router, SLUG, PATH, BOARD, LIST
- `blank_draft(zone: ZoneInfo, now: datetime) -> ReminderDraft` — Return an empty add form, due tomorrow morning in ``zone``.
- `reminder_days(bind: Engine, user_id: Snowflake, zone: ZoneInfo, now: datetime) -> Generator[ReminderDay]` — Yield the user ``user_id``'s reminders grouped by the day they're due in ``zone``, soonest first.
- `@profile_page reminders(context: ProfileContext) -> dict[str, object]` — Return the page's context: the member's reminders and an empty add form, due tomorrow morning.
- `@router.post add_reminder(request: Request, account: SignedIn, bind: Database, content: str='', day: str='', at: str='', repeat: str=Repeat.NEVER, every_days: str='3') -> Response` — Add the reminder the form describes, or show the form again with why it can't be set.
- `@router.post remove_reminder(request: Request, key: str, account: SignedIn, bind: Database) -> Response` — Remove the signed-in member's reminder ``key``; someone else's, or one already gone, is left be.

### `class Repeat(StrEnum)`
How often a reminder added on the page comes back.

- attributes: NEVER, DAILY, WEEKLY, EVERY_DAYS

### `@dataclass class ReminderDraft`
What the add form holds, as typed, so a refused form comes back filled in.

- fields: content: str, day: str, at: str, repeat: Repeat, every_days: str
- `reminder(user_id: Snowflake, zone: ZoneInfo, now: datetime) -> AnyReminder | Refused` — Return the reminder this draft describes for the user ``user_id``, read in ``zone``, or why it can't be set.

### `@dataclass class ReminderStop`
One reminder on the page, with its due time in the visitor's zone.

- fields: reminder: AnyReminder, zone: ZoneInfo
- `@property key -> str` — The reminder's table and ID, which its delete button posts to.
- `@property due -> datetime` — When it's due next, in the visitor's zone.
- `@property repeat -> str | None` — How often it comes back, in words; ``None`` for a one-off.

### `@dataclass class ReminderDay`
The reminders due on one day, under its heading.

- fields: label: str, stops: tuple[ReminderStop, ...]

## `winter_dragon.web.profile_pages.riot` — `src/winter_dragon/web/profile_pages/riot.py`
The Profile's Riot accounts page: link a Riot account through Discord or an icon challenge, and unlink one.

- module names: router, PATH, SLUG, DISCORD_PATH, CALLBACK_PATH, LINKED_PATH, STATUS_PATH, STATE_KEY, FOUND_KEY, FOUND,
  CONNECTIONS_HELP, Riot
- `riot_api(request: Request) -> RiotApi` — Return the Riot API the app was created with; a FastAPI dependency.
- `@profile_page riot_accounts(context: ProfileContext) -> dict[str, object]` — Return the page's context: the member's linked accounts and open icon challenges.
- `@router.get linked_page(request: Request, linked_id: int, account: SignedIn, bind: Database) -> Response` — Show the page with a success box for the member's linked account ``linked_id``; someone else's shows none.
- `@router.get challenge_status(puuid: str, account: SignedIn, bind: Database) -> Response` — Tell the page polling an open challenge for ``puuid`` whether the bot linked the account yet.
- `@router.get to_discord(request: Request, _: SignedIn) -> Response` — Send the member to Discord to share their connections.
- `@router.get async from_discord(request: Request, account: SignedIn, bind: Database, riot: Riot, code: str | None=None, state: str | None=None, error: str | None=None) -> Response` — Read the Riot connections of the member who granted ``code``, and show the accounts behind them to pick from.
- `@router.post link_found(request: Request, account: SignedIn, bind: Database, puuid: list[str] | None=None) -> Response` — Link the ticked accounts among those found through Discord; others are ignored.
- `@router.post async new_challenge(request: Request, account: SignedIn, bind: Database, riot: Riot, riot_id: str='') -> Response` — Open an icon challenge for the account going by the typed Riot ID; while trust is on, link it at once.
- `@router.post async check_icon(request: Request, challenge_id: int, account: SignedIn, bind: Database, riot: Riot) -> Response` — Link the challenge's account if it wears the challenge's icon now, or say why not; the bot checks it too.
- `@router.post unlink_account(linked_id: int, account: SignedIn, bind: Database) -> Response` — Unlink the member's linked account ``linked_id``; someone else's, or one already gone, is left be.
- `@router.post choose_collection(choice: str, account: SignedIn, bind: Database) -> Response` — Turn the collection of the member's pair results off (``off``) or on (``on``); any other choice is left be.

### `@dataclass class ChallengeRow`
One open icon challenge on the page, with its expiry in the visitor's zone.

- fields: challenge: IconChallenge, zone: ZoneInfo
- `@property expires -> datetime` — When the challenge expires, in the visitor's zone.
- `@property icon_url -> str` — The picture of the icon to set, from Riot's Data Dragon.
- `@property icon_name -> str` — The name the League client shows for the icon to set.

## `winter_dragon.web.profile_pages.steam` — `src/winter_dragon/web/profile_pages/steam.py`
The Profile's Steam page: the sales Steam DMs told the member about, newest first, with a total.

- `@profile_page steam(context: ProfileContext) -> dict[str, object]` — Return the Steam page's context: the member's sale notifications, newest first.

## `winter_dragon.web.profile_pages.teams` — `src/winter_dragon/web/profile_pages/teams.py`
The Profile's teams page: the member's lasting teams, with their captain, members, and the tournaments each one entered.

- `@profile_page teams(context: ProfileContext) -> dict[str, object]` — Return the teams page context: lasting teams by name, each with captain, members and tournament entries.

### `@dataclass class EntryRow`
One tournament a team entered, and how it went for the team.

- fields: tournament: str, result: str

### `@dataclass class TeamRow`
One lasting team: its name, captain (None if unset), members longest-standing first, and its tournament entries.

- fields: name: str, captain: ReferenceLink | None, members: tuple[ReferenceLink, ...], entries: tuple[EntryRow, ...]

## `winter_dragon.web.profile_pages.urban` — `src/winter_dragon/web/profile_pages/urban.py`
The Profile's Urban Dictionary page: the member's lookups, newest first, with a total.

- `@profile_page urban(context: ProfileContext) -> dict[str, object]` — Return the Urban page's context: the member's lookups, newest first, in their time zone.

## `winter_dragon.web.records` — `src/winter_dragon/web/records.py`
What the dashboard shows of the bot: the features its cogs define, and every record it stores about a member.

- module names: DOCS_URL, HIDDEN_FIELDS
- `create_dashboard_tables(bind: Engine) -> None` — Make sure the tables the dashboard writes to exist (deletion requests, deleted entries, reminders), as the cogs do.
- `features() -> Generator[Feature]` — Yield every available command group the app's cogs define, by name.
- `member_records(bind: Engine, member_id: Snowflake) -> Generator[DataRecord]` — Yield a record for every table holding rows a deletion request by the member ``member_id`` removes, by name.
- `record_groups(bind: Engine, member_id: Snowflake) -> Generator[RecordGroup]` — Yield the member ``member_id``'s records grouped by feature, features and tables by name.
- `hidden_groups(bind: Engine, member_id: Snowflake, now: datetime) -> Generator[RecordGroup]` — Yield the rows the member ``member_id`` deleted and can still restore at ``now``, grouped like :func:`record_groups`.
- `record_table(bind: Engine, member_id: Snowflake, key: str, zone: ZoneInfo) -> RecordTable | None` — Return the rows of the table ``key`` a deletion request by the member ``member_id`` removes, times in ``zone``.
- `hidden_table(bind: Engine, member_id: Snowflake, key: str, zone: ZoneInfo, now: datetime) -> RecordTable | None` — Return the rows of the table ``key`` the member ``member_id`` can restore at ``now``, times in ``zone``.
- `chosen_rows(bind: Engine, member_id: Snowflake, selection: Selection) -> dict[type[LifecycleModel], set[int]]` — Return the IDs, by table, of the rows ``selection`` names: every row of each ticked feature, and each ticked row.
- `chosen_hidden_rows(bind: Engine, member_id: Snowflake, selection: Selection, now: datetime) -> dict[type[LifecycleModel], set[int]]` — Return the IDs, by table, of the restorable rows ``selection`` names: all of each ticked feature, and each row.
- `chosen_summary(chosen: dict[type[LifecycleModel], set[int]]) -> list[tuple[str, str]]` — Return each feature in ``chosen`` with how many rows of it are chosen, in words, features by name.

### `@dataclass class Feature`
A command group the bot offers: ``/name``, and what it does.

- fields: name: str, description: str
- `@property docs_url -> str` — The address of this group's page on the documentation site.

### `@dataclass class DataRecord`
One table's worth of what the bot stores about a member: which table, and how many rows.

- fields: model: type[LifecycleModel], count: int
- `@property key -> str` — The table's name, which the page asks for the rows by.
- `@property name -> str` — The table's name in words.
- `@property summary -> str` — How many rows there are, in words.
- `@property category -> str` — The name of the feature the table belongs to.

### `@dataclass class RecordGroup`
The records of one feature, as the data page groups them.

- fields: name: str, records: tuple[DataRecord, ...], note: str, link: str
- `@property summary -> str` — How many rows the feature's tables hold, in words.

### `@dataclass class RecordRow`
One row of a record: its ID, which its checkbox names, and its values as the page shows them.

- fields: id: int, values: tuple[str, ...]

### `@dataclass class RecordTable`
The rows of one :class:`DataRecord`, as the data page shows them.

- fields: key: str, columns: tuple[str, ...], rows: tuple[RecordRow, ...]

### `@dataclass class Selection`
What a member ticked on the data page: whole features by name, and single rows as ``table:id``.

- fields: categories: frozenset[str], rows: frozenset[str]

## `winter_dragon.web.redirect` — `src/winter_dragon/web/redirect.py`
The redirect page: opens an app link (``steam://...``) from Discord, which only makes http(s) links clickable.

- module names: router, MOBILE_HINT, PHONE_AGENTS
- `is_phone(headers: Mapping[str, str]) -> bool` — Whether the request ``headers`` come from a phone: by its client hint, else by its ``User-Agent``.
- `@router.get open_link(request: Request, uri: str='', mobile: str | None=None, fallback: str | None=None) -> Response` — Open ``uri``, or ``mobile`` on a phone, with a button in case the browser blocks it and a ``fallback`` page.

## `winter_dragon.web.references` — `src/winter_dragon/web/references.py`
Reference links: how a dashboard page shows a Discord ID, as the entity's name linking to its card.

- `card_path(kind: ReferenceKind, id: Snowflake, guild_id: Snowflake | None=None) -> str` — Return the address of the card of ``id``; a role's includes its ``guild_id``, which Discord needs to fetch it.
- `link(kind: ReferenceKind, id: Snowflake, named: Named, *, guild_id: Snowflake | None=None) -> ReferenceLink` — Return the reference link for ``id``, given what Discord said about it.

### `class ReferenceKind(StrEnum)`
What a reference link points at; the path segment of its card is the value.

- attributes: USER, CHANNEL, ROLE, GUILD

### `class LookupStatus(StrEnum)`
How asking Discord for an entity's name went.

- attributes: FOUND, UNKNOWN, UNAVAILABLE

### `@dataclass class Named`
What Discord said about one entity: its status, and its name and picture when found.

- fields: status: LookupStatus, name: str | None, image_url: str | None, guild_id: Snowflake | None

### `@dataclass class ReferenceLink`
One Discord ID as a page shows it: the entity's name linking to its card, or the plain ID with a note.

- fields: kind: ReferenceKind, id: Snowflake, status: LookupStatus, name: str | None, href: str | None
- `@property label -> str` — The entity's name, or the plain ID when there is no name.
- `@property note -> str | None` — A short remark for a reference that couldn't be named; ``None`` when it could.

### `class Directory(Protocol)`
Asks Discord for the names of entities; the web app's :class:`~winter_dragon.web.discord_lookup.DiscordLookup`.

- `async users(ids: Iterable[Snowflake]) -> dict[Snowflake, Named]` — Return what Discord says about each user.

### `@dataclass class References`
Builds the reference links of a page, from a sync page builder that runs in a worker thread.

- fields: directory: Directory | None
- `users(ids: Iterable[Snowflake]) -> tuple[ReferenceLink, ...]` — Return a reference link for each user ID, in order.
- `user(id: Snowflake) -> ReferenceLink` — Return the reference link of one user.

## `winter_dragon.web.responses` — `src/winter_dragon/web/responses.py`
Rendering the dashboard's templates, as a whole page or as the fragment an htmx request swaps in.

- module names: TEMPLATES_DIR, STATIC_DIR, templates, Database
- `is_htmx(request: Request) -> bool` — Whether ``request`` came from htmx, which swaps in a fragment instead of loading a page.
- `render(request: Request, name: str, *, status_code: int=status.HTTP_200_OK, **context: object) -> Response` — Render the template ``name`` with ``context``, plus what every page gets: the account, owner flag and CSRF token.
- `render_mapping(request: Request, name: str, context: Mapping[str, object], *, status_code: int=status.HTTP_200_OK) -> Response` — Like :func:`render`, for a ``context`` built elsewhere, whose keys can't be passed as keyword arguments.
- `page_or_fragment(request: Request, page: str, fragment: str, *, status_code: int=status.HTTP_200_OK, **context: object) -> Response` — Render the whole template ``page``, or only the template ``fragment`` when htmx asked, to swap it in.
- `after_post(request: Request, url: str, fragment: Callable[[], Response]) -> Response` — Answer a form that went through: send a plain browser back to the page ``url``, or render htmx its ``fragment``.
- `see_other(url: str) -> RedirectResponse` — Redirect a submitted form to the page ``url``, which the browser then loads with a GET.
- `database(request: Request) -> Engine` — Return the database the app was created on; a FastAPI dependency.

## `winter_dragon.web.riot_deletions` — `src/winter_dragon/web/riot_deletions.py`
The owners' page for Riot's deletion requests: paste the list of account identifiers Riot sent, and the bot purges them.

- module names: router, PATH
- `@router.get riot_deletions_page(request: Request, _: BotOwner) -> Response` — Show the form that takes the list of identifiers.
- `@router.post purge_riot_identifiers(request: Request, _: BotOwner, bind: Database, identifiers: str='') -> Response` — Purge the linked accounts the list names, and show how many matched; the page repeats no identifier.

## `winter_dragon.web.settings` — `src/winter_dragon/web/settings.py`
The dashboard's config scope, in ``dashboard.ini``; only the web process defines it, so the bot never asks for it.

### `class DashboardConfig[T](Config[T])`
Config descriptor scoped to the dashboard settings file.

### `class DashboardSettings`
Where the dashboard is served, and how it signs people in with Discord.

- attributes: host, port, public_url, client_secret, session_secret, session_days, privacy_email
- `@classmethod https_only() -> bool` — Whether the dashboard is served over HTTPS, so its session cookie is only ever sent over it.

## `winter_dragon.web.shared_guilds` — `src/winter_dragon/web/shared_guilds.py`
The guilds each signed-in session shares with the bot, kept in memory for a while (ADR 0006).

- module names: SHARED_GUILDS_LIFETIME, RETURN_PREFIXES
- `safe_return_path(path: str | None) -> str | None` — Return ``path`` when it is a page of this site that signing in may return to, else ``None``.

### `class SharedGuilds`
Which guilds the bot and each session's member are both in, and when each session's were read.

- `remember(session_id: str, guild_ids: frozenset[Snowflake]) -> None` — Keep ``guild_ids`` as the guilds the session's member shares with the bot, read just now.
- `current(session_id: str | None) -> frozenset[Snowflake] | None` — Return the session's shared guilds; ``None`` when there are none yet or they have gone stale.
- `forget(session_id: str | None) -> None` — Drop the session's guilds, when it ends.
