<!-- GENERATED FILE - do not hand-edit. Regenerate with: uv run python scripts/generate_api_reference.py -->

# `winter_dragon.cogs` (winter-dragon)
Cogs for the winter_dragon example bot (see run_test_bot.py).

Public names only — open the file when you need a body. Index: [API reference](index.md).

## `winter_dragon.cogs` — `src/winter_dragon/cogs/__init__.py`

- `import_cogs() -> None` — Import every module the bot loads as an extension, so each feature and table the cogs define is known.

## `winter_dragon.cogs.auto_reassign` — `src/winter_dragon/cogs/auto_reassign.py`
The /autoreassign command group: a member who leaves and rejoins a guild gets their roles back.

- module names: REASSIGN_REASON, AUTO_REASSIGN_TABLES
- `is_enabled(session: Session, guild_id: Snowflake) -> bool` — Whether the guild ``guild_id`` gives rejoining members their roles back.
- `guild_setting(session: Session, guild_id: Snowflake) -> AutoReassignGuild | None` — Return the alive row turning giving roles back on in the guild ``guild_id``, if any.
- `remembered_roles(session: Session, guild_id: Snowflake, user_id: Snowflake | None=None) -> Generator[RememberedRole]` — Yield the roles remembered in the guild ``guild_id``: of the member ``user_id``, or of everyone without one.
- `forget(session: Session, guild_id: Snowflake, user_id: Snowflake | None=None) -> list[RememberedRole]` — Soft-delete the roles :func:`remembered_roles` yields, and return them; the caller commits.
- `giveable(bot: PermissionSolver, role_ids: Iterable[Snowflake]) -> Generator[Snowflake]` — Yield the roles of ``role_ids`` the bot may give: still in the guild, not managed, and below its highest role.

### `class AutoReassignGuild(DiscordKeyedModel, table=True)`
A guild that gives rejoining members their roles back; ``id`` is the guild's.

- fields: ownership: ClassVar[Ownership]

### `class RememberedRole(LifecycleModel, table=True)`
A role a member had when they left a guild that gives roles back.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], guild_id: int, user_id: int, role_id:
  int

### `class AutoReassign(GroupCog, name='autoreassign', description='Give members who leave and rejoin the roles they had', default_member_permissions=Permissions.MANAGE_ROLES, contexts=[InteractionContextType.GUILD])`
Remembers a leaving member's roles, and gives them back when they rejoin.

- `async load() -> None` — Create the auto-reassign tables if missing.
- `@Cog.listener async on_member_remove(event: MemberRemove) -> None` — Remember the roles of a member leaving a guild that gives roles back, replacing what was remembered.
- `@Cog.listener async on_member_add(member: Member) -> None` — Give a rejoining member the roles remembered from when they left, then forget them.
- `@Cog.command async enable(interaction: GuildCommandInteraction) -> None` — Start remembering leaving members' roles in this guild; needs MANAGE_ROLES.
- `@Cog.command async disable(interaction: GuildCommandInteraction) -> None` — Stop remembering roles in this guild, and forget those remembered; needs MANAGE_ROLES.

## `winter_dragon.cogs.autochannel` — `src/winter_dragon/cogs/autochannel.py`
The /autochannel command group: joining a guild's hub voice channel gives a member a voice channel of their own.

- module names: OWNER_PERMISSIONS, CREATE_REASON, AUTOCHANNEL_TABLES
- `owner_overwrite(user_id: Snowflake) -> OverwriteParams` — Return the overwrite letting the member ``user_id`` run their own channel.
- `default_name(display_name: str) -> str` — Return the name of a member's channel when they didn't choose one.
- `channel_params(member: Member, parent_id: Snowflake | None, settings: AutoChannelSettings, remembered: Iterable[OverwriteParams]=()) -> GuildChannelParams` — Return ``member``'s new channel: under ``parent_id``, named and limited as their ``settings`` say.
- `hub_of(session: Session, guild_id: Snowflake) -> AutoChannelHub | None` — Return the guild ``guild_id``'s hub, if it has one.
- `owned_channel(session: Session, guild_id: Snowflake, owner_id: Snowflake) -> AutoChannel | None` — Return the automatic channel the member ``owner_id`` has in the guild ``guild_id``, if any.
- `remembered_overwrites(session: Session, guild_id: Snowflake, owner_id: Snowflake) -> list[AutoChannelOverwrite]` — Return the overwrites the member ``owner_id`` set on their channel in the guild ``guild_id``.
- `remember_overwrites(session: Session, record: AutoChannel, overwrites: Iterable[PermissionOverwrite]) -> None` — Make the overwrites remembered for ``record``'s owner exactly ``overwrites``, minus the owner's own; caller commits.
- `usable_overwrites(rows: Iterable[AutoChannelOverwrite], role_ids: Container[Snowflake] | None) -> list[OverwriteParams]` — Return ``rows`` as overwrites to set, without those for roles not in ``role_ids`` (``None`` if unknown: all stay).
- `settings_of(session: Session, user_id: Snowflake) -> AutoChannelSettings` — Return the member ``user_id``'s channel settings; new defaults, not in ``session``, when they have none.

### `class AutoChannelHub(DiscordKeyedModel, table=True)`
A guild's hub: the voice channel that gives whoever joins it a channel of their own; ``id`` is the guild's.

- fields: ownership: ClassVar[Ownership], channel_id: int, max_channels: int

### `class AutoChannel(DiscordKeyedModel, table=True)`
A member's automatic channel; ``id`` is the channel's.

- fields: ownership: ClassVar[Ownership], guild_id: int, owner_id: int

### `class AutoChannelSettings(DiscordKeyedModel, table=True)`
How a member wants their automatic channels: its name and user limit, in every guild; ``id`` is the member's.

- fields: ownership: ClassVar[Ownership], name: str | None, user_limit: int

### `class AutoChannelOverwrite(LifecycleModel, table=True)`
A permission overwrite a member set on their automatic channel in a guild, for their next channel there.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], guild_id: int, owner_id: int,
  target_id: int, target_type: int, allow: int, deny: int

### `class AutoChannels(GroupCog, name='autochannel', description='Voice channels of your own, made by joining the hub channel', contexts=[InteractionContextType.GUILD])`
Gives a member who joins the hub their own voice channel, and deletes it once it's empty.

- `@property channels -> EmptiedChannels[AutoChannel]` — The automatic channels, deleted once empty.
- `async load() -> None` — Create the autochannel tables if missing.
- `@Cog.listener async on_guild_create(guild: GatewayGuild) -> None` — Learn who is in which voice channel, then delete the automatic channels that emptied while offline.
- `@Cog.listener async on_voice_state_update(state: VoiceState) -> None` — Give a member joining the hub their own channel, and delete an automatic channel the member left empty.
- `@Cog.listener async on_channel_update(channel: Channel) -> None` — Remember the name, user limit and permission overwrites an owner gave their automatic channel, for the next.
- `async give_channel(member: Member | PartialMember, hub: AutoChannelHub) -> None` — Move ``member`` into their automatic channel, creating it next to ``hub`` when they have none.
- `async create_channel(member: Member | PartialMember, hub: AutoChannelHub, settings: AutoChannelSettings, remembered: Iterable[AutoChannelOverwrite]=()) -> NetworkError | None` — Create ``member``'s channel in the hub's category, remember it and move them into it.
- `async delete_channel(channel: AutoChannel) -> None` — Delete the automatic ``channel`` and forget it once it's gone; one that's left is tried again later.
- `@Cog.command async setup(interaction: GuildCommandInteraction, category_name: str, hub_name: str) -> None` — Create the category ``category_name`` holding the hub voice channel ``hub_name``.
- `@Cog.command async mark(interaction: GuildCommandInteraction, channel: Channel) -> None` — Make ``channel`` the guild's hub, replacing the one it had.
- `@Cog.command async guild_limit(interaction: GuildCommandInteraction, limit: int) -> None` — Allow at most ``limit`` automatic channels at once, 0 for no limit.
- `@Cog.command async set_limit(interaction: GuildCommandInteraction, limit: int) -> None` — Remember ``limit`` as the invoker's user limit, and apply it to their channel here if they have one.
- `@Cog.command async set_name(interaction: GuildCommandInteraction, name: str) -> None` — Remember ``name`` as the invoker's channel name, and rename their channel here if they have one.

## `winter_dragon.cogs.bot_commands` — `src/winter_dragon/cogs/bot_commands.py`
Admin command group for inspecting and forcing the application-command sync state.

- `describe_sync_status(registry: CommandRegistry) -> Generator[str]` — Yield one "name (scope): synced|pending" line per registered command, scope by scope.
- `describe_sync_status_embed(registry: CommandRegistry) -> Embed` — Return an embed describing the sync status of every registered command.

### `class BotCommands(GroupCog, name='bot-commands', description="Inspect and manage the bot's application commands", default_member_permissions=Permissions.MANAGE_GUILD, contexts=[InteractionContextType.GUILD])`
Admin ``/bot-commands`` group for inspecting/managing application-command sync.

- `@Cog.command async list_commands(interaction: CommandInteraction) -> None` — Show every registered command's synced/pending state.
- `@Cog.command async resync(interaction: CommandInteraction) -> None` — Acknowledge within Discord's 3s window, then re-read every scope from Discord and sync it; owners only.

## `winter_dragon.cogs.bot_stats` — `src/winter_dragon/cogs/bot_stats.py`
The /botstats command: what the bot serves right now, for its owners; and the snapshot the dashboard reads.

- module names: MAX_SHARD_LINES
- `shard_line(shard: ShardStats) -> str` — Return one shard as ``#0 up, 42 ms``.
- `shards_value(stats: BotStats) -> str` — Return the embed's shard field: each shard, or only the dead ones when there are too many to list.
- `stats_embed(stats: BotStats) -> Embed` — Return ``stats`` as the /botstats reply.

### `class BotStatsSettings`
Settings for the bot stats, in their ``cogs.ini`` section.

- attributes: snapshot_interval

### `class BotStatsCommand(Cog)`
Shows the bot's owners what it serves: guilds, channels, members, shards and uptime.

- `async load() -> None` — Create the snapshot table if missing.
- `@Cog.periodic async store() -> None` — Store a snapshot for the dashboard.
- `@Cog.command async botstats(interaction: CommandInteraction) -> None` — Reply, privately, with a :class:`BotStats` snapshot; only the bot's owners may.

## `winter_dragon.cogs.channel_utils` — `src/winter_dragon/cogs/channel_utils.py`
The /channel-utils command group: delete a whole category, and lock or unlock a channel for a role or member.

- module names: UNLOCKABLE, DELETE_PERMISSIONS
- `locked_permissions(existing: Iterable[PermissionOverwrite], target: User | Role, *, lock: bool) -> tuple[Permissions, Permissions]` — Return what ``target``'s overwrite among ``existing`` allows and denies, with SEND_MESSAGES denied or not.

### `class ChannelUtils(GroupCog, name='channel-utils', description='Manage channels', default_member_permissions=Permissions.MANAGE_CHANNELS, contexts=[InteractionContextType.GUILD])`
Moderation helpers for channels: removing a category with its channels, and locking channels.

- `@Cog.command async delete_category(interaction: GuildCommandInteraction, category: Channel) -> None` — Delete every channel in ``category``, then the category itself.
- `@Cog.command async lock(interaction: GuildCommandInteraction, target: User | Role) -> None` — Deny ``target`` SEND_MESSAGES in the channel the command was used in.
- `@Cog.command async unlock(interaction: GuildCommandInteraction, target: User | Role) -> None` — Stop denying ``target`` SEND_MESSAGES in the channel the command was used in.

## `winter_dragon.cogs.clash.announce` — `src/winter_dragon/cogs/clash/announce.py`
Posts a guild's Clashes and makes their Discord events, edits them as days change, and takes them back.

- module names: REASON
- `message_address(guild_id: Snowflake, channel_id: int, message_id: int) -> str` — Return the address of a message, for someone to open it from a Discord event.

### `class Announcer(LoggerMixin)`
Announces Clashes in guilds: one post per Clash in the guild's Clash channel, and one Discord event per day.

- `async announce(guild_id: Snowflake, platforms: Collection[Platform], now: datetime) -> None` — Post each Clash the guild's platforms have and make an event for each of its days, as of ``now``.
- `async announce_now(riot: Callable[[], RiotApi], guild_id: Snowflake, now: datetime) -> None` — Read the Clashes of the guild's platforms from Riot, whatever was read lately, then announce them.
- `async announce_clash(guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, now: datetime, *, show_region: bool, relink: bool=False) -> None` — Post ``clash`` and make an event for each of its days, as of ``now``; an abandoned Clash is left alone.
- `async remove_events(guild_id: Snowflake, clash: Clash) -> None` — Delete the guild's events of ``clash``; one Discord won't delete is kept, for a next try.
- `async send(guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, *, show_region: bool) -> str | None` — Send a new post of ``clash`` and remember it in place of an earlier one.

## `winter_dragon.cogs.clash.board` — `src/winter_dragon/cogs/clash/board.py`
The registration board: one message per Clash listing each day's teams, who confirmed, and the buttons to answer.

- `review_panel(clash: Clash, shown: DayListing, settings: GuildClashSettings, controls: ReviewControls, names: Mapping[int, str], movable: Sequence[int], *, first: int | None=None) -> Container` — Return the organiser's panel: the proposal, a menu to move members, and a button to approve it.
- `registration_board(clash: Clash, days: Sequence[DayListing], settings: GuildClashSettings, controls: BoardControls, now: datetime, *, show_region: bool, answers: bool=True) -> Container` — Return the board of ``clash``: each day with its teams and members, and buttons while the day is still to come.
- `reminder_card(clash: Clash, day: ClashDay, settings: GuildClashSettings, ready: Sequence[str], short: Sequence[str]) -> Container` — Return the reminder posted before lock-in opens: who leads the teams that are ready, and the ones that are short.

### `@dataclass class BoardControls`
The handlers behind the board's buttons; each carries the Clash day's ID.

- fields: join: ComponentHandler, leave: ComponentHandler, team: ComponentHandler, take: ComponentHandler, review:
  ComponentHandler

### `@dataclass class ReviewControls`
The handlers behind an organiser's approval panel.

- fields: first: ComponentHandler, second: ComponentHandler, approve: ComponentHandler

### `@dataclass class DayListing`
One Clash day of the board: its entries, and the Riot ID each member plays on.

- fields: day: ClashDay, listed: Sequence[Listed], riot_ids: Mapping[int, str], pool: Sequence[int], drawn: bool,
  awaiting: bool, results: Sequence[str]

## `winter_dragon.cogs.clash.brackets` — `src/winter_dragon/cogs/clash/brackets.py`
Riot's Clash brackets, rebuilt as tournaments from the games the guild's players played.

- module names: QUEUES, DAY_LENGTH, READ_FOR
- `group_games(games: Iterable[SeenGame]) -> list[BracketGames]` — Group ``games`` into brackets: games that share a team and are both main or both consolation games.
- `async collect_games(riot: RiotApi, day: ClashDay, accounts: Iterable[LinkedAccount], budget: Budget) -> list[SeenGame]` — Read the Clash games of ``accounts`` on ``day`` and look up both Riot teams of each; return the games found.
- `window_of(day: ClashDay) -> tuple[datetime, datetime]` — Return when the bot reads the games of ``day``: from its start to a day after it is over.
- `is_over(day: ClashDay, now: datetime) -> bool` — Whether ``day`` has run its course at ``now``.
- `is_followed(session: Session, registration: ClashRegistration, day: ClashDay, now: datetime) -> bool` — Whether the bot still reads the games of ``day``: it started, and its brackets aren't finished yet.
- `players_of(session: Session, registration: ClashRegistration, day: ClashDay) -> set[int]` — Return the members the games of ``day`` are read from: confirmed players of its entries and of its brackets.
- `has_bracket(session: Session, registration: ClashRegistration, day: ClashDay) -> bool` — Whether a Riot bracket of ``day`` was built for ``registration``.
- `sync_brackets(session: Session, registration: ClashRegistration, clash: Clash, day: ClashDay, found: Sequence[BracketGames], accounts: Mapping[str, LinkedAccount], organiser_id: int) -> bool` — Make a tournament of each bracket in ``found``, or bring the one made before up to date; return whether anything changed.
- `mark_played_together(session: Session, registration: ClashRegistration, day: ClashDay, found: Sequence[BracketGames], accounts: Mapping[str, LinkedAccount]) -> bool` — Mark the drawn teams of ``day`` whose every member is on one side of a game in ``found``; return whether any was new.
- `finish_over(session: Session, registration: ClashRegistration, day: ClashDay) -> bool` — Mark the tournaments of ``day`` finished; return whether any changed.
- `results_of(session: Session, registration: ClashRegistration, day: ClashDay) -> list[str]` — Return each guild team's run on ``day``, game by game, for the results on the board.

### `class ClashBracket(LifecycleModel, table=True)`
A tournament the bot built from one Riot bracket of a Clash day.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], tournament_id: int, day_id: int,
  registration_id: int, consolation: bool

### `class ClashTeam(LifecycleModel, table=True)`
What the bot knows of a Riot Clash team in one bracket: its Riot ID and tier. The PUUIDs of its players aren't kept.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], bracket_id: int, team_id: int,
  riot_team_id: str, tier: int

### `@dataclass class SeenTeam`
A Riot Clash team that played a game, as clash-v1 names it, and the PUUIDs of its players in that game.

- fields: riot_id: str, name: str, tier: int, played: frozenset[str]

### `@dataclass class SeenGame`
One Clash game between two Riot teams.

- fields: match_id: str, at: datetime, first: SeenTeam, second: SeenTeam, winner: str
- `@property loser -> str` — The Riot ID of the team that lost.

### `@dataclass class BracketGames`
The games of one bracket, in the order they were played.

- fields: consolation: bool, games: Sequence[SeenGame]
- `@property team_ids -> set[str]` — The Riot IDs of the teams in the bracket.

### `@dataclass class Budget`
How many more accounts and teams one round may ask Riot about.

- fields: left: int
- `spend() -> bool` — Use one lookup; return whether any was left.

## `winter_dragon.cogs.clash.cards` — `src/winter_dragon/cogs/clash/cards.py`
The messages Clash shows: the setup panel and the pickers its Change buttons open.

- `when(moment: datetime, settings: GuildClashSettings) -> str` — Return ``moment`` as the guild shows times: a Discord timestamp, or plain UTC text when it turned timestamps off.
- `on_date(moment: datetime, settings: GuildClashSettings) -> str` — Return ``moment`` with its date like :func:`when`, without how far off it is.
- `at_time(moment: datetime, settings: GuildClashSettings) -> str` — Return only the time of day of ``moment``, as the guild shows times.
- `next_clash_line(day: ClashDay | None, settings: GuildClashSettings) -> str` — Return the line telling which Clash day the bot found next, or that it found none.
- `setup_panel(settings: GuildClashSettings, controls: SetupControls, next_day: ClashDay | None=None) -> Container` — Return the setup panel: each setting with its value and a button to change it, and the next Clash found.
- `picker(setting: Setting, settings: GuildClashSettings, controls: SetupControls) -> Container` — Return the card that asks for ``setting``'s new value with a menu, and a Back button.
- `day_name(clash: Clash, day: ClashDay, settings: GuildClashSettings) -> str` — Return the name the guild's naming pattern gives ``day`` of ``clash``.
- `event_name(name: str, *, cancelled: bool) -> str` — Return ``name`` as a Discord event is called, cut to Discord's limit; a cancelled day's starts with its mark.
- `announcement(clash: Clash, settings: GuildClashSettings) -> list[TextDisplay | MediaGallery]` — Return what every message about ``clash`` starts with: the guild's ping role and banner, when it set them.
- `clash_post(clash: Clash, settings: GuildClashSettings, *, show_region: bool) -> Container` — Return the message announcing ``clash``: its name, banner, and each day with its lock-in and start.

### `class Setting(StrEnum)`
One setting of the setup panel; it's part of its Change button's custom ID.

- attributes: POSTING, TRACKING, CHANNEL, ORGANISER, PING, PLACEMENT, RULES, DEADLINE, TIMESTAMPS, FORMAT
- `@property toggled_column -> str | None` — The settings flag a Change button flips; ``None`` when the button asks for a value first.

### `@dataclass class SetupControls`
The handlers behind the setup panel's buttons and menus.

- fields: change: ComponentHandler, pick: ComponentHandler, back: ComponentHandler, repost: ComponentHandler

## `winter_dragon.cogs.clash.cog` — `src/winter_dragon/cogs/clash/cog.py`
The /clash command group: linking Riot accounts, and the settings panel a guild's Clash is run from.

- module names: YOUR_DATA_PAGE, LINK_MESSAGE, PICKED_COLUMNS, FORM_SETTINGS, HOURS_INPUT, PATTERN_INPUT,
  MAX_REPOST_OPTIONS, BANNER_INPUT
- `is_organiser(interaction: AnyInteraction, settings: GuildClashSettings) -> bool` — Whether the member behind ``interaction`` organises Clash: they may manage the server, or hold the organiser role.

### `class Clash(NeedsRiot, GroupCog, name='clash', description='League of Legends Clash')`
Cog for League of Legends Clash.

- `@property controls -> SetupControls` — The handlers behind the setup panel's buttons and menus.
- `@Cog.command async link(interaction: CommandInteraction) -> None` — Reply with a card whose button opens the dashboard's Riot accounts page.
- `@Cog.command async trust(interaction: CommandInteraction, hours: int) -> None` — Let typed Riot IDs link at once for ``hours``, or end that now with 0; only the bot's owners may.
- `@Cog.command async setup(interaction: GuildCommandInteraction) -> None` — Show the guild's Clash settings, each with a button to change it.
- `@cached_property link_commands -> dict[int, LinkCommand]` — Each member's latest /clash link, by user ID, to follow up on with the accounts they link.
- `@cached_property link_listener -> Listener` — Wakes the cog when the dashboard links an account.
- `@Cog.periodic async tell_links() -> float` — Tell members about their new links, then wait for the next one or :attr:`NoticeSettings.sweep_seconds`.
- `async unload() -> None` — Close the listener's connection, then unload as any cog does.
- `async send_link_notices(now: datetime) -> int` — Tell each member about the accounts they linked; return how many notices were settled.
- `@Cog.component async change_button(interaction: ComponentInteraction, setting: str) -> None` — Flip a toggle, or open the menu or form that changes the setting the clicked button names.
- `@Cog.component async pick_menu(interaction: ComponentInteraction, setting: str) -> None` — Store the channel, role or strategy chosen from a picker, and show the panel again.
- `@Cog.component async back_button(interaction: ComponentInteraction) -> None` — Show the panel again, leaving the picker.
- `@property presence -> ClashPresence` — What sends a Clash's message again.
- `@Cog.component async repost_button(interaction: ComponentInteraction) -> None` — Send the guild's posted Clash again, asking which when there are several.
- `@Cog.component async repost_pick(interaction: ComponentInteraction) -> None` — Send the picked Clash again.
- `@Cog.modal async form_submit(interaction: ModalSubmitInteraction, setting: str) -> None` — Store the deadline, or the naming pattern and banner, a form was submitted with, and show the panel again.
- `riot() -> RiotApi` — Return the client the bot asks Riot with; tests replace it with a fake.

## `winter_dragon.cogs.clash.joining` — `src/winter_dragon/cogs/clash/joining.py`
Joining a Clash day: a captain enters a team, a member joins one or any team, and a member leaves the day again.

- `enter(session: Session, registration: ClashRegistration, day: ClashDay, team: Team, captain_id: Snowflake, settings: GuildClashSettings, now: datetime) -> Entered` — Enter the lasting ``team`` into ``day``, listing its captain and each member who still has to answer.
- `join_team(session: Session, registration: ClashRegistration, day: ClashDay, team: Team, account: LinkedAccount, settings: GuildClashSettings, now: datetime) -> None` — Confirm the owner of ``account`` in ``team`` for ``day``, listing them and starting its entry when needed.
- `leave_day(session: Session, registration: ClashRegistration, day: ClashDay, user_id: Snowflake, now: datetime) -> Listed | None` — Take ``user_id`` out of ``day``: their team's entry, which opens their spot, or the pool; return the entry's listing.

### `@dataclass class Entered`
What entering a team did: its entry, and the members newly listed who still have to answer.

- fields: entry: ClashEntry, asked: Sequence[int]

## `winter_dragon.cogs.clash.link_notices` — `src/winter_dragon/cogs/clash/link_notices.py`
Telling members about the Riot accounts they linked, as a follow-up to their /clash link.

- module names: FOLLOW_UP_MINUTES
- `linked_card(notice: LinkNotice) -> Container` — Return the card telling the member which account they linked, where it plays and how they proved it.

### `class NoticeSettings`
Settings for telling members about their links, in their ``cogs.ini`` section.

- attributes: sweep_seconds

### `@dataclass class LinkCommand`
A member's /clash link, which the bot can follow up on for a while.

- fields: interaction: CommandInteraction, at: datetime
- `answerable(now: datetime) -> bool` — Whether Discord still takes a follow-up to it at ``now``.

## `winter_dragon.cogs.clash.pairs` — `src/winter_dragon/cogs/clash/pairs.py`
Pair results: how often two linked members won games they played in one team, kept per queue and nothing else.

- module names: FLEX_QUEUE, SOLO_DUO_QUEUE, CLASH_QUEUES, TIERS, DIVISIONS, SOLO_DUO_LEAGUE, STEPS_PER_TIER
- `queue_ids(queue: PairQueue) -> tuple[int, ...]` — Return the Riot queue IDs ``queue`` stands for; none for Ranked 5s while no ID is configured.
- `rank_step(tier: str, division: str) -> int | None` — Return the ladder step of ``tier`` and ``division``, only to tell how far two ranks are apart.
- `type PairKey = tuple[int, int, PairQueue]`
- `type Tally = tuple[int, int]`
- `opted_out(session: Session) -> set[int]` — Return the members who turned collection off.
- `opt_out(session: Session, user_id: int) -> None` — Turn collection off for ``user_id``; their earlier results stay until they delete them.
- `opt_in(session: Session, user_id: int) -> None` — Turn collection back on for ``user_id``.
- `async collect_pairs(riot: RiotApi, accounts: Sequence[LinkedAccount], budget: Budget, skipped: Collection[int], reading: Collection[int] | None=None) -> dict[PairKey, Tally]` — Read the latest games of ``accounts`` in each queue's turn and count the pairs; members in ``skipped`` are left out.
- `store_pairs(session: Session, totals: Mapping[PairKey, Tally]) -> bool` — Replace the stored totals of the pairs in ``totals`` with them; return whether anything changed.
- `async collect_ranks(riot: RiotApi, accounts: Sequence[LinkedAccount], budget: Budget, reading: Collection[int]) -> dict[int, tuple[str, str]]` — Read the ranked solo/duo tier and division of the members in ``reading``; return the best of each, by member.
- `store_ranks(session: Session, ranks: Mapping[int, tuple[str, str]]) -> bool` — Replace the stored ranks of the members in ``ranks``; return whether anything changed.
- `ranks_of(session: Session, users: Collection[int]) -> dict[int, int]` — Return the ladder step of each of ``users`` Riot lists a rank for.
- `pair_totals(session: Session, users: Collection[int]) -> dict[tuple[int, int], Tally]` — Return the games and wins of each pair among ``users``, over all queues, by the smaller ID first.
- `results_with(session: Session, user_id: int, others: Iterable[int]) -> dict[int, Tally]` — Return the games and wins ``user_id`` has with each of ``others``, over all queues; pairs without games are left out.

### `class PairQueue(StrEnum)`
The queues pair results are kept for, in the order they are collected.

- attributes: CLASH, RANKED_5S, FLEX, SOLO_DUO

### `class PairSettings`
Settings for collecting pair results, in the ``cogs.ini`` section.

- attributes: check_hours, max_lookups, games_per_queue, members_per_round, ranked_5s_queue

### `class PairResult(LifecycleModel, table=True)`
Games two members won or lost together in one queue. ``user_a`` is the smaller ID of the two.

- fields: ownership: ClassVar[Ownership], anonymised: ClassVar[tuple[str, ...]], user_a: int, user_b: int, queue:
  PairQueue, games: int, wins: int

### `class CollectionOptOut(LifecycleModel, table=True)`
A member who turned pair collection off. Deleting the row turns it back on.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], user_id: int

### `class OfficialRank(LifecycleModel, table=True)`
The tier and division Riot lists a member at in ranked, as league-v4 names them. It is not a rating the bot computes.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], user_id: int, tier: str, division: str

### `class DeleteEmptiedPairs(MemberHiddenHook)`
A pair result whose other member already deleted it is deleted with this member's side, not kept anonymously.

- attributes: tables
- `@classmethod on_member_hidden(session: Session, member_id: Snowflake) -> None` — Delete the pair results the member ``member_id`` shares with someone who deleted theirs.
- `@classmethod on_rows_hidden(session: Session, member_id: Snowflake, model: type[LifecycleModel], ids: Collection[int]) -> set[int]` — Delete the chosen pair results whose other side is gone; the rest are anonymised as usual.

## `winter_dragon.cogs.clash.pairs_cog` — `src/winter_dragon/cogs/clash/pairs_cog.py`
Collects the pair results of linked members from the games Riot lists, a few accounts at a time.

### `class ClashPlayerData(NeedsRiot, Cog)`
Keeps the pair results of every linked member who didn't opt out.

- fields: cursor: int
- `riot() -> RiotApi` — Return the client the bot asks Riot with; tests replace it with a fake.
- `@Cog.periodic async check_pairs() -> None` — Collect one round of pair results.
- `async check() -> None` — Run one round.

## `winter_dragon.cogs.clash.placement` — `src/winter_dragon/cogs/clash/placement.py`
Placing by hand: an organiser reviews, swaps and approves the bot's proposal, or captains pick from the pool.

- `movable(session: Session, registration: ClashRegistration, day: ClashDay) -> list[int]` — Return the members an organiser may move: those proposed into a team, then those on the bench.
- `swap(session: Session, registration: ClashRegistration, day: ClashDay, first: int, second: int) -> None` — Swap the places of members ``first`` and ``second`` in the proposal.
- `approve(session: Session, registration: ClashRegistration, day: ClashDay) -> None` — Confirm every member proposed for ``day``, and mark the proposal approved.
- `awaiting_approval(session: Session, registration: ClashRegistration, day: ClashDay) -> bool` — Whether ``day`` has a proposal that no organiser approved yet.
- `open_entry_of(session: Session, registration: ClashRegistration, day: ClashDay, captain_id: int) -> Listed` — Return the entry on ``day`` led by ``captain_id`` that has an open spot.
- `take(session: Session, registration: ClashRegistration, day: ClashDay, captain_id: int, user_id: int, settings: GuildClashSettings, now: datetime) -> None` — Have the captain ``captain_id`` pick ``user_id`` from the pool into an open spot of their team.
- `waiting(session: Session, registration: ClashRegistration, day: ClashDay) -> list[ClashPoolMember]` — Return the pool members of ``day`` that no team took, in the order they joined.

### `@dataclass class Position`
Where a member stands in a proposal: in an entry, or on the bench when ``entry`` is ``None``.

- fields: entry: ClashEntry | None, account_id: int | None

## `winter_dragon.cogs.clash.pool` — `src/winter_dragon/cogs/clash/pool.py`
The clash pool: members without a team join a Clash day alone, and the draw places them into teams.

- `pool_of(session: Session, registration: ClashRegistration, day: ClashDay) -> list[ClashPoolMember]` — Return the members in the pool of ``day``, in the order they joined.
- `pool_member(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> ClashPoolMember | None` — Return the pool place of ``user_id`` on ``day``, if they have one.
- `draw_of(session: Session, registration: ClashRegistration, day: ClashDay) -> ClashDraw | None` — Return the draw of ``day``, if it was done.
- `is_drawn(session: Session, registration: ClashRegistration, day: ClashDay) -> bool` — Whether the pool of ``day`` was drawn already.
- `is_in_team(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> bool` — Whether an entry of ``registration`` on ``day`` lists ``user_id``.
- `join_pool(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int, account_id: int, settings: GuildClashSettings, now: datetime) -> None` — Put ``user_id`` in the pool of ``day``, playing on ``account_id``.
- `forget_gave_up(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> None` — Drop that ``user_id`` gave up their spot on ``day``, as they play after all.
- `leave_pool(session: Session, member: ClashPoolMember) -> None` — Take ``member`` out of the pool.
- `bench_count(session: Session, user_id: int, before: datetime) -> int` — Return how many Clash weeks before ``before`` the member sat on the bench since they last played.
- `sat_out_together(session: Session, entry: ClashEntry) -> bool` — Whether the members of ``entry`` count as benched: a drawn team short of five that Riot never saw play together.
- `placed_user_ids(session: Session, registration: ClashRegistration, day: ClashDay) -> set[int]` — Return the members listed in a team of ``registration`` on ``day``.
- `weeks_waited(session: Session, settings: GuildClashSettings, day: ClashDay, user_ids: Iterable[int]) -> dict[int, int]` — Return how many Clash weeks each of ``user_ids`` sat out before ``day``; empty when the guild has the bench rule off.
- `by_priority(session: Session, each: Listed, players: Sequence[ClashEntryPlayer], day: ClashDay, settings: GuildClashSettings) -> list[ClashEntryPlayer]` — Return ``players``, members of ``each``, in the order they get its five spots.
- `choose_five(session: Session, registration: ClashRegistration, day: ClashDay, settings: GuildClashSettings) -> bool` — Move the members without a spot of every team with more than five to the pool; return whether there were any.
- `fill_open_spots(session: Session, registration: ClashRegistration, day: ClashDay, settings: GuildClashSettings) -> list[Filled]` — Give the open spots of ``day``'s teams to its bench, once it was drawn; return who got which.
- `draw(session: Session, registration: ClashRegistration, day: ClashDay, settings: GuildClashSettings, *, propose: bool=False) -> None` — Place the pool of ``day`` and mark the day drawn; the caller commits.
- `draw_due(session: Session, registration: ClashRegistration, days: Sequence[ClashDay], settings: GuildClashSettings, now: datetime) -> bool` — Choose each team's five and draw every day of ``registration`` that is due; return whether anything changed.

### `class ClashPoolMember(LifecycleModel, table=True)`
A member waiting in the pool of one Clash day, with the linked account they play on.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], registration_id: int, day_id: int,
  user_id: int, account_id: int | None, left_entry_id: int | None

### `class ClashDraw(LifecycleModel, table=True)`
Marks a Clash day of a registration as drawn: its pool was placed, and what is left is the bench.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], registration_id: int, day_id: int,
  approved: bool

### `class ClashGaveUp(LifecycleModel, table=True)`
A captain who gave up their spot on a Clash day to someone who sat out longer; it counts as sitting the day out.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], registration_id: int, day_id: int,
  user_id: int

### `@dataclass class Candidate`
A member the draw places, and the account they play on.

- fields: user_id: int, account_id: int | None

### `@dataclass class Filled`
A bench member who got a spot that opened in a team.

- fields: listed: Listed, user_id: int

## `winter_dragon.cogs.clash.presence` — `src/winter_dragon/cogs/clash/presence.py`
Whether a Clash's message is still in Discord: a Clash whose message was deleted is abandoned, until it is reposted.

- module names: REASON
- `posted_clashes(session: Session, guild_id: Snowflake, now: datetime) -> list[Clash]` — Return the Clashes the guild has or had a message about and that aren't over at ``now``, earliest first.
- `abandon(session: Session, message_ids: Collection[int], now: datetime) -> list[tuple[Snowflake, Clash]]` — Mark what was posted as ``message_ids`` abandoned; return the Clashes that stopped, each with its guild.

### `@dataclass class ClashPresence(LoggerMixin)`
Abandons the Clashes whose message was deleted, and posts them again when asked.

- fields: client: Client, bind: Engine | Connection, announcer: Announcer
- `async check(guild_id: Snowflake, now: datetime) -> None` — Abandon each of the guild's Clashes whose message is gone, as one deleted while the bot was offline is.
- `async messages_deleted(message_ids: Collection[int], now: datetime) -> None` — Abandon the Clashes that aren't over yet and whose message is among ``message_ids``.
- `repostable(guild_id: Snowflake, now: datetime) -> list[Clash]` — Return the Clashes the guild can repost: those it had a message about that aren't over or cancelled.
- `async repost(registrar: Registrar, guild_id: Snowflake, clash: Clash, now: datetime) -> str` — Send the message of ``clash`` again, with the guild's settings of now, and remove the earlier one.

## `winter_dragon.cogs.clash.registrar` — `src/winter_dragon/cogs/clash/registrar.py`
Posts a guild's registration boards, edits them as entries change, and applies the confirmation deadline.

### `class Registrar(LoggerMixin)`
Keeps a guild's registration boards: one message per Clash, posted once and edited when what it shows changes.

- `async run(guild_id: Snowflake, platforms: Collection[Platform], now: datetime) -> None` — Post a board for each new Clash of a guild that wants one, apply deadlines, and edit changed boards.
- `day_listing(session: Session, registration: ClashRegistration | None, day: ClashDay) -> DayListing` — Return what the board shows for ``day``: its entries, pool or bench, and who plays on which account.
- `async send(guild_id: Snowflake, settings: GuildClashSettings, clash: Clash, now: datetime, *, show_region: bool | None=None) -> bool` — Send the board of ``clash`` to the guild's Clash channel and remember it in place of an earlier one.
- `async refresh(guild_id: Snowflake, clash: Clash, now: datetime, *, show_region: bool | None=None) -> None` — Edit the guild's board of ``clash`` when what it shows changed; a Clash without a board is left alone.

## `winter_dragon.cogs.clash.registration` — `src/winter_dragon/cogs/clash/registration.py`
Clash registration: the teams a guild enters into each Clash day, and which of their members play.

- module names: TEAM_SIZE
- `guilds_using_clash(session: Session, now: datetime) -> list[Snowflake]` — Return the guilds to look after: those that post or track Clashes, and those with a message of one not yet over.
- `stored_registration(session: Session, guild_id: Snowflake, clash: Clash) -> ClashRegistration | None` — Return the guild's registration for ``clash``, abandoned or not, if it has one.
- `registration_of(session: Session, guild_id: Snowflake, clash: Clash) -> ClashRegistration | None` — Return the guild's registration for ``clash``, if it has one that isn't abandoned.
- `is_abandoned(session: Session, guild_id: Snowflake, clash: Clash) -> bool` — Whether the guild deleted every message it had about ``clash``, so the bot leaves the Clash alone.
- `deadline_of(day: ClashDay, settings: GuildClashSettings) -> datetime` — Return when members must have answered for ``day``: the set hours before lock-in opens, else when it opens.
- `players_of(session: Session, entry: ClashEntry) -> list[ClashEntryPlayer]` — Return the members listed in ``entry``, in the order they were listed.
- `listed_on(session: Session, registration: ClashRegistration, day: ClashDay) -> list[Listed]` — Return the entries of ``registration`` on ``day``, oldest first, each with its team and listed members.
- `listing_of(session: Session, registration: ClashRegistration, day: ClashDay, user_id: int) -> tuple[Listed, ClashEntryPlayer] | None` — Return the entry of ``registration`` on ``day`` that lists ``user_id`` and their place in it, if one does.
- `accounts_in(session: Session, user_id: Snowflake, platform: Platform) -> list[LinkedAccount]` — Return the accounts ``user_id`` linked that play on ``platform``.
- `lasting_teams(session: Session, user_id: Snowflake) -> list[Team]` — Return the lasting teams ``user_id`` is in, by name.
- `captained_teams(session: Session, captain_id: Snowflake) -> list[Team]` — Return the lasting teams ``captain_id`` leads, by name.
- `require_answerable(day: ClashDay, settings: GuildClashSettings, now: datetime) -> None` — Refuse once the deadline for ``day`` has passed, or the day is called off.
- `confirm(session: Session, player: ClashEntryPlayer, day: ClashDay, account: LinkedAccount, settings: GuildClashSettings, now: datetime) -> None` — Confirm ``player`` for ``day`` playing on ``account``.
- `leave(session: Session, listed: Listed, player: ClashEntryPlayer) -> None` — Take ``player`` out of the entry, which opens their spot; an entry left without members is removed too.
- `apply_deadline(session: Session, registration: ClashRegistration, days: Sequence[ClashDay], settings: GuildClashSettings, now: datetime) -> bool` — Take every member who hasn't answered out of a day of ``registration`` past its deadline; return whether any was.
- `riot_ids_of(session: Session, players: Sequence[HasAccount]) -> dict[int, str]` — Return the Riot ID each of ``players`` plays on, by user ID; a player without an account has none.

### `class Confirmation(StrEnum)`
What a listed member answered for one Clash day.

- attributes: PENDING, PROPOSED, CONFIRMED, DECLINED

### `class ClashRegistration(LifecycleModel, table=True)`
A guild's registration for one Clash: the board it posted, edited as entries change.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], guild_id: int, first_day_id: int,
  channel_id: int, message_id: int, signature: str, takes_answers: bool, abandoned: bool

### `class ClashEntry(LifecycleModel, table=True)`
A lasting team entered into one Clash day of a registration.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], registration_id: int, day_id: int,
  team_id: int, captain_asked: bool, played_together: bool

### `class ClashEntryPlayer(LifecycleModel, table=True)`
A member listed in an entry, with their answer and the linked account they play on.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], entry_id: int, user_id: int,
  confirmation: Confirmation, account_id: int | None, answered_at: datetime | None, in_client: bool

### `@dataclass class Listed`
An entry with its team and the members listed in it, for the board and for answering.

- fields: entry: ClashEntry, team: Team, players: Sequence[ClashEntryPlayer]
- `@property confirmed -> Sequence[ClashEntryPlayer]` — The members who confirmed.
- `@property open_spots -> int` — How many of the team's five places no listed member takes.

### `class HasAccount(Protocol)`
A member's place in an entry or the pool, with the linked account they play on.

- fields: user_id: int, account_id: int | None

## `winter_dragon.cogs.clash.registration_cog` — `src/winter_dragon/cogs/clash/registration_cog.py`
The registration board's cog: posts boards, applies the deadline, and answers the board's buttons.

- exports: ClashRegistrations, Confirmation
- module names: CHECK_MINUTES, MAX_MENU_OPTIONS, ANY_TEAM

### `@dataclass class ThreadNews`
What a click means for others: lines for the board's thread, and a warning for the member who clicked.

- fields: lines: list[tuple[str, Sequence[ActionRow]]], warning: str

### `class ClashRegistrations(NeedsRiot, Cog)`
The registration boards of the guilds that use Clash.

- `@classmethod board_controls() -> BoardControls` — Return the handlers behind the board's buttons.
- `@property controls -> BoardControls` — The handlers behind the board's buttons.
- `@property review_controls -> ReviewControls` — The handlers behind an organiser's approval panel.
- `@property registrar -> Registrar` — What posts and edits the boards.
- `@property presence -> ClashPresence` — What abandons the Clashes whose message was deleted.
- `@Cog.listener async on_message_delete(event: MessageDelete) -> None` — Abandon the Clash whose message was deleted.
- `@Cog.listener async on_messages_delete(event: MessageDeleteBulk) -> None` — Abandon the Clashes whose messages were deleted together with others.
- `@Cog.periodic async check_boards() -> None` — Post and update the boards of every guild that uses Clash.
- `async check(now: datetime) -> None` — Run one check as of ``now``.
- `@Cog.component async join_button(interaction: ComponentInteraction, day_id: str) -> None` — Confirm a member for the day: in the team that lists them, in one they pick, or in any team.
- `@Cog.component async join_pick(interaction: ComponentInteraction, day_id: str) -> None` — Confirm the member in the team they picked, or in any team.
- `@Cog.component async account_pick(interaction: ComponentInteraction, day_id: str, target: str) -> None` — Confirm the member in ``target``, a team or any team, with the account they picked.
- `@Cog.component async give_up_button(interaction: ComponentInteraction, day_id: str, team_id: str) -> None` — Take the captain who was asked out of their team's five, which counts as sitting the day out.
- `@Cog.component async leave_button(interaction: ComponentInteraction, day_id: str) -> None` — Take the member out of the day: their team's entry, which opens their spot, or the pool.
- `@Cog.component async team_button(interaction: ComponentInteraction, day_id: str) -> None` — Enter the captain's team into the day, asking which when they lead several.
- `@Cog.component async team_pick(interaction: ComponentInteraction, day_id: str) -> None` — Enter the picked team into the day.
- `@Cog.component async review_button(interaction: ComponentInteraction, day_id: str) -> None` — Show an organiser the proposed placement for the day, with the controls to change and approve it.
- `@Cog.component async swap_first(interaction: ComponentInteraction, day_id: str) -> None` — Take the first member of a swap, and ask who to swap them with.
- `@Cog.component async swap_second(interaction: ComponentInteraction, day_id: str, first: str) -> None` — Swap the two picked members' places in the proposal, and show the panel again.
- `@Cog.component async approve_button(interaction: ComponentInteraction, day_id: str) -> None` — Approve the proposed placement: everyone proposed is confirmed.
- `@Cog.component async take_button(interaction: ComponentInteraction, day_id: str) -> None` — Offer a captain with an open spot the members waiting in the pool.
- `@Cog.component async take_pick(interaction: ComponentInteraction, day_id: str) -> None` — Place the picked pool member in the captain's open spot.

## `winter_dragon.cogs.clash.riot_deletions` — `src/winter_dragon/cogs/clash/riot_deletions.py`
Riot forwards its users' deletion requests as lists of account identifiers; this purges what the bot holds for them.

- module names: CLASH_DATA, SEPARATORS
- `parse_identifiers(text: str) -> set[str]` — Return the identifiers in ``text``, which Riot's list separates by lines, spaces, commas or semicolons.

### `@dataclass class DeletionReport`
What acting on a list of identifiers did; it names no identifier.

- fields: given: int, accounts: int, members: int, unknown: int

### `class RiotDeletions(LoggerMixin)`
Purges the accounts Riot's deletion requests name, and what the bot collected for their members.

- `purge(identifiers: Collection[str], now: datetime) -> DeletionReport` — Purge every linked account whose PUUID is in ``identifiers``, and the data collected for it; return the counts.

## `winter_dragon.cogs.clash.schedule` — `src/winter_dragon/cogs/clash/schedule.py`
The Clash schedule: the Clash days Riot lists, and what a guild posts and makes for them.

- module names: NAME_SEPARATORS, DAY_NUMBER, CANCELLED_MARK
- `clash_title(name_key: str) -> str` — Return the name Riot's ``name_key`` stands for: ``worlds`` is ``Worlds Clash``, ``bard_cup`` is ``Bard Cup``.
- `group_clashes(days: Iterable[ClashDay]) -> list[Clash]` — Return ``days`` grouped into Clashes: days on one platform with one name and theme, starting close together.
- `store_days(session: Session, platform: Platform, tournaments: Iterable[ClashTournament]) -> list[ClashDay]` — Store the Clash days ``tournaments`` list on ``platform``, updating those stored before; return them. The caller commits.
- `stale_platforms(session: Session, platforms: Iterable[Platform], now: datetime) -> list[Platform]` — Return those of ``platforms`` whose Clashes weren't read from Riot within :attr:`ScheduleSettings.check_hours`.
- `async fetch_days(bind: Engine | Connection, riot: Callable[[], RiotApi], platforms: Iterable[Platform], now: datetime, *, force: bool=False) -> dict[Platform, RiotUnavailable]` — Read the Clashes of each of ``platforms`` not read lately from Riot, and store their days.
- `open_clashes(session: Session, platforms: Iterable[Platform], now: datetime) -> list[Clash]` — Return the Clashes stored on ``platforms`` that aren't over at ``now``, earliest first.
- `next_day(session: Session, now: datetime) -> ClashDay | None` — Return the next Clash day that starts after ``now`` and isn't cancelled, on any platform.
- `digest(text: str) -> str` — Return a short digest of ``text``, to tell when what a post shows changed.
- `stored_post(session: Session, guild_id: Snowflake, clash: Clash) -> ClashPost | None` — Return the guild's post of ``clash``, abandoned or not, if it has one.
- `post_of(session: Session, guild_id: Snowflake, clash: Clash) -> ClashPost | None` — Return the guild's post of ``clash``, if it has one that isn't abandoned.
- `event_of(session: Session, guild_id: Snowflake, day: ClashDay) -> ScheduledEventLink | None` — Return the guild's link to the Discord event of ``day``, if it made one.
- `async guild_member_accounts(client: Client, bind: Engine | Connection, guild_id: Snowflake) -> list[LinkedAccount]` — Return the linked accounts of the guild's members; a member who left brings none.
- `async guild_platforms(client: Client, bind: Engine | Connection, guild_id: Snowflake) -> set[Platform]` — Return the platforms the linked accounts of the guild's members play on; a member who left brings none.
- `clash_of(session: Session, day_id: int) -> Clash | None` — Return the Clash that the stored day ``day_id`` belongs to, with all its days; ``None`` when there is no such day.

### `class ScheduleSettings`
Settings for the Clash schedule, in its ``cogs.ini`` section.

- attributes: check_hours, tick_minutes, event_hours, same_clash_days, location

### `class ClashDay(LifecycleModel, table=True)`
One Clash day as Riot lists it on a platform; shared data, owned by no guild.

- fields: natural_key: ClassVar[tuple[str, ...]], riot_id: int, platform: Platform, theme_id: int, name_key: str,
  name_key_secondary: str, lock_in_at: datetime, starts_at: datetime, cancelled: bool

### `class ScheduleFetch(LifecycleModel, table=True)`
When the bot last read a platform's Clashes from Riot; shared data, owned by no guild.

- fields: natural_key: ClassVar[tuple[str, ...]], platform: Platform, fetched_at: datetime

### `class ClashPost(LifecycleModel, table=True)`
A guild's message announcing one Clash, edited as its days change.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], guild_id: int, first_day_id: int,
  channel_id: int, message_id: int, signature: str, abandoned: bool

### `class ScheduledEventLink(LifecycleModel, table=True)`
The Discord scheduled event a guild made for one Clash day.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], guild_id: int, day_id: int, event_id:
  int, closed: bool

### `@dataclass class Clash`
The Clash days of one Clash on one platform, earliest first.

- fields: days: Sequence[ClashDay]
- `@property first -> ClashDay` — The Clash's earliest day.
- `@property platform -> Platform` — The server the Clash is played on.
- `@property title -> str` — The Clash's name, such as ``Worlds Clash``.
- `@property cancelled -> bool` — Whether every day of the Clash is cancelled.
- `number_of(day: ClashDay) -> int` — Return ``day``'s number: the one in Riot's key for it, else its place among the Clash's days.
- `@property ends_at -> datetime` — When the Clash's last day is over.

## `winter_dragon.cogs.clash.schedule_cog` — `src/winter_dragon/cogs/clash/schedule_cog.py`
Keeps the Clash days Riot lists, and has each guild that uses Clash announce them.

### `class ClashSchedule(NeedsRiot, Cog)`
Asks Riot which Clashes are on for every guild that uses Clash, then has each of them announce those.

- `@property announcer -> Announcer` — What posts and makes the guilds' Clashes.
- `riot() -> RiotApi` — Return the client the bot asks Riot with; tests replace it with a fake.
- `@Cog.periodic async check_schedule() -> None` — Fetch the Clash days of the platforms a Clash guild's members play on, when stale, then announce them.
- `async check(now: datetime) -> None` — Run one check as of ``now``: fetch stale days for every guild that uses Clash, then announce them.

## `winter_dragon.cogs.clash.settings` — `src/winter_dragon/cogs/clash/settings.py`
A guild's Clash settings: which parts of Clash it uses, where posts go, who organises, and how posts look.

- module names: DEFAULT_NAMING_PATTERN, MAX_NAMING_PATTERN_LENGTH, MAX_BANNER_URL_LENGTH, MAX_DEADLINE_HOURS,
  NAMING_PATTERN
- `settings_of(session: Session, guild_id: Snowflake) -> GuildClashSettings` — Return the Clash settings of the guild ``guild_id``; a guild that never changed any gets the defaults, unsaved.
- `change_settings(session: Session, guild_id: Snowflake, **changes: object) -> GuildClashSettings` — Set the named settings of the guild ``guild_id``, keeping the others; return the stored row. The caller commits.
- `is_naming_pattern(pattern: str) -> bool` — Whether ``pattern`` is a usable naming pattern: short, plain text with only ``{clash}`` and ``{n}`` in braces.
- `clash_day_name(pattern: str, clash: str, day: int) -> str` — Return the name ``pattern`` gives day ``day`` of the Clash called ``clash``.

### `class Posting(StrEnum)`
What the bot posts for each Clash; a Clash already posted stays as it was posted when this changes.

- attributes: OFF, SCHEDULE, REGISTRATION
- `@property label -> str` — The choice's name, as the setup panel shows it.
- `@property description -> str` — What the bot posts, in one sentence.

### `class PlacementStrategy(StrEnum)`
How members of the clash pool are placed into teams.

- attributes: AUTOMATIC, APPROVAL, CAPTAINS_PICK
- `@property label -> str` — The strategy's name, as the setup panel shows it.
- `@property description -> str` — What the strategy does, in one sentence.

### `class PlacementRule(StrEnum)`
A rule the automatic draw follows after the hard rule that members are placed only within their region.

- attributes: KEEP_TEAMS, BENCH_FIRST, PAIR_RESULTS, OFFICIAL_RANK
- `@property column -> str` — The settings column that switches the rule on or off.
- `@property label -> str` — The rule's name, as the setup panel shows it.
- `@property description -> str` — What the rule does, in one sentence.

### `class GuildClashSettings(DiscordKeyedModel, table=True)`
One guild's Clash settings; ``id`` is the guild's. A guild without a row has every default.

- fields: ownership: ClassVar[Ownership], posting: Posting, tracking_enabled: bool, channel_id: int | None,
  organiser_role_id: int | None, ping_role_id: int | None, placement: PlacementStrategy, deadline_hours_before: int |
  None, timestamps: bool, banner_url: str | None, naming_pattern: str, keep_teams: bool, bench_first: bool,
  pair_results: bool, official_rank: bool
- `@property posts_board -> bool` — Whether a new Clash gets a registration board: to register on, or to show the teams tracking follows.
- `rule_on(rule: PlacementRule) -> bool` — Whether the guild follows ``rule``.

## `winter_dragon.cogs.clash.spots` — `src/winter_dragon/cogs/clash/spots.py`
A team's five spots while members still join: who may be benched, and a captain giving up the spot they keep.

- `mentions(user_ids: Sequence[int]) -> str` — Return the members ``user_ids`` as mentions in a sentence: ``@A, @B and @C``.
- `crowd_of(session: Session, each: Listed, day: ClashDay, settings: GuildClashSettings) -> Crowd` — Return how crowded the entry ``each`` gets on ``day`` if everyone it lists accepts.
- `outwaited_captain(session: Session, each: Listed, day: ClashDay, settings: GuildClashSettings) -> int | None` — Return the captain of ``each`` when five others who confirmed sat out longer, so only being captain keeps their spot.
- `give_up_spot(session: Session, registration: ClashRegistration, day: ClashDay, team_id: int, user_id: int, settings: GuildClashSettings, now: datetime) -> str` — Take the captain ``user_id`` out of their team's entry, which counts as sitting the day out; return the team's name.

### `@dataclass class Crowd`
How many members a team lists for a day, and who of them gets no spot if everyone accepts.

- fields: size: int, at_risk: Sequence[int]

## `winter_dragon.cogs.clash.testing` — `src/winter_dragon/cogs/clash/testing.py`
Test setup shared by the Clash tests: a stored Clash, linked members, teams, and button presses.

- module names: GUILD, CHANNEL, BOARD_MESSAGE, NOW, DAY_ONE, DAY_TWO, LOCK_IN_ONE
- `tournament(riot_id: int, day: str, start: datetime) -> ClashTournament` — Return Riot's Clash tournament ``riot_id``, the Worlds Clash day ``day``, that starts at ``start``.
- `asker(user_id: int) -> User` — Return the Discord user ``user_id``, as the one who presses a button.
- `link(engine: Engine, user_id: int, platform: Platform=Platform.EUW1, name: str='Player') -> int` — Link a Riot account of ``user_id`` on ``platform``, going by ``name``; return its ID.
- `enable(engine: Engine, **changes: object) -> None` — Turn registration on for the test guild, with its Clash channel set, and apply ``changes`` to its settings.
- `store_world_days(engine: Engine) -> tuple[int, int]` — Store the two days of the test Worlds Clash on EUW; return their IDs, first day first.
- `make_team(engine: Engine, *members: int) -> int` — Create a lasting team led by the first of ``members``, and join the others to it; return its ID.
- `nested(components: list[dict[str, Any]]) -> Generator[dict[str, Any]]` — Yield every component of ``components``, and the ones inside them.
- `texts(components: list[dict[str, Any]]) -> str` — Return the text of every text display in ``components``.
- `labels(components: list[dict[str, Any]]) -> list[str]` — Return the label of every button in ``components``.
- `async posted(cog: ClashRegistrations, at: datetime=NOW) -> None` — Run one registration check as of ``at``.
- `board_text(client: RecordingClient) -> str` — Return the text of the board as the bot last sent or edited it.
- `refusal(client: RecordingClient) -> str` — Return what the bot last told the member: a refusal is an ephemeral reply.
- `async click(cog: ClashRegistrations, handler: Any, make: Callable[..., ComponentInteraction], user_id: int, day: int, values: list[str] | None=None, *, permissions: Permissions | None=None, params: tuple[str, ...]=()) -> None` — Have the member ``user_id`` press the button, or pick from the menu, ``handler`` of the day ``day``.
- `async entered(engine: Engine, cog: ClashRegistrations, make: Callable[..., ComponentInteraction], day: int, *members: int) -> int` — Post the board, then have the first of ``members`` enter a new team of them into ``day``; return the team's ID.
- `seed_history(engine: Engine, user_id: int, *played: bool) -> None` — Give ``user_id`` an earlier Clash week for each of ``played``, oldest first.
- `thread_texts(client: RecordingClient) -> list[str]` — Return what the bot wrote in the board's thread, oldest first.
- `menu_options(client: RecordingClient) -> dict[str, str]` — Return the options of the menu the bot last showed the member, label by value.
- `puuid_of(user_id: int, platform: Platform=Platform.EUW1, name: str='Player') -> str` — Return the PUUID that :func:`link` gives the account of ``user_id`` going by ``name``.

## `winter_dragon.cogs.clash.thread` — `src/winter_dragon/cogs/clash/thread.py`
The thread under a Clash's board, where the bot tells teams what concerns them without filling the channel.

- module names: REASON

### `class BoardThread(LoggerMixin)`
Writes in the thread of one board, which the first message starts.

- `async say(content: str, components: Sequence[ActionRow]=()) -> None` — Write ``content`` in the thread, with ``components`` under it; a failure is logged.

## `winter_dragon.cogs.clash.tracking` — `src/winter_dragon/cogs/clash/tracking.py`
Tracking: following members' Clash teams in the League client, and reminding captains before lock-in.

- `async poll(riot: RiotApi, accounts: Sequence[LinkedAccount], limit: int) -> dict[str, ClashTeam]` — Ask Riot which Clash team each of the first ``limit`` ``accounts`` is on; return the teams by account PUUID.
- `apply_client(session: Session, registration: ClashRegistration, clash: Clash, polled: Mapping[str, ClashTeam], accounts: Mapping[str, LinkedAccount]) -> bool` — Mark who is on the Riot team of each day and enter Riot teams nobody registered; return whether anything changed.
- `is_ready(each: Listed) -> bool` — Whether the team has all five places taken by players on the Riot team.
- `reminder_due(day: ClashDay, now: datetime) -> bool` — Whether ``now`` is within the reminder window before ``day``'s lock-in, which is before its start.
- `reminded(session: Session, registration: ClashRegistration, day: ClashDay) -> bool` — Whether the reminder for ``day`` was posted.
- `mark_reminded(session: Session, registration: ClashRegistration, day: ClashDay, channel_id: int) -> None` — Remember that the reminder for ``day`` was posted.
- `reminder_lines(session: Session, registration: ClashRegistration, day: ClashDay) -> tuple[list[str], list[str]]` — Return who to name in the reminder of ``day``: the captains of ready teams, then those of short teams.

### `class TrackingSettings`
Settings for following Clash teams in the client, in the ``cogs.ini`` section.

- attributes: poll_minutes, max_lookups, reminder_minutes

### `class ClashReminder(LifecycleModel, table=True)`
Marks that a guild's lock-in reminder for one Clash day was posted, so it is posted once.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], registration_id: int, day_id: int,
  channel_id: int

## `winter_dragon.cogs.clash.tracking_cog` — `src/winter_dragon/cogs/clash/tracking_cog.py`
Follows the members of guilds that turned tracking on through Riot's Clash API, and reminds captains before lock-in.

### `class ClashTracking(NeedsRiot, Cog)`
Marks who is on their Clash team in the client, enters teams made in the client first, and sends the reminder.

- `riot() -> RiotApi` — Return the client the bot asks Riot with; tests replace it with a fake.
- `@property registrar -> Registrar` — What edits the boards.
- `@Cog.periodic async check_tracking() -> None` — Follow the Clash teams of every guild with tracking on.
- `async check(now: datetime) -> None` — Run one round as of ``now``.
- `async client_send(channel_id: int, card: Container) -> bool` — Send ``card`` to the channel; return whether Discord took it.

## `winter_dragon.cogs.fuel` — `src/winter_dragon/cogs/fuel.py`
The /fuel command group: log refuels, and graph fuel efficiency over time.

- `member_units(session: Session, user_id: Snowflake) -> FuelUnits` — Return the units ``user_id`` picked, or km/L when they never did.
- `parse_refuel_date(value: str) -> datetime | None` — Return midnight UTC of the ``YYYY-MM-DD`` day in ``value``, or ``None`` when it isn't one.
- `graphable(refuels: Sequence[CarFuels], units: FuelUnits=FuelUnits.KM_PER_L) -> list[tuple[datetime, float]]` — Return the ``(date, efficiency in units)`` of each of ``refuels`` that added fuel, oldest first.
- `render_efficiency_graph(refuels: Sequence[CarFuels], units: FuelUnits=FuelUnits.KM_PER_L) -> bytes` — Return a PNG line graph of the efficiency of ``refuels`` over time, oldest first; refuels without fuel are left out.

### `class FuelSettings`
Settings for /fuel, in its ``cogs.ini`` section.

- attributes: graph_width_inches, graph_height_inches, graph_filename

### `class FuelUnits(StrEnum)`
How a member wants fuel efficiency shown; refuels are stored as distance and amount either way.

- attributes: KM_PER_L, L_PER_100_KM
- `convert(km_per_l: float) -> float` — Return ``km_per_l`` in these units; a value of 0 or less has no L/100km, so it gives 0.

### `class FuelPreferences(DiscordKeyedModel, table=True)`
A member's fuel settings; ``id`` is their Discord user ID, and they own it.

- fields: ownership: ClassVar[Ownership], units: FuelUnits

### `class CarFuels(LifecycleModel, table=True)`
One refuel a user logged; ``user_id`` is their Discord user ID, and they own it.

- fields: ownership: ClassVar[Ownership], user_id: int, amount: float, distance: float, price: float, timestamp:
  datetime, refueled_at: datetime | None
- `@property refuel_date -> datetime` — When the refuel happened: ``refueled_at``, or the entry time when that is empty.
- `@property efficiency -> float` — Distance driven per unit of fuel (km/L).
- `efficiency_in(units: FuelUnits) -> float` — Return the efficiency of this refuel in ``units``.

### `class Fuel(GroupCog, name='fuel', description="Track your car's refuels and fuel efficiency")`
Logs a user's refuels and graphs their fuel efficiency.

- `async load() -> None` — Create the refuel table if missing.
- `@Cog.command async add(interaction: CommandInteraction, price: float, distance: float, amount: float, date: str | None=None) -> None` — Store a refuel for the invoking user, dated ``date`` (``YYYY-MM-DD``, UTC) or now.
- `@Cog.command async efficiency(interaction: CommandInteraction) -> None` — Reply with a graph of the invoking user's fuel efficiency.
- `async units_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the units that contain what was typed.
- `@Cog.command async units(interaction: CommandInteraction, units: str) -> None` — Store the invoking user's fuel efficiency units.

## `winter_dragon.cogs.hangman.cards` — `src/winter_dragon/cogs/hangman/cards.py`
The message a hangman game shows, and its Guess button.

- module names: GALLOWS
- `drawing(wrong: int) -> str` — Return the gallows after ``wrong`` wrong guesses.
- `game_message(game: HangmanGame, participants: Sequence[int]=()) -> str` — Return the text of the game's message: the drawing, the word so far, the wrong guesses and, once over, the result.
- `guess_buttons(guess_button: ComponentHandler, game: HangmanGame) -> list[ActionRow]` — Return the row holding the Guess button of ``game``; none once the game is over.

## `winter_dragon.cogs.hangman.cog` — `src/winter_dragon/cogs/hangman/cog.py`
The /hangman command: start a game, and guess at it with a button and a modal.

- module names: MODAL_INPUT

### `class Hangman(Cog)`
Plays hangman in a channel: each game is one message, anyone may guess, and a channel can hold several.

- attributes: rng
- `async load() -> None` — Create the hangman tables if missing.
- `@Cog.command async hangman(interaction: GuildCommandInteraction) -> None` — Start a game: a message with a Guess button that anyone in the channel may use.
- `@Cog.component async guess_button(interaction: ComponentInteraction, game_id: str) -> None` — Open the modal for guessing a letter or the whole word.
- `@Cog.modal async guess_modal(interaction: ModalSubmitInteraction, game_id: str) -> None` — Apply the submitted guess to the game and update its message.

## `winter_dragon.cogs.hangman.models` — `src/winter_dragon/cogs/hangman/models.py`
The hangman tables: a game, and the members who took part in it.

- module names: MAX_WRONG_GUESSES, HANGMAN_TABLES

### `class HangmanStatus(StrEnum)`
Where a hangman game is: still being guessed, or over with a result.

- attributes: ACTIVE, WON, LOST

### `class HangmanGame(LifecycleModel, table=True)`
One hangman game in a channel, owned by its guild; it keeps its state while active and its result once over.

- fields: ownership: ClassVar[Ownership], guild_id: int, channel_id: int, word: str, letters: str, wrong_words: str,
  status: HangmanStatus, finished_at: datetime | None
- `@property wrong_letters -> str` — The guessed letters that are not in the word.
- `@property wrong_word_list -> list[str]` — The wrong whole-word guesses.
- `@property wrong_count -> int` — How many lives the game has cost: wrong letters plus wrong words.
- `@property masked -> str` — The word with the letters not guessed yet hidden as ``_``.
- `@property solved -> bool` — Whether every letter of the word was guessed.

### `class HangmanParticipant(LifecycleModel, table=True)`
A member who guessed a correct letter in a game; every Participant of a won game is credited.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], game_id: int, user_id: int

## `winter_dragon.cogs.hangman.service` — `src/winter_dragon/cogs/hangman/service.py`
The rules of hangman: starting a game, and what a guess does to it.

- module names: WORDS_FILE
- `load_words() -> list[str]` — Return the words of the bundled list.
- `start_game(session: Session, *, guild_id: Snowflake, channel_id: Snowflake, rng: Random, words: list[str] | None=None) -> HangmanGame` — Store a new game in the channel with a word drawn from ``words`` (default: the bundled list).
- `parse_guess(text: str) -> str` — Return ``text`` as a guess: a single letter or a whole word, lowercase; refuse anything else.
- `guess(session: Session, game: HangmanGame, user_id: Snowflake, text: str) -> Guess` — Apply ``text`` (one letter or the whole word) from ``user_id`` to ``game``; the caller commits.
- `participants_of(session: Session, game: HangmanGame) -> list[int]` — Return the IDs of the members who took part in ``game``, in the order they joined.

### `class Guess(StrEnum)`
What a guess did to a game.

- attributes: CORRECT_LETTER, WRONG_LETTER, CORRECT_WORD, WRONG_WORD

## `winter_dragon.cogs.health` — `src/winter_dragon/cogs/health.py`
Tells the container's healthcheck that the bot is connected to Discord; see :mod:`winter_dragon.health`.

- module names: TOUCH_INTERVAL

### `class Health(Cog)`
Touches :data:`~winter_dragon.health.ALIVE_FILE` every :data:`TOUCH_INTERVAL` while every shard is alive.

- `@Cog.periodic async touch_alive_file() -> None` — Touch the alive file, but only while :attr:`~wd_discord.gateway.sharding.ShardManager.alive`.

## `winter_dragon.cogs.heartbeat` — `src/winter_dragon/cogs/heartbeat.py`
A cog demonstrating independent background work, not just reacting to dispatch events.

### `class HeartbeatSettings`
Settings for the heartbeat, in its ``cogs.ini`` section.

- attributes: interval

### `class Heartbeat(Cog)`
Logs "still alive" every :attr:`HeartbeatSettings.interval` seconds for as long as the cog is loaded.

- `@Cog.periodic async beat() -> None` — Log a heartbeat; the bot repeats it at the configured interval and stops when the cog unloads.

## `winter_dragon.cogs.invite` — `src/winter_dragon/cogs/invite.py`
The /invite command group: invite the bot to a guild, or join the support guild.

- module names: NO_SUPPORT_INVITE
- `async invite_channel(client: Client, guild_id: Snowflake) -> BaseChannel | NetworkError | None` — Return the channel to invite people to in the guild ``guild_id``: its system channel, else its first text channel.

### `class InviteSettings`
Settings for /invite, in its ``cogs.ini`` section.

- attributes: support_invite_max_age

### `class Invite(GroupCog, name='invite', description='Invite the bot to your guild, or join its support guild')`
Cog for inviting the bot to a guild or getting support.

- `@Cog.command async bot_invite(interaction: CommandInteraction) -> None` — Reply with the link that adds the bot to a guild.
- `@Cog.command async support_invite(interaction: CommandInteraction) -> None` — Reply with a single-use, short-lived invite to the support guild.

## `winter_dragon.cogs.message_logger` — `src/winter_dragon/cogs/message_logger.py`
A cog that logs real gateway dispatch events at DEBUG level.

### `class MessageLogger(Cog)`
Logs every READY/MESSAGE_CREATE/GUILD_CREATE it's dispatched, at DEBUG level.

- `@Cog.listener async on_ready(ready: Ready) -> None` — Log a shard's READY.
- `@Cog.listener async on_message_create(message: Message) -> None` — Log a dispatched MESSAGE_CREATE event.
- `@Cog.listener async on_guild_create(guild: Guild) -> None` — Log a dispatched GUILD_CREATE event.

## `winter_dragon.cogs.metrics` — `src/winter_dragon/cogs/metrics.py`
Serves the bot's Prometheus metrics on ``/metrics``; see :mod:`winter_dragon.metrics`.

### `class Metrics(Cog)`
Starts the ``/metrics`` endpoint with the bot's stats, timings and gateway event counts.

- `async load() -> None` — Serve the bot's metrics, read from this cog's bot at each scrape.

## `winter_dragon.cogs.percentage` — `src/winter_dragon/cogs/percentage.py`
A cog with a single command: a random compatibility percentage between two users.

- `record_check(session: Session, user_id: Snowflake, target_id: Snowflake, target_name: str) -> CompatibilityCheck` — Store that ``user_id`` checked ``target_id``, or refresh the earlier check of the same pair; the caller commits.
- `calculate_percentage(user_id_a: Snowflake, user_id_b: Snowflake) -> int` — Compute a random 0-100 percentage, seeded by both user IDs (order-independent).
- `build_love_embed(target: User, percent: int) -> Embed` — Build the "Love Meter" embed for ``target`` with the given compatibility ``percent``.

### `class PercentageSettings`
Settings for /love, in its ``cogs.ini`` section.

- attributes: love_color

### `class CompatibilityCheck(LifecycleModel, table=True)`
A member's check of their compatibility with another user; ``user_id`` is the member who asked, and they own it.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], user_id: int, target_id: int,
  target_name: str, checked_at: datetime

### `class Love(Cog)`
Cog for the /love command.

- `async load() -> None` — Create the compatibility check table if missing.
- `@Cog.command async love(interaction: CommandInteraction, user: User) -> None` — Reply with a random compatibility love between the invoking user and ``user``.

## `winter_dragon.cogs.privacy.cog` — `src/winter_dragon/cogs/privacy/cog.py`
Privacy: soft-deleted records are purged for good once they've been deleted for :data:`RETENTION`.

- `command_path(interaction: CommandInteraction) -> str` — Return the full name of the command ``interaction`` ran, with its group and subcommand: ``reminder add``.

### `class Privacy(Cog)`
Purges soft-deleted records daily, and hides the data of departed guilds and of members who asked.

- `async load() -> None` — Create the privacy tables; the bot then starts :meth:`purge_daily`.
- `@Cog.periodic async purge_daily() -> None` — Purge what's due now; the bot repeats it every :data:`PURGE_INTERVAL` while the cog is loaded.
- `@Cog.listener async on_guild_delete(event: GuildDelete) -> None` — Hide the data of a guild that removed the bot; a guild that only went offline keeps it.
- `@Cog.listener async on_guild_create(guild: GatewayGuild) -> None` — Bring back the data a guild had when it removed the bot, if it's back within :data:`RETENTION`.
- `async request_deletion(member_id: Snowflake, now: datetime) -> None` — Hide all of the member ``member_id``'s data at ``now`` (:func:`hide_member_data`); :meth:`purge` deletes it later.
- `deletion_steps(member_id: Snowflake) -> Generator[tuple[DeletionStep, datetime]]` — Yield the steps the member ``member_id``'s deletion request got through, with when, in order.
- `@Cog.listener async on_interaction(interaction: AnyInteraction) -> None` — Count a run of an application command; autocomplete and component interactions don't count.
- `usage(member_id: Snowflake) -> Generator[UsageCount]` — Yield the member ``member_id``'s command usage counts, day by day.
- `async purge(now: datetime) -> None` — Hard-delete every lifecycle row soft-deleted more than :data:`RETENTION` before ``now``, children first.

## `winter_dragon.cogs.privacy.domain` — `src/winter_dragon/cogs/privacy/domain.py`
The privacy tables, and the rules for hiding a member's or a guild's data, for the privacy cog and the dashboard.

- module names: RETENTION, PURGE_INTERVAL, USAGE_RETENTION, PRIVACY_TABLES
- `purge_order(models: Iterable[type[LifecycleModel]]) -> list[type[LifecycleModel]]` — Return ``models`` children first: a table that points at another (by foreign key) comes before it.
- `stored_models(bind: Engine | Connection) -> list[type[LifecycleModel]]` — Return every lifecycle model whose table exists in ``bind``, children first.
- `hide_owned(session: Session, models: Iterable[type[LifecycleModel]], now: datetime, *, member: Snowflake | None=None, guild: Snowflake | None=None) -> None` — Soft-delete at ``now`` every alive row of ``models`` owned by ``member`` and/or ``guild``.
- `anonymise_member(session: Session, models: Iterable[type[LifecycleModel]], member_id: Snowflake) -> None` — Replace ``member_id`` with :data:`~wd_db.extension.lifecycle.DELETED_MEMBER` in every alive row's anonymised columns.
- `hide_member_data(bind: Engine | Connection, member_id: Snowflake, now: datetime) -> bool` — Hide all of the member ``member_id``'s data at ``now``, for their deletion request; ``False`` if it was already.
- `removable_rows[M: LifecycleModel](model: type[M], member_id: Snowflake, stored: Collection[type[LifecycleModel]]) -> SelectOfScalar[M]` — Select the ``model`` rows a deletion request by ``member_id`` removes: owned, hook-removed and anonymised rows.
- `removable_only(bind: Engine | Connection, member_id: Snowflake, chosen: Mapping[type[LifecycleModel], Collection[int]]) -> dict[type[LifecycleModel], set[int]]` — Return ``chosen`` (IDs by table) with only the rows a deletion request by ``member_id`` removes.
- `category_rows(bind: Engine | Connection, member_id: Snowflake, names: Collection[str]) -> dict[type[LifecycleModel], set[int]]` — Return the IDs of every row a deletion request by ``member_id`` removes, in the tables of the categories ``names``.
- `hide_member_rows(bind: Engine | Connection, member_id: Snowflake, chosen: Mapping[type[LifecycleModel], Collection[int]], now: datetime, *, delete_now: bool=False) -> MemberRowsHidden` — Hide the rows ``chosen`` (IDs by table) of the member ``member_id``'s data at ``now``, as a deletion request would.
- `purge_rows(bind: Engine | Connection, model: type[LifecycleModel], ids: Iterable[int]) -> list[tuple[int, Exception]]` — Hard-delete the ``model`` rows ``ids``, each on its own; return the IDs that failed, with why.
- `restorable_rows(bind: Engine | Connection, member_id: Snowflake, now: datetime) -> dict[type[LifecycleModel], set[int]]` — Return the IDs, by table, of the rows the member ``member_id`` hid that they can still restore at ``now``.
- `restore_member_rows(bind: Engine | Connection, member_id: Snowflake, chosen: Mapping[type[LifecycleModel], Collection[int]], now: datetime) -> int` — Bring back the rows ``chosen`` (IDs by table) the member ``member_id`` hid; return how many came back.
- `deletion_steps(bind: Engine | Connection, member_id: Snowflake) -> Generator[tuple[DeletionStep, datetime]]` — Yield the steps the member ``member_id``'s deletion request got through, with when, in order.

### `class DepartedGuild(DiscordKeyedModel, table=True)`
A guild that removed the bot, whose data is hidden until it's back or purged; ``id`` is the guild's.

- fields: departed_at: datetime

### `class DeletionStep(StrEnum)`
How far a member's deletion request got, in order.

- attributes: REQUESTED, HIDDEN, PURGED

### `class DeletionRequest(DiscordKeyedModel, table=True)`
A member's request to delete all their data, and when each :class:`DeletionStep` was done; ``id`` is the member's.

- fields: requested_at: datetime, hidden_at: datetime | None, purged_at: datetime | None
- `@property steps -> Generator[tuple[DeletionStep, datetime]]` — Yield each step done so far with when it was done, in order.

### `class CommandUsage(LifecycleModel, table=True)`
How often a member ran a command in a guild on one UTC day; the member owns it, so a departing guild leaves it.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], user_id: int, command: str, guild_id:
  int | None, day: date, uses: int

### `@dataclass class UsageCount`
How often a member ran ``command`` in the guild ``guild_id`` (``None`` for a DM) on ``day``.

- fields: command: str, guild_id: Snowflake | None, day: date, count: int

### `class HiddenEntry(LifecycleModel, table=True)`
A row a member hid from Your data, which they can restore until :data:`RETENTION` after ``hidden_at``.

- fields: user_id: int, table_name: str, row_id: int, hidden_at: datetime

### `@dataclass class MemberRowsHidden`
What :func:`hide_member_rows` did with the chosen rows.

- fields: done: int, still_hidden: int

## `winter_dragon.cogs.reminder.cog` — `src/winter_dragon/cogs/reminder/cog.py`
The /reminder command group: one-off and repeating reminders, sent as DMs by a background task.

- `reminder_choices(reminders: Generator[AnyReminder], current: str) -> Generator[ApplicationCommandOptionChoice]` — Yield a choice for each of ``reminders`` whose content contains ``current``, ignoring case.
- `async send_reminder(client: Client, reminder: AnyReminder) -> bool` — DM ``reminder`` to its user; ``False`` when Discord refused it (e.g. their DMs are closed).
- `delete_reminder(session: Session, reminder: AnyReminder) -> None` — Soft-delete ``reminder`` through the repository of its table; the caller commits.

### `class Reminders(GroupCog, name='reminder', description='Set reminders for yourself')`
Stores reminders and DMs them to their users when due, from a background task.

- `async load() -> None` — Create the reminder tables if missing; the bot then starts :meth:`deliver_due`.
- `@Cog.periodic async deliver_due() -> None` — Send the reminders due now; the bot repeats it every :attr:`ReminderSettings.check_interval` seconds.
- `async send_due(now: datetime) -> int` — DM every reminder due at ``now``; soft-delete one-off ones and move repeating ones on. Return how many were due.
- `@Cog.command async add(interaction: CommandInteraction, reminder: str, minutes: int=0, hours: int=0, days: int=0) -> None` — Remind the invoking user of ``reminder`` once, after the given time.
- `@Cog.command async repeat(interaction: CommandInteraction, reminder: str, minutes: int=0, hours: int=0, days: int=0, weeks: int=0) -> None` — Remind the invoking user of ``reminder`` every given time, starting one interval from now.
- `async remove_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the invoking user's reminders whose content contains what they typed.
- `@Cog.command async remove(interaction: CommandInteraction, reminder: Reminder | TimedReminder) -> None` — Remove the invoking user's ``reminder``; refuse another member's.

## `winter_dragon.cogs.reminder.domain` — `src/winter_dragon/cogs/reminder/domain.py`
The reminder tables, their queries, and the rules a new reminder must meet, for ``/reminder`` and the dashboard alike.

- module names: SECONDS_PER_UNIT, REMINDER_TABLES
- `type AnyReminder = Reminder | TimedReminder`
- `delay_from(**amounts: int) -> timedelta` — Return the delay made of ``amounts`` per unit (``minutes=5, hours=1``), for :func:`new_reminder` to check.
- `new_reminder(content: str, user_id: Snowflake, due: datetime, now: datetime, repeat_every: timedelta | None=None) -> AnyReminder | Refused` — Return the reminder of ``content`` for ``user_id``, due at ``due``, or why it can't be set at ``now``.
- `next_occurrence(due: datetime, repeat_every: timedelta, now: datetime) -> datetime` — Return the first time after ``now`` that a reminder due at ``due`` and repeating every ``repeat_every`` is due.
- `reminder_message(content: str) -> str` — Return the DM reminding someone of ``content``.
- `owned_reminders(session: Session, user_id: Snowflake) -> Generator[AnyReminder]` — Yield every reminder of the user ``user_id``: repeating ones first, then one-off ones by when they're due.

### `class ReminderSettings`
Settings for reminders, in their ``cogs.ini`` section.

- attributes: check_interval, max_delay_days, max_content_length

### `class ReminderBase(LifecycleModel)`
What one-off and repeating reminders share; ``user_id`` is the Discord user to remind, who owns it.

- fields: ownership: ClassVar[Ownership], content: str, user_id: int, timestamp: datetime

### `class Reminder(ReminderBase, table=True)`
A reminder sent once, then soft-deleted.

### `class TimedReminder(ReminderBase, table=True)`
A reminder sent again every :attr:`repeat_every`, until removed.

- fields: repeat_every: timedelta

## `winter_dragon.cogs.riot.api` — `src/winter_dragon/cogs/riot/api.py`
The parts of Riot's API answers the bot reads, named as Riot's DTOs are (https://developer.riotgames.com/apis).

### `class RiotModel(BaseModel)`
A part of a Riot API answer.

- attributes: model_config

### `class Account(RiotModel)`
account-v1's ``AccountDto``: a Riot account and its current Riot ID.

- fields: puuid: Puuid, game_name: str, tag_line: str
- `@property riot_id -> RiotId` — The account's current Riot ID.

### `class ActiveRegion(RiotModel)`
account-v1's ``AccountRegionDTO``: the platform an account last played a game on.

- fields: puuid: Puuid, game: str, region: str

### `class Summoner(RiotModel)`
summoner-v4's ``SummonerDTO``: an account's League of Legends profile on one platform.

- fields: puuid: Puuid, profile_icon_id: int, summoner_level: int

### `class LeagueEntry(RiotModel)`
league-v4's ``LeagueEntryDTO``: an account's official rank in one ranked queue.

- fields: queue_type: str, tier: str, rank: str, league_points: int, wins: int, losses: int

### `class ClashPhase(RiotModel)`
clash-v1's ``TournamentPhaseDto``: one Clash day.

- fields: id: int, registration_time: datetime, start_time: datetime, cancelled: bool

### `class ClashTournament(RiotModel)`
clash-v1's ``TournamentDto``: one Clash, with its days.

- fields: id: int, theme_id: int, name_key: str, name_key_secondary: str, schedule: list[ClashPhase]

### `class ClashPlayer(RiotModel)`
clash-v1's ``PlayerDto``: an account's place on a Clash team.

- fields: puuid: Puuid, team_id: str | None, position: str, role: str

### `class ClashTeam(RiotModel)`
clash-v1's ``TeamDto``: a Clash team, as the client shows it.

- fields: id: str, tournament_id: int, name: str, abbreviation: str, tier: int, players: list[ClashPlayer]

### `class MatchMetadata(RiotModel)`
match-v5's ``MetadataDto``.

- fields: match_id: str, participants: list[Puuid]

### `class Participant(RiotModel)`
match-v5's ``ParticipantDto``: one player's game; only the fields the bot reads so far.

- fields: puuid: Puuid, team_id: int, win: bool, champion_name: str, team_position: str, kills: int, deaths: int,
  assists: int

### `class MatchInfo(RiotModel)`
match-v5's ``InfoDto``.

- fields: game_creation: datetime, game_duration: int, queue_id: int, participants: list[Participant]

### `class Match(RiotModel)`
match-v5's ``MatchDto``: one game.

- fields: metadata: MatchMetadata, info: MatchInfo

## `winter_dragon.cogs.riot.client` — `src/winter_dragon/cogs/riot/client.py`
Ask Riot's API about accounts, ranks, Clash and games.

- module names: NOT_FOUND, KEY_REFUSED, TOO_MANY_REQUESTS, LOL, KEY_HEADER, ACCOUNT, ACTIVE_REGION, SUMMONER,
  LEAGUE_ENTRIES, CLASH_TOURNAMENTS, CLASH_PLAYERS, CLASH_TEAM, MATCH_IDS, MATCH, SHARED_LIMIT

### `class RiotUnavailable(BaseError)`
Riot couldn't be asked, refused, or answered something unexpected; the message says which, for the user.

### `class RiotApi(Protocol)`
The Riot API calls features make; :class:`RiotClient` sends them, the fake client answers them in tests.

- `async account_by_riot_id(riot_id: RiotId) -> Account | RiotUnavailable | None` — account-v1: the account going by ``riot_id`` now; ``None`` when no account does.
- `async account_by_puuid(puuid: Puuid) -> Account | RiotUnavailable | None` — account-v1: the account ``puuid`` with its current Riot ID; ``None`` when Riot doesn't know it.
- `async active_platform(puuid: Puuid) -> Platform | RiotUnavailable | None` — account-v1: the platform ``puuid`` last played League on; ``None`` when it never did, or Riot names another.
- `async summoner(platform: Platform, puuid: Puuid) -> Summoner | RiotUnavailable | None` — summoner-v4: the League profile of ``puuid`` on ``platform``, with its profile icon.
- `async league_entries(platform: Platform, puuid: Puuid) -> list[LeagueEntry] | RiotUnavailable` — league-v4: the official rank of ``puuid`` in each ranked queue it played on ``platform``.
- `async clash_tournaments(platform: Platform) -> list[ClashTournament] | RiotUnavailable` — clash-v1: the active and upcoming Clashes on ``platform``.
- `async clash_players(platform: Platform, puuid: Puuid) -> list[ClashPlayer] | RiotUnavailable` — clash-v1: the Clash teams ``puuid`` is on, on ``platform``.
- `async clash_team(platform: Platform, team_id: str) -> ClashTeam | RiotUnavailable | None` — clash-v1: the Clash team ``team_id`` on ``platform``.
- `async match_ids(platform: Platform, puuid: Puuid, *, queue: int | None=None, start: int=0, count: int=20, start_time: datetime | None=None) -> list[str] | RiotUnavailable` — match-v5: the IDs of the latest games of ``puuid``, newest first; filtered by ``queue`` and ``start_time``.
- `async match(platform: Platform, match_id: str) -> Match | RiotUnavailable | None` — match-v5: the game ``match_id``, played on ``platform``.

### `@dataclass class RateLimit`
Spaces requests so a key stays under Riot's limits, counted apart for each route.

- fields: limits: tuple[tuple[int, float], ...], clock: Callable[[], float], sleep: Callable[[float], Awaitable[None]]
- `@classmethod of_key() -> RateLimit` — Return the limits :class:`RiotSettings` names.
- `async wait(route: str) -> None` — Return when one more request to ``route`` fits every limit, and count it.

### `class RiotClient(LoggerMixin)`
Asks Riot's API; use as ``async with RiotClient() as riot``.

- `@with_known_exception async account_by_riot_id(riot_id: RiotId) -> Account | None` — account-v1: the account going by ``riot_id`` now; ``None`` when no account does.
- `@with_known_exception async account_by_puuid(puuid: Puuid) -> Account | None` — account-v1: the account ``puuid`` with its current Riot ID; ``None`` when Riot doesn't know it.
- `@with_known_exception async active_platform(puuid: Puuid) -> Platform | None` — account-v1: the platform ``puuid`` last played League on; ``None`` when it never did, or Riot names another.
- `@with_known_exception async summoner(platform: Platform, puuid: Puuid) -> Summoner | None` — summoner-v4: the League profile of ``puuid`` on ``platform``, with its profile icon.
- `@with_known_exception async league_entries(platform: Platform, puuid: Puuid) -> list[LeagueEntry]` — league-v4: the official rank of ``puuid`` in each ranked queue it played on ``platform``.
- `@with_known_exception async clash_tournaments(platform: Platform) -> list[ClashTournament]` — clash-v1: the active and upcoming Clashes on ``platform``.
- `@with_known_exception async clash_players(platform: Platform, puuid: Puuid) -> list[ClashPlayer]` — clash-v1: the Clash teams ``puuid`` is on, on ``platform``.
- `@with_known_exception async clash_team(platform: Platform, team_id: str) -> ClashTeam | None` — clash-v1: the Clash team ``team_id`` on ``platform``.
- `@with_known_exception async match_ids(platform: Platform, puuid: Puuid, *, queue: int | None=None, start: int=0, count: int=20, start_time: datetime | None=None) -> list[str]` — match-v5: the IDs of the latest games of ``puuid``, newest first; filtered by ``queue`` and ``start_time``.
- `@with_known_exception async match(platform: Platform, match_id: str) -> Match | None` — match-v5: the game ``match_id``, played on ``platform``.

## `winter_dragon.cogs.riot.cog` — `src/winter_dragon/cogs/riot/cog.py`
Background upkeep of the Riot linking tables, which the bot runs whatever feature uses them.

### `class IconChecks(NeedsRiot, Cog)`
Checks open icon challenges on their schedule, and links each account once it wears its icon.

- fields: checked_until: datetime | None
- `riot() -> RiotApi` — Return the client the bot asks Riot with; tests replace it with a fake.
- `@Cog.periodic async check_challenges() -> None` — Check the challenges with a check due since the last tick.
- `async check_due(since: datetime, now: datetime) -> int` — Check every open challenge with a check due after ``since`` up to ``now``; return how many were checked.

### `class RiotAccounts(Cog)`
Deletes expired icon challenges for good, every :attr:`LinkingSettings.challenge_minutes` minutes.

- `@Cog.periodic async purge_challenges() -> None` — Delete the icon challenges that expired.

## `winter_dragon.cogs.riot.linking` — `src/winter_dragon/cogs/riot/linking.py`
Linking a Riot account to a member, once they proved they own it.

- module names: RIOT_CONNECTION, LINKING_PAGE, STARTER_ICON_NAMES, LINKED_CHANNEL, FIRST_CHECKS
- `icon_name(icon_id: int) -> str` — Return the name the League client shows for the profile icon ``icon_id``, or ``icon <id>`` past the starter icons.
- `async connected_accounts(riot: RiotApi, connections: Iterable[UserConnection]) -> list[ConnectedAccount]` — Return the League accounts behind the verified Riot connections among ``connections``, each once.
- `linked_accounts(session: Session, user_id: int) -> Generator[LinkedAccount]` — Yield the member ``user_id``'s linked accounts, by Riot ID.
- `linked_account(session: Session, user_id: int, puuid: Puuid) -> LinkedAccount | None` — Return the member ``user_id``'s link of the account ``puuid``, if they linked it.
- `is_linked(session: Session, user_id: int, puuid: Puuid) -> bool` — Whether the member ``user_id`` linked the account ``puuid``.
- `link(session: Session, user_id: int, account: ConnectedAccount, proven_by: ProvenBy) -> LinkedAccount` — Link ``account`` to the member ``user_id``, proven by ``proven_by``; linking it again refreshes its Riot ID.
- `pending_notices(session: Session) -> Generator[LinkNotice]` — Yield the links the bot hasn't told their members about yet, oldest first.
- `unlink(session: Session, user_id: int, linked_id: int | None) -> bool` — Unlink the member ``user_id``'s linked account ``linked_id``; whether there was one. The caller commits.
- `open_challenges(session: Session, user_id: int, now: datetime) -> Generator[IconChallenge]` — Yield the member ``user_id``'s icon challenges that haven't expired at ``now``, soonest to expire first.
- `trust_until(session: Session, ends_at: datetime, owner_id: int) -> None` — Trust typed Riot IDs until ``ends_at``, replacing any trust open now; ``owner_id`` opened it. The caller commits.
- `end_trust(session: Session) -> None` — Stop trusting typed Riot IDs now. The caller commits.
- `trusted_until(session: Session, now: datetime) -> datetime | None` — Return until when typed Riot IDs link at once, as of ``now``; ``None`` while they need an icon challenge.
- `async link_trusted(session: Session, riot: RiotApi, user_id: int, riot_id: RiotId, *, now: datetime) -> LinkedAccount` — Link the account going by ``riot_id`` to the member ``user_id`` with no challenge, while trust is on at ``now``.
- `check_times(challenge: IconChallenge) -> Generator[datetime]` — Yield when the bot checks ``challenge``, earliest first, until it expires.
- `due_challenges(session: Session, since: datetime, now: datetime) -> list[IconChallenge]` — Return the open challenges with a check due after ``since`` up to ``now``.
- `purge_expired_challenges(session: Session, now: datetime) -> int` — Delete every icon challenge expired at ``now``, for good; return how many. The caller commits.
- `async start_challenge(session: Session, riot: RiotApi, user_id: int, riot_id: RiotId, now: datetime, dice: random.Random | None=None) -> IconChallenge` — Open an icon challenge for the account going by ``riot_id``, replacing the member's open one for it.
- `async check_challenge(session: Session, riot: RiotApi, user_id: int, challenge_id: int | None, now: datetime) -> LinkedAccount` — Link the account of the member ``user_id``'s challenge ``challenge_id`` if it wears the challenge's icon at ``now``.

### `class LinkingSettings`
Settings for linking Riot accounts, in their ``cogs.ini`` section.

- attributes: challenge_minutes, check_span_seconds, late_check_seconds, poll_seconds, tick_seconds, last_starter_icon,
  icon_url

### `class ProvenBy(StrEnum)`
How a member proved they own a linked account.

- attributes: DISCORD_CONNECTION, ICON_CHALLENGE, TRUSTED
- `@property label -> str` — The proof in words, as the dashboard shows it.

### `class RiotAccountRow(LifecycleModel)`
What a linked account and an open icon challenge share: the member who owns it, and the Riot account it names.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], user_id: int, puuid: str, game_name:
  str, tag_line: str, platform: Platform
- `@property riot_id -> RiotId` — The account's Riot ID, as Riot last spelled it.
- `@property connected -> ConnectedAccount` — The account this row names.

### `class LinkedAccount(RiotAccountRow, table=True)`
A Riot account a member proved is theirs; Clash and Ranked tracking follow it. ``user_id`` owns it.

- fields: proven_by: ProvenBy

### `class IconChallenge(RiotAccountRow, table=True)`
An open icon challenge: the member links the account once it wears ``icon_id``, before ``expires_at``.

- fields: icon_id: int, started_at: datetime, expires_at: datetime

### `class LinkNotice(RiotAccountRow, table=True)`
A link the bot still has to tell its member about; written with the link, soft-deleted once told.

- fields: proven_by: ProvenBy

### `class RiotTrust(LifecycleModel, table=True)`
A while in which a typed Riot ID links its account at once, with no icon challenge.

- fields: ends_at: datetime, started_by: int

### `@dataclass class ConnectedAccount`
A Riot account read from Riot, ready to link: who it is now, and where it plays.

- fields: puuid: Puuid, riot_id: RiotId, platform: Platform

## `winter_dragon.cogs.riot.routing` — `src/winter_dragon/cogs/riot/routing.py`
Where a Riot API call goes: platforms, regional routes, and the Riot ID players are known by.

- module names: PUUID_LENGTH, GAME_NAME_LENGTH, TAG_LINE_LENGTH, PLATFORM_INFO
- `type Puuid = str`
- `is_puuid(value: str) -> bool` — Whether ``value`` has the shape of a PUUID: 78 characters of letters, digits, ``-`` and ``_``.

### `class RegionalRoute(StrEnum)`
A cluster of platforms; account-v1 and match-v5 are routed to one.

- attributes: AMERICAS, ASIA, EUROPE, SEA
- `@property host -> str` — The route's API host.

### `class Platform(StrEnum)`
A League of Legends server; summoner-v4, league-v4 and clash-v1 are routed to the account's platform.

- attributes: BR1, EUN1, EUW1, JP1, KR, LA1, LA2, ME1, NA1, OC1, RU, SG2, TR1, TW2, VN2
- `@classmethod parse(value: str) -> Self | None` — Return the platform named ``value`` in any case, as account-v1's region endpoint gives it; ``None`` if unknown.
- `@property host -> str` — The platform's API host.
- `@property match_route -> RegionalRoute` — The regional route match-v5 answers this platform's games on.
- `@property label -> str` — The server's short name players know, such as ``EUW``.

### `@dataclass class RiotId`
The name a player goes by, ``game_name#tag_line``; it can change, the PUUID can't.

- fields: game_name: str, tag_line: str
- `@classmethod parse(text: str) -> Self | None` — Return the Riot ID typed as ``Name#TAG``, or ``None`` when ``text`` isn't one.
- `matches(other: RiotId) -> bool` — Whether ``other`` names the same player; Riot IDs ignore case.

## `winter_dragon.cogs.riot.settings` — `src/winter_dragon/cogs/riot/settings.py`
Settings for the Riot API client, in its ``cogs.ini`` section.

- `riot_ready() -> bool` — Whether the bot has a Riot API key; without one the features that ask Riot are hidden.

### `class RiotSettings`
The bot's Riot API key, and how it talks to Riot.

- attributes: api_key, account_route, request_timeout, requests_per_second, requests_per_two_minutes, max_retry_wait

### `class NeedsRiot`
Mixed into a cog that asks Riot, so the cog is only loaded once the bot has a Riot API key.

- `@classmethod available() -> bool` — Whether the bot has a Riot API key.

## `winter_dragon.cogs.riot.testing` — `src/winter_dragon/cogs/riot/testing.py`
A :class:`~winter_dragon.cogs.riot.client.RiotApi` that answers from memory, so no test calls Riot.

### `@dataclass class FakeAccount`
One account the fake knows: the account as account-v1 answers it, the platform it plays on, and its icon.

- fields: account: Account, platform: Platform, icon: int

### `@dataclass class FakeRiotClient`
Answers Riot API calls from what it was loaded with; with ``down`` set, every call is :class:`RiotUnavailable`.

- fields: down: bool, accounts: dict[Puuid, FakeAccount], league: dict[Puuid, list[LeagueEntry]], tournaments:
  dict[Platform, list[ClashTournament]], clash_players_by_puuid: dict[Puuid, list[ClashPlayer]], teams: dict[str,
  ClashTeam], matches: dict[str, Match]
- `add_account(puuid: Puuid, riot_id: RiotId, platform: Platform, *, icon: int=0) -> None` — Know the account ``puuid``, going by ``riot_id`` and playing on ``platform`` with profile icon ``icon``.
- `set_icon(puuid: Puuid, icon: int) -> None` — Change the profile icon of the account ``puuid``, as its player does in the client.
- `rename(puuid: Puuid, riot_id: RiotId) -> None` — Change the Riot ID of the account ``puuid``.
- `async account_by_riot_id(riot_id: RiotId) -> Account | RiotUnavailable | None` — Return the known account going by ``riot_id``, in any case.
- `async account_by_puuid(puuid: Puuid) -> Account | RiotUnavailable | None` — Return the known account ``puuid``.
- `async active_platform(puuid: Puuid) -> Platform | RiotUnavailable | None` — Return the platform the known account ``puuid`` plays on.
- `async summoner(platform: Platform, puuid: Puuid) -> Summoner | RiotUnavailable | None` — Return the known account's profile, when it plays on ``platform``.
- `async league_entries(platform: Platform, puuid: Puuid) -> list[LeagueEntry] | RiotUnavailable` — Return the entries loaded for ``puuid``.
- `async clash_tournaments(platform: Platform) -> list[ClashTournament] | RiotUnavailable` — Return the Clashes loaded for ``platform``.
- `async clash_players(platform: Platform, puuid: Puuid) -> list[ClashPlayer] | RiotUnavailable` — Return the Clash team places loaded for ``puuid``.
- `async clash_team(platform: Platform, team_id: str) -> ClashTeam | RiotUnavailable | None` — Return the Clash team loaded as ``team_id``.
- `async match_ids(platform: Platform, puuid: Puuid, *, queue: int | None=None, start: int=0, count: int=20, start_time: datetime | None=None) -> list[str] | RiotUnavailable` — Return the IDs of the loaded games ``puuid`` played, newest first, filtered as match-v5 filters them.
- `async match(platform: Platform, match_id: str) -> Match | RiotUnavailable | None` — Return the game loaded as ``match_id``.

## `winter_dragon.cogs.stats` — `src/winter_dragon/cogs/stats.py`
The /stats command group: a guild's member counts, shown on demand and as the names of locked voice channels.

- module names: SHOWN, STATS_TABLES
- `async count_bots(guild: BaseGuild) -> int | NetworkError` — Count the bots among ``guild``'s members.
- `async guild_counts(guild: BaseGuild) -> GuildCounts | NetworkError` — Read ``guild``'s member, bot and online counts.
- `channel_name(kind: StatKind, counts: GuildCounts, peak: int) -> str` — Return the name of the stats channel showing ``kind``.
- `plan_renames(stats: Iterable[StatChannel], names: Mapping[int, str | None], counts: GuildCounts, peak: int) -> RenamePlan` — Plan updating ``stats`` to ``counts`` and ``peak``, given each existing channel's name by ID.
- `category_params(guild_id: Snowflake) -> GuildChannelParams` — Return the stats category: listed first, visible to everyone, and joined by nobody.
- `stats_embed(name: str, counts: GuildCounts, afk_channel: BaseChannel | None) -> Embed` — Return the embed /stats show answers with.
- `guild_stat_channels(session: Session, guild_id: Snowflake) -> list[StatChannel]` — Return the stats channels recorded for the guild ``guild_id``, category included.
- `stats_guild_ids(session: Session) -> Generator[Snowflake]` — Yield every guild with stats channels.

### `class StatsSettings`
Settings for the stats channels, in their ``cogs.ini`` section.

- attributes: update_interval, category_name

### `class StatKind(StrEnum)`
What a stats channel shows; the category holding them is one too.

- attributes: CATEGORY, USERS, ONLINE, BOTS, CREATED, PEAK

### `class StatChannel(DiscordKeyedModel, table=True)`
One of a guild's stats channels, or the category holding them; ``id`` is the channel's.

- fields: ownership: ClassVar[Ownership], alive_unique: ClassVar[tuple[str, ...]], guild_id: int, kind: StatKind

### `class PeakOnline(DiscordKeyedModel, table=True)`
The most users a guild has seen online at once, since its stats channels were added; ``id`` is the guild's.

- fields: ownership: ClassVar[Ownership], peak: int

### `@dataclass class GuildCounts`
How many members a guild has, how many are bots and how many are online; Discord's counts are approximate.

- fields: members: int, bots: int, online: int, created: datetime
- `@property users -> int` — Members that aren't bots.
- `@property online_users -> int` — Members online that aren't bots, taking every bot to be online.

### `@dataclass class RenamePlan`
What an update does to a guild's stats channels: rename those showing stale counts, forget deleted ones.

- fields: renames: dict[int, str], gone: list[StatChannel]

### `class Stats(GroupCog, name='stats', description="Show this server's member counts", contexts=[InteractionContextType.GUILD])`
Shows a guild's member counts, and keeps a locked category of voice channels named after them up to date.

- `async load() -> None` — Create the stats tables if missing; the bot then starts :meth:`rename_channels`.
- `@Cog.periodic async rename_channels() -> None` — Update every guild's stats channels; the bot repeats it every :attr:`StatsSettings.update_interval` seconds.
- `async update_all() -> None` — Update the stats channels of every guild that has them.
- `async update_guild(guild_id: Snowflake) -> None` — Rename ``guild_id``'s stats channels to the current counts, record a new peak, and forget deleted ones.
- `async create_channels(client: Client, guild_id: Snowflake, *, reason: str) -> NetworkError | None` — Create ``guild_id``'s locked stats category and its channels, named after the current counts.
- `async remove_channels(client: Client, stats: Iterable[StatChannel], *, reason: str) -> bool` — Delete the channels of ``stats``, category last, soft-deleting each one that's gone; whether all of them are.
- `@Cog.command async show(interaction: GuildCommandInteraction) -> None` — Answer with an embed of the guild's member counts.
- `@Cog.command async add(interaction: GuildCommandInteraction) -> None` — Create the stats channels, unless the guild has them already.
- `@Cog.command async remove(interaction: GuildCommandInteraction) -> None` — Delete the guild's stats channels.
- `@Cog.command async reset(interaction: GuildCommandInteraction) -> None` — Delete and recreate every guild's stats channels; only the bot's owners may.

## `winter_dragon.cogs.steam.cog` — `src/winter_dragon/cogs/steam/cog.py`
The /steam command group, its page buttons, and the background scrape of Steam's specials.

- `next_scrape_time(now: datetime, interval: timedelta) -> datetime` — Return when to scrape next: after ``interval``, or just after Steam's daily rollover if that comes first.
- `sale_queries(percent: int, complete_percent: int, top_sellers: int) -> Generator[tuple[int, int | None]]` — Yield the ``(percent, limit)`` of each query a scrape makes.

### `class SteamSales(GroupCog, name='steam', description='Get notified about free and discounted Steam games')`
Lists Steam sales on request and DMs subscribers new ones, re-checking sales right after they end.

- `@property throttle -> RequestThrottle` — The request throttle every scraper of this cog shares, so spacing and rate-limit pauses span them all.
- `async load() -> None` — Create the Steam tables if missing; the bot then starts :meth:`scrape_and_recheck`.
- `@Cog.periodic async scrape_and_recheck() -> float` — Scrape when due, re-check sales that just ended, and return the seconds until either is due next.
- `async scrape(now: datetime) -> None` — Ask Steam for its sales, store them, and DM subscribers new ones.
- `async recheck_due(now: datetime) -> None` — Check the sales whose announced end has passed: update those still running, remove those that ended.
- `@Cog.command async add(interaction: CommandInteraction) -> None` — Subscribe the invoking user to Steam sale DMs.
- `@Cog.command async percentage(interaction: CommandInteraction, percent: int) -> None` — Set the minimum discount the invoking user is notified about, subscribing them when they aren't.
- `@Cog.command async remove(interaction: CommandInteraction) -> None` — Unsubscribe the invoking user from Steam sale DMs.
- `@Cog.command async show(interaction: CommandInteraction, percent: int | None=None) -> None` — Show the first page of current sales of at least ``percent``, with buttons to page through them.
- `@Cog.component async show_page(interaction: ComponentInteraction, owner_id: str, percent: str, page: str) -> None` — Turn a /steam show listing to ``page``; only the user who ran the command may.

## `winter_dragon.cogs.steam.models` — `src/winter_dragon/cogs/steam/models.py`
Database tables for Steam sales and the users subscribed to them.

- module names: STEAM_TABLES

### `class SaleTypes(StrEnum)`
What kind of store item a sale is for, beyond a plain game.

- attributes: DLC, BUNDLE

### `class SteamSale(LifecycleModel, table=True)`
A Steam store item on sale; ``id`` is its Steam app (or bundle/sub) ID. Shared data, owned by no one.

- fields: title: str, url: str, sale_percent: int, final_price: float, update_datetime: datetime, discovered_at:
  datetime, sale_end: datetime | None
- attributes: properties
- `@property steam_url -> SteamURL` — The sale's store page.
- `is_outdated(after: timedelta, now: datetime) -> bool` — Whether the sale hasn't been seen on Steam for at least ``after``.

### `class SteamSaleProperties(LifecycleModel, table=True)`
One :class:`SaleTypes` a sale has.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], steam_sale_id: int, property:
  SaleTypes
- attributes: sale

### `class SteamUsers(DiscordKeyedModel, table=True)`
A Discord user subscribed to Steam sale DMs; ``id`` is their Discord user ID, and they own it.

- fields: ownership: ClassVar[Ownership], sale_threshold: int, last_notification: datetime

### `class SaleNotification(LifecycleModel, table=True)`
One sale a DM told a member about; ``user_id`` is their Discord user ID, and they own it.

- fields: ownership: ClassVar[Ownership], user_id: int, sale_id: int, title: str, sale_percent: int, sale_threshold:
  int, sent_at: datetime

## `winter_dragon.cogs.steam.notifier` — `src/winter_dragon/cogs/steam/notifier.py`
DM subscribers the Steam sales they haven't been told about yet.

### `@dataclass class SteamSaleNotifier(LoggerMixin)`
Sends each subscriber one DM with the sales above their threshold discovered since their last notification.

- fields: client: Client, engine: Engine, color: int
- `async notify(*, now: datetime, content: str) -> int` — DM every subscriber with new sales, with ``content`` above the embed; return how many were notified.

## `winter_dragon.cogs.steam.pages` — `src/winter_dragon/cogs/steam/pages.py`
Embeds and buttons that show Steam sales: the pages of /steam show and the sale DMs.

- module names: HTTP_SCHEMES
- `format_sale(sale: SteamSale, properties: set[SaleTypes], *, open_in_steam: bool=False) -> str` — Describe one sale: link, discount, price, kind, when it was last seen, and an install link for apps.
- `page_count(total: int) -> int` — Return how many /steam show pages ``total`` sales take; at least one.
- `build_page(sales: Sequence[SteamSale], properties: Mapping[int, set[SaleTypes]], *, page: int, color: int) -> Embed` — Build page ``page`` (0-based, clamped to the valid range) of the /steam show listing of ``sales``.
- `page_buttons(handler: ComponentHandler, *, owner_id: Snowflake, percent: int, page: int, pages: int) -> list[ActionRow]` — Build the previous / page counter / next buttons under page ``page`` of ``pages``.
- `build_notification(sales: Sequence[SteamSale], properties: Mapping[int, set[SaleTypes]], *, color: int) -> Embed` — Build the DM embed announcing ``sales``, dropping trailing sales that don't fit Discord's embed limits.

## `winter_dragon.cogs.steam.scrapers` — `src/winter_dragon/cogs/steam/scrapers.py`
Find Steam sales through Steam's store web APIs.

- module names: STORE_API_URL, QUERY_URL, GET_ITEMS_URL, TOP_SELLERS_SORT, MIN_DISCOUNT_FILTER, RATE_LIMITED

### `class ScrapeFailure(Enum)`
Why Steam gave no answer, as opposed to answering "not on sale".

- attributes: UNAVAILABLE

### `@dataclass class ScrapedSale`
One sale as found on Steam.

- fields: id: int, title: str, url: SteamURL, sale_percent: int, final_price: float, properties: frozenset[SaleTypes],
  sale_end: datetime | None
- `@classmethod from_store_item(item: StoreItem) -> Self | None` — Return the sale on ``item``, or ``None`` when it isn't discounted (or isn't a store item Steam knows).

### `class SteamScraper(LoggerMixin)`
Asks Steam's store APIs for sales; use as ``async with SteamScraper() as scraper``.

- `async query_sales(percent: int, limit: int | None=None) -> AsyncGenerator[ScrapedSale]` — Yield the sales of at least ``percent``, best-selling first: the first ``limit``, or every one without.
- `async get_sales(items: Iterable[StoreItemID]) -> AsyncGenerator[tuple[StoreItemID, ScrapedSale | ScrapeFailure | None]]` — Yield each item with its current sale, ``None`` when it isn't on sale, or why Steam gave no answer.

## `winter_dragon.cogs.steam.settings` — `src/winter_dragon/cogs/steam/settings.py`
Settings for the Steam sale finder, in its ``cogs.ini`` section.

### `class SteamSettings`
How often Steam is scraped, and how its sales are shown.

- attributes: country_code, stored_percent, complete_percent, top_sellers, request_interval, update_interval,
  outdated_after, recheck_delay, embed_color, steam_redirect, default_threshold, min_sleep, sale_end_hour,
  rollover_grace, query_page_size, get_items_batch_size, request_timeout, language, initial_backoff, max_backoff,
  items_per_page

## `winter_dragon.cogs.steam.store` — `src/winter_dragon/cogs/steam/store.py`
Storing and querying Steam sales and their subscribers.

### `@dataclass class SaleRef`
What a re-check needs to know of a stored sale, copied out so it outlives the session that read it.

- fields: id: int, title: str, url: str
- `@property steam_url -> SteamURL` — The sale's store page.
- `@classmethod of_all(sales: Iterable[SteamSale]) -> list[SaleRef]` — Copy the sales that have an ID.

### `class SteamSaleStore(Repository[SteamSale], Scoped)`
Reads and writes Steam sales through one database session; the caller commits.

- `record(scraped: ScrapedSale, *, now: datetime, outdated_after: timedelta) -> tuple[SteamSale, bool]` — Store one scraped sale; see :meth:`record_many`.
- `record_many(scraped: Iterable[ScrapedSale], *, now: datetime, outdated_after: timedelta) -> list[tuple[SteamSale, bool]]` — Store scraped sales, returning each stored row with whether it counts as new.
- `refresh(rechecked: Iterable[tuple[SteamSale, ScrapedSale]], *, now: datetime) -> None` — Apply what Steam now says about each sale: its current discount, end and properties.
- `in_ids(ids: Iterable[int]) -> dict[int, SteamSale]` — Return the alive sales among ``ids``, by ID, in one query.
- `remove(sales: Iterable[SteamSale]) -> None` — Soft-delete ``sales`` and their properties, in two statements whatever their number.
- `properties(sales: Iterable[SteamSale]) -> dict[int, set[SaleTypes]]` — Return the properties of each of ``sales`` that has any, by sale ID.
- `current_sales(percent: int, *, now: datetime, outdated_after: timedelta) -> list[SteamSale]` — Return the sales of at least ``percent`` still running: biggest discount first, then cheapest.
- `unseen_without_end(moment: datetime, percent: int, *, outdated_after: timedelta) -> list[SteamSale]` — Return the shown sales of at least ``percent`` last seen before ``moment``, longest unseen first.
- `due_rechecks(*, now: datetime, delay: timedelta) -> Sequence[SteamSale]` — Return the sales whose announced end was at least ``delay`` ago.
- `next_recheck(*, delay: timedelta) -> datetime | None` — Return when the next sale is due for a re-check, if any sale has a known end.
- `new_since(moment: datetime, percent: int) -> list[SteamSale]` — Return the sales of at least ``percent`` discovered after ``moment``, newest first.
- `subscriber(user_id: Snowflake) -> SteamUsers | None` — Return the subscription of ``user_id``, if subscribed.
- `subscribers() -> Sequence[SteamUsers]` — Return every subscribed user.
- `lowest_threshold() -> int | None` — Return the lowest ``sale_threshold`` among subscribers, or ``None`` without subscribers.

## `winter_dragon.cogs.steam.store_api` — `src/winter_dragon/cogs/steam/store_api.py`
The parts of Steam's store web APIs the sale finder reads.

- module names: ITEM_KINDS, DLC_APP_TYPE, FOUND

### `class SteamModel(BaseModel)`
A part of a Steam store API answer.

- attributes: model_config

### `class ActiveDiscount(SteamModel)`
One discount applied to a purchase option.

- fields: discount_end_date: datetime | None

### `class PurchaseOption(SteamModel)`
The cheapest way to buy a store item, and the discount it gets.

- fields: final_price_in_cents: int, discount_pct: int, active_discounts: list[ActiveDiscount], is_free_to_keep: bool,
  free_to_keep_ends: datetime | None
- `@property discount_end -> datetime | None` — When the discount ends: its first discount to run out, or the end of a free giveaway.

### `class StoreItem(SteamModel)`
An app, package or bundle on the Steam store.

- fields: item_type: int, id: int, success: int, name: str, store_url_path: str, type: int, best_purchase_option:
  PurchaseOption | None
- `@property item_id -> StoreItemID | None` — The item's ID, or ``None`` for an ``item_type`` the sale finder doesn't know.
- `@property url -> SteamURL | None` — The item's store page.

### `class QueryMetadata(SteamModel)`
How many items a store query matches in total.

- fields: total_matching_records: int

### `class QueryResult(SteamModel)`
One page of ``IStoreQueryService/Query`` results.

- fields: metadata: QueryMetadata, store_items: list[StoreItem]

### `class QueryResponse(SteamModel)`
The answer of ``IStoreQueryService/Query``.

- fields: response: QueryResult

### `class ItemsResult(SteamModel)`
The items ``IStoreBrowseService/GetItems`` looked up.

- fields: store_items: list[StoreItem]

### `class ItemsResponse(SteamModel)`
The answer of ``IStoreBrowseService/GetItems``.

- fields: response: ItemsResult

## `winter_dragon.cogs.steam.throttle` — `src/winter_dragon/cogs/steam/throttle.py`
Space out requests to Steam, and stop sending them for a while once Steam rate-limits us.

### `@dataclass class RequestThrottle`
Lets requests through at least ``interval`` seconds apart, and none at all while paused by a rate limit.

- fields: interval: float, clock: Callable[[], float], sleep: Callable[[float], Awaitable[None]], sent: int
- `@property paused -> bool` — Whether requests are paused after a rate-limit answer.
- `async acquire() -> bool` — Wait for the next request slot and claim it; ``False`` (without waiting) while paused.
- `rate_limited(retry_after: float | None) -> float` — Pause requests for ``retry_after`` seconds, or the current backoff when Steam didn't say; return the pause.
- `succeeded() -> None` — Reset the backoff after a request Steam answered normally.

## `winter_dragon.cogs.steam.urls` — `src/winter_dragon/cogs/steam/urls.py`
Steam store URLs, and the IDs of the store items they point at.

- module names: STORE_URL, CLIENT_OPEN_URL, APP_URL_PATTERN, ITEM_URL_PATTERN, ITEM_PATHS

### `class StoreItemKind(StrEnum)`
What a Steam store ID numbers; the value is the key Steam's store APIs take such an ID under.

- attributes: APP, PACKAGE, BUNDLE
- `@property path -> str` — The store URL path segment of this kind's pages.

### `@dataclass class StoreItemID`
One store item: app, package and bundle IDs are separate number ranges, so the kind is part of the ID.

- fields: kind: StoreItemKind, id: int
- `as_request() -> dict[str, int]` — Return this ID the way Steam's store APIs take it, e.g. ``{"appid": 730}``.
- `@property url -> SteamURL` — The item's store page.

### `class SteamURL(str)`
A Steam store URL.

- `@property app_id -> int | None` — The app ID of an app page URL, or ``None`` for any other page (bundles, subs, search).
- `@property client_url -> str` — The ``steam://`` link opening this page in the Steam client.
- `@property is_app -> bool` — Whether this URL points at a single app's store page.
- `@property is_bundle -> bool` — Whether this URL points at a bundle (``/bundle/``) or a package (``/sub/``).
- `@property store_item -> StoreItemID | None` — The store item this URL's page is for, or ``None`` for a page that isn't one item's.

## `winter_dragon.cogs.team.cards` — `src/winter_dragon/cogs/team/cards.py`
The messages the team features post: the split teams, with the buttons under them.

- module names: BUTTONS_PER_ROW
- `split_post(teams: Sequence[tuple[Team, Sequence[Snowflake]]], keep: ComponentHandler, move: Callable[[Team], str] | None=None) -> tuple[Embed, list[ActionRow]]` — Return the post showing freshly split teams: a field per team, with Keep buttons under it.

## `winter_dragon.cogs.team.cog` — `src/winter_dragon/cogs/team/cog.py`
The /team command group: create a lasting team, split members into temporary ones, invite, manage and leave teams.

- module names: KEEP_NAME_INPUT

### `class TeamSettings`
Settings for /team, in its ``cogs.ini`` section.

- attributes: max_name_length, temporary_lifetime_hours

### `class Teams(GroupCog, name='team', description='Teams of members that outlast any one tournament', contexts=[InteractionContextType.GUILD])`
Lasting teams: create one, see who is in it, and leave it. Temporary teams come from a split and can be kept.

- attributes: rng
- `async load() -> None` — Create the team tables if missing.
- `async team_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the invoker's teams whose name contains what was typed.
- `@Cog.command async create(interaction: GuildCommandInteraction, name: str) -> None` — Create the lasting team ``name`` with the invoker as its captain.
- `@Cog.command async split(interaction: GuildCommandInteraction, teams: int=2) -> None` — Ask for the members to split, with a user select menu taking at least ``teams`` and at most 25 of them.
- `@Cog.component async split_select(interaction: GuildComponentInteraction, teams: str) -> None` — Draw temporary teams from the picked members and post them publicly, each with a Keep button.
- `@Cog.component async keep_button(interaction: GuildComponentInteraction, team_id: str) -> None` — Open the modal asking for a name, when the presser may keep the temporary team.
- `@Cog.modal async keep_modal(interaction: ModalSubmitInteraction, team_id: str) -> None` — Make the temporary team lasting under the submitted name, with the presser as captain.
- `@Cog.periodic async end_expired_teams() -> None` — End the temporary teams nobody kept within ``temporary_lifetime_hours``.
- `@Cog.command async show(interaction: GuildCommandInteraction, team: Team) -> None` — Post the team's name, captain and members.
- `@Cog.command async leave_team(interaction: GuildCommandInteraction, team: Team) -> None` — Take the invoker out of the team.
- `@Cog.command async invite(interaction: GuildCommandInteraction, team: Team, member: User) -> None` — Post a public invite with a Join button that only ``member`` can press.
- `@Cog.component async accept_invite(interaction: GuildComponentInteraction, team_id: str, invitee_id: str) -> None` — Join the invitee to the team when the invitee presses Join.
- `@Cog.command async kick_member(interaction: GuildCommandInteraction, team: Team, member: User) -> None` — Take ``member`` out of the team, for its captain.
- `@Cog.command async make_captain(interaction: GuildCommandInteraction, team: Team, member: User) -> None` — Make ``member`` the captain of the team, for its captain.
- `@Cog.command async disband_team(interaction: GuildCommandInteraction, team: Team) -> None` — Soft-delete the team and every membership, for its captain.

## `winter_dragon.cogs.team.models` — `src/winter_dragon/cogs/team/models.py`
The team tables: a team and its members, lasting or temporary.

- module names: TEAM_TABLES

### `class TeamKind(StrEnum)`
Whether a team was drawn for one occasion or is kept.

- attributes: TEMPORARY, LASTING

### `class TeamOrigin(StrEnum)`
How a team came to be.

- attributes: CREATED, VOICE_SPLIT, TEXT_SPLIT, SOLO_TOURNAMENT, CLASH_POOL, CLIENT_FIRST, CLASH_OPPONENT

### `class Team(LifecycleModel, table=True)`
A group of members, from any guild, apart from any tournament; it belongs to no guild.

- fields: name: str, kind: TeamKind, origin: TeamOrigin, captain_id: int | None, ended_at: datetime | None

### `class TeamMember(LifecycleModel, table=True)`
A member of a team, since ``joined_at``; the longest-standing member takes over from a leaving captain.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], team_id: int, user_id: int, joined_at:
  datetime

## `winter_dragon.cogs.team.service` — `src/winter_dragon/cogs/team/service.py`
What can happen to a team: creating it, keeping a temporary one, listing its members, and members leaving it.

- `create_team(session: Session, name: str, captain_id: Snowflake) -> Team` — Create the lasting team ``name`` with ``captain_id`` as its captain and first member.
- `create_temporary_teams(session: Session, groups: Sequence[Sequence[Snowflake]], origin: TeamOrigin) -> list[Team]` — Store one temporary team per group, named Team 1, Team 2, ..., with no captain; return them in order.
- `require_keepable(session: Session, team: Team, user_id: Snowflake) -> None` — Refuse unless ``user_id`` is a member of ``team``, which must be temporary and unended, so they may keep it.
- `keep(session: Session, team: Team, user_id: Snowflake, name: str) -> None` — Make the temporary ``team`` lasting under ``name``, with ``user_id`` as its captain; only its members may.
- `end_expired(session: Session, now: datetime, lifetime: timedelta) -> int` — End every alive temporary team, except a solo tournament's, made at or before ``now - lifetime``; return how many.
- `end_team(session: Session, team: Team, now: datetime) -> None` — End the temporary ``team`` at ``now``; a lasting or already ended team stays as it is.
- `members_of(session: Session, team: Team) -> Generator[TeamMember]` — Yield the team's members, longest-standing first.
- `teams_of(session: Session, user_id: Snowflake) -> Generator[Team]` — Yield the alive, unended teams ``user_id`` is a member of, by name, in one statement.
- `membership(session: Session, team: Team, user_id: Snowflake) -> TeamMember | None` — Return ``user_id``'s alive membership of ``team``, if they're in it.
- `leave(session: Session, team: Team, user_id: Snowflake) -> None` — Take ``user_id`` out of ``team``.
- `require_captain(team: Team, user_id: Snowflake) -> None` — Refuse unless ``user_id`` captains ``team``.
- `join(session: Session, team: Team, user_id: Snowflake) -> None` — Add ``user_id`` to ``team``, joining now, or bring back the membership they left; refuse when they're in it.
- `kick(session: Session, team: Team, captain_id: Snowflake, user_id: Snowflake) -> None` — Take ``user_id`` out of ``team`` for its captain; the captain can't kick themselves.
- `hand_over(session: Session, team: Team, captain_id: Snowflake, user_id: Snowflake) -> None` — Make the member ``user_id`` captain of ``team``, for its captain.
- `disband(session: Session, team: Team, captain_id: Snowflake) -> None` — Disband ``team`` for its captain: soft-delete it and every membership, in two statements.

### `class LeaveHiddenMember(MemberHiddenHook)`
A member whose data is hidden leaves each of their teams, by the rule ``/team leave`` follows.

- attributes: tables
- `@classmethod on_member_hidden(session: Session, member_id: Snowflake) -> None` — Take the member ``member_id`` out of every team they're in, handing over captaincies.
- `@classmethod on_rows_hidden(session: Session, member_id: Snowflake, model: type[LifecycleModel], ids: Collection[int]) -> set[int]` — Take the member ``member_id`` out of the team of each chosen membership, handing over its captaincy.

## `winter_dragon.cogs.team.split` — `src/winter_dragon/cogs/team/split.py`
Splitting members into teams: pure arithmetic, no database, no Discord.

- module names: MIN_TEAMS
- `split_into_teams[T](user_ids: Sequence[T], team_size: int, rng: Random) -> list[list[T]]` — Shuffle ``user_ids`` into teams of ``team_size``; players left over join the first teams, one each.
- `split_into[T](user_ids: Sequence[T], count: int, rng: Random) -> list[list[T]]` — Shuffle ``user_ids`` into ``count`` teams whose sizes differ by at most one; none if there are too few players.

## `winter_dragon.cogs.tournament.bracket` — `src/winter_dragon/cogs/tournament/bracket.py`
The arithmetic of a single-elimination bracket, and of splitting players into teams; no database, no Discord.

- module names: MAX_VOTE_OPTIONS, MAX_QUESTION_LENGTH
- `round_count(teams: int) -> int` — Return how many rounds a bracket of ``teams`` teams takes.
- `first_round[T](seeds: Sequence[T]) -> list[Pairing[T]]` — Pair ``seeds`` for the first round, in seed order; a ``None`` second seed is a bye.
- `slots(teams: int) -> Generator[BracketSlot]` — Yield every match slot of a bracket of ``teams`` teams, round by round, top to bottom.
- `winner_goes(at: BracketSlot, teams: int) -> NextMatch | None` — Return where the winner of the match at ``at`` plays next: its round, its slot, and whether as entry A.
- `round_name(round_: int, rounds: int) -> str` — Return how players call round ``round_`` of a bracket of ``rounds`` rounds.
- `parse_options(text: str) -> list[str]` — Split comma-separated answers, dropping blanks and repeats; check the vote's limits with :func:`valid_options`.
- `valid_options(options: Sequence[str]) -> bool` — Whether ``options`` can be voted on: 2 to :data:`MAX_VOTE_OPTIONS` answers that fit on a button.
- `tally(option_count: int, choices: Iterable[int]) -> list[int]` — Count the votes for each of ``option_count`` answers; out-of-range choices are ignored.

### `@dataclass class Pairing[T]`
Two seeds meeting in a first-round match; ``second`` is ``None`` for a bye.

- fields: first: T, second: T | None
- `@property bye -> bool` — Whether ``first`` goes through without playing.

### `@dataclass class BracketSlot`
Where in the bracket a match sits: its round (0 first) and its place in that round, top to bottom.

- fields: round: int, slot: int

### `@dataclass class NextMatch`
Where a match's winner plays next, and on which side.

- fields: at: BracketSlot, as_entry_a: bool

## `winter_dragon.cogs.tournament.bracket_image` — `src/winter_dragon/cogs/tournament/bracket_image.py`
Draw a tournament's bracket as a PNG: each round a column of match boxes, joined to the next, climbing to the champion.

- module names: FONT, SCALE, SNOW, WHITE, ICE, SLATE, GRANITE, BOX_WIDTH, BOX_HEIGHT, ROW_GAP, LINK, MARGIN, HEADER,
  SUMMIT_WIDTH, PLAYING
- `bracket_png(matches: Sequence[TournamentMatch], names: Mapping[int, str], champion: int | None) -> bytes` — Return the bracket of ``matches`` as a PNG, with the champion's name at its summit once there is one.

## `winter_dragon.cogs.tournament.cards` — `src/winter_dragon/cogs/tournament/cards.py`
The messages a tournament shows: its sign-up card, bracket, match cards and votes, with their buttons.

- module names: PHASE_LABELS, CARD_LIST_CHARACTERS, BRACKET_IMAGE, ROUTE, ROUTE_NAMES, NEXT_STEPS, VOTE_BAR_LENGTH
- `plural(count: int, noun: str) -> str` — Return ``count`` with ``noun``, adding an ``s`` unless there's exactly one.
- `solo_progress(players: int, team_size: int) -> str` — Return how far solo sign-up is: the teams it makes so far, and how many more players make the next one.
- `signup_card(tournament: Tournament, rosters: Mapping[str, Sequence[Snowflake]], solo_players: Sequence[Snowflake], controls: SignupControls) -> Container` — Return the sign-up card: what the format is, who signed up, and the buttons to join, enter a team or leave.
- `participants_card(tournament: Tournament, rosters: Mapping[str, Sequence[Snowflake]], solo_players: Sequence[Snowflake]) -> Container` — Return everyone signed up to ``tournament``: the players, or each team with its players.
- `match_ids(matches: Iterable[TournamentMatch]) -> dict[BracketSlot, int]` — Return each match's ID by where it sits in the bracket.
- `match_line(match: TournamentMatch, names: Mapping[int, str], ids: Mapping[BracketSlot, int] | None=None) -> str` — Return one line of the bracket: the match's number, its teams, and its state or winner.
- `bracket_file(tournament: Tournament, matches: Sequence[TournamentMatch], names: Mapping[int, str]) -> File` — Return the bracket drawn as an image, to send with :func:`bracket_card`.
- `bracket_card(tournament: Tournament, matches: Sequence[TournamentMatch], names: Mapping[int, str], show_match: ComponentHandler) -> Container` — Return the bracket: what's being played now or who won, the bracket image, and a button per match being played.
- `card_of_match(view: MatchView, controls: MatchControls | None) -> Container` — Return a match card: its teams, a route line through its phases, where it stands, and each team's players and drafts.
- `manage_panel(view: MatchView, act: ComponentHandler, card_at: tuple[Snowflake, Snowflake]) -> Container` — Return the organiser's panel for a match: each action beside a line saying when to use it.
- `vote_options(vote: MatchVote) -> list[str]` — Return the vote's answers.
- `vote_card(vote: MatchVote, choices: Sequence[int], choose: ComponentHandler, close: ComponentHandler) -> Container` — Return a vote: its question, how many voted, and each answer with its share of the votes and a Vote button.

### `class MatchAction(StrEnum)`
What one of the organiser's buttons under a match card does; it's part of the button's custom ID.

- attributes: NEXT, WIN, FORFEIT

### `@dataclass class SignupControls`
The handlers behind a sign-up card's buttons; each button carries the tournament's ID.

- fields: join: ComponentHandler, leave: ComponentHandler, participants: ComponentHandler, enter: ComponentHandler,
  add_player: ComponentHandler

### `@dataclass class MatchControls`
The handlers behind a match card's buttons and its organiser's panel; each button carries the match's ID.

- fields: manage: ComponentHandler, act: ComponentHandler, clash: ComponentHandler

### `@dataclass class MatchView`
What a match card shows: the match, its tournament and round, the teams, their players and drafts.

- fields: match: TournamentMatch, tournament_name: str, rounds: int, names: Mapping[int, str], rosters: Mapping[int,
  Sequence[Snowflake]], drafts: Sequence[DraftChoice], clash: Sequence[Snowflake]
- `@property teams -> list[int]` — The IDs of the match's teams known so far.
- `name(team: int | None) -> str` — Return the team's name.
- `@property playable -> bool` — Whether the organiser can still act on the match: both teams known, and no winner yet.

## `winter_dragon.cogs.tournament.cog` — `src/winter_dragon/cogs/tournament/cog.py`
The /tournament command group: sign-up, teams, a single-elimination bracket, match cards, drafts and votes.

- `is_organiser(interaction: AnyGuildInteraction, tournament: Tournament) -> bool` — Whether the invoker runs ``tournament``: they created it, or they may manage the server.
- `require_organiser(interaction: AnyGuildInteraction, tournament: Tournament) -> None` — Refuse unless the invoker runs ``tournament``.
- `async require_server_member(interaction: AnyGuildInteraction, player_id: Snowflake) -> None` — Refuse unless ``player_id`` is a member of the invoker's server, the only members who can play in its tournaments.
- `entry_names(session: Session, tournament: Tournament) -> dict[int, str]` — Return each team's name by its ID.
- `captained_entry(session: Session, tournament: Tournament, captain_id: Snowflake) -> TournamentEntry` — Return the entry whose team ``captain_id`` captains in ``tournament``; refuse when there's none.
- `play(session: Session, match: TournamentMatch, action: MatchAction, entry_id: str, actor_id: Snowflake) -> None` — Do what the organiser's button ``action`` under the match card says, for the team ``entry_id`` if it names one.

### `class TournamentSettings`
Settings for /tournament, in its ``cogs.ini`` section.

- attributes: max_name_length, max_team_size

### `class Tournaments(GroupCog, name='tournament', description='Run a team tournament: sign-up, a bracket, drafts and votes', contexts=[InteractionContextType.GUILD])`
Runs tournaments per guild: players sign up, teams form, and a single-elimination bracket plays out.

- attributes: rng
- `async load() -> None` — Create the tournament tables if missing.
- `async tournament_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the tournaments the invoker can see that aren't over, whose name contains what was typed.
- `async log_tournament_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest every tournament the invoker can see, finished ones too, whose name contains what was typed.
- `@Cog.command async create(interaction: GuildCommandInteraction, name: str, team_size: int=1, captains: bool=False) -> None` — Open a tournament: solo sign-up into drawn teams of ``team_size``, or teams registered by ``captains``.
- `@Cog.command async post_tournament(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Post ``tournament`` in this channel; every change to the tournament edits the post.
- `@Cog.command async join(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Sign the invoker up for the tournament.
- `@Cog.command async leave(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Take the invoker out of the tournament; a captain leaving disbands their team.
- `@Cog.component async join_button(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Sign the clicker up, then refresh the sign-up card.
- `@Cog.component async leave_button(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Take the clicker out, then refresh the sign-up card.
- `@Cog.component async participants_button(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Show the clicker, and only them, everyone signed up so far.
- `@Cog.component async enter_button(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Enter the clicker's team; with more than one team they could enter, ask which first.
- `@Cog.component async enter_pick(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Enter the team the clicker chose from the select of their teams.
- `@Cog.component async add_player_button(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Ask the clicker which members to add to the entry they captain, up to the places it has left.
- `@Cog.component async add_player_pick(interaction: GuildComponentInteraction, tournament_id: str) -> None` — Add the members the clicker chose to the entry they captain.
- `async team_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the lasting teams the invoker captains whose name contains what was typed.
- `@Cog.command async enter(interaction: GuildCommandInteraction, tournament: Tournament, team: Team) -> None` — Enter the invoker's team into the tournament, with the invoker as its first player.
- `@Cog.command async entry_add(interaction: GuildCommandInteraction, tournament: Tournament, player: User) -> None` — Add ``player``, a member of this server and of your team, to the entry you captain.
- `@Cog.command async entry_remove(interaction: GuildCommandInteraction, tournament: Tournament, player: User) -> None` — Remove ``player`` from the entry you captain.
- `@Cog.command async lineup_in(interaction: GuildCommandInteraction, tournament: Tournament, player: User, reason: str | None=None) -> None` — Put ``player``, a server member, in the lineup of the entry you captain; a stand-in needn't be in your team.
- `@Cog.command async lineup_out(interaction: GuildCommandInteraction, tournament: Tournament, player: User, reason: str | None=None) -> None` — Take ``player`` out of the lineup of the entry you captain, for its next match not yet live.
- `@Cog.command async start_tournament(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Start the tournament and show its bracket; organisers only.
- `@Cog.command async bracket(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Show the bracket, or the sign-up card before the tournament starts.
- `@Cog.command async cancel_tournament(interaction: GuildCommandInteraction, tournament: Tournament) -> None` — Cancel the tournament; organisers only.
- `async match_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest the undecided matches of the tournaments the invoker can see, whose label contains what was typed.
- `async log_match_choices(interaction: AutocompleteInteraction, current: str) -> list[ApplicationCommandOptionChoice]` — Suggest every match, decided or not, of the tournaments the invoker can see, finished ones too.
- `@Cog.command async match_card(interaction: GuildCommandInteraction, match: TournamentMatch) -> None` — Post the card of match ``match``.
- `@Cog.command async log(interaction: GuildCommandInteraction, tournament: Tournament, match: TournamentMatch) -> None` — Post the log of ``match`` to the invoker only; its organiser and the captains of its two entries can see it.
- `@Cog.component async manage_button(interaction: GuildComponentInteraction, match_id: str) -> None` — Show the organiser, and only them, the panel to move the match on, report its winner or record a forfeit.
- `@Cog.component async show_match_button(interaction: GuildComponentInteraction, match_id: str) -> None` — Show the clicker, and only them, the card of a match from the bracket.
- `@Cog.component async match_control(interaction: GuildComponentInteraction, match_id: str, action: str, entry_id: str='', card_channel_id: str='', card_message_id: str='') -> None` — Move a match to its next phase, report its winner, or record a forfeit; organisers only.
- `@Cog.component async clash_button(interaction: GuildComponentInteraction, match_id: str, entry_id: str) -> None` — Drop the clashing members from one side of a ready match; its organiser or a captain of either side only.
- `@Cog.command async ban(interaction: GuildCommandInteraction, match: TournamentMatch, choice: str) -> None` — Record the invoker's team banning ``choice`` in ``match``.
- `@Cog.command async pick(interaction: GuildCommandInteraction, match: TournamentMatch, choice: str) -> None` — Record the invoker's team picking ``choice`` in ``match``.
- `@Cog.command async vote(interaction: GuildCommandInteraction, match: TournamentMatch, question: str, answers: str) -> None` — Post a vote on ``question`` for the players of ``match``; organisers only.
- `@Cog.component async vote_button(interaction: GuildComponentInteraction, vote_id: str, choice: str) -> None` — Record the clicker's answer, refresh the tally, and tell the clicker, and only them, what they voted.
- `@Cog.component async close_vote_button(interaction: GuildComponentInteraction, vote_id: str) -> None` — Close the vote and show the final tally; organisers only.

## `winter_dragon.cogs.tournament.models` — `src/winter_dragon/cogs/tournament/models.py`
The tournament tables: a tournament, its teams and players, its bracket's matches, their drafts and votes.

- module names: ACTIVE, TOURNAMENT_TABLES

### `class TeamMode(StrEnum)`
How a tournament's teams are formed.

- attributes: SOLO, CAPTAINS

### `class TournamentStatus(StrEnum)`
Where a tournament is in its life.

- attributes: SIGNUP, RUNNING, FINISHED, CANCELLED

### `class MatchPhase(StrEnum)`
Where a match is: waiting for its teams, through the draft, live, and decided.

- attributes: WAITING, READY, BAN, PICK, LIVE, FINISHED, FORFEIT
- `@property decided -> bool` — Whether the match has a winner.

### `class MatchStep(StrEnum)`
What happens to a match: its teams become known, it advances, it is reported or forfeited, or a bye decides it.

- attributes: TEAMS_KNOWN, ADVANCE, REPORT, FORFEIT, BYE

### `class DraftKind(StrEnum)`
Whether a team bans something from the match, or picks it.

- attributes: BAN, PICK

### `class MatchEventKind(StrEnum)`
What happened in a match.

- attributes: PHASE, DRAFT, VOTE_OPENED, VOTE_CLOSED, WINNER, FORFEIT, CLASH_DROPPED

### `class Tournament(LifecycleModel, table=True)`
A guild's tournament, shown in any channels it is posted to; the guild owns it and everything in it.

- fields: ownership: ClassVar[Ownership], guild_id: int, organiser_id: int, name: str, mode: TeamMode, team_size: int,
  status: TournamentStatus, winner_entry_id: int | None

### `class TournamentPost(LifecycleModel, table=True)`
A message showing a tournament in one channel of its guild; the bot edits it whenever the tournament changes.

- fields: ownership: ClassVar[Ownership], tournament_id: int, channel_id: int, message_id: int

### `class TournamentEntry(LifecycleModel, table=True)`
A team's place in one tournament; its team's captain bans and picks for it.

- fields: ownership: ClassVar[Ownership], tournament_id: int, team_id: int, name: str

### `class TournamentSignup(LifecycleModel, table=True)`
A member signed up alone for a solo tournament, before its teams are drawn.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], tournament_id: int, user_id: int

### `class EntryPlayer(LifecycleModel, table=True)`
A member playing for a tournament entry; a member may play for several entries of one tournament.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], entry_id: int, user_id: int

### `class TournamentMatch(LifecycleModel, table=True)`
One match of a tournament's single-elimination bracket; round 0 is the first.

- fields: ownership: ClassVar[Ownership], tournament_id: int, round: int, slot: int, entry_a_id: int | None, entry_b_id:
  int | None, phase: MatchPhase, winner_id: int | None, started_at: datetime | None, decided_at: datetime | None,
  decided_by: int | None, anonymised: ClassVar[tuple[str, ...]]

### `class MatchLineup(LifecycleModel, table=True)`
A member playing for an entry in one match; a decided match's lineup is what was played.

- fields: ownership: ClassVar[Ownership], anonymised: ClassVar[tuple[str, ...]], match_id: int, entry_id: int, user_id:
  int

### `class MatchEvent(LifecycleModel, table=True)`
Something someone did in a match, and when.

- fields: ownership: ClassVar[Ownership], anonymised: ClassVar[tuple[str, ...]], match_id: int, kind: MatchEventKind,
  actor_id: int, at: datetime, detail: str

### `class LineupChange(LifecycleModel, table=True)`
A member put in or taken out of an entry's lineup, by whom, when, and why.

- fields: ownership: ClassVar[Ownership], anonymised: ClassVar[tuple[str, ...]], entry_id: int, match_id: int | None,
  user_id: int, playing: bool, changed_by: int, changed_at: datetime, reason: str | None

### `class DraftChoice(LifecycleModel, table=True)`
Something a team banned from, or picked for, a match.

- fields: ownership: ClassVar[Ownership], match_id: int, entry_id: int, kind: DraftKind, value: str

### `class MatchVote(LifecycleModel, table=True)`
A question the players of a match vote on, like which map to play.

- fields: ownership: ClassVar[Ownership], match_id: int, question: str, options: str, open: bool

### `class MatchBallot(LifecycleModel, table=True)`
One player's answer to a vote; voting again changes it.

- fields: ownership: ClassVar[Ownership], natural_key: ClassVar[tuple[str, ...]], vote_id: int, user_id: int, choice:
  int

## `winter_dragon.cogs.tournament.service` — `src/winter_dragon/cogs/tournament/service.py`
What can happen to a tournament: signing up, forming teams, running the bracket, drafting and voting.

- module names: ExternalCheck, EXTERNAL_BRACKETS: list[ExternalCheck], PHASES: StateMachine[MatchPhase, MatchStep,
  PhaseContext]
- `visible_tournaments(session: Session, guild_id: Snowflake, user_id: Snowflake, channel_id: Snowflake | None, *, include_over: bool=False) -> Generator[Tournament]` — Yield the guild's tournaments that ``user_id`` organises, signed up for, or that are posted in ``channel_id``, by name.
- `posts_of(session: Session, tournament: Tournament) -> Generator[TournamentPost]` — Yield the tournament's posts.
- `add_post(session: Session, tournament: Tournament, channel_id: Snowflake, message_id: Snowflake) -> None` — Record that the tournament is shown by ``message_id`` in ``channel_id``.
- `signups_of(session: Session, tournament: Tournament) -> list[TournamentSignup]` — Return everyone signed up alone for the tournament, in sign-up order.
- `signup_of(session: Session, tournament: Tournament, user_id: Snowflake) -> TournamentSignup | None` — Return the user's solo sign-up for the tournament, if any.
- `entries_of(session: Session, tournament: Tournament) -> list[TournamentEntry]` — Return the tournament's teams, in the order they were formed.
- `roster(session: Session, entry: TournamentEntry) -> list[Snowflake]` — Return the user IDs of the entry's players.
- `rosters_of(session: Session, entries: Iterable[TournamentEntry]) -> dict[int, list[Snowflake]]` — Return the user IDs of each entry's players, by entry ID, in one query whatever the number of entries.
- `matches_of(session: Session, tournament: Tournament) -> list[TournamentMatch]` — Return the tournament's matches, round by round, top to bottom.
- `require_managed_id(session: Session, tournament_id: int | None) -> None` — Refuse when another feature runs the bracket of tournament ``tournament_id``, so nobody starts or edits it here.
- `require_managed(session: Session, tournament: Tournament) -> None` — Refuse when another feature runs ``tournament``'s bracket.
- `require_managed_match(session: Session, match_id: int) -> None` — Refuse when another feature runs the bracket of match ``match_id``.
- `record_event(session: Session, match: TournamentMatch, kind: MatchEventKind, actor_id: Snowflake, detail: str='') -> None` — Record that ``actor_id`` did ``kind`` in ``match`` now, with a short ``detail``.
- `match_log(session: Session, match: TournamentMatch) -> list[MatchEvent | LineupChange]` — Return what happened in ``match``: its events, and the lineup changes made for it, oldest first.
- `sign_up(session: Session, tournament: Tournament, user_id: Snowflake) -> None` — Sign ``user_id`` up for a solo tournament.
- `open_signups_of(session: Session, user_id: Snowflake) -> Generator[Tournament]` — Yield the tournaments ``user_id`` signed up for, alone or in an entry, that haven't started.
- `withdraw(session: Session, tournament: Tournament, user_id: Snowflake) -> None` — Take ``user_id`` out of the tournament before it starts; a captain leaving withdraws their entry.
- `enter(session: Session, tournament: Tournament, team: Team, captain_id: Snowflake) -> TournamentEntry` — Enter the lasting ``team`` into ``tournament`` for its captain, with the captain as its first player.
- `add_player(session: Session, tournament: Tournament, entry: TournamentEntry, captain_id: Snowflake, user_id: Snowflake) -> None` — Add the team member ``user_id`` to ``entry``'s players, for its captain.
- `remove_player(session: Session, tournament: Tournament, entry: TournamentEntry, captain_id: Snowflake, user_id: Snowflake) -> None` — Take ``user_id`` off ``entry``'s players, for its captain; the captain stays.
- `entry_of_captain(session: Session, tournament: Tournament, captain_id: Snowflake) -> TournamentEntry | None` — Return the entry whose team ``captain_id`` captains in ``tournament``, if any.
- `start(session: Session, tournament: Tournament, rng: Random) -> None` — Form the teams of a solo tournament, then lay out the bracket and give the byes their wins.
- `following_phase(phase: MatchPhase) -> MatchPhase | None` — Return the phase the next button moves a match in ``phase`` to; ``None`` when that step is reporting a winner.
- `advance(session: Session, match: TournamentMatch, actor_id: Snowflake) -> None` — Move ``match`` on to its next phase: from ready to the bans, the picks, and live.
- `report(session: Session, match: TournamentMatch, winner_id: int, actor_id: Snowflake, *, forfeit: bool=False) -> None` — Record ``winner_id`` as the winner of ``match``: by playing it live, or because the other team forfeited.
- `cancel(session: Session, tournament: Tournament) -> None` — Call the tournament off: soft-delete it and everything in it, so none of it is seen again.
- `lineup(session: Session, match: TournamentMatch, entry: TournamentEntry) -> list[Snowflake]` — Return the user IDs playing for ``entry`` in ``match``.
- `clashes(session: Session, match: TournamentMatch) -> list[Snowflake]` — Return the members in both lineups of ``match``, ignoring anonymised ones: their deleted IDs don't match.
- `change_lineup(session: Session, tournament: Tournament, entry: TournamentEntry, change: LineupRequest) -> None` — Put ``change.user_id`` in (or take them out of) ``entry``'s lineup for its captain, from its next match not yet live.
- `drop_clash(session: Session, match: TournamentMatch, entry: TournamentEntry, actor_id: Snowflake) -> None` — Drop the clashing members from ``entry``'s side of ``match``, recording who did it.
- `entry_in_match(session: Session, match: TournamentMatch, user_id: Snowflake) -> TournamentEntry | None` — Return the entry in ``match`` whose team ``user_id`` captains, if they captain one of the two.
- `draft(session: Session, match: TournamentMatch, captain_id: Snowflake, kind: DraftKind, value: str) -> None` — Record ``captain_id``'s team banning or picking ``value`` in ``match``, during that phase.
- `drafts_of(session: Session, match: TournamentMatch) -> list[DraftChoice]` — Return the bans and picks made in the match, in the order they were made.
- `open_vote(session: Session, match: TournamentMatch, question: str, options: Sequence[str], actor_id: Snowflake) -> MatchVote` — Open a vote on ``question`` among ``options`` for the players of ``match``, recording who opened it.
- `close_vote(session: Session, vote: MatchVote, actor_id: Snowflake) -> None` — Close ``vote`` so it takes no more answers, recording who closed it.
- `cast(session: Session, vote: MatchVote, user_id: Snowflake, choice: int) -> None` — Record ``user_id``'s answer ``choice`` to ``vote``, replacing their earlier one.
- `choices_of(session: Session, vote: MatchVote) -> list[int]` — Return every answer given to the vote.

### `class WithdrawHiddenMember(MemberHiddenHook)`
A member whose data is hidden leaves each tournament that hasn't started.

- attributes: tables
- `@classmethod on_member_hidden(session: Session, member_id: Snowflake) -> None` — Take the member ``member_id`` out of every tournament they're in that hasn't started.
- `@classmethod removes(member_id: Snowflake) -> Generator[RemovedRows]` — Yield the entries the member ``member_id`` is the only player of, in tournaments that haven't started.
- `@classmethod on_rows_hidden(session: Session, member_id: Snowflake, model: type[LifecycleModel], ids: Collection[int]) -> set[int]` — Take the member ``member_id`` out of the tournaments in sign-up that the chosen places are in.

### `@dataclass class PhaseContext`
What a match step acts on: the session, the match, who took the step, and the winner it names.

- fields: session: Session, match: TournamentMatch, actor_id: Snowflake | None, winner_id: int | None

### `@dataclass class LineupRequest`
A captain's request to put a member in or take them out of their entry's lineup.

- fields: captain_id: Snowflake, user_id: Snowflake, playing: bool, reason: str | None

## `winter_dragon.cogs.uptime` — `src/winter_dragon/cogs/uptime.py`
The /uptime command group: how long the bot has been running.

- `uptime_message(launch_time: datetime) -> str` — Return the reply to /uptime bot: when the bot started, as an absolute and a relative Discord timestamp.

### `class Uptime(GroupCog, name='uptime', description='Show how long the bot has been running')`
Cog for showing the bot's uptime.

- `@Cog.command async bot_uptime(interaction: CommandInteraction) -> None` — Reply with when the bot started.

## `winter_dragon.cogs.urban` — `src/winter_dragon/cogs/urban.py`
The /urban command group: look up a term, or random terms, on Urban Dictionary.

- module names: DEFINE_URL, RANDOM_URL
- `definition_field(index: int, definition: Definition) -> EmbedField` — Return the embed field showing ``definition``, numbered ``index``, with its votes and link.
- `definition_fields(definitions: Sequence[Definition], limit: int, budget: int) -> Generator[EmbedField]` — Yield a field for each of the first ``limit`` definitions, stopping before their text exceeds ``budget``.
- `build_embed(title: str, definitions: Sequence[Definition], limit: int) -> Embed` — Return an embed titled ``title`` showing up to ``limit`` of ``definitions``, within Discord's embed limits.

### `class Lookup(LifecycleModel, table=True)`
One /urban search that returned a definition; ``user_id`` is the Discord user ID of who searched, and they own it.

- fields: ownership: ClassVar[Ownership], user_id: int, term: str, looked_up_at: datetime

### `class UrbanSettings`
Settings for /urban, in its ``cogs.ini`` section.

- attributes: allow_random, max_definitions, request_timeout

### `class Definition(BaseModel)`
One definition of a term, as Urban Dictionary's API returns it.

- fields: word: str, definition: str, permalink: str, thumbs_up: int, thumbs_down: int

### `class DefinitionList(BaseModel)`
The body of an Urban Dictionary API response.

- fields: definitions: list[Definition]

### `class LookupFailed(BaseError)`
Urban Dictionary couldn't be asked, or answered something unexpected; the message says which, for the user.

### `class UrbanDictionary(LoggerMixin)`
Asks Urban Dictionary's API for definitions; use as ``async with UrbanDictionary() as urban``.

- `async define(term: str) -> list[Definition] | LookupFailed` — Return the definitions of ``term``, best first; empty when it has none.
- `async random() -> list[Definition] | LookupFailed` — Return a handful of definitions of random terms.

### `class Urban(GroupCog, name='urban', description='Look up words on Urban Dictionary')`
Looks up terms on Urban Dictionary.

- fields: http: AsyncClient | None
- `async load() -> None` — Create the lookup table if missing.
- `@Cog.command async search(interaction: CommandInteraction, query: str) -> None` — Reply with the definitions of ``query``.
- `@Cog.command async random(interaction: CommandInteraction) -> None` — Reply with definitions of random terms, unless that's turned off.

## `winter_dragon.cogs.voice` — `src/winter_dragon/cogs/voice.py`
The /voice command group: split a voice channel into teams that each get a voice channel of their own.

- module names: VOICE_TABLES, CHANNEL_REFUSAL

### `class TeamVoiceChannel(DiscordKeyedModel, table=True)`
A voice channel made for a team of a voice split; ``id`` is the channel's, deleted once empty.

- fields: ownership: ClassVar[Ownership], guild_id: int, team_id: int

### `class Voice(GroupCog, name='voice', description='Voice channel tools: split everyone in your channel into teams', contexts=[InteractionContextType.GUILD])`
Splits the members of a voice channel into random teams, and gives each team a voice channel to move to.

- attributes: rng
- `@property channels -> EmptiedChannels[TeamVoiceChannel]` — The team voice channels, deleted once empty.
- `async load() -> None` — Create the voice tables if missing.
- `@Cog.listener async on_guild_create(guild: GatewayGuild) -> None` — Learn who is in which voice channel, then delete the team channels that emptied while offline.
- `@Cog.listener async on_voice_state_update(state: VoiceState) -> None` — Track who joins and leaves voice, and delete a team channel the member left empty.
- `@Cog.command async split(interaction: GuildCommandInteraction, teams: int=2, move: bool=True) -> None` — Draw temporary teams from the members of the caller's voice channel and post them in its chat.
- `@Cog.component async move_button(interaction: GuildComponentInteraction, team_id: str, split_channel_id: str) -> None` — Move the presser to their team's voice channel, creating it on the team's first press.
