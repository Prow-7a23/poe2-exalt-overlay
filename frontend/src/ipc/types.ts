import type { LanguageCode } from '@/i18n';

// ---------------------------------------------------------------------------
// Generic JSON & Window Primitives
// ---------------------------------------------------------------------------

export type JsonPrimitive = string | number | boolean | null;
export type JsonValue = JsonPrimitive | JsonObject | JsonArray;
export interface JsonObject {
  [key: string]: JsonValue;
}
export type JsonArray = JsonValue[];

export type WindowLabel =
  | 'dashboard'
  | 'price-overlay'
  | 'live-search'
  | 'ingame-dock'
  | 'item-preview'
  | 'stash-highlight'
  | 'cheatsheet';

export type AppModalKind = null | 'whats-new' | 'update' | 'quick-search';
export type ToastKind = 'info' | 'success' | 'warning' | 'error';

// ---------------------------------------------------------------------------
// Core Item & Economy Models (crates/poe2-core/src/models.rs)
// ---------------------------------------------------------------------------

export type ModOrigin =
  | 'explicit'
  | 'implicit'
  | 'rune'
  | 'enchant'
  | 'fractured'
  | 'desecrated'
  | 'crafted';

export interface ItemMod {
  raw_text: string;
  clean_text: string;
  values: number[];
  origin: ModOrigin;
  affix_type: string | null;
  tier: number | null;
  mod_name: string | null;
  roll_min: number | null;
  roll_max: number | null;
}

export interface WeaponStats {
  phys_dps: number;
  ele_dps: number;
  fire_dps: number;
  cold_dps: number;
  lightning_dps: number;
  chaos_dps: number;
  total_dps: number;
  pdps_q20: number;
  total_dps_q20: number;
  aps: number;
  crit_chance: number;
}

export interface ArmourStats {
  armour: number;
  evasion: number;
  energy_shield: number;
  block_chance: number;
  spirit: number;
}

/** `[label, [[text, colorCode], ...]]` matching PoE2 trade display_properties. */
export type DisplayPropertyValue = [string, number];
export type DisplayProperty = [string, DisplayPropertyValue[]];

export interface ParsedItem {
  raw_text: string;
  item_class: string;
  rarity: string;
  name: string;
  base_type: string;
  item_level: number | null;
  quality: number;
  corrupted: boolean;
  unidentified: boolean;
  mirrored: boolean;
  sanctified: boolean;
  unrevealed_desecrated: boolean;
  stack_size: number;
  max_stack: number;
  gem_level: number | null;
  rune_sockets: number;
  weapon: WeaponStats | null;
  armour: ArmourStats | null;
  mods: ItemMod[];
  pseudo_totals: Record<string, number>;
  listed_price: number | null;
  listed_currency: string;
  listed_note_type: string;
  req_level: number | null;
  req_str: number | null;
  req_dex: number | null;
  req_int: number | null;
  waystone_tier: number | null;
  monster_level: number | null;
  waystone_revives: number | null;
  waystone_pack_size: number | null;
  waystone_drop_chance: number | null;
  waystone_magic_monsters: number | null;
  waystone_rare_monsters: number | null;
  waystone_rarity: number | null;
  area_level: number | null;
  num_trials: number | null;
  ultimatum_reward: string;
  ultimatum_sacrifice: string;
  icon_url: string;
  socket_icons: string[];
  display_properties: DisplayProperty[];
  note: string;
  grid_w: number;
  grid_h: number;
}

export interface CurrencyRates {
  league: string;
  exalted_per_divine: number;
  exalted_per_chaos: number;
  currency_to_exalted: Record<string, number>;
  fetched_at: number;
  source: string;
}

export interface EconomyQuote {
  name: string;
  base_type: string;
  category: string;
  exalted_value: number;
  divine_value: number;
  chaos_value: number;
  change_7d: number | null;
  sparkline: Array<number | null>;
  volume_exalted: number | null;
  listing_count: number | null;
  corrupted: boolean;
  icon_url: string;
  source: string;
  variant: string;
}

export interface TradeFilterRow {
  label: string;
  stat_id: string | null;
  filter_kind: string | null;
  value: number | null;
  min_val: number | null;
  max_val: number | null;
  invert: boolean;
  enabled: boolean;
  origin_tag: string;
  tier_tag: string;
  note: string;
  is_key_mod: boolean;
  is_low_value: boolean;
}

export interface TradeListing {
  listing_id: string;
  seller: string;
  indexed: string;
  age_text: string;
  original_amount: number;
  original_currency: string;
  exalted_value: number;
  divine_value: number;
  sale_type: string;
  gold_fee: number | null;
  item_name: string;
  item_level: number | null;
  corrupted: boolean;
  seller_url: string;
  parsed_item: ParsedItem | null;
  hideout_token: string;
  whisper_token: string;
  whisper_text: string;
  continue_token: string;
  note: string;
  icon_url: string;
}

export interface TradeActionResult {
  status: string;
  message: string;
  continue_token: string;
  whisper_text: string;
  seller_url: string;
  fallback_url: string;
  http_status: number;
}

export interface TradeSearchResult {
  query_id: string;
  total: number;
  trade_url: string;
  listings: TradeListing[];
  unique_seller_count: number;
  min_exalted: number | null;
  median_exalted: number | null;
  max_exalted: number | null;
  suggested_exalted: number | null;
  warning: string | null;
  error: string | null;
}

export interface PriceCheckContext {
  item: ParsedItem;
  league: string;
  rates: CurrencyRates;
  economy_quote: EconomyQuote | null;
  unidentified_candidates: EconomyQuote[];
  filter_rows: TradeFilterRow[];
  trade_url: string;
  mode: string;
}

export interface UniqueStatOption {
  stat_id: string;
  label: string;
  origin: string;
  obs_min: number | null;
  obs_max: number | null;
  variable: boolean;
}

// ---------------------------------------------------------------------------
// Shop / Profit Ledger / Reprice / Watcher / Dump Triage
// ---------------------------------------------------------------------------

export interface ShopItemAudit {
  listing_id: string;
  tab_name: string;
  item: ParsedItem;
  listed_amount: number;
  listed_currency: string;
  listed_exalted: number;
  stash_x: number | null;
  stash_y: number | null;
  indexed: string;
  age_hours: number | null;
  age_text: string;
  sale_type: string;
  gold_fee: number | null;
  market_exalted: number | null;
  market_source: string;
  market_sample_size: number;
  diff_pct: number | null;
  verdict: string;
  verdict_label: string;
  suggested_exalted: number | null;
  trade_url: string;
  stale: boolean;
  note: string;
}

export interface SoldShopEvent {
  listing_id: string;
  title: string;
  tab_name: string;
  listed_exalted: number;
  listed_raw: string;
  first_seen: string;
  sold_detected_at: string;
  duration_hours: number | null;
  duration_text: string;
  speed_hint: string;
  craft_cost_exalted: number | null;
  item_class: string;
  divine_rate_at_sale: number;
}

export interface ShopScanResult {
  account_name: string;
  league: string;
  total_listed: number;
  items: ShopItemAudit[];
  sold_events: SoldShopEvent[];
  tabs: string[];
  shop_trade_url: string;
  error: string | null;
  warning: string | null;
}

export interface ProfitLedger {
  today_exalted: number;
  today_divines_at_sale: number;
  today_divines_current: number;
  week_exalted: number;
  week_divines_at_sale: number;
  week_divines_current: number;
  league_exalted: number;
  league_divines_at_sale: number;
  league_divines_current: number;
  total_craft_cost_exalted: number;
  net_profit_exalted: number;
  net_profit_divines_current: number;
  sold_count: number;
  today_count: number;
  week_count: number;
  avg_sell_hours: number | null;
  by_category: Record<string, [number, number]>;
}

export interface RepriceRecommendation {
  listing_id: string;
  current_exalted: number;
  recommended_exalted: number | null;
  cut_pct: number;
  action: string;
  protected: boolean;
  reason_key: string;
}

export interface WatchRule {
  rule_id: string;
  name: string;
  league: string;
  query_payload: JsonObject;
  max_price_ex: number | null;
  interval_s: number;
  enabled: boolean;
  last_seen_ids: string[];
  last_checked_at: number;
  hit_count: number;
  status: string;
}

export interface WatchHit {
  rule_id: string;
  rule_name: string;
  listing: TradeListing;
  found_at: number;
}

export interface WatcherStateResponse {
  enabled: boolean;
  interval_s: number;
  rules: WatchRule[];
  hits: WatchHit[];
}

export type TriageTier = 'gold' | 'blue' | 'dim';

export interface TriageResult {
  listing_id: string;
  tab_name: string;
  stash_x: number | null;
  stash_y: number | null;
  tier: TriageTier;
  est_exalted: number | null;
  reason: string;
}

export interface TriageSummary {
  gold: number;
  blue: number;
  dim: number;
  total: number;
}

export interface TriageDumpResponse {
  results: TriageResult[];
  summary: TriageSummary;
}

// ---------------------------------------------------------------------------
// Upgrade Finder & Item Grader
// ---------------------------------------------------------------------------

export interface UpgradeSearchOptions {
  max_budget: number;
  budget_currency: string;
  max_level: number | null;
  min_gain_pct: number;
  primary_metric: string;
  sort_mode: string;
  instant_only: boolean;
  include_uniques: boolean;
  same_base_only: boolean;
  name_query: string;
  search_mode: string;
  item_class_override: string;
  rarity_filter: string;
  match_all_mods: boolean;
}

export interface UpgradeStatDelta {
  label: string;
  current_val: number;
  candidate_val: number;
  delta: number;
  unit: string;
}

export interface UpgradeCandidate {
  listing: TradeListing;
  item: ParsedItem;
  primary_label: string;
  current_primary: number;
  candidate_primary: number;
  primary_gain_pct: number | null;
  score: number;
  deltas: UpgradeStatDelta[];
  pros: string[];
  cons: string[];
  verdict: string;
  verdict_label: string;
}

export interface UpgradeSearchResult {
  current_item: ParsedItem;
  league: string;
  query_id: string;
  total: number;
  trade_url: string;
  candidates: UpgradeCandidate[];
  warning: string | null;
  error: string | null;
}

/** D4-style comparison chip `(symbol, label, color_hex)`. */
export type DeltaChip = [string, string, string];

export interface ItemGradeResult {
  score: number;
  grade: string;
  verdict: string;
  hero_mods: string[];
  divine_roi_note: string;
  divine_percentile: number | null;
  equipped_slot: string;
  equipped_title: string;
  equipped_deltas: DeltaChip[];
}

// ---------------------------------------------------------------------------
// Craft Advisor
// ---------------------------------------------------------------------------

export interface CraftItemAnalysis {
  item: ParsedItem;
  item_category: string;
  can_modify_affixes: boolean;
  can_quality_socket: boolean;
  is_locked: boolean;
  lock_reason: string;
  max_affixes: number;
  occupied_affixes: number;
  open_affixes: number;
  prefix_count: number;
  suffix_count: number;
  unknown_side_count: number;
  affix_counts_exact: boolean;
  max_quality: number;
  current_quality: number;
  missing_quality: number;
  max_sockets: number;
  current_sockets: number;
  missing_sockets: number;
  filled_rune_mods: number;
  has_desecrated: boolean;
  unrevealed_desecrated: boolean;
  has_fractured: boolean;
  has_crafted: boolean;
  item_tier_hint: string;
  damage_profile: string;
  highlights: string[];
}

export interface CraftRecommendation {
  step_order: number;
  phase: string;
  phase_label: string;
  currency_name: string;
  quantity: number;
  unit_price_ex: number | null;
  total_cost_ex: number | null;
  risk: string;
  risk_label: string;
  budget_tier: string;
  budget_label: string;
  category_tag: string;
  action_title: string;
  why: string;
  warning: string;
  synergy_with: string;
}

export interface CraftEVOption {
  option_id: string;
  label: string;
  currencies: string[];
  total_cost_ex: number | null;
  est_hit_chance_pct: number | null;
  estimated: boolean;
  odds_marker: string;
  expected_cost_per_hit_ex: number | null;
  risk: string;
  note: string;
}

export interface WaystoneGradeResult {
  kind: string;
  tier: number | null;
  bucket: string;
  mod_count: number;
  nexus_ready: boolean;
  juice_score: number;
  danger_count: number;
  action: string;
  reason: string;
}

export interface CraftPlanResult {
  analysis: CraftItemAnalysis;
  budget_mode: string;
  goal: string;
  league: string;
  rates: CurrencyRates;
  verdict_headline: string;
  safe_total_ex: number;
  warnings: string[];
  recommendations: CraftRecommendation[];
  ev_options: CraftEVOption[];
  waystone_grade: WaystoneGradeResult | null;
}

// ---------------------------------------------------------------------------
// RegEx / Waystone / Filter Patcher
// ---------------------------------------------------------------------------

export type BadgeLevel = 'critical' | 'danger' | 'warn' | 'good';

export interface WaystoneBadge {
  level: BadgeLevel;
  code: string;
  label: string;
  detail: string;
}

export interface StashRegexResult {
  pattern: string;
  length: number;
  limit: number;
  exceeds_limit: boolean;
  active_keys: string[];
}

export interface PatchStats {
  s_tier_count: number;
  a_tier_count: number;
  build_base_count: number;
  preset_key: string;
  s_threshold_ex: number;
  a_threshold_ex: number;
}

export interface FilterPatchPreview {
  stats: PatchStats;
  block: string;
}

// ---------------------------------------------------------------------------
// Session Telemetry (crates/poe2-telemetry/)
// ---------------------------------------------------------------------------

export interface MapRun {
  zone_name: string;
  area_id: string;
  area_level: number | null;
  instance_key: string;
  entered_at: number;
  left_at: number | null;
  duration_s: number;
  deaths: number;
  is_hideout: boolean;
  is_town: boolean;
  is_map: boolean;
  completed: boolean;
}

export interface SessionSnapshot {
  is_running: boolean;
  elapsed_s: number;
  active_map_name: string;
  active_map_area_id: string;
  active_map_level: number | null;
  active_map_elapsed_s: number;
  current_zone_name: string;
  current_in_hideout: boolean;
  current_in_town: boolean;
  last_town: string;
  maps_completed: number;
  maps_per_hour: number;
  hideout_pct: number;
  hideout_s: number;
  deaths: number;
  levels_gained: number;
  exalted_earned: number;
  divine_rate: number;
  div_per_hour: number;
  recent_zones: MapRun[];
}

export interface ZoneStatus {
  current_area: string;
  in_hideout: boolean;
  last_town: string;
  log_path: string;
}

// ---------------------------------------------------------------------------
// Build Profile & Ascendancy
// ---------------------------------------------------------------------------

export interface BuildPreset {
  key: string;
  danger_chips: string[];
  regex_chips: string[];
  stat_weights: Record<string, number>;
  hero_hints: string[];
}

export interface BuildProfile {
  name: string;
  preset_key: string;
  char_class: string;
  level: number;
  weapon_set: number;
  map_ele_penalty: number;
  target_fire_res: number;
  target_cold_res: number;
  target_lightning_res: number;
  target_chaos_res: number;
  fire_res: number;
  cold_res: number;
  lightning_res: number;
  chaos_res: number;
  req_str: number;
  req_dex: number;
  req_int: number;
  spirit_total: number;
  spirit_reserved: number;
  source: string;
}

/** `(symbol, label, color_hex)` tuple. */
export type EvalChip = [string, string, string];

export interface BuildEvalResult {
  ok: boolean;
  chips: EvalChip[];
  cap_breaks: string[];
  req_fails: string[];
}

export type AssessmentVerdict = 'SAFE' | 'CAUTION' | 'DANGER';

export interface AscendancyPresetDto {
  key: string;
  kind: string;
  asc_points: number;
  min_area_level: number | null;
  max_area_level: number | null;
  min_trials: number | null;
  max_trials: number | null;
  name_query: string;
  label_key: string;
  desc_key: string;
  default_relic_stats: string[];
}

export interface AscendancyStage {
  stage: number;
  points_label: string;
  points_min: number;
  points_max: number;
  sekhema_area_level: number | null;
  sekhema_trials: number | null;
  sekhema_key: string;
  sekhema_boss: string;
  chaos_area_level: number | null;
  chaos_trials: number | null;
  chaos_key: string;
  chaos_boss: string;
  tip_key: string;
}

export interface RelicTarget {
  key: string;
  name_key: string;
  stat_hint: string;
  target_value: string;
  cap: number | null;
  priority: number;
  tip_key: string;
}

export interface AscendancyMetadata {
  presets: AscendancyPresetDto[];
  stages: AscendancyStage[];
  relic_targets: RelicTarget[];
}

export interface TrialAssessment {
  kind: string;
  asc_points_eligible: number;
  area_level: number | null;
  num_trials: number | null;
  reward_text: string;
  sacrifice_text: string;
  verdict: AssessmentVerdict;
  danger_tags: string[];
  tips: string[];
  estimated_profit_ex: number | null;
}

export interface AscendancySearchOptions {
  kind: string;
  min_area_level: number | null;
  max_area_level: number | null;
  min_trials: number | null;
  max_trials: number | null;
  min_budget: number;
  max_budget: number;
  budget_currency: string;
  instant_only: boolean;
  sort_mode: string;
  name_query: string;
  reward_query: string;
  relic_filters: TradeFilterRow[];
}

export interface AscendancySearchResult {
  options: AscendancySearchOptions;
  league: string;
  query_id: string;
  total: number;
  trade_url: string;
  listings: TradeListing[];
  assessments: Record<string, TrialAssessment>;
  error: string | null;
  warning: string | null;
}

// ---------------------------------------------------------------------------
// Economy Helpers, Stat Catalog, Presets & Live Search
// ---------------------------------------------------------------------------

export interface LeagueInfo {
  id: string;
  name: string;
}

export interface ConversionRoute {
  path: string;
  output_amount: number;
  effective_rate: number;
  hops: number;
  note: string;
}

export interface FlipOpportunity {
  name: string;
  category: string;
  exalted_value: number;
  change_7d: number;
  volume_exalted: number;
  score: number;
  estimated: boolean;
}

export interface ManualFlipResult {
  net_profit_ex: number;
  roi_pct: number;
  total_gold: number;
  ex_per_10k_gold: number;
}

export interface StatCatalogEntry {
  ref: string;
  stat_id: string;
  tag: string;
  scope: string;
  display: string;
  search_text: string;
  invert: boolean;
  fixed_value: number | null;
  has_value: boolean;
}

export interface SmartPresetChip {
  key: string;
  label_key: string;
  fallback_label: string;
  tip_key: string;
  fallback_tip: string;
  group_tag: string;
  kind: string;
  stat_id: string;
  filter_kind: string;
  min_val: number | null;
  max_val: number | null;
  corrupt_opt: string;
}

export interface LiveStatFilterSpec {
  stat_id: string;
  min_val: number | null;
  max_val: number | null;
  display: string;
}

export interface LiveSearchFilterSpec {
  query_text: string;
  item_class: string;
  rarity: string;
  min_price: number;
  max_price: number;
  price_currency: string;
  instant_only: boolean;
  hide_above_cap: boolean;
  min_ilvl: number;
  max_req_level: number;
  min_dps: number;
  corrupt_state: string;
  stats: LiveStatFilterSpec[];
  preserved_filters: JsonObject;
}

export interface StartWatchRequest {
  watch_id: string;
  label?: string;
  league?: string;
  payload: JsonObject;
  hide_above_cap?: boolean;
}

export type WatchStatus =
  | 'Stopped'
  | 'NoSess'
  | 'Connecting'
  | 'Authenticating'
  | 'Live'
  | 'Http401'
  | 'Http403'
  | { Error: string };

export interface LiveWatchState {
  watch_id: string;
  league: string;
  query_id: string;
  live_url: string;
  payload: JsonObject | null;
  label: string;
  listings: TradeListing[];
  listing_ids: string[];
  sold_ids: string[];
  unread_ids: string[];
  unread_count: number;
  min_exalted: number;
  cap_exalted: number;
  hide_above_cap: boolean;
  connected: boolean;
  auth_ok: boolean;
  status: WatchStatus;
  ws_ids_received: number;
  fetch_errors: number;
  last_fetch_error: string;
  poll_initialized: boolean;
  poll_baseline_ids: string[];
  poll_total: number | null;
  poll_error: string;
  poll_in_flight: boolean;
}

export interface LiveHitRecord {
  watch_id: string;
  query_id: string;
  source: string;
  listing: TradeListing;
  alert_tier: number | null;
  received_at: number;
}

// ---------------------------------------------------------------------------
// App / Config / Win32 / Changelog / Updater (src-tauri/src/{commands,state}.rs)
// ---------------------------------------------------------------------------

export interface ChangelogEntry {
  version: string;
  date: string;
  title: Record<string, string>;
  features: Record<string, string[]>;
  fixes: Record<string, string[]>;
  security: Record<string, string[]>;
}

export interface AppInfo {
  name: string;
  version: string;
  platform: string;
  is_windows: boolean;
  updated_from: string | null;
  language: string;
  window_labels: string[];
}

export interface SavedWindowGeometry {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ForegroundWindowInfo {
  hwnd: number;
  title: string;
  class_name: string;
  exe_name: string;
  pid: number;
  is_poe2: boolean;
  is_elevated: boolean;
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Public config projection — NEVER includes raw `poesessid`. */
export interface ConfigResponse {
  league: string;
  language: string;
  hotkey_price_check: string;
  hotkey_open_trade: string;
  hotkey_quick_search: string;
  hotkey_toggle_dashboard: string;
  hotkey_hideout: string;
  hideout_f5_open_world_map: boolean;
  overlay_opacity: number;
  dashboard_overlay_mode: boolean;
  dashboard_opacity: number;
  show_ingame_dock: boolean;
  instant_buyout_only: boolean;
  min_roll_ratio: number;
  poesessid_set: boolean;
  account_name: string;
  character_level: number;
  upgrade_budget: number;
  upgrade_budget_currency: string;
  show_dashboard_on_start: boolean;
  auto_check_updates: boolean;
  show_whats_new: boolean;
  last_seen_version: string;
  skipped_version: string;
  stash_highlight_enabled: boolean;
  stash_highlight_grid: number;
  stash_highlight_rect: number[] | null;
  stash_heatmap_enabled: boolean;
  alerts_enabled: boolean;
  alerts_mid_exalted: number;
  alerts_high_divines: number;
  chat_macros_enabled: boolean;
  client_log_path: string;
  active_build_preset: string;
  shop_max_sold_history: number;
  session_hud_enabled: boolean;
  hud_show_chaos: boolean;
  hud_show_zone: boolean;
  hud_show_deaths: boolean;
  hud_show_build: boolean;
  watcher_enabled: boolean;
  watcher_interval_s: number;
  quick_replies: string[];
  history: Array<Record<string, JsonValue>>;
  ui_layout: Record<string, JsonValue>;
  extra: Record<string, JsonValue>;
}

/** Partial patch sent to `save_config`. */
export interface SaveConfigPatch {
  league?: string;
  language?: string;
  hotkey_price_check?: string;
  hotkey_open_trade?: string;
  hotkey_quick_search?: string;
  hotkey_toggle_dashboard?: string;
  hotkey_hideout?: string;
  hideout_f5_open_world_map?: boolean;
  overlay_opacity?: number;
  dashboard_overlay_mode?: boolean;
  dashboard_opacity?: number;
  show_ingame_dock?: boolean;
  instant_buyout_only?: boolean;
  min_roll_ratio?: number;
  poesessid?: string;
  clear_poesessid?: boolean;
  account_name?: string;
  character_level?: number;
  upgrade_budget?: number;
  upgrade_budget_currency?: string;
  show_dashboard_on_start?: boolean;
  auto_check_updates?: boolean;
  show_whats_new?: boolean;
  last_seen_version?: string;
  skipped_version?: string;
  stash_highlight_enabled?: boolean;
  stash_highlight_grid?: number;
  stash_highlight_rect?: number[] | null;
  stash_heatmap_enabled?: boolean;
  alerts_enabled?: boolean;
  alerts_mid_exalted?: number;
  alerts_high_divines?: number;
  chat_macros_enabled?: boolean;
  client_log_path?: string;
  active_build_preset?: string;
  shop_max_sold_history?: number;
  session_hud_enabled?: boolean;
  hud_show_chaos?: boolean;
  hud_show_zone?: boolean;
  hud_show_deaths?: boolean;
  hud_show_build?: boolean;
  watcher_enabled?: boolean;
  watcher_interval_s?: number;
  quick_replies?: string[];
  ui_layout?: Record<string, JsonValue>;
}

export interface PriceCheckResponse {
  context: PriceCheckContext;
  icon_url: string;
  trade_result: TradeSearchResult | null;
  grade: ItemGradeResult | null;
  equipped_slot: string;
}

export interface HotDataFileEntry {
  sha256: string;
  size: number;
}

export interface DataUpdateInfo {
  data_version: string;
  bundle_url: string;
  bundle_size: number;
  bundle_sha256: string;
  manifest_url: string;
  file_count: number;
  release_tag: string;
  min_app_version: string;
  files: Record<string, HotDataFileEntry>;
}

export type HotDataStatus =
  | { state: 'up_to_date'; local_version: string }
  | { state: 'update_available'; local_version: string; info: DataUpdateInfo }
  | { state: 'no_bundle_found' }
  | {
      state: 'incompatible_app_version';
      current_app_version: string;
      min_app_version: string;
      data_version: string;
    };

export type InstallMode = 'installed' | 'portable';
export type AssetKind = 'setup' | 'portable_zip' | 'legacy_exe' | 'none';
export type CheckStatus = 'up_to_date' | 'update_available' | 'skipped' | 'error';

export interface UpdateInfo {
  current_version: string;
  latest_version: string;
  tag_name: string;
  title: string;
  release_notes: string;
  published_at: string;
  release_url: string;
  asset_name: string;
  download_url: string;
  asset_size: number;
  asset_kind: AssetKind;
  sha256: string;
  is_update_available: boolean;
  install_mode: InstallMode;
}

export interface UpdateCheckResult {
  info: UpdateInfo | null;
  status: CheckStatus;
  error: string;
}

export interface PortableSwapResponse {
  exe_path: string;
  backup_path: string;
  updated_from: string;
}

export interface UpdateInstallResponse {
  mode: 'installed' | 'portable' | string;
  launched: boolean;
  installer_path: string;
  backup_path: string;
  updated_from: string;
}

export interface UpdateProgressEvent {
  stage: 'downloading' | 'verifying' | 'launching' | 'cancelled' | 'error' | string;
  downloaded: number;
  total: number;
  pct: number | null;
  message: string;
}

// ---------------------------------------------------------------------------
// Events (18 Tauri & browser CustomEvent channels)
// ---------------------------------------------------------------------------

export interface LiveStatusEvent {
  watch_id: string;
  status: 'connected' | 'auth' | 'disconnected' | 'gone' | 'baseline' | 'fetch_error' | 'error';
  ok?: boolean;
  gone_ids?: string[];
  baseline_count?: number;
  total?: number;
  query_id?: string;
  error?: string;
  message?: string;
  http_status?: number | null;
}

export interface ShopUpdateEvent {
  hits: WatchHit[];
}

export interface LanguageChangedEvent {
  language: LanguageCode | string;
}

export interface MarketRefreshedEvent {
  league: string;
  quote_count: number;
  exalted_per_divine: number;
  exalted_per_chaos: number;
  fetched_at: number;
}

export interface HotkeyTriggeredEvent {
  hotkey: 'price_check' | 'open_trade' | 'quick_search' | 'toggle_dashboard' | 'hideout' | string;
}

export interface NavigateTabEvent {
  tab?: number | string;
  index?: number;
}

export interface OpenModalEvent {
  modal: Exclude<AppModalKind, null> | null;
}

export interface OpenTradeUrlEvent {
  url: string;
}

export interface ItemPreviewUpdateEvent {
  item: ParsedItem | null;
  listing?: TradeListing | null;
  anchor_x?: number;
  anchor_y?: number;
  anchor_width?: number;
  anchor_height?: number;
  equipped_slot?: string;
  visible?: boolean;
}

export interface PendingUiActions {
  tab: number | null;
  modal: string | null;
}

export interface StashOverlayCellHighlight {
  col: number;
  row: number;
  tier?: TriageTier | 'match';
  label?: string;
  color?: string;
  rect?: Rect;
}

export interface StashOverlayUpdateEvent {
  visible: boolean;
  grid_size: 12 | 24 | number;
  cells: StashOverlayCellHighlight[];
  tab_name?: string;
  heatmap?: boolean;
  mode?: 'single' | 'heatmap' | 'triage' | 'calibration';
}

export const APP_EVENTS = [
  'price-check-result',
  'live-hit',
  'live-status',
  'session-tick',
  'shop-update',
  'config-updated',
  'language-changed',
  'market-refreshed',
  'update-available',
  'update-status',
  'update-progress',
  'update-ready-relaunch',
  'hotkey-triggered',
  'navigate-tab',
  'open-modal',
  'open-trade-url',
  'item-preview-update',
  'stash-overlay-update',
] as const;

export type EventName = (typeof APP_EVENTS)[number];

export interface EventPayloadMap {
  'price-check-result': PriceCheckResponse;
  'live-hit': LiveHitRecord[];
  'live-status': LiveStatusEvent;
  'session-tick': SessionSnapshot;
  'shop-update': ShopUpdateEvent;
  'config-updated': ConfigResponse;
  'language-changed': LanguageChangedEvent;
  'market-refreshed': MarketRefreshedEvent;
  'update-available': UpdateInfo;
  'update-status': UpdateCheckResult;
  'update-progress': UpdateProgressEvent;
  'update-ready-relaunch': PortableSwapResponse;
  'hotkey-triggered': HotkeyTriggeredEvent;
  'navigate-tab': NavigateTabEvent;
  'open-modal': OpenModalEvent;
  'open-trade-url': OpenTradeUrlEvent;
  'item-preview-update': ItemPreviewUpdateEvent;
  'stash-overlay-update': StashOverlayUpdateEvent;
}
