<!-- GENERATED FILE - do not hand-edit. Regenerate with: uv run python scripts/generate_api_reference.py -->

# `winter_dragon.migrations` (winter-dragon)
The database's schema history: Alembic revisions in ``versions/``, run by ``python -m winter_dragon.migrations``.

Public names only — open the file when you need a body. Index: [API reference](index.md).

## `winter_dragon.migrations` — `src/winter_dragon/migrations/__init__.py`

- module names: BASELINE
- `adopt_premigration_database(config: Config, connection: Connection) -> bool` — Mark a database the bot built before migrations existed as at :data:`BASELINE`; return whether it was one.
- `alembic_config(connection: Connection) -> Config` — Return the Alembic configuration for this package's revisions, running them on ``connection``.
- `include_object(obj: SchemaItem, name: str | None, type_: str, _reflected: bool, _compare_to: SchemaItem | None) -> bool` — Leave herogold's custom-data side tables out, except the archive's: every model declares one, only it uses them.
- `render_item(type_: str, obj: object, _autogen_context: AutogenContext) -> str | Literal[False]` — Write a wrapper column type (``AwareDateTime``, sqlmodel's ``AutoString``) as the SQLAlchemy type it stores.

## `winter_dragon.migrations.env` — `src/winter_dragon/migrations/env.py`
Alembic environment: compares the database with every table the app's cogs and the archive define.

- module names: connection

## `winter_dragon.migrations.versions.2026_10_19_2a9de84f886e_baseline_every_table_the_cogs_define` — `src/winter_dragon/migrations/versions/2026_10_19_2a9de84f886e_baseline_every_table_the_cogs_define.py`
baseline: every table the cogs define.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_19_e53d62945ef6_reconcile_databases_made_before_` — `src/winter_dragon/migrations/versions/2026_10_19_e53d62945ef6_reconcile_databases_made_before_.py`
Reconcile databases made before migrations with the baseline.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None,
  LIFECYCLE_TABLES, PRIMARY_KEY_INDEXES, UNUSED_TABLES
- `upgrade() -> None` — Make a pre-migration database match the baseline.
- `downgrade() -> None` — Nothing to undo: the baseline is what this revision brings a database to.

## `winter_dragon.migrations.versions.2026_10_22_c9b4b18ba344_add_the_archive_s_tables` — `src/winter_dragon/migrations/versions/2026_10_22_c9b4b18ba344_add_the_archive_s_tables.py`
add the archive's tables.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_5b7094b12d2c_sale_notification_log_and_steam_profile_` — `src/winter_dragon/migrations/versions/2026_10_26_5b7094b12d2c_sale_notification_log_and_steam_profile_.py`
Sale notification log and Steam profile page.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_80ee15b45b3a_urban_lookups_and_profile_page` — `src/winter_dragon/migrations/versions/2026_10_26_80ee15b45b3a_urban_lookups_and_profile_page.py`
Urban lookups and profile page.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_bc19dfc865e9_fuel_units_setting` — `src/winter_dragon/migrations/versions/2026_10_26_bc19dfc865e9_fuel_units_setting.py`
Fuel units setting.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_c599311115ab_compatibility_checks_and_love_profile_` — `src/winter_dragon/migrations/versions/2026_10_26_c599311115ab_compatibility_checks_and_love_profile_.py`
Compatibility checks and Love profile page.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_cfb33b25e168_refuel_date` — `src/winter_dragon/migrations/versions/2026_10_26_cfb33b25e168_refuel_date.py`
Refuel date.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_e2cb2128ed54_hangman_port_and_profile_page` — `src/winter_dragon/migrations/versions/2026_10_26_e2cb2128ed54_hangman_port_and_profile_page.py`
Hangman port and profile page.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_26_fdbd33c005e3_incremental_game` — `src/winter_dragon/migrations/versions/2026_10_26_fdbd33c005e3_incremental_game.py`
Incremental game.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_10_30_2dbbfb633e0d_feat_autochannel_remember_settings_` — `src/winter_dragon/migrations/versions/2026_10_30_2dbbfb633e0d_feat_autochannel_remember_settings_.py`
feat(autochannel): remember settings owners change in Discord.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_02_3e73a57c5c77_feat_tournaments_without_a_channel_` — `src/winter_dragon/migrations/versions/2026_11_02_3e73a57c5c77_feat_tournaments_without_a_channel_.py`
feat: tournaments without a channel, several per guild, with posts (#428).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_02_4f7b28620752_353_team_model` — `src/winter_dragon/migrations/versions/2026_11_02_4f7b28620752_353_team_model.py`
353 team model.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_02_8b4ae287fd47_feat_tournament_entries_lineups_and_` — `src/winter_dragon/migrations/versions/2026_11_02_8b4ae287fd47_feat_tournament_entries_lineups_and_.py`
feat: tournament entries, lineups and match audit (#429, #430, #431, #432).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None,
  RESUME_SEQUENCE
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision, moving entries back into tournament teams; the Teams made by the upgrade stay.

## `winter_dragon.migrations.versions.2026_11_02_c17c3335ce1d_feat_team_split_and_voice_split_with_` — `src/winter_dragon/migrations/versions/2026_11_02_c17c3335ce1d_feat_team_split_and_voice_split_with_.py`
feat: /team split and /voice split with Keep and Move (#426, #427).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_06_291c67bece4f_add_the_bot_stats_snapshot_table` — `src/winter_dragon/migrations/versions/2026_11_06_291c67bece4f_add_the_bot_stats_snapshot_table.py`
add the bot stats snapshot table.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_13_5d5d11426f46_team_foreign_keys` — `src/winter_dragon/migrations/versions/2026_11_13_5d5d11426f46_team_foreign_keys.py`
team foreign keys.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_13_61db09c1eec4_tournament_foreign_keys` — `src/winter_dragon/migrations/versions/2026_11_13_61db09c1eec4_tournament_foreign_keys.py`
tournament foreign keys.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_17_3eee35c48567_feat_web_delete_now_or_restore_within_` — `src/winter_dragon/migrations/versions/2026_11_17_3eee35c48567_feat_web_delete_now_or_restore_within_.py`
feat(web): delete now, or restore within 30 days.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_11_17_a1c3e5d7f902_drop_the_incremental_game_tables` — `src/winter_dragon/migrations/versions/2026_11_17_a1c3e5d7f902_drop_the_incremental_game_tables.py`
Drop the Incremental game's tables.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_03_d4fbb0e37420_entity_model_type` — `src/winter_dragon/migrations/versions/2026_12_03_d4fbb0e37420_entity_model_type.py`
entity model type.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_01c572f18ce8_feat_clash_follow_clash_teams_in_the_cli_` — `src/winter_dragon/migrations/versions/2026_12_08_01c572f18ce8_feat_clash_follow_clash_teams_in_the_cli_.py`
feat(clash): follow Clash teams in the client and remind captains before lock-in (#571).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_13a994f9a06f_feat_clash_clash_schedule_lists_the_seas_` — `src/winter_dragon/migrations/versions/2026_12_08_13a994f9a06f_feat_clash_clash_schedule_lists_the_seas_.py`
feat(clash): /clash schedule lists the season and organisers can skip a Clash (#567).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_2d9e21619571_feat_clash_clash_pool_bench_and_the_auto_` — `src/winter_dragon/migrations/versions/2026_12_08_2d9e21619571_feat_clash_clash_pool_bench_and_the_auto_.py`
feat(clash): clash pool, bench and the automatic draw (#569).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_2f430ad20d48_feat_clash_post_each_clash_and_make_its_` — `src/winter_dragon/migrations/versions/2026_12_08_2f430ad20d48_feat_clash_post_each_clash_and_make_its_.py`
feat(clash): post each Clash and make its Discord events (#566).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_7065c6b82ed7_feat_clash_registration_board_where_capt_` — `src/winter_dragon/migrations/versions/2026_12_08_7065c6b82ed7_feat_clash_registration_board_where_capt_.py`
feat(clash): registration board where captains enter teams and members confirm each day (#568).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_9ac8047727fa_feat_clash_clash_setup_settings_panel_56_` — `src/winter_dragon/migrations/versions/2026_12_08_9ac8047727fa_feat_clash_clash_setup_settings_panel_56_.py`
feat(clash): /clash setup settings panel (#565).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_c2843a8d99e2_feat_clash_rebuild_riot_brackets_as_tour_` — `src/winter_dragon/migrations/versions/2026_12_08_c2843a8d99e2_feat_clash_rebuild_riot_brackets_as_tour_.py`
feat(clash): rebuild Riot brackets as tournaments and show results (#572).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_c43e29f85f59_feat_clash_pair_results_from_games_membe_` — `src/winter_dragon/migrations/versions/2026_12_08_c43e29f85f59_feat_clash_pair_results_from_games_membe_.py`
feat(clash): pair results from games members played together (#573).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_e4d36c3f55ff_feat_clash_placement_prefers_pair_result_` — `src/winter_dragon/migrations/versions/2026_12_08_e4d36c3f55ff_feat_clash_placement_prefers_pair_result_.py`
feat(clash): placement prefers pair results and official rank (#574).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_08_fb6f101d4b78_feat_clash_organiser_approval_and_captai_` — `src/winter_dragon/migrations/versions/2026_12_08_fb6f101d4b78_feat_clash_organiser_approval_and_captai_.py`
feat(clash): organiser approval and captains pick placement (#570).

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_15_1f027d8f3c00_feat_clash_remove_clash_schedule_and_` — `src/winter_dragon/migrations/versions/2026_12_15_1f027d8f3c00_feat_clash_remove_clash_schedule_and_.py`
feat(clash): remove /clash schedule and skipping a Clash.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Drop the table of skipped Clashes, with its rows: skipping was removed.
- `downgrade() -> None` — Bring the empty table back.

## `winter_dragon.migrations.versions.2026_12_15_22f8a95aed7b_feat_riot_check_icon_challenges_in_the_` — `src/winter_dragon/migrations/versions/2026_12_15_22f8a95aed7b_feat_riot_check_icon_challenges_in_the_.py`
feat(riot): check icon challenges in the bot.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_15_2fdeee4a77a7_feat_riot_let_bot_owners_trust_typed_` — `src/winter_dragon/migrations/versions/2026_12_15_2fdeee4a77a7_feat_riot_let_bot_owners_trust_typed_.py`
feat(riot): let bot owners trust typed Riot IDs for a while.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision, except the enum value Postgres can't drop.

## `winter_dragon.migrations.versions.2026_12_15_45e507ad3a3e_feat_clash_remember_when_a_member_` — `src/winter_dragon/migrations/versions/2026_12_15_45e507ad3a3e_feat_clash_remember_when_a_member_.py`
feat(clash): remember when a member confirmed.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Add the time of confirming; a member who confirmed before gets the time their row last changed.
- `downgrade() -> None` — Drop the time of confirming.

## `winter_dragon.migrations.versions.2026_12_15_661f60fdbfda_feat_clash_one_setting_for_what_the_bot_` — `src/winter_dragon/migrations/versions/2026_12_15_661f60fdbfda_feat_clash_one_setting_for_what_the_bot_.py`
feat(clash): one setting for what the bot posts.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None, POSTING
- `upgrade() -> None` — Merge the schedule and registration switches into one setting, and keep which boards take answers.
- `downgrade() -> None` — Split the setting back into the two switches.

## `winter_dragon.migrations.versions.2026_12_15_83722e88c125_fix_clash_read_a_newly_linked_server_s_` — `src/winter_dragon/migrations/versions/2026_12_15_83722e88c125_fix_clash_read_a_newly_linked_server_s_.py`
fix(clash): read a newly linked server's Clash schedule within 15 minutes.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_15_ee4ccf0cc379_feat_riot_tell_members_in_discord_which_` — `src/winter_dragon/migrations/versions/2026_12_15_ee4ccf0cc379_feat_riot_tell_members_in_discord_which_.py`
feat(riot): tell members in Discord which Riot account they linked.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Apply this revision.
- `downgrade() -> None` — Undo this revision.

## `winter_dragon.migrations.versions.2026_12_16_57f82792fc0c_feat_clash_giving_up_a_spot` — `src/winter_dragon/migrations/versions/2026_12_16_57f82792fc0c_feat_clash_giving_up_a_spot.py`
feat(clash): giving up a spot.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Add captains who gave up their spot, and whether a captain was asked to.
- `downgrade() -> None` — Drop both.

## `winter_dragon.migrations.versions.2026_12_16_774d10366611_feat_clash_abandoned_clashes` — `src/winter_dragon/migrations/versions/2026_12_16_774d10366611_feat_clash_abandoned_clashes.py`
feat(clash): abandoned Clashes.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None, TABLES
- `upgrade() -> None` — Add whether a Clash's message was deleted; those stored before were not.
- `downgrade() -> None` — Drop whether a Clash's message was deleted.

## `winter_dragon.migrations.versions.2026_12_16_929779b3f33a_feat_clash_short_drawn_teams_and_` — `src/winter_dragon/migrations/versions/2026_12_16_929779b3f33a_feat_clash_short_drawn_teams_and_.py`
feat(clash): short drawn teams and members left over.

- module names: revision: str, down_revision: str | None, branch_labels: str | None, depends_on: str | None
- `upgrade() -> None` — Add whether a drawn team played together, and which entry a member was left over from.
- `downgrade() -> None` — Drop both.
