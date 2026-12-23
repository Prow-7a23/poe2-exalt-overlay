import { invoke } from '@tauri-apps/api/core';
import { handleMockCommand } from './mocks';
import type {
  AppInfo,
  AscendancyMetadata,
  AscendancySearchOptions,
  AscendancySearchResult,
  BuildEvalResult,
  BuildPreset,
  BuildProfile,
  ChangelogEntry,
  ConfigResponse,
  ConversionRoute,
  CraftEVOption,
  CraftItemAnalysis,
  CraftPlanResult,
  CurrencyRates,
  EconomyQuote,
  FilterPatchPreview,
  FlipOpportunity,
  ForegroundWindowInfo,
  HotDataStatus,
  ItemPreviewUpdateEvent,
  JsonObject,
  JsonValue,
  LeagueInfo,
  LiveSearchFilterSpec,
  LiveWatchState,
  ManualFlipResult,
  ParsedItem,
  PendingUiActions,
  PortableSwapResponse,
  PriceCheckContext,
  PriceCheckResponse,
  ProfitLedger,
  Rect,
  RepriceRecommendation,
  SaveConfigPatch,
  SavedWindowGeometry,
  SessionSnapshot,
  ShopScanResult,
  SmartPresetChip,
  SoldShopEvent,
  StashRegexResult,
  StatCatalogEntry,
  TradeActionResult,
  TradeFilterRow,
  TradeListing,
  TradeSearchResult,
  TrialAssessment,
  TriageDumpResponse,
  UniqueStatOption,
  UpdateCheckResult,
  UpdateInstallResponse,
  UpgradeSearchOptions,
  UpgradeSearchResult,
  WatcherStateResponse,
  WatchRule,
  WaystoneBadge,
  WaystoneGradeResult,
  ZoneStatus,
} from './types';

/** Detect whether the frontend is running inside the native Tauri 2 WebView. */
export function isTauriRuntime(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
}

const ICON_SCHEME_PREFIX = 'poe-icon://localhost/';
const ICON_WIN_HTTP_PREFIX = 'http://poe-icon.localhost/';
const ICON_WIN_HTTPS_PREFIX = 'https://poe-icon.localhost/';
const ALLOWED_REMOTE_ICON_HOSTS = new Set([
  'web.poecdn.com',
  'assets.poe.ninja',
  'poe.ninja',
  'cdn.poe2db.tw',
  'poe2db.tw',
]);
const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f]/;
const ALLOWED_ICON_EXT_RE = /\.(png|webp|jpe?g|svg|ico)(\?.*)?$/i;

/** Return the platform-appropriate origin prefix for Tauri custom `poe-icon` requests. */
export function getIconHostPrefix(): string {
  if (
    isTauriRuntime() &&
    typeof navigator !== 'undefined' &&
    /windows/i.test(navigator.userAgent)
  ) {
    return ICON_WIN_HTTP_PREFIX;
  }
  return ICON_SCHEME_PREFIX;
}

function sanitizeRelativeIconPath(raw: string): string {
  const cleaned = raw.trim().replace(/^\/+/, '');
  if (!cleaned || CONTROL_CHAR_RE.test(cleaned) || cleaned.includes('\\') || cleaned.includes(':')) {
    return '';
  }
  const stripped = cleaned
    .replace(/^shared\/data\/icons\//i, '')
    .replace(/^data\/icons\//i, '')
    .replace(/^icons\//i, '');
  let decoded = stripped;
  try {
    decoded = decodeURIComponent(decodeURIComponent(stripped));
  } catch {
    try {
      decoded = decodeURIComponent(stripped);
    } catch {
      return '';
    }
  }
  if (CONTROL_CHAR_RE.test(decoded) || decoded.includes('\\') || decoded.includes(':')) {
    return '';
  }
  const segments = decoded.split('/');
  if (segments.some((seg) => seg === '' || seg === '.' || seg === '..')) {
    return '';
  }
  if (!ALLOWED_ICON_EXT_RE.test(decoded)) {
    return '';
  }
  return `${getIconHostPrefix()}${segments.map((seg) => encodeURIComponent(seg)).join('/')}`;
}

/**
 * Safely resolve local (`poe-icon://localhost/...` / `http://poe-icon.localhost/...` or relative icon paths)
 * and remote PoE/PoE2 CDN (`https://web.poecdn.com/...`, `https://assets.poe.ninja/...`, `https://cdn.poe2db.tw/...`) URLs.
 */
export function resolveIconUrl(iconUrl: string): string {
  const trimmed = String(iconUrl ?? '').trim();
  if (!trimmed || CONTROL_CHAR_RE.test(trimmed)) {
    return '';
  }

  const lower = trimmed.toLowerCase();
  if (lower.startsWith(ICON_SCHEME_PREFIX)) {
    return sanitizeRelativeIconPath(trimmed.slice(ICON_SCHEME_PREFIX.length));
  }
  if (lower.startsWith(ICON_WIN_HTTP_PREFIX)) {
    return sanitizeRelativeIconPath(trimmed.slice(ICON_WIN_HTTP_PREFIX.length));
  }
  if (lower.startsWith(ICON_WIN_HTTPS_PREFIX)) {
    return sanitizeRelativeIconPath(trimmed.slice(ICON_WIN_HTTPS_PREFIX.length));
  }

  // Normalize protocol-relative and well-known root-relative CDN paths before local sanitization.
  if (trimmed.startsWith('//')) {
    return resolveIconUrl(`https:${trimmed}`);
  }
  if (trimmed.startsWith('/poe2/items/')) {
    return `https://assets.poe.ninja${trimmed}`;
  }
  if (trimmed.startsWith('/gen/image/')) {
    return `https://web.poecdn.com${trimmed}`;
  }
  if (trimmed.startsWith('/image/')) {
    return `https://cdn.poe2db.tw${trimmed}`;
  }

  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
        return '';
      }
      if (parsed.protocol === 'http:' && parsed.hostname !== 'localhost' && parsed.hostname !== '127.0.0.1') {
        return '';
      }
      return parsed.toString();
    } catch {
      return '';
    }
  }

  if (trimmed.includes('://') || /^(javascript|data|vbscript|file|blob):/i.test(trimmed)) {
    return '';
  }

  return sanitizeRelativeIconPath(trimmed);
}

/**
 * Build a Rust disk-cached proxy URL for allow-listed HTTPS PoE/PoE2 CDN icons inside Tauri WebView.
 * Returns `''` outside Tauri or for non-allow-listed origins.
 */
export function buildProxyIconUrl(httpsUrl: string): string {
  if (!isTauriRuntime()) return '';
  const trimmed = String(httpsUrl ?? '').trim();
  if (!trimmed) return '';
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'https:' || parsed.port !== '') return '';
    if (!ALLOWED_REMOTE_ICON_HOSTS.has(parsed.hostname.toLowerCase())) return '';
    return `${getIconHostPrefix()}remote?url=${encodeURIComponent(parsed.toString())}`;
  } catch {
    return '';
  }
}

function stripUndefined(args?: Record<string, unknown>): Record<string, unknown> | undefined {
  if (!args) return undefined;
  const cleaned: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(args)) {
    if (value !== undefined) {
      cleaned[key] = value;
    }
  }
  return cleaned;
}

async function callCommand<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  const payload = stripUndefined(args);
  if (!isTauriRuntime()) {
    return (await handleMockCommand(command, payload)) as T;
  }
  return invoke<T>(command, payload);
}

// ---------------------------------------------------------------------------
// App / Config / Windows / i18n / Changelog
// ---------------------------------------------------------------------------

/** Rust: `get_app_info() -> AppInfo` */
export function getAppInfo(): Promise<AppInfo> {
  return callCommand<AppInfo>('get_app_info');
}

/** Rust: `get_config() -> Result<ConfigResponse, String>` */
export function getConfig(): Promise<ConfigResponse> {
  return callCommand<ConfigResponse>('get_config');
}

/** Rust: `save_config(patch: SaveConfigPatch) -> Result<ConfigResponse, String>` */
export function saveConfig(patch: SaveConfigPatch): Promise<ConfigResponse> {
  return callCommand<ConfigResponse>('save_config', { patch });
}

/** Rust: `set_language(lang: String) -> Result<String, String>` */
export function setLanguage(lang: string): Promise<string> {
  return callCommand<string>('set_language', { lang });
}

/** Rust: `get_locale_catalog(lang: String) -> HashMap<String, String>` */
export function getLocaleCatalog(lang: string): Promise<Record<string, string>> {
  return callCommand<Record<string, string>>('get_locale_catalog', { lang });
}

/** Rust: `get_changelog() -> Vec<ChangelogEntry>` */
export function getChangelog(): Promise<ChangelogEntry[]> {
  return callCommand<ChangelogEntry[]>('get_changelog');
}

/** Rust: `get_cheatsheets() -> Value` */
export function getCheatsheets(): Promise<JsonValue> {
  return callCommand<JsonValue>('get_cheatsheets');
}

/** Rust: `open_window(label: String) -> Result<(), String>` */
export function openWindow(label: string): Promise<void> {
  return callCommand<void>('open_window', { label });
}

/** Rust: `open_dashboard_tab(tab_index: usize) -> Result<(), String>` */
export function openDashboardTab(tabIndex: number): Promise<void> {
  return callCommand<void>('open_dashboard_tab', { tabIndex });
}

/** Rust: `consume_pending_ui_actions() -> Result<PendingUiActions, String>` */
export function consumePendingUiActions(): Promise<PendingUiActions> {
  return callCommand<PendingUiActions>('consume_pending_ui_actions');
}

/** Rust: `hide_window(label: String) -> Result<(), String>` */
export function hideWindow(label: string): Promise<void> {
  return callCommand<void>('hide_window', { label });
}

/** Rust: `toggle_window(label: String) -> Result<bool, String>` */
export function toggleWindow(label: string): Promise<boolean> {
  return callCommand<boolean>('toggle_window', { label });
}

/** Rust: `resize_window(label: String, width: f64, height: f64) -> Result<(), String>` */
export function resizeWindow(label: string, width: number, height: number): Promise<void> {
  return callCommand<void>('resize_window', { label, width, height });
}

/** Rust: `begin_window_drag(label: String) -> Result<bool, String>` */
export function beginWindowDrag(label: string): Promise<boolean> {
  return callCommand<boolean>('begin_window_drag', { label });
}

/** Rust: `end_window_drag() -> Result<(), String>` */
export function endWindowDrag(): Promise<void> {
  return callCommand<void>('end_window_drag');
}

/** Rust: `show_item_preview(payload: Value) -> Result<(), String>` */
export function showItemPreview(payload: ItemPreviewUpdateEvent): Promise<void> {
  return callCommand<void>('show_item_preview', { payload });
}

/** Rust: `hide_item_preview() -> Result<(), String>` */
export function hideItemPreview(): Promise<void> {
  return callCommand<void>('hide_item_preview');
}

/** Rust: `get_last_item_preview() -> Result<Option<Value>, String>` */
export function getLastItemPreview(): Promise<ItemPreviewUpdateEvent | null> {
  return callCommand<ItemPreviewUpdateEvent | null>('get_last_item_preview');
}

/** Rust: `get_last_price_check() -> Result<Option<PriceCheckResponse>, String>` */
export function getLastPriceCheck(): Promise<PriceCheckResponse | null> {
  return callCommand<PriceCheckResponse | null>('get_last_price_check');
}

/** Rust: `set_click_through(label: String, enabled: bool) -> Result<(), String>` */
export function setClickThrough(label: string, enabled: boolean): Promise<void> {
  return callCommand<void>('set_click_through', { label, enabled });
}

/** Rust: `set_always_on_top(label: String, enabled: bool) -> Result<(), String>` */
export function setAlwaysOnTop(label: string, enabled: boolean): Promise<void> {
  return callCommand<void>('set_always_on_top', { label, enabled });
}

/** Rust: `persist_window_geometry(label: String) -> Result<Option<SavedWindowGeometry>, String>` */
export function persistWindowGeometry(label: string): Promise<SavedWindowGeometry | null> {
  return callCommand<SavedWindowGeometry | null>('persist_window_geometry', { label });
}

/** Rust: `reset_ui_layout() -> Result<(), String>` */
export function resetUiLayout(): Promise<void> {
  return callCommand<void>('reset_ui_layout');
}

/** Rust: `open_external_url(url: String) -> Result<(), String>` */
export function openExternalUrl(url: string): Promise<void> {
  return callCommand<void>('open_external_url', { url });
}

// ---------------------------------------------------------------------------
// Hotkeys / Win32 / Chat (7 commands)
// ---------------------------------------------------------------------------

/** Rust: `reregister_hotkeys() -> Result<usize, String>` */
export function reregisterHotkeys(): Promise<number> {
  return callCommand<number>('reregister_hotkeys');
}

/** Rust: `get_foreground_info() -> ForegroundWindowInfo` */
export function getForegroundInfo(): Promise<ForegroundWindowInfo> {
  return callCommand<ForegroundWindowInfo>('get_foreground_info');
}

/** Rust: `send_chat_command(command: String) -> Result<(), String>` */
export function sendChatCommand(command: string): Promise<void> {
  return callCommand<void>('send_chat_command', { command });
}

/** Rust: `send_hideout_action(in_hideout: Option<bool>) -> Result<(), String>` */
export function sendHideoutAction(inHideout?: boolean | null): Promise<void> {
  return callCommand<void>('send_hideout_action', { inHideout: inHideout ?? null });
}

/** Rust: `send_quick_reply(text: String) -> Result<(), String>` */
export function sendQuickReply(text: string): Promise<void> {
  return callCommand<void>('send_quick_reply', { text });
}

/** Rust: `copy_text(text: String) -> Result<(), String>` */
export function copyText(text: string): Promise<void> {
  return callCommand<void>('copy_text', { text });
}

/** Rust: `play_alert_chime(wav_path: Option<String>) -> Result<(), String>` */
export function playAlertChime(wavPath?: string | null): Promise<void> {
  return callCommand<void>('play_alert_chime', { wavPath: wavPath ?? null });
}

// ---------------------------------------------------------------------------
// Parse / Price Check / Trade / History (7 commands)
// ---------------------------------------------------------------------------

/** Rust: `parse_item_text(raw_text: String) -> Result<ParsedItem, String>` */
export function parseItemText(rawText: string): Promise<ParsedItem> {
  return callCommand<ParsedItem>('parse_item_text', { rawText });
}

/** Rust: `price_check_text(raw_text: String, run_trade: Option<bool>) -> Result<PriceCheckResponse, String>` */
export function priceCheckText(rawText: string, runTrade?: boolean | null): Promise<PriceCheckResponse> {
  return callCommand<PriceCheckResponse>('price_check_text', { rawText, runTrade: runTrade ?? null });
}

/** Rust: `search_trade_context(context, filter_rows, use_base_type, match_all, instant_only)` */
export function searchTradeContext(
  context: PriceCheckContext,
  filterRows: TradeFilterRow[],
  useBaseType: boolean,
  matchAll: boolean,
  instantOnly: boolean,
): Promise<TradeSearchResult> {
  return callCommand<TradeSearchResult>('search_trade_context', {
    context,
    filterRows,
    useBaseType,
    matchAll,
    instantOnly,
  });
}

/** Rust: `trade_whisper(listing: TradeListing) -> Result<TradeActionResult, String>` */
export function tradeWhisper(listing: TradeListing): Promise<TradeActionResult> {
  return callCommand<TradeActionResult>('trade_whisper', { listing });
}

/** Rust: `trade_travel_hideout(listing: TradeListing) -> Result<TradeActionResult, String>` */
export function tradeTravelHideout(listing: TradeListing): Promise<TradeActionResult> {
  return callCommand<TradeActionResult>('trade_travel_hideout', { listing });
}

/** Rust: `get_history() -> Result<Vec<HashMap<String, Value>>, String>` */
export function getHistory(): Promise<Array<Record<string, JsonValue>>> {
  return callCommand<Array<Record<string, JsonValue>>>('get_history');
}

/** Rust: `clear_history() -> Result<(), String>` */
export function clearHistory(): Promise<void> {
  return callCommand<void>('clear_history');
}

// ---------------------------------------------------------------------------
// Economy / Unique Stats / Exchange / Flip Radar / Stat Catalog (10 commands)
// ---------------------------------------------------------------------------

/** Rust: `fetch_leagues(force_refresh: Option<bool>) -> Result<Vec<LeagueInfo>, String>` */
export function fetchLeagues(forceRefresh?: boolean | null): Promise<LeagueInfo[]> {
  return callCommand<LeagueInfo[]>('fetch_leagues', { forceRefresh: forceRefresh ?? null });
}

/** Rust: `fetch_currency_rates(league: Option<String>, force_refresh: Option<bool>)` */
export function fetchCurrencyRates(
  league?: string | null,
  forceRefresh?: boolean | null,
): Promise<CurrencyRates> {
  return callCommand<CurrencyRates>('fetch_currency_rates', {
    league: league ?? null,
    forceRefresh: forceRefresh ?? null,
  });
}

/** Rust: `fetch_economy_quotes(league: Option<String>, include_all: Option<bool>, force_refresh: Option<bool>)` */
export function fetchEconomyQuotes(
  league?: string | null,
  includeAll?: boolean | null,
  forceRefresh?: boolean | null,
): Promise<EconomyQuote[]> {
  return callCommand<EconomyQuote[]>('fetch_economy_quotes', {
    league: league ?? null,
    includeAll: includeAll ?? null,
    forceRefresh: forceRefresh ?? null,
  });
}

/** Rust: `search_economy_items(query: String, category: Option<String>, league: Option<String>, include_all: Option<bool>)` */
export function searchEconomyItems(
  query: string,
  category?: string | null,
  league?: string | null,
  includeAll?: boolean | null,
): Promise<EconomyQuote[]> {
  return callCommand<EconomyQuote[]>('search_economy_items', {
    query,
    category: category ?? null,
    league: league ?? null,
    includeAll: includeAll ?? null,
  });
}

/** Rust: `get_unique_stat_options(unique_name: String, listings: Option<Vec<TradeListing>>)` */
export function getUniqueStatOptions(
  uniqueName: string,
  listings?: TradeListing[] | null,
): Promise<UniqueStatOption[]> {
  return callCommand<UniqueStatOption[]>('get_unique_stat_options', {
    uniqueName,
    listings: listings ?? null,
  });
}

/** Rust: `compute_exchange_route(amount: f64, from_currency: String, to_currency: String)` */
export function computeExchangeRoute(
  amount: number,
  fromCurrency: string,
  toCurrency: string,
): Promise<ConversionRoute[]> {
  return callCommand<ConversionRoute[]>('compute_exchange_route', {
    amount,
    fromCurrency,
    toCurrency,
  });
}

/** Rust: `get_flip_radar(top_n: Option<usize>) -> Result<Vec<FlipOpportunity>, String>` */
export function getFlipRadar(topN?: number | null): Promise<FlipOpportunity[]> {
  return callCommand<FlipOpportunity[]>('get_flip_radar', { topN: topN ?? null });
}

/** Rust: `compute_manual_flip(buy_price_ex: f64, sell_price_ex: f64, quantity: f64, gold_fee_per_trade: i64)` */
export function computeManualFlip(
  buyPriceEx: number,
  sellPriceEx: number,
  quantity: number,
  goldFeePerTrade: number,
): Promise<ManualFlipResult> {
  return callCommand<ManualFlipResult>('compute_manual_flip', {
    buyPriceEx,
    sellPriceEx,
    quantity,
    goldFeePerTrade,
  });
}

/** Rust: `search_stat_catalog(item_class: String, query: Option<String>, limit: Option<usize>)` */
export function searchStatCatalog(
  itemClass: string,
  query?: string | null,
  limit?: number | null,
): Promise<StatCatalogEntry[]> {
  return callCommand<StatCatalogEntry[]>('search_stat_catalog', {
    itemClass,
    query: query ?? null,
    limit: limit ?? null,
  });
}

/** Rust: `get_search_presets(item_class: String, rarity: String, unique_name: Option<String>)` */
export function getSearchPresets(
  itemClass: string,
  rarity: string,
  uniqueName?: string | null,
): Promise<SmartPresetChip[]> {
  return callCommand<SmartPresetChip[]>('get_search_presets', {
    itemClass,
    rarity,
    uniqueName: uniqueName ?? null,
  });
}

// ---------------------------------------------------------------------------
// Live Search WS & Multi-Watch (6 commands)
// ---------------------------------------------------------------------------

export interface LiveStartWatchRequest {
  watch_id: string;
  label?: string;
  league?: string;
  payload: JsonObject;
  hide_above_cap?: boolean;
}

/** Rust: `live_start_watch(req: StartWatchRequest) -> Result<String, String>` */
export function liveStartWatch(req: LiveStartWatchRequest): Promise<string> {
  return callCommand<string>('live_start_watch', { req });
}

/** Rust: `live_stop_watch(watch_id: String) -> Result<(), String>` */
export function liveStopWatch(watchId: string): Promise<void> {
  return callCommand<void>('live_stop_watch', { watchId });
}

/** Rust: `live_stop_all() -> Result<(), String>` */
export function liveStopAll(): Promise<void> {
  return callCommand<void>('live_stop_all');
}

/** Rust: `live_list_watches() -> Result<Vec<LiveWatchState>, String>` */
export function liveListWatches(): Promise<LiveWatchState[]> {
  return callCommand<LiveWatchState[]>('live_list_watches');
}

/** Rust: `live_build_query(spec: LiveSearchFilterSpec) -> Value` */
export function liveBuildQuery(spec: LiveSearchFilterSpec): Promise<JsonObject> {
  return callCommand<JsonObject>('live_build_query', { spec });
}

/** Rust: `live_clear_hits(scope: Option<String>) -> Result<(), String>` */
export function liveClearHits(scope?: string | null): Promise<void> {
  return callCommand<void>('live_clear_hits', { scope: scope ?? null });
}

// ---------------------------------------------------------------------------
// My Shop / Ledger / Reprice / Watcher / Dump Triage (11 commands)
// ---------------------------------------------------------------------------

/** Rust: `shop_scan(account_name: Option<String>, league: Option<String>, max_items: Option<usize>)` */
export function shopScan(
  accountName?: string | null,
  league?: string | null,
  maxItems?: number | null,
): Promise<ShopScanResult> {
  return callCommand<ShopScanResult>('shop_scan', {
    accountName: accountName ?? null,
    league: league ?? null,
    maxItems: maxItems ?? null,
  });
}

/** Rust: `shop_get_history(account_name: Option<String>, league: Option<String>)` */
export function shopGetHistory(
  accountName?: string | null,
  league?: string | null,
): Promise<SoldShopEvent[]> {
  return callCommand<SoldShopEvent[]>('shop_get_history', {
    accountName: accountName ?? null,
    league: league ?? null,
  });
}

/** Rust: `shop_set_craft_cost(league: Option<String>, account_name: Option<String>, listing_id: String, cost_ex: Option<f64>)` */
export function shopSetCraftCost(
  league: string | null | undefined,
  accountName: string | null | undefined,
  listingId: string,
  costEx?: number | null,
): Promise<boolean> {
  return callCommand<boolean>('shop_set_craft_cost', {
    league: league ?? null,
    accountName: accountName ?? null,
    listingId,
    costEx: costEx ?? null,
  });
}

/** Rust: `shop_get_profit_ledger(account_name: Option<String>, league: Option<String>)` */
export function shopGetProfitLedger(
  accountName?: string | null,
  league?: string | null,
): Promise<ProfitLedger> {
  return callCommand<ProfitLedger>('shop_get_profit_ledger', {
    accountName: accountName ?? null,
    league: league ?? null,
  });
}

/** Rust: `shop_get_reprice_ladder() -> Result<BTreeMap<String, RepriceRecommendation>, String>` */
export function shopGetRepriceLadder(): Promise<Record<string, RepriceRecommendation>> {
  return callCommand<Record<string, RepriceRecommendation>>('shop_get_reprice_ladder');
}

/** Rust: `watcher_list_rules() -> Result<WatcherStateResponse, String>` */
export function watcherListRules(): Promise<WatcherStateResponse> {
  return callCommand<WatcherStateResponse>('watcher_list_rules');
}

/** Rust: `watcher_save_rule(rule: WatchRule) -> Result<WatchRule, String>` */
export function watcherSaveRule(rule: WatchRule): Promise<WatchRule> {
  return callCommand<WatchRule>('watcher_save_rule', { rule });
}

/** Rust: `watcher_delete_rule(rule_id: String) -> Result<bool, String>` */
export function watcherDeleteRule(ruleId: string): Promise<boolean> {
  return callCommand<boolean>('watcher_delete_rule', { ruleId });
}

/** Rust: `watcher_toggle(enabled: bool) -> Result<bool, String>` */
export function watcherToggle(enabled: boolean): Promise<boolean> {
  return callCommand<boolean>('watcher_toggle', { enabled });
}

/** Rust: `watcher_set_interval(interval_s: i32) -> Result<i32, String>` */
export function watcherSetInterval(intervalS: number): Promise<number> {
  return callCommand<number>('watcher_set_interval', { intervalS });
}

/** Rust: `triage_dump(gold_min_ex: Option<f64>, blue_min_ex: Option<f64>)` */
export function triageDump(
  goldMinEx?: number | null,
  blueMinEx?: number | null,
): Promise<TriageDumpResponse> {
  return callCommand<TriageDumpResponse>('triage_dump', {
    goldMinEx: goldMinEx ?? null,
    blueMinEx: blueMinEx ?? null,
  });
}

// ---------------------------------------------------------------------------
// Equipped Gear / Upgrades / Custom Search (5 commands)
// ---------------------------------------------------------------------------

/** Rust: `equipped_list() -> Result<Vec<(String, ParsedItem)>, String>` */
export function equippedList(): Promise<Array<[string, ParsedItem]>> {
  return callCommand<Array<[string, ParsedItem]>>('equipped_list');
}

/** Rust: `equipped_set(raw_text: String, slot: Option<String>, preferred_weapon_set: Option<i32>)` */
export function equippedSet(
  rawText: string,
  slot?: string | null,
  preferredWeaponSet?: number | null,
): Promise<[string, ParsedItem]> {
  return callCommand<[string, ParsedItem]>('equipped_set', {
    rawText,
    slot: slot ?? null,
    preferredWeaponSet: preferredWeaponSet ?? null,
  });
}

/** Rust: `equipped_remove(slot: String) -> Result<(), String>` */
export function equippedRemove(slot: string): Promise<void> {
  return callCommand<void>('equipped_remove', { slot });
}

/** Rust: `upgrade_search(current_item, filter_rows, options, league, keep_caps_and_reqs)` */
export function upgradeSearch(
  currentItem: ParsedItem,
  filterRows: TradeFilterRow[],
  options: UpgradeSearchOptions,
  league?: string | null,
  keepCapsAndReqs?: boolean | null,
): Promise<UpgradeSearchResult> {
  return callCommand<UpgradeSearchResult>('upgrade_search', {
    currentItem,
    filterRows,
    options,
    league: league ?? null,
    keepCapsAndReqs: keepCapsAndReqs ?? null,
  });
}

/** Rust: `custom_gear_search(item_class, filter_rows, options, league)` */
export function customGearSearch(
  itemClass: string,
  filterRows: TradeFilterRow[],
  options: UpgradeSearchOptions,
  league?: string | null,
): Promise<UpgradeSearchResult> {
  return callCommand<UpgradeSearchResult>('custom_gear_search', {
    itemClass,
    filterRows,
    options,
    league: league ?? null,
  });
}

// ---------------------------------------------------------------------------
// Craft Advisor (4 commands)
// ---------------------------------------------------------------------------

/** Rust: `craft_analyze_item(raw_text: String) -> Result<CraftItemAnalysis, String>` */
export function craftAnalyzeItem(rawText: string): Promise<CraftItemAnalysis> {
  return callCommand<CraftItemAnalysis>('craft_analyze_item', { rawText });
}

/** Rust: `craft_build_plan(raw_text, budget_mode, goal, league)` */
export function craftBuildPlan(
  rawText: string,
  budgetMode?: string | null,
  goal?: string | null,
  league?: string | null,
): Promise<CraftPlanResult> {
  return callCommand<CraftPlanResult>('craft_build_plan', {
    rawText,
    budgetMode: budgetMode ?? null,
    goal: goal ?? null,
    league: league ?? null,
  });
}

/** Rust: `craft_compute_ev(raw_text, goal, league)` */
export function craftComputeEv(
  rawText: string,
  goal?: string | null,
  league?: string | null,
): Promise<CraftEVOption[]> {
  return callCommand<CraftEVOption[]>('craft_compute_ev', {
    rawText,
    goal: goal ?? null,
    league: league ?? null,
  });
}

/** Rust: `craft_grade_waystone(raw_text: String) -> Result<Option<WaystoneGradeResult>, String>` */
export function craftGradeWaystone(rawText: string): Promise<WaystoneGradeResult | null> {
  return callCommand<WaystoneGradeResult | null>('craft_grade_waystone', { rawText });
}

// ---------------------------------------------------------------------------
// RegEx / Waystone / Filter Patcher (5 commands)
// ---------------------------------------------------------------------------

/** Rust: `build_regex(selected_keys, lang, custom_terms, limit)` */
export function buildRegex(
  selectedKeys: string[],
  lang?: string | null,
  customTerms?: string[] | null,
  limit?: number | null,
): Promise<StashRegexResult> {
  return callCommand<StashRegexResult>('build_regex', {
    selectedKeys,
    lang: lang ?? null,
    customTerms: customTerms ?? null,
    limit: limit ?? null,
  });
}

/** Rust: `analyze_waystone(raw_text: String) -> Result<Vec<WaystoneBadge>, String>` */
export function analyzeWaystone(rawText: string): Promise<WaystoneBadge[]> {
  return callCommand<WaystoneBadge[]>('analyze_waystone', { rawText });
}

/** Rust: `preview_filter_patch(preset_key, high_div, mid_ex, include_build_bases)` */
export function previewFilterPatch(
  presetKey: string,
  highDiv?: number | null,
  midEx?: number | null,
  includeBuildBases?: boolean | null,
): Promise<FilterPatchPreview> {
  return callCommand<FilterPatchPreview>('preview_filter_patch', {
    presetKey,
    highDiv: highDiv ?? null,
    midEx: midEx ?? null,
    includeBuildBases: includeBuildBases ?? null,
  });
}

/** Rust: `apply_filter_patch(source_path, output_path, preset_key, high_div, mid_ex, include_build_bases, in_place)` */
export function applyFilterPatch(
  sourcePath: string,
  outputPath: string | null | undefined,
  presetKey: string,
  highDiv?: number | null,
  midEx?: number | null,
  includeBuildBases?: boolean | null,
  inPlace?: boolean | null,
): Promise<string> {
  return callCommand<string>('apply_filter_patch', {
    sourcePath,
    outputPath: outputPath ?? null,
    presetKey,
    highDiv: highDiv ?? null,
    midEx: midEx ?? null,
    includeBuildBases: includeBuildBases ?? null,
    inPlace: inPlace ?? null,
  });
}

/** Rust: `strip_filter_patch(target_path: String) -> Result<String, String>` */
export function stripFilterPatch(targetPath: string): Promise<string> {
  return callCommand<string>('strip_filter_patch', { targetPath });
}

// ---------------------------------------------------------------------------
// Session / Client.txt Telemetry (6 commands)
// ---------------------------------------------------------------------------

/** Rust: `session_get_snapshot() -> Result<SessionSnapshot, String>` */
export function sessionGetSnapshot(): Promise<SessionSnapshot> {
  return callCommand<SessionSnapshot>('session_get_snapshot');
}

/** Rust: `session_toggle(running: bool) -> Result<SessionSnapshot, String>` */
export function sessionToggle(running: boolean): Promise<SessionSnapshot> {
  return callCommand<SessionSnapshot>('session_toggle', { running });
}

/** Rust: `session_reset() -> Result<SessionSnapshot, String>` */
export function sessionReset(): Promise<SessionSnapshot> {
  return callCommand<SessionSnapshot>('session_reset');
}

/** Rust: `session_detect_logs() -> Vec<String>` */
export function sessionDetectLogs(): Promise<string[]> {
  return callCommand<string[]>('session_detect_logs');
}

/** Rust: `session_set_log_path(path: String) -> Result<String, String>` */
export function sessionSetLogPath(path: string): Promise<string> {
  return callCommand<string>('session_set_log_path', { path });
}

/** Rust: `session_get_zone_status(custom_path: Option<String>)` */
export function sessionGetZoneStatus(customPath?: string | null): Promise<ZoneStatus> {
  return callCommand<ZoneStatus>('session_get_zone_status', { customPath: customPath ?? null });
}

// ---------------------------------------------------------------------------
// Build Profile & PoB2 (7 commands)
// ---------------------------------------------------------------------------

/** Rust: `build_get_profile() -> Result<BuildProfile, String>` */
export function buildGetProfile(): Promise<BuildProfile> {
  return callCommand<BuildProfile>('build_get_profile');
}

/** Rust: `build_save_profile(profile: BuildProfile) -> Result<BuildProfile, String>` */
export function buildSaveProfile(profile: BuildProfile): Promise<BuildProfile> {
  return callCommand<BuildProfile>('build_save_profile', { profile });
}

/** Rust: `build_list_presets() -> Vec<BuildPreset>` */
export function buildListPresets(): Promise<BuildPreset[]> {
  return callCommand<BuildPreset[]>('build_list_presets');
}

/** Rust: `build_apply_preset(preset_key: String) -> Result<BuildProfile, String>` */
export function buildApplyPreset(presetKey: string): Promise<BuildProfile> {
  return callCommand<BuildProfile>('build_apply_preset', { presetKey });
}

/** Rust: `build_sync_equipped() -> Result<BuildProfile, String>` */
export function buildSyncEquipped(): Promise<BuildProfile> {
  return callCommand<BuildProfile>('build_sync_equipped');
}

/** Rust: `build_evaluate_item(raw_text: String, replaced_raw_text: Option<String>)` */
export function buildEvaluateItem(
  rawText: string,
  replacedRawText?: string | null,
): Promise<BuildEvalResult> {
  return callCommand<BuildEvalResult>('build_evaluate_item', {
    rawText,
    replacedRawText: replacedRawText ?? null,
  });
}

/** Rust: `build_import_pob2(payload: String, save: Option<bool>)` */
export function buildImportPob2(payload: string, save?: boolean | null): Promise<BuildProfile> {
  return callCommand<BuildProfile>('build_import_pob2', { payload, save: save ?? null });
}

// ---------------------------------------------------------------------------
// Ascendancy & Trials (3 commands)
// ---------------------------------------------------------------------------

/** Rust: `ascendancy_get_metadata() -> AscendancyMetadata` */
export function ascendancyGetMetadata(): Promise<AscendancyMetadata> {
  return callCommand<AscendancyMetadata>('ascendancy_get_metadata');
}

/** Rust: `ascendancy_search(options: AscendancySearchOptions, league: Option<String>)` */
export function ascendancySearch(
  options: AscendancySearchOptions,
  league?: string | null,
): Promise<AscendancySearchResult> {
  return callCommand<AscendancySearchResult>('ascendancy_search', {
    options,
    league: league ?? null,
  });
}

/** Rust: `ascendancy_assess_trial(raw_text: String) -> Result<TrialAssessment, String>` */
export function ascendancyAssessTrial(rawText: string): Promise<TrialAssessment> {
  return callCommand<TrialAssessment>('ascendancy_assess_trial', { rawText });
}

// ---------------------------------------------------------------------------
// Stash Highlight / Calibration (3 commands)
// ---------------------------------------------------------------------------

/** Rust: `stash_save_calibration(rect: Vec<i32>, grid_size: i32) -> Result<ConfigResponse, String>` */
export function stashSaveCalibration(rect: number[], gridSize: number): Promise<ConfigResponse> {
  return callCommand<ConfigResponse>('stash_save_calibration', { rect, gridSize });
}

/** Rust: `stash_get_cell_rects(screen_w: u32, screen_h: u32, cells: Vec<(u32, u32)>)` */
export function stashGetCellRects(
  screenW: number,
  screenH: number,
  cells: Array<[number, number]>,
): Promise<Array<Rect | null>> {
  return callCommand<Array<Rect | null>>('stash_get_cell_rects', { screenW, screenH, cells });
}

/** Rust: `stash_toggle_overlay() -> Result<bool, String>` */
export function stashToggleOverlay(): Promise<boolean> {
  return callCommand<boolean>('stash_toggle_overlay');
}

// ---------------------------------------------------------------------------
// Hot Data & App Updater (5 commands)
// ---------------------------------------------------------------------------

/** Rust: `hot_data_check(force: Option<bool>) -> Result<HotDataStatus, String>` */
export function hotDataCheck(force?: boolean | null): Promise<HotDataStatus> {
  return callCommand<HotDataStatus>('hot_data_check', { force: force ?? null });
}

/** Rust: `hot_data_install() -> Result<String, String>` */
export function hotDataInstall(): Promise<string> {
  return callCommand<string>('hot_data_install');
}

/** Rust: `hot_data_rollback() -> Result<(), String>` */
export function hotDataRollback(): Promise<void> {
  return callCommand<void>('hot_data_rollback');
}

/** Rust: `updater_check(manual: Option<bool>) -> Result<UpdateCheckResult, String>` */
export function updaterCheck(manual?: boolean | null): Promise<UpdateCheckResult> {
  return callCommand<UpdateCheckResult>('updater_check', { manual: manual ?? null });
}

/** Rust: `updater_install_update() -> Result<UpdateInstallResponse, String>` */
export function updaterInstallUpdate(): Promise<UpdateInstallResponse> {
  return callCommand<UpdateInstallResponse>('updater_install_update');
}

/** Rust: `updater_cancel_install() -> Result<bool, String>` */
export function updaterCancelInstall(): Promise<boolean> {
  return callCommand<boolean>('updater_cancel_install');
}

/** Rust: `updater_install_portable() -> Result<PortableSwapResponse, String>` */
export function updaterInstallPortable(): Promise<PortableSwapResponse> {
  return callCommand<PortableSwapResponse>('updater_install_portable');
}

/** Convenience namespace grouping all typed IPC commands + runtime helpers. */
export const ipc = {
  isTauriRuntime,
  getIconHostPrefix,
  resolveIconUrl,
  buildProxyIconUrl,
  // App / Config / Windows / i18n / Changelog
  getAppInfo,
  getConfig,
  saveConfig,
  setLanguage,
  getLocaleCatalog,
  getChangelog,
  getCheatsheets,
  openWindow,
  openDashboardTab,
  consumePendingUiActions,
  hideWindow,
  toggleWindow,
  resizeWindow,
  beginWindowDrag,
  endWindowDrag,
  showItemPreview,
  hideItemPreview,
  getLastItemPreview,
  setClickThrough,
  setAlwaysOnTop,
  persistWindowGeometry,
  resetUiLayout,
  openExternalUrl,
  // Hotkeys / Win32 / Chat
  reregisterHotkeys,
  getForegroundInfo,
  sendChatCommand,
  sendHideoutAction,
  sendQuickReply,
  copyText,
  playAlertChime,
  // Parse / Price Check / Trade / History
  parseItemText,
  priceCheckText,
  getLastPriceCheck,
  searchTradeContext,
  tradeWhisper,
  tradeTravelHideout,
  getHistory,
  clearHistory,
  // Economy / Unique Stats / Exchange / Flip Radar / Stat Catalog
  fetchLeagues,
  fetchCurrencyRates,
  fetchEconomyQuotes,
  searchEconomyItems,
  getUniqueStatOptions,
  computeExchangeRoute,
  getFlipRadar,
  computeManualFlip,
  searchStatCatalog,
  getSearchPresets,
  // Live Search WS & Multi-Watch
  liveStartWatch,
  liveStopWatch,
  liveStopAll,
  liveListWatches,
  liveBuildQuery,
  liveClearHits,
  // My Shop / Ledger / Reprice / Watcher / Dump Triage
  shopScan,
  shopGetHistory,
  shopSetCraftCost,
  shopGetProfitLedger,
  shopGetRepriceLadder,
  watcherListRules,
  watcherSaveRule,
  watcherDeleteRule,
  watcherToggle,
  watcherSetInterval,
  triageDump,
  // Equipped Gear / Upgrades / Custom Search
  equippedList,
  equippedSet,
  equippedRemove,
  upgradeSearch,
  customGearSearch,
  // Craft Advisor
  craftAnalyzeItem,
  craftBuildPlan,
  craftComputeEv,
  craftGradeWaystone,
  // RegEx / Waystone / Filter Patcher
  buildRegex,
  analyzeWaystone,
  previewFilterPatch,
  applyFilterPatch,
  stripFilterPatch,
  // Session / Client.txt Telemetry
  sessionGetSnapshot,
  sessionToggle,
  sessionReset,
  sessionDetectLogs,
  sessionSetLogPath,
  sessionGetZoneStatus,
  // Build Profile & PoB2
  buildGetProfile,
  buildSaveProfile,
  buildListPresets,
  buildApplyPreset,
  buildSyncEquipped,
  buildEvaluateItem,
  buildImportPob2,
  // Ascendancy & Trials
  ascendancyGetMetadata,
  ascendancySearch,
  ascendancyAssessTrial,
  // Stash Highlight / Calibration
  stashSaveCalibration,
  stashGetCellRects,
  stashToggleOverlay,
  // Hot Data & App Updater
  hotDataCheck,
  hotDataInstall,
  hotDataRollback,
  updaterCheck,
  updaterInstallUpdate,
  updaterCancelInstall,
  updaterInstallPortable,
} as const;
