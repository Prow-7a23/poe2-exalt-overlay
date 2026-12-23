import { LOCALES, normalizeLanguage } from '@/i18n';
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
  JsonObject,
  LeagueInfo,
  LiveHitRecord,
  LiveSearchFilterSpec,
  LiveWatchState,
  ManualFlipResult,
  ParsedItem,
  PortableSwapResponse,
  PriceCheckContext,
  PriceCheckResponse,
  ProfitLedger,
  Rect,
  RepriceRecommendation,
  SaveConfigPatch,
  SavedWindowGeometry,
  SessionSnapshot,
  ShopItemAudit,
  ShopScanResult,
  SmartPresetChip,
  SoldShopEvent,
  StashRegexResult,
  StatCatalogEntry,
  TradeActionResult,
  TradeListing,
  TradeSearchResult,
  TrialAssessment,
  TriageDumpResponse,
  UniqueStatOption,
  UpdateCheckResult,
  UpgradeCandidate,
  UpgradeSearchOptions,
  UpgradeSearchResult,
  WatcherStateResponse,
  WatchHit,
  WatchRule,
  WaystoneBadge,
  WaystoneGradeResult,
  ZoneStatus,
} from './types';

const NOW_UNIX = () => Date.now() / 1000;

export const MOCK_APP_INFO: AppInfo = {
  name: 'PoE2 Exalt Overlay',
  version: '2.5.0',
  platform: 'linux',
  is_windows: false,
  updated_from: null,
  language: 'tr',
  window_labels: [
    'dashboard',
    'price-overlay',
    'live-search',
    'ingame-dock',
    'item-preview',
    'stash-highlight',
    'cheatsheet',
  ],
};

export const MOCK_LEAGUES: LeagueInfo[] = [
  { id: 'Standard', name: 'Standard' },
  { id: 'Dawn of the Hunt', name: 'Dawn of the Hunt' },
  { id: 'Hardcore Dawn of the Hunt', name: 'Hardcore Dawn of the Hunt' },
  { id: 'SSF Dawn of the Hunt', name: 'SSF Dawn of the Hunt' },
];

export const MOCK_RATES: CurrencyRates = {
  league: 'Dawn of the Hunt',
  exalted_per_divine: 145,
  exalted_per_chaos: 4.2,
  currency_to_exalted: {
    exalted: 1,
    divine: 145,
    chaos: 4.2,
    regal: 0.35,
    alchemy: 0.25,
    vaal: 1.8,
    annulment: 24,
    artificer: 0.6,
    glassblower: 1.4,
    gemcutter: 3.1,
    mirror: 52000,
  },
  fetched_at: NOW_UNIX(),
  source: 'mock',
};

export const MOCK_QUOTES: EconomyQuote[] = [
  {
    name: 'Divine Orb',
    base_type: 'Divine Orb',
    category: 'Currency',
    exalted_value: 145,
    divine_value: 1,
    chaos_value: 34.5,
    change_7d: 18.5,
    sparkline: [0, -6.2, 1.5, 5.8, 12.4, 15.1, 18.5],
    volume_exalted: 142000,
    listing_count: 980,
    corrupted: false,
    icon_url: 'https://web.poecdn.com/gen/image/WzI1LDE0LHsiZiI6IjJESXRlbXMvQ3VycmVuY3kvQ3VycmVuY3lNb2RWYWx1ZXMiLCJzY2FsZSI6MSwicmVhbG0iOiJwb2UyIn1d/2986e220b3/CurrencyModValues.png',
    source: 'mock',
    variant: '',
  },
  {
    name: 'Chaos Orb',
    base_type: 'Chaos Orb',
    category: 'Currency',
    exalted_value: 4.2,
    divine_value: 0.029,
    chaos_value: 1,
    change_7d: -4.8,
    sparkline: [0, 1.2, 0.5, -1.8, -2.9, -4.1, -4.8],
    volume_exalted: 88000,
    listing_count: 1450,
    corrupted: false,
    icon_url: 'https://web.poecdn.com/gen/image/WzI1LDE0LHsiZiI6IjJESXRlbXMvQ3VycmVuY3kvQ3VycmVuY3lSZXJvbGxSYXJlIiwic2NhbGUiOjEsInJlYWxtIjoicG9lMiJ9XQ/c0ca392a78/CurrencyRerollRare.png',
    source: 'mock',
    variant: '',
  },
  {
    name: 'Orb of Annulment',
    base_type: 'Orb of Annulment',
    category: 'Currency',
    exalted_value: 24,
    divine_value: 0.165,
    chaos_value: 5.7,
    change_7d: 6.4,
    sparkline: [0, 0.8, 2.1, 1.6, 3.8, 5.2, 6.4],
    volume_exalted: 31200,
    listing_count: 420,
    corrupted: false,
    icon_url: '',
    source: 'mock',
    variant: '',
  },
  {
    name: "Painter's Servant",
    base_type: 'Torn Gloves',
    category: 'Unique Armour',
    exalted_value: 38,
    divine_value: 0.26,
    chaos_value: 9.0,
    change_7d: 11.2,
    sparkline: [0, 2.4, 4.0, 3.1, 7.6, 9.8, 11.2],
    volume_exalted: 12400,
    listing_count: 164,
    corrupted: false,
    icon_url: '',
    source: 'mock',
    variant: '',
  },
  {
    name: 'Widowhail',
    base_type: 'Crude Bow',
    category: 'Unique Weapon',
    exalted_value: 210,
    divine_value: 1.45,
    chaos_value: 50.0,
    change_7d: -2.4,
    sparkline: [0, 1.8, 0.9, -0.5, -1.2, -1.9, -2.4],
    volume_exalted: 44500,
    listing_count: 230,
    corrupted: false,
    icon_url: '',
    source: 'mock',
    variant: '',
  },
  {
    name: 'Vaal Orb',
    base_type: 'Vaal Orb',
    category: 'Currency',
    exalted_value: 1.8,
    divine_value: 0.012,
    chaos_value: 0.43,
    change_7d: 3.1,
    sparkline: [0, 0.4, 0.9, 1.2, 1.8, 2.6, 3.1],
    volume_exalted: 26700,
    listing_count: 890,
    corrupted: false,
    icon_url: '',
    source: 'mock',
    variant: '',
  },
];

export const MOCK_RARE_BOW: ParsedItem = {
  raw_text: `Item Class: Bows\nRarity: Rare\nGale Song\nDualstring Bow\nQuality: +20% (augmented)\nPhysical Damage: 142-268 (augmented)\nLightning Damage: 18-310 (augmented)\nCritical Hit Chance: 8.50% (augmented)\nAttacks per Second: 1.38 (augmented)\nRequirements:\nLevel: 72\nDex: 179\nSockets: S S\nItem Level: 82\n---\nBow Attacks fire an additional Arrow (implicit)\n---\n14% increased Attack Speed (rune)\n---\n+2 to Level of all Projectile Skills (desecrated)\n---\n124% increased Physical Damage\nAdds 18 to 310 Lightning Damage\n22% increased Attack Speed\n+3.5% to Critical Hit Chance\n+31% to Fire Resistance\n+28% to Cold Resistance`,
  item_class: 'Bows',
  rarity: 'Rare',
  name: 'Gale Song',
  base_type: 'Dualstring Bow',
  item_level: 82,
  quality: 20,
  corrupted: false,
  unidentified: false,
  mirrored: false,
  sanctified: false,
  unrevealed_desecrated: false,
  stack_size: 1,
  max_stack: 1,
  gem_level: null,
  rune_sockets: 2,
  weapon: {
    phys_dps: 282.9,
    ele_dps: 226.3,
    fire_dps: 0,
    cold_dps: 0,
    lightning_dps: 226.3,
    chaos_dps: 0,
    total_dps: 509.2,
    pdps_q20: 282.9,
    total_dps_q20: 509.2,
    aps: 1.38,
    crit_chance: 8.5,
  },
  armour: null,
  mods: [
    {
      raw_text: 'Bow Attacks fire an additional Arrow',
      clean_text: 'Bow Attacks fire an additional Arrow',
      values: [1],
      origin: 'implicit',
      affix_type: null,
      tier: null,
      mod_name: null,
      roll_min: null,
      roll_max: null,
    },
    {
      raw_text: '14% increased Attack Speed',
      clean_text: '#% increased Attack Speed',
      values: [14],
      origin: 'rune',
      affix_type: null,
      tier: null,
      mod_name: 'Soul Core',
      roll_min: null,
      roll_max: null,
    },
    {
      raw_text: '+2 to Level of all Projectile Skills',
      clean_text: '+# to Level of all Projectile Skills',
      values: [2],
      origin: 'desecrated',
      affix_type: 'suffix',
      tier: 1,
      mod_name: 'Desecrated',
      roll_min: 1,
      roll_max: 2,
    },
    {
      raw_text: '124% increased Physical Damage',
      clean_text: '#% increased Physical Damage',
      values: [124],
      origin: 'explicit',
      affix_type: 'prefix',
      tier: 2,
      mod_name: 'Cruel',
      roll_min: 110,
      roll_max: 134,
    },
    {
      raw_text: 'Adds 18 to 310 Lightning Damage',
      clean_text: 'Adds # to # Lightning Damage',
      values: [18, 310],
      origin: 'explicit',
      affix_type: 'prefix',
      tier: 1,
      mod_name: 'Storming',
      roll_min: 15,
      roll_max: 325,
    },
    {
      raw_text: '22% increased Attack Speed',
      clean_text: '#% increased Attack Speed',
      values: [22],
      origin: 'explicit',
      affix_type: 'suffix',
      tier: 1,
      mod_name: 'of Celebration',
      roll_min: 19,
      roll_max: 24,
    },
    {
      raw_text: '+31% to Fire Resistance',
      clean_text: '+#% to Fire Resistance',
      values: [31],
      origin: 'explicit',
      affix_type: 'suffix',
      tier: 3,
      mod_name: 'of the Magma',
      roll_min: 28,
      roll_max: 35,
    },
  ],
  pseudo_totals: {
    ele_res: 59,
    total_res: 59,
    total_dps: 509.2,
  },
  listed_price: 290,
  listed_currency: 'exalted',
  listed_note_type: '~b/o',
  req_level: 72,
  req_str: null,
  req_dex: 179,
  req_int: null,
  waystone_tier: null,
  monster_level: null,
  waystone_revives: null,
  waystone_pack_size: null,
  waystone_drop_chance: null,
  waystone_magic_monsters: null,
  waystone_rare_monsters: null,
  waystone_rarity: null,
  area_level: null,
  num_trials: null,
  ultimatum_reward: '',
  ultimatum_sacrifice: '',
  icon_url: '',
  socket_icons: ['', ''],
  display_properties: [
    ['Quality', [['+20%', 1]]],
    ['Physical Damage', [['142-268', 1]]],
    ['Lightning Damage', [['18-310', 6]]],
    ['Critical Hit Chance', [['8.50%', 1]]],
    ['Attacks per Second', [['1.38', 1]]],
  ],
  note: '~b/o 2 divine',
  grid_w: 2,
  grid_h: 4,
};

export const MOCK_UNIQUE_GLOVES: ParsedItem = {
  ...MOCK_RARE_BOW,
  raw_text: "Item Class: Gloves\nRarity: Unique\nPainter's Servant\nTorn Gloves\nCorrupted",
  item_class: 'Gloves',
  rarity: 'Unique',
  name: "Painter's Servant",
  base_type: 'Torn Gloves',
  item_level: 75,
  quality: 20,
  corrupted: true,
  weapon: null,
  armour: {
    armour: 42,
    evasion: 88,
    energy_shield: 36,
    block_chance: 0,
    spirit: 0,
  },
  rune_sockets: 1,
  socket_icons: [''],
  req_level: 52,
  req_str: 24,
  req_dex: 24,
  req_int: 24,
  listed_price: 45,
  listed_currency: 'exalted',
  mods: [
    {
      raw_text: '33% of Elemental Damage Converted to Fire Damage',
      clean_text: '#% of Elemental Damage Converted to Fire Damage',
      values: [33],
      origin: 'explicit',
      affix_type: null,
      tier: null,
      mod_name: null,
      roll_min: 30,
      roll_max: 35,
    },
    {
      raw_text: 'Gain 10% of Damage as Extra Cold Damage',
      clean_text: 'Gain #% of Damage as Extra Cold Damage',
      values: [10],
      origin: 'explicit',
      affix_type: null,
      tier: null,
      mod_name: null,
      roll_min: 5,
      roll_max: 12,
    },
    {
      raw_text: '+12% to Fire Resistance',
      clean_text: '+#% to Fire Resistance',
      values: [12],
      origin: 'enchant',
      affix_type: null,
      tier: null,
      mod_name: 'Vaal',
      roll_min: null,
      roll_max: null,
    },
  ],
  display_properties: [
    ['Quality', [['+20%', 1]]],
    ['Armour', [['42', 1]]],
    ['Evasion Rating', [['88', 1]]],
    ['Energy Shield', [['36', 1]]],
  ],
  grid_w: 2,
  grid_h: 2,
};

export const MOCK_RARE_HELM: ParsedItem = {
  ...MOCK_RARE_BOW,
  raw_text: 'Item Class: Helmets\nRarity: Rare\nSol Crown\nViper Cap',
  item_class: 'Helmets',
  rarity: 'Rare',
  name: 'Sol Crown',
  base_type: 'Viper Cap',
  item_level: 80,
  weapon: null,
  armour: {
    armour: 0,
    evasion: 312,
    energy_shield: 118,
    block_chance: 0,
    spirit: 0,
  },
  rune_sockets: 1,
  socket_icons: [''],
  req_level: 68,
  req_str: null,
  req_dex: 88,
  req_int: 64,
  listed_price: 60,
  listed_currency: 'exalted',
  mods: [
    {
      raw_text: '+84 to maximum Life',
      clean_text: '+# to maximum Life',
      values: [84],
      origin: 'explicit',
      affix_type: 'prefix',
      tier: 2,
      mod_name: 'Vigorous',
      roll_min: 75,
      roll_max: 94,
    },
    {
      raw_text: '+38% to Cold Resistance',
      clean_text: '+#% to Cold Resistance',
      values: [38],
      origin: 'explicit',
      affix_type: 'suffix',
      tier: 2,
      mod_name: 'of the Polar',
      roll_min: 36,
      roll_max: 40,
    },
    {
      raw_text: '+35% to Lightning Resistance',
      clean_text: '+#% to Lightning Resistance',
      values: [35],
      origin: 'explicit',
      affix_type: 'suffix',
      tier: 2,
      mod_name: 'of the Tempest',
      roll_min: 32,
      roll_max: 39,
    },
  ],
  display_properties: [
    ['Quality', [['+20%', 1]]],
    ['Evasion Rating', [['312', 1]]],
    ['Energy Shield', [['118', 1]]],
  ],
  grid_w: 2,
  grid_h: 2,
};

export const MOCK_RARE_WAND: ParsedItem = {
  ...MOCK_RARE_BOW,
  raw_text: 'Item Class: Wands\nRarity: Rare\nStorm Spire\nSiphoning Wand',
  item_class: 'Wands',
  rarity: 'Rare',
  name: 'Storm Spire',
  base_type: 'Siphoning Wand',
  weapon: null,
  armour: null,
  rune_sockets: 1,
  socket_icons: [''],
  req_level: 70,
  req_str: null,
  req_dex: null,
  req_int: 162,
  mods: [
    {
      raw_text: '+4 to Level of all Lightning Spell Skills',
      clean_text: '+# to Level of all Lightning Spell Skills',
      values: [4],
      origin: 'explicit',
      affix_type: 'prefix',
      tier: 1,
      mod_name: 'Thunder',
      roll_min: 4,
      roll_max: 4,
    },
    {
      raw_text: '86% increased Spell Damage',
      clean_text: '#% increased Spell Damage',
      values: [86],
      origin: 'explicit',
      affix_type: 'prefix',
      tier: 2,
      mod_name: 'Runic',
      roll_min: 75,
      roll_max: 92,
    },
  ],
  display_properties: [['Quality', [['+20%', 1]]]],
  grid_w: 1,
  grid_h: 3,
};

export const MOCK_EQUIPPED_GEAR: Array<[string, ParsedItem]> = [
  ['Silah (Ana El)', MOCK_RARE_BOW],
  ['Kask', MOCK_RARE_HELM],
  ['Eldiven', MOCK_UNIQUE_GLOVES],
  ['Silah II (Ana El)', MOCK_RARE_WAND],
];

export const MOCK_TRADE_LISTINGS: TradeListing[] = [
  {
    listing_id: 'mock-lst-1',
    seller: 'ExileTraderTR',
    indexed: new Date(Date.now() - 8 * 60_000).toISOString(),
    age_text: '8dk',
    original_amount: 1.8,
    original_currency: 'divine',
    exalted_value: 261,
    divine_value: 1.8,
    sale_type: 'securable',
    gold_fee: 4200,
    item_name: 'Gale Song Dualstring Bow',
    item_level: 82,
    corrupted: false,
    seller_url: 'https://www.pathofexile.com/trade2/search/poe2/Dawn%20of%20the%20Hunt/mock1',
    parsed_item: MOCK_RARE_BOW,
    hideout_token: '',
    whisper_token: '',
    whisper_text: '@ExileTraderTR Hi, I would like to buy your Gale Song listed for 1.8 divine.',
    continue_token: '',
    note: '~b/o 1.8 divine',
    icon_url: '',
  },
  {
    listing_id: 'mock-lst-2',
    seller: 'KalandraBroker',
    indexed: new Date(Date.now() - 3 * 60_000).toISOString(),
    age_text: '3dk',
    original_amount: 42,
    original_currency: 'exalted',
    exalted_value: 42,
    divine_value: 0.29,
    sale_type: 'securable',
    gold_fee: 1850,
    item_name: "Painter's Servant Torn Gloves",
    item_level: 75,
    corrupted: true,
    seller_url: 'https://www.pathofexile.com/trade2/search/poe2/Dawn%20of%20the%20Hunt/mock2',
    parsed_item: MOCK_UNIQUE_GLOVES,
    hideout_token: '',
    whisper_token: '',
    whisper_text: "@KalandraBroker Hi, I would like to buy your Painter's Servant listed for 42 exalted.",
    continue_token: '',
    note: '~b/o 42 exalted',
    icon_url: '',
  },
];

export const MOCK_CONFIG: ConfigResponse = {
  league: 'Dawn of the Hunt',
  language: 'tr',
  hotkey_price_check: 'Ctrl+D',
  hotkey_open_trade: 'Ctrl+Alt+D',
  hotkey_quick_search: 'Ctrl+Shift+F',
  hotkey_toggle_dashboard: 'F9',
  hotkey_hideout: 'F5',
  hideout_f5_open_world_map: false,
  overlay_opacity: 0.94,
  dashboard_overlay_mode: false,
  dashboard_opacity: 0.98,
  show_ingame_dock: true,
  instant_buyout_only: true,
  min_roll_ratio: 0.75,
  poesessid_set: false,
  account_name: 'MockExile',
  character_level: 88,
  upgrade_budget: 2,
  upgrade_budget_currency: 'divine',
  show_dashboard_on_start: true,
  auto_check_updates: true,
  show_whats_new: false,
  last_seen_version: '2.5.0',
  skipped_version: '',
  stash_highlight_enabled: true,
  stash_highlight_grid: 12,
  stash_highlight_rect: null,
  stash_heatmap_enabled: false,
  alerts_enabled: true,
  alerts_mid_exalted: 50,
  alerts_high_divines: 1,
  chat_macros_enabled: true,
  client_log_path: '',
  active_build_preset: 'deadeye_lightning',
  shop_max_sold_history: 200,
  session_hud_enabled: true,
  hud_show_chaos: true,
  hud_show_zone: true,
  hud_show_deaths: true,
  hud_show_build: true,
  watcher_enabled: false,
  watcher_interval_s: 60,
  quick_replies: ['1 sec, in map', 'ty gl!', 'sold sorry'],
  history: [],
  ui_layout: {},
  extra: {},
};

export const MOCK_BUILD_PROFILE: BuildProfile = {
  name: 'Deadeye Lightning',
  preset_key: 'deadeye_lightning',
  char_class: 'Deadeye',
  level: 88,
  weapon_set: 1,
  map_ele_penalty: -60,
  target_fire_res: 75,
  target_cold_res: 75,
  target_lightning_res: 75,
  target_chaos_res: 0,
  fire_res: 78,
  cold_res: 75,
  lightning_res: 82,
  chaos_res: 24,
  req_str: 88,
  req_dex: 214,
  req_int: 92,
  spirit_total: 160,
  spirit_reserved: 150,
  source: 'mock',
};

export const MOCK_BUILD_PRESETS: BuildPreset[] = [
  {
    key: 'deadeye_lightning',
    danger_chips: ['no_ele_pen', 'no_max_res', 'no_crit'],
    regex_chips: ['no_ele_pen', 'no_max_res', 'ms_25', 'dual_res', 'breach', 't15_16'],
    stat_weights: { dps: 1.0, edps: 1.1, life: 0.7, res: 0.8 },
    hero_hints: ['Projectile Skills', 'Attack Speed', 'Lightning Damage'],
  },
  {
    key: 'stormweaver_es',
    danger_chips: ['no_regen', 'less_recovery', 'no_max_res'],
    regex_chips: ['no_regen', 'dual_res', 't15_16'],
    stat_weights: { es: 1.2, spell: 1.1, cast: 0.9, spirit: 0.8 },
    hero_hints: ['Spell Skills', 'Energy Shield', 'Cast Speed'],
  },
  {
    key: 'invoker_crit',
    danger_chips: ['no_crit', 'no_ele_pen'],
    regex_chips: ['no_crit', 'ms_25', 't15_16'],
    stat_weights: { dps: 1.0, crit: 1.2, ev: 0.8, es: 0.8 },
    hero_hints: ['Critical Hit Chance', 'Attack Speed', 'Spirit'],
  },
];

export const MOCK_SESSION_SNAPSHOT: SessionSnapshot = {
  is_running: true,
  elapsed_s: 4320,
  active_map_name: 'Willow',
  active_map_area_id: 'MapWillow',
  active_map_level: 79,
  active_map_elapsed_s: 142,
  current_zone_name: 'Willow',
  current_in_hideout: false,
  current_in_town: false,
  last_town: 'The Ziggurat Refuge',
  maps_completed: 14,
  maps_per_hour: 11.7,
  hideout_pct: 14.5,
  hideout_s: 626,
  deaths: 1,
  levels_gained: 1,
  exalted_earned: 435,
  divine_rate: 145,
  div_per_hour: 2.5,
  recent_zones: [
    {
      zone_name: 'Savannah',
      area_id: 'MapSavannah',
      area_level: 79,
      instance_key: 'inst-1',
      entered_at: NOW_UNIX() - 420,
      left_at: NOW_UNIX() - 160,
      duration_s: 260,
      deaths: 0,
      is_hideout: false,
      is_town: false,
      is_map: true,
      completed: true,
    },
    {
      zone_name: 'Hideout',
      area_id: 'Hideout',
      area_level: null,
      instance_key: 'inst-2',
      entered_at: NOW_UNIX() - 160,
      left_at: NOW_UNIX() - 142,
      duration_s: 18,
      deaths: 0,
      is_hideout: true,
      is_town: false,
      is_map: false,
      completed: false,
    },
  ],
};

export const MOCK_STAT_CATALOG: StatCatalogEntry[] = [
  {
    ref: '+# to maximum Life',
    stat_id: 'explicit.stat_3299347043',
    tag: 'explicit',
    scope: 'all',
    display: '+# Maks. Can (+# to maximum Life)',
    search_text: 'maximum life can hp',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '+#% to Fire Resistance',
    stat_id: 'explicit.stat_3372524247',
    tag: 'explicit',
    scope: 'all',
    display: '+#% Ateş Direnci (+#% to Fire Resistance)',
    search_text: 'fire resistance ates direnc',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '+#% to Cold Resistance',
    stat_id: 'explicit.stat_4220027924',
    tag: 'explicit',
    scope: 'all',
    display: '+#% Soğuk Direnci (+#% to Cold Resistance)',
    search_text: 'cold resistance soguk direnc',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '+#% to Lightning Resistance',
    stat_id: 'explicit.stat_1671376347',
    tag: 'explicit',
    scope: 'all',
    display: '+#% Yıldırım Direnci (+#% to Lightning Resistance)',
    search_text: 'lightning resistance yildirim direnc',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '#% increased Attack Speed',
    stat_id: 'explicit.stat_681332047',
    tag: 'explicit',
    scope: 'weapon',
    display: '#% Saldırı Hızı (#% increased Attack Speed)',
    search_text: 'attack speed saldiri hizi aps',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '#% increased Movement Speed',
    stat_id: 'explicit.stat_2250533757',
    tag: 'explicit',
    scope: 'boots',
    display: '#% Hareket Hızı (#% increased Movement Speed)',
    search_text: 'movement speed hareket hizi ms',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '+# to Level of all Projectile Skills',
    stat_id: 'explicit.stat_3408502135',
    tag: 'explicit',
    scope: 'weapon',
    display: '+# Projectile Skill Lv (+# to Level of all Projectile Skills)',
    search_text: 'projectile skills mermi seviye',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '#% increased Physical Damage',
    stat_id: 'explicit.stat_1509134228',
    tag: 'explicit',
    scope: 'weapon',
    display: '#% Fiziksel Hasar (#% increased Physical Damage)',
    search_text: 'physical damage fiziksel hasar pdps',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
  {
    ref: '+# to Spirit',
    stat_id: 'explicit.stat_3981240776',
    tag: 'explicit',
    scope: 'all',
    display: '+# Spirit (+# to Spirit)',
    search_text: 'spirit ruh',
    invert: false,
    fixed_value: null,
    has_value: true,
  },
];

export const MOCK_PRESET_CHIPS: SmartPresetChip[] = [
  {
    key: 'corrupt_yes',
    label_key: 'studio.chip.corrupt_yes',
    fallback_label: 'Vaal / Corrupted',
    tip_key: 'studio.chip.corrupt_yes_tip',
    fallback_tip: 'Filter corrupted items',
    group_tag: 'VAAL',
    kind: 'corrupt',
    stat_id: '',
    filter_kind: 'corrupt',
    min_val: null,
    max_val: null,
    corrupt_opt: 'true',
  },
  {
    key: 'corrupt_no',
    label_key: 'studio.chip.corrupt_no',
    fallback_label: 'Clean (Vaal Target)',
    tip_key: 'studio.chip.corrupt_no_tip',
    fallback_tip: 'Filter uncorrupted items',
    group_tag: 'VAAL',
    kind: 'corrupt',
    stat_id: '',
    filter_kind: 'corrupt',
    min_val: null,
    max_val: null,
    corrupt_opt: 'false',
  },
  {
    key: 'quality_20',
    label_key: 'studio.chip.quality_20',
    fallback_label: 'Quality ≥20%',
    tip_key: 'studio.chip.quality_20_tip',
    fallback_tip: 'Minimum 20% quality',
    group_tag: 'META',
    kind: 'quality',
    stat_id: '',
    filter_kind: 'quality',
    min_val: 20,
    max_val: null,
    corrupt_opt: '',
  },
  {
    key: 'ilvl_81',
    label_key: 'studio.chip.ilvl_81',
    fallback_label: 'iLvl ≥81',
    tip_key: 'studio.chip.ilvl_81_tip',
    fallback_tip: 'High item level craft base',
    group_tag: 'RARE',
    kind: 'ilvl',
    stat_id: '',
    filter_kind: 'ilvl',
    min_val: 81,
    max_val: null,
    corrupt_opt: '',
  },
  {
    key: 'sockets_2',
    label_key: 'studio.chip.sockets_2',
    fallback_label: '2+ Sockets',
    tip_key: 'studio.chip.sockets_2_tip',
    fallback_tip: 'Items with 2 or more rune sockets',
    group_tag: 'VAAL',
    kind: 'sockets',
    stat_id: '',
    filter_kind: 'sockets',
    min_val: 2,
    max_val: null,
    corrupt_opt: '',
  },
];

export const MOCK_UNIQUE_STAT_OPTIONS: UniqueStatOption[] = [
  {
    stat_id: 'explicit.stat_conv_fire',
    label: '#% of Elemental Damage Converted to Fire Damage',
    origin: 'explicit',
    obs_min: 30,
    obs_max: 35,
    variable: true,
  },
  {
    stat_id: 'explicit.stat_extra_cold',
    label: 'Gain #% of Damage as Extra Cold Damage',
    origin: 'explicit',
    obs_min: 5,
    obs_max: 12,
    variable: true,
  },
  {
    stat_id: 'enchant.stat_fire_res',
    label: '+#% to Fire Resistance',
    origin: 'enchant',
    obs_min: 10,
    obs_max: 15,
    variable: true,
  },
];

export const MOCK_LIVE_WATCHES: LiveWatchState[] = [
  {
    watch_id: 'watch-widowhail',
    league: 'Dawn of the Hunt',
    query_id: 'mockq1',
    live_url: 'https://www.pathofexile.com/trade2/search/poe2/Dawn%20of%20the%20Hunt/mockq1/live',
    payload: {},
    label: 'Widowhail < 2 Div',
    listings: MOCK_TRADE_LISTINGS.slice(0, 1),
    listing_ids: ['mock-lst-1'],
    sold_ids: [],
    unread_ids: ['mock-lst-1'],
    unread_count: 1,
    min_exalted: 0,
    cap_exalted: 290,
    hide_above_cap: true,
    connected: false,
    auth_ok: false,
    status: 'NoSess',
    ws_ids_received: 1,
    fetch_errors: 0,
    last_fetch_error: '',
    poll_initialized: true,
    poll_baseline_ids: ['mock-lst-1'],
    poll_total: 14,
    poll_error: '',
    poll_in_flight: false,
  },
];

export const MOCK_LIVE_HITS: LiveHitRecord[] = [
  {
    watch_id: 'watch-widowhail',
    query_id: 'mockq1',
    source: 'Poll',
    listing: MOCK_TRADE_LISTINGS[0]!,
    alert_tier: 2,
    received_at: NOW_UNIX() - 45,
  },
];

export const MOCK_SHOP_ITEMS: ShopItemAudit[] = [
  {
    listing_id: 'shop-1',
    tab_name: 'Shop 1',
    item: MOCK_RARE_BOW,
    listed_amount: 2,
    listed_currency: 'divine',
    listed_exalted: 290,
    stash_x: 0,
    stash_y: 0,
    indexed: new Date(Date.now() - 12 * 3600_000).toISOString(),
    age_hours: 12,
    age_text: '12sa',
    sale_type: 'securable',
    gold_fee: 4800,
    market_exalted: 255,
    market_source: 'mock',
    market_sample_size: 18,
    diff_pct: 13.7,
    verdict: 'fair',
    verdict_label: 'İdeal',
    suggested_exalted: 260,
    trade_url: 'https://www.pathofexile.com/trade2',
    stale: false,
    note: '~b/o 2 divine',
  },
  {
    listing_id: 'shop-2',
    tab_name: 'Dump',
    item: MOCK_UNIQUE_GLOVES,
    listed_amount: 15,
    listed_currency: 'exalted',
    listed_exalted: 15,
    stash_x: 4,
    stash_y: 2,
    indexed: new Date(Date.now() - 62 * 3600_000).toISOString(),
    age_hours: 62,
    age_text: '62sa',
    sale_type: 'securable',
    gold_fee: 1100,
    market_exalted: 42,
    market_source: 'mock',
    market_sample_size: 32,
    diff_pct: -64.3,
    verdict: 'very_low',
    verdict_label: 'Çok Düşük!',
    suggested_exalted: 40,
    trade_url: 'https://www.pathofexile.com/trade2',
    stale: true,
    note: '~b/o 15 exalted',
  },
];

export const MOCK_SOLD_EVENTS: SoldShopEvent[] = [
  {
    listing_id: 'sold-1',
    title: 'Sol Crown (Viper Cap)',
    tab_name: 'Shop 1',
    listed_exalted: 85,
    listed_raw: '85 exalted',
    first_seen: new Date(Date.now() - 28 * 3600_000).toISOString(),
    sold_detected_at: new Date(Date.now() - 4 * 3600_000).toISOString(),
    duration_hours: 24,
    duration_text: '24sa',
    speed_hint: 'normal',
    craft_cost_exalted: 15,
    item_class: 'Helmets',
    divine_rate_at_sale: 140,
  },
];

export const MOCK_PROFIT_LEDGER: ProfitLedger = {
  today_exalted: 85,
  today_divines_at_sale: 0.61,
  today_divines_current: 0.59,
  week_exalted: 410,
  week_divines_at_sale: 2.95,
  week_divines_current: 2.83,
  league_exalted: 1620,
  league_divines_at_sale: 11.4,
  league_divines_current: 11.17,
  total_craft_cost_exalted: 240,
  net_profit_exalted: 1380,
  net_profit_divines_current: 9.52,
  sold_count: 19,
  today_count: 1,
  week_count: 6,
  avg_sell_hours: 18.4,
  by_category: {
    Bows: [4, 680],
    Helmets: [6, 390],
    Gloves: [9, 550],
  },
};

export const MOCK_ASCENDANCY_METADATA: AscendancyMetadata = {
  presets: [
    {
      key: 'barya_asc2',
      kind: 'barya',
      asc_points: 4,
      min_area_level: 45,
      max_area_level: null,
      min_trials: 2,
      max_trials: null,
      name_query: 'Djinn Barya',
      label_key: 'dash.asc.preset.barya_2nd',
      desc_key: 'dash.asc.preset.tip.barya_2nd',
      default_relic_stats: [],
    },
    {
      key: 'ult_asc4',
      kind: 'ultimatum',
      asc_points: 8,
      min_area_level: 75,
      max_area_level: null,
      min_trials: 10,
      max_trials: null,
      name_query: 'Inscribed Ultimatum',
      label_key: 'dash.asc.preset.ult_4th',
      desc_key: 'dash.asc.preset.tip.ult_4th',
      default_relic_stats: [],
    },
  ],
  stages: [
    {
      stage: 1,
      points_label: '1–2',
      points_min: 1,
      points_max: 2,
      sekhema_area_level: 22,
      sekhema_trials: 1,
      sekhema_key: 'dash.asc.preset.barya_2nd',
      sekhema_boss: 'Rattlecage',
      chaos_area_level: 38,
      chaos_trials: 4,
      chaos_key: 'dash.asc.preset.ult_2nd',
      chaos_boss: 'Uxmal',
      tip_key: 'dash.asc.preset.tip.barya_2nd',
    },
  ],
  relic_targets: [
    {
      key: 'honour_res',
      name_key: 'dash.asc.relic.honour_res',
      stat_hint: 'Honour Resistance',
      target_value: '75%',
      cap: 75,
      priority: 1,
      tip_key: 'dash.asc.relic.honour_res_note',
    },
    {
      key: 'max_honour',
      name_key: 'dash.asc.relic.max_honour',
      stat_hint: 'Maximum Honour',
      target_value: '+40%–80%',
      cap: null,
      priority: 2,
      tip_key: 'dash.asc.relic.max_honour_note',
    },
  ],
};

export const MOCK_CHANGELOG: ChangelogEntry[] = [
  {
    version: '2.5.0',
    date: '2026-12-23',
    title: {
      tr: 'Tauri 2 + React 19 + Rust Çekirdek',
      en: 'Tauri 2 + React 19 + Rust Core',
      zh: 'Tauri 2 + React 19 + Rust 核心',
    },
    features: {
      tr: ['Rust çekirdeği ile yüksek performanslı parse/matcher/economy', '7 pencere ve 11 sekme için modern obsidian arayüz'],
      en: ['High-performance Rust core for parse/matcher/economy', 'Modern obsidian UI across 7 windows and 11 tabs'],
      zh: ['高性能 Rust 解析/匹配/经济核心', '涵盖 7 个窗口与 11 个标签页的黑曜石界面'],
    },
    fixes: { tr: [], en: [], zh: [] },
    security: {
      tr: ['POESESSID WebView katmanına asla sızdırılmaz'],
      en: ['POESESSID is never exposed to WebViews'],
      zh: ['POESESSID 永不暴露给 WebView'],
    },
  },
];

let mockConfigState: ConfigResponse = { ...MOCK_CONFIG };
let mockEquippedState: Array<[string, ParsedItem]> = [...MOCK_EQUIPPED_GEAR];
let mockBuildState: BuildProfile = { ...MOCK_BUILD_PROFILE };
let mockSessionState: SessionSnapshot = { ...MOCK_SESSION_SNAPSHOT };
let mockWatcherRules: WatchRule[] = [];
let mockWatcherHits: WatchHit[] = [];
let mockWatcherEnabled = false;
let mockWatcherInterval = 60;

function makePriceCheckResponse(): PriceCheckResponse {
  const ctx: PriceCheckContext = {
    item: MOCK_RARE_BOW,
    league: mockConfigState.league,
    rates: MOCK_RATES,
    economy_quote: MOCK_QUOTES[0] ?? null,
    unidentified_candidates: [],
    filter_rows: [
      {
        label: '+# to Level of all Projectile Skills',
        stat_id: 'explicit.stat_3408502135',
        filter_kind: 'stat',
        value: 2,
        min_val: 2,
        max_val: null,
        invert: false,
        enabled: true,
        origin_tag: 'DES',
        tier_tag: 'S1',
        note: '',
        is_key_mod: true,
        is_low_value: false,
      },
      {
        label: '#% increased Attack Speed',
        stat_id: 'explicit.stat_681332047',
        filter_kind: 'stat',
        value: 22,
        min_val: 18,
        max_val: null,
        invert: false,
        enabled: true,
        origin_tag: 'EXP',
        tier_tag: 'S1',
        note: '',
        is_key_mod: true,
        is_low_value: false,
      },
    ],
    trade_url: 'https://www.pathofexile.com/trade2',
    mode: 'trade_rare',
  };
  return {
    context: ctx,
    icon_url: '',
    trade_result: {
      query_id: 'mock-pc-1',
      total: 18,
      trade_url: ctx.trade_url,
      listings: MOCK_TRADE_LISTINGS,
      unique_seller_count: 14,
      min_exalted: 210,
      median_exalted: 261,
      max_exalted: 435,
      suggested_exalted: 255,
      warning: null,
      error: null,
    },
    grade: {
      score: 91,
      grade: 'S',
      verdict: 'sell',
      hero_mods: ['+2 Projectile Skills', '22% Attack Speed', '509 DPS'],
      divine_roi_note: 'Divine ROI: 86% roll',
      divine_percentile: 86,
      equipped_slot: 'Silah (Ana El)',
      equipped_title: 'Gale Song (Dualstring Bow)',
      equipped_deltas: [['▲', '+42 DPS', '#3DDC84'], ['=', 'AS 1.38', '#9DA7BE']],
    },
    equipped_slot: 'Silah (Ana El)',
  };
}

function mockCraftAnalysis(rawText: string): CraftItemAnalysis {
  const isUnique = rawText.toLowerCase().includes('unique');
  return {
    item: isUnique ? MOCK_UNIQUE_GLOVES : MOCK_RARE_BOW,
    item_category: isUnique ? 'gloves' : 'bow',
    can_modify_affixes: !isUnique,
    can_quality_socket: !isUnique,
    is_locked: isUnique,
    lock_reason: isUnique ? 'Corrupted' : '',
    max_affixes: 6,
    occupied_affixes: 5,
    open_affixes: isUnique ? 0 : 1,
    prefix_count: 2,
    suffix_count: 3,
    unknown_side_count: 0,
    affix_counts_exact: true,
    max_quality: 20,
    current_quality: 20,
    missing_quality: 0,
    max_sockets: 2,
    current_sockets: 2,
    missing_sockets: 0,
    filled_rune_mods: 1,
    has_desecrated: true,
    unrevealed_desecrated: false,
    has_fractured: false,
    has_crafted: false,
    item_tier_hint: 'high',
    damage_profile: 'hybrid',
    highlights: ['509 Total DPS', '+2 Projectile Skills'],
  };
}

function mockCraftEv(): CraftEVOption[] {
  return [
    {
      option_id: 'exalt_slam',
      label: 'Exalted Orb (1x)',
      currencies: ['Exalted Orb'],
      total_cost_ex: 1,
      est_hit_chance_pct: 14.5,
      estimated: true,
      odds_marker: '~',
      expected_cost_per_hit_ex: 6.9,
      risk: 'low',
      note: 'Mock EV estimate for open prefix.',
    },
  ];
}

function mockUpgradeSearch(
  currentItem: ParsedItem,
  options: UpgradeSearchOptions,
  league?: string,
): UpgradeSearchResult {
  const candidate: UpgradeCandidate = {
    listing: MOCK_TRADE_LISTINGS[0]!,
    item: MOCK_RARE_BOW,
    primary_label: 'Total DPS',
    current_primary: currentItem.weapon?.total_dps ?? 420,
    candidate_primary: 509.2,
    primary_gain_pct: 21.2,
    score: 88,
    deltas: [
      { label: 'Total DPS', current_val: 420, candidate_val: 509.2, delta: 89.2, unit: '' },
      { label: 'Fire Res', current_val: 18, candidate_val: 31, delta: 13, unit: '%' },
    ],
    pros: ['+21% Total DPS', '+13% Fire Resistance'],
    cons: ['Higher Dexterity requirement'],
    verdict: 'big_upgrade',
    verdict_label: 'Büyük Yükseltme',
  };
  return {
    current_item: currentItem,
    league: league ?? mockConfigState.league,
    query_id: 'mock-upg-1',
    total: 9,
    trade_url: 'https://www.pathofexile.com/trade2',
    candidates: options.search_mode === 'custom' ? [candidate] : [candidate],
    warning: null,
    error: null,
  };
}

/**
 * Typed mock command router used automatically when running outside Tauri
 * (e.g., `vite preview`, browser dev server, or Vitest jsdom environment).
 */
export async function handleMockCommand(
  command: string,
  args: Record<string, unknown> = {},
): Promise<unknown> {
  switch (command) {
    case 'get_app_info':
      return { ...MOCK_APP_INFO, language: mockConfigState.language };
    case 'get_config':
      return { ...mockConfigState };
    case 'save_config': {
      const patch = (args['patch'] ?? {}) as SaveConfigPatch;
      const { poesessid, clear_poesessid, ...rest } = patch;
      mockConfigState = {
        ...mockConfigState,
        ...rest,
        poesessid_set: clear_poesessid
          ? false
          : typeof poesessid === 'string' && poesessid.trim().length > 0
            ? true
            : mockConfigState.poesessid_set,
      };
      return { ...mockConfigState };
    }
    case 'set_language': {
      const norm = normalizeLanguage(String(args['lang'] ?? 'tr'));
      mockConfigState = { ...mockConfigState, language: norm };
      return norm;
    }
    case 'get_locale_catalog': {
      const norm = normalizeLanguage(String(args['lang'] ?? 'tr'));
      return { ...LOCALES[norm] };
    }
    case 'get_changelog':
      return MOCK_CHANGELOG;
    case 'get_cheatsheets':
      return {
        version: '2.5.0',
        sections: [
          { id: 'currency', title: 'Currency & Craft', entries: [] },
          { id: 'waystones', title: 'Waystones & Tablets', entries: [] },
        ],
      } satisfies JsonObject;
    case 'open_window':
    case 'hide_window':
    case 'set_click_through':
    case 'set_always_on_top':
    case 'open_external_url':
    case 'send_chat_command':
    case 'send_hideout_action':
    case 'send_quick_reply':
    case 'copy_text':
    case 'play_alert_chime':
    case 'clear_history':
    case 'live_stop_watch':
    case 'live_stop_all':
    case 'live_clear_hits':
    case 'hot_data_rollback':
    case 'open_dashboard_tab':
    case 'resize_window':
    case 'end_window_drag':
    case 'show_item_preview':
    case 'hide_item_preview':
      return undefined;
    case 'begin_window_drag':
      return true;
    case 'consume_pending_ui_actions':
      return { tab: null, modal: null };
    case 'get_last_item_preview':
    case 'get_last_price_check':
      return null;
    case 'toggle_window':
    case 'stash_toggle_overlay':
      return true;
    case 'persist_window_geometry':
      return { x: 120, y: 80, width: 1280, height: 820 } satisfies SavedWindowGeometry;
    case 'reset_ui_layout':
      mockConfigState = { ...mockConfigState, ui_layout: {} };
      return undefined;
    case 'reregister_hotkeys':
      return 5;
    case 'get_foreground_info':
      return {
        hwnd: 0,
        title: 'Mock Browser',
        class_name: 'Mock',
        exe_name: 'browser',
        pid: 0,
        is_poe2: false,
        is_elevated: false,
      } satisfies ForegroundWindowInfo;
    case 'parse_item_text': {
      const raw = String(args['rawText'] ?? '');
      return { ...MOCK_RARE_BOW, raw_text: raw || MOCK_RARE_BOW.raw_text };
    }
    case 'price_check_text':
      return makePriceCheckResponse();
    case 'search_trade_context':
      return {
        query_id: 'mock-trade-1',
        total: MOCK_TRADE_LISTINGS.length,
        trade_url: 'https://www.pathofexile.com/trade2',
        listings: MOCK_TRADE_LISTINGS,
        unique_seller_count: MOCK_TRADE_LISTINGS.length,
        min_exalted: 42,
        median_exalted: 151.5,
        max_exalted: 261,
        suggested_exalted: 145,
        warning: null,
        error: null,
      } satisfies TradeSearchResult;
    case 'trade_whisper':
    case 'trade_travel_hideout': {
      const listing = args['listing'] as TradeListing | undefined;
      return {
        status: 'mock',
        message: 'Mock mode: trade action simulated.',
        continue_token: '',
        whisper_text: listing?.whisper_text ?? '',
        seller_url: listing?.seller_url ?? '',
        fallback_url: listing?.seller_url ?? '',
        http_status: 200,
      } satisfies TradeActionResult;
    }
    case 'get_history':
      return [...mockConfigState.history];
    case 'fetch_leagues':
      return [...MOCK_LEAGUES];
    case 'fetch_currency_rates':
      return { ...MOCK_RATES, league: String(args['league'] ?? mockConfigState.league) };
    case 'fetch_economy_quotes':
      return [...MOCK_QUOTES];
    case 'search_economy_items': {
      const q = String(args['query'] ?? '').trim().toLowerCase();
      const cat = String(args['category'] ?? '').trim().toLowerCase();
      return MOCK_QUOTES.filter(
        (item) =>
          (!q || item.name.toLowerCase().includes(q) || item.base_type.toLowerCase().includes(q)) &&
          (!cat || item.category.toLowerCase() === cat),
      );
    }
    case 'get_unique_stat_options':
      return [...MOCK_UNIQUE_STAT_OPTIONS];
    case 'compute_exchange_route': {
      const amount = Number(args['amount'] ?? 1);
      const from = String(args['fromCurrency'] ?? 'divine');
      const to = String(args['toCurrency'] ?? 'exalted');
      const rate = from === 'divine' && to === 'exalted' ? 145 : from === 'exalted' && to === 'divine' ? 1 / 145 : 1;
      return [
        {
          path: `${from} → ${to}`,
          output_amount: amount * rate,
          effective_rate: rate,
          hops: 1,
          note: 'Mock direct route',
        },
      ] satisfies ConversionRoute[];
    }
    case 'get_flip_radar':
      return MOCK_QUOTES.slice(0, Number(args['topN'] ?? 5)).map(
        (q): FlipOpportunity => ({
          name: q.name,
          category: q.category,
          exalted_value: q.exalted_value,
          change_7d: q.change_7d ?? 0,
          volume_exalted: q.volume_exalted ?? 0,
          score: Math.abs(q.change_7d ?? 0) * 5,
          estimated: true,
        }),
      );
    case 'compute_manual_flip': {
      const buy = Number(args['buyPriceEx'] ?? 0);
      const sell = Number(args['sellPriceEx'] ?? 0);
      const qty = Number(args['quantity'] ?? 1);
      const fee = Number(args['goldFeePerTrade'] ?? 0);
      const net = (sell - buy) * qty;
      const totalGold = Math.round(fee * qty * 2);
      return {
        net_profit_ex: net,
        roi_pct: buy > 0 ? ((sell - buy) / buy) * 100 : 0,
        total_gold: totalGold,
        ex_per_10k_gold: totalGold > 0 ? (net / totalGold) * 10000 : 0,
      } satisfies ManualFlipResult;
    }
    case 'search_stat_catalog': {
      const q = String(args['query'] ?? '').trim().toLowerCase();
      const limit = Number(args['limit'] ?? 50);
      return MOCK_STAT_CATALOG.filter(
        (entry) =>
          !q ||
          entry.display.toLowerCase().includes(q) ||
          entry.ref.toLowerCase().includes(q) ||
          entry.search_text.toLowerCase().includes(q) ||
          entry.stat_id.toLowerCase().includes(q),
      ).slice(0, Math.min(limit, 200));
    }
    case 'get_search_presets':
      return [...MOCK_PRESET_CHIPS];
    case 'live_start_watch': {
      const req = args['req'] as { watch_id?: string } | undefined;
      return req?.watch_id ?? 'mock-watch';
    }
    case 'live_list_watches':
      return [...MOCK_LIVE_WATCHES];
    case 'live_build_query': {
      const spec = args['spec'] as LiveSearchFilterSpec | undefined;
      return {
        query: {
          status: { option: spec?.instant_only ? 'securable' : 'online' },
          term: spec?.query_text ?? '',
        },
        sort: { price: 'asc' },
      } satisfies JsonObject;
    }
    case 'shop_scan':
      return {
        account_name: String(args['accountName'] ?? mockConfigState.account_name),
        league: String(args['league'] ?? mockConfigState.league),
        total_listed: MOCK_SHOP_ITEMS.length,
        items: MOCK_SHOP_ITEMS,
        sold_events: MOCK_SOLD_EVENTS,
        tabs: ['Shop 1', 'Dump'],
        shop_trade_url: 'https://www.pathofexile.com/trade2',
        error: null,
        warning: null,
      } satisfies ShopScanResult;
    case 'shop_get_history':
      return [...MOCK_SOLD_EVENTS];
    case 'shop_set_craft_cost':
      return true;
    case 'shop_get_profit_ledger':
      return { ...MOCK_PROFIT_LEDGER };
    case 'shop_get_reprice_ladder':
      return {
        'shop-2': {
          listing_id: 'shop-2',
          current_exalted: 15,
          recommended_exalted: 40,
          cut_pct: 0,
          action: 'raise',
          protected: false,
          reason_key: 'shop.verdict.very_low',
        },
      } satisfies Record<string, RepriceRecommendation>;
    case 'watcher_list_rules':
      return {
        enabled: mockWatcherEnabled,
        interval_s: mockWatcherInterval,
        rules: [...mockWatcherRules],
        hits: [...mockWatcherHits],
      } satisfies WatcherStateResponse;
    case 'watcher_save_rule': {
      const rule = args['rule'] as WatchRule;
      mockWatcherRules = [rule, ...mockWatcherRules.filter((r) => r.rule_id !== rule.rule_id)];
      return rule;
    }
    case 'watcher_delete_rule': {
      const ruleId = String(args['ruleId'] ?? '');
      const before = mockWatcherRules.length;
      mockWatcherRules = mockWatcherRules.filter((r) => r.rule_id !== ruleId);
      return mockWatcherRules.length < before;
    }
    case 'watcher_toggle':
      mockWatcherEnabled = Boolean(args['enabled']);
      return mockWatcherEnabled;
    case 'watcher_set_interval':
      mockWatcherInterval = Math.max(45, Number(args['intervalS'] ?? 60));
      return mockWatcherInterval;
    case 'triage_dump':
      return {
        results: [
          {
            listing_id: 'shop-1',
            tab_name: 'Shop 1',
            stash_x: 0,
            stash_y: 0,
            tier: 'gold',
            est_exalted: 260,
            reason: 'High DPS +2 Projectile Bow',
          },
          {
            listing_id: 'shop-2',
            tab_name: 'Dump',
            stash_x: 4,
            stash_y: 2,
            tier: 'blue',
            est_exalted: 42,
            reason: 'Popular Unique Gloves',
          },
        ],
        summary: { gold: 1, blue: 1, dim: 0, total: 2 },
      } satisfies TriageDumpResponse;
    case 'equipped_list':
      return [...mockEquippedState];
    case 'equipped_set': {
      const slot = String(args['slot'] ?? 'Silah (Ana El)');
      const item = { ...MOCK_RARE_BOW, raw_text: String(args['rawText'] ?? MOCK_RARE_BOW.raw_text) };
      mockEquippedState = [[slot, item], ...mockEquippedState.filter(([s]) => s !== slot)];
      return [slot, item] satisfies [string, ParsedItem];
    }
    case 'equipped_remove': {
      const slot = String(args['slot'] ?? '');
      mockEquippedState = mockEquippedState.filter(([s]) => s !== slot);
      return undefined;
    }
    case 'upgrade_search':
      return mockUpgradeSearch(
        (args['currentItem'] as ParsedItem | undefined) ?? MOCK_RARE_BOW,
        args['options'] as UpgradeSearchOptions,
        args['league'] as string | undefined,
      );
    case 'custom_gear_search':
      return mockUpgradeSearch(
        MOCK_RARE_BOW,
        args['options'] as UpgradeSearchOptions,
        args['league'] as string | undefined,
      );
    case 'craft_analyze_item':
      return mockCraftAnalysis(String(args['rawText'] ?? ''));
    case 'craft_build_plan': {
      const analysis = mockCraftAnalysis(String(args['rawText'] ?? ''));
      return {
        analysis,
        budget_mode: String(args['budgetMode'] ?? 'auto'),
        goal: String(args['goal'] ?? 'auto'),
        league: String(args['league'] ?? mockConfigState.league),
        rates: MOCK_RATES,
        verdict_headline: '1 open prefix — consider Exalted slam or Abyssal Bone.',
        safe_total_ex: 1,
        warnings: [],
        recommendations: [
          {
            step_order: 1,
            phase: 'affix',
            phase_label: 'Affix',
            currency_name: 'Exalted Orb',
            quantity: 1,
            unit_price_ex: 1,
            total_cost_ex: 1,
            risk: 'safe',
            risk_label: 'Güvenli',
            budget_tier: 'budget',
            budget_label: 'Ekonomik',
            category_tag: 'PREFIX',
            action_title: 'Fill open prefix',
            why: 'Strong base already has +2 Projectile and T1 Lightning.',
            warning: '',
            synergy_with: '',
          },
        ],
        ev_options: mockCraftEv(),
        waystone_grade: null,
      } satisfies CraftPlanResult;
    }
    case 'craft_compute_ev':
      return mockCraftEv();
    case 'craft_grade_waystone':
      return null satisfies WaystoneGradeResult | null;
    case 'build_regex': {
      const keys = (args['selectedKeys'] as string[] | undefined) ?? [];
      const custom = (args['customTerms'] as string[] | undefined) ?? [];
      const pattern = [...keys, ...custom].join('|');
      const limit = Number(args['limit'] ?? 50);
      return {
        pattern,
        length: pattern.length,
        limit,
        exceeds_limit: pattern.length > limit,
        active_keys: keys,
      } satisfies StashRegexResult;
    }
    case 'analyze_waystone':
      return [
        {
          level: 'good',
          code: 'rarity',
          label: 'High Rarity',
          detail: '+78% Item Rarity',
        },
      ] satisfies WaystoneBadge[];
    case 'preview_filter_patch':
      return {
        stats: {
          s_tier_count: 12,
          a_tier_count: 28,
          build_base_count: 8,
          preset_key: String(args['presetKey'] ?? 'deadeye_lightning'),
          s_threshold_ex: Number(args['highDiv'] ?? 1) * MOCK_RATES.exalted_per_divine,
          a_threshold_ex: Number(args['midEx'] ?? 50),
        },
        block: '# PoE2 Exalt Overlay Mock Filter Block\nShow\n  BaseType "Dualstring Bow"\n  SetBorderColor 230 184 76',
      } satisfies FilterPatchPreview;
    case 'apply_filter_patch':
      return String(args['outputPath'] ?? args['sourcePath'] ?? 'mock.filter');
    case 'strip_filter_patch':
      return String(args['targetPath'] ?? 'mock.filter');
    case 'session_get_snapshot':
      return { ...mockSessionState };
    case 'session_toggle':
      mockSessionState = { ...mockSessionState, is_running: Boolean(args['running']) };
      return { ...mockSessionState };
    case 'session_reset':
      mockSessionState = {
        ...mockSessionState,
        elapsed_s: 0,
        maps_completed: 0,
        deaths: 0,
        levels_gained: 0,
        exalted_earned: 0,
        div_per_hour: 0,
        maps_per_hour: 0,
        recent_zones: [],
      };
      return { ...mockSessionState };
    case 'session_detect_logs':
      return [];
    case 'session_set_log_path': {
      const path = String(args['path'] ?? '').trim();
      mockConfigState = { ...mockConfigState, client_log_path: path };
      return path;
    }
    case 'session_get_zone_status':
      return {
        current_area: mockSessionState.current_zone_name,
        in_hideout: mockSessionState.current_in_hideout,
        last_town: mockSessionState.last_town,
        log_path: mockConfigState.client_log_path,
      } satisfies ZoneStatus;
    case 'build_get_profile':
      return { ...mockBuildState };
    case 'build_save_profile':
      mockBuildState = { ...(args['profile'] as BuildProfile) };
      return { ...mockBuildState };
    case 'build_list_presets':
      return [...MOCK_BUILD_PRESETS];
    case 'build_apply_preset': {
      const key = String(args['presetKey'] ?? 'custom');
      mockBuildState = { ...mockBuildState, preset_key: key };
      mockConfigState = { ...mockConfigState, active_build_preset: key };
      return { ...mockBuildState };
    }
    case 'build_sync_equipped':
      return { ...mockBuildState, source: 'equipped' };
    case 'build_evaluate_item':
      return {
        ok: true,
        chips: [['✓', 'Fire Cap OK', '#3DDC84'], ['✓', 'Req OK', '#3DDC84']],
        cap_breaks: [],
        req_fails: [],
      } satisfies BuildEvalResult;
    case 'build_import_pob2':
      return { ...mockBuildState, source: 'pob2' };
    case 'ascendancy_get_metadata':
      return MOCK_ASCENDANCY_METADATA;
    case 'ascendancy_search': {
      const opts = args['options'] as AscendancySearchOptions;
      const assessment: TrialAssessment = {
        kind: opts.kind,
        asc_points_eligible: 4,
        area_level: opts.min_area_level ?? 45,
        num_trials: opts.min_trials ?? 2,
        reward_text: 'Ascendancy Trial',
        sacrifice_text: '',
        verdict: 'SAFE',
        danger_tags: [],
        tips: ['Mock assessment'],
        estimated_profit_ex: null,
      };
      return {
        options: opts,
        league: String(args['league'] ?? mockConfigState.league),
        query_id: 'mock-asc-1',
        total: 1,
        trade_url: 'https://www.pathofexile.com/trade2',
        listings: MOCK_TRADE_LISTINGS.slice(0, 1),
        assessments: { [MOCK_TRADE_LISTINGS[0]!.listing_id]: assessment },
        error: null,
        warning: null,
      } satisfies AscendancySearchResult;
    }
    case 'ascendancy_assess_trial':
      return {
        kind: 'barya',
        asc_points_eligible: 4,
        area_level: 52,
        num_trials: 2,
        reward_text: '2nd Ascendancy',
        sacrifice_text: '',
        verdict: 'SAFE',
        danger_tags: [],
        tips: [],
        estimated_profit_ex: null,
      } satisfies TrialAssessment;
    case 'stash_save_calibration': {
      const rect = (args['rect'] as number[] | undefined) ?? null;
      const gridSize = Number(args['gridSize'] ?? 12) === 24 ? 24 : 12;
      mockConfigState = {
        ...mockConfigState,
        stash_highlight_rect: rect,
        stash_highlight_grid: gridSize,
      };
      return { ...mockConfigState };
    }
    case 'stash_get_cell_rects': {
      const screenW = Number(args['screenW'] ?? 1920);
      const screenH = Number(args['screenH'] ?? 1080);
      const cells = (args['cells'] as Array<[number, number]> | undefined) ?? [];
      const size = Math.round(Math.min(screenW, screenH) * 0.045);
      return cells.map(
        ([col, row]): Rect => ({
          x: Math.round(screenW * 0.02 + col * size),
          y: Math.round(screenH * 0.16 + row * size),
          width: size,
          height: size,
        }),
      );
    }
    case 'hot_data_check':
      return { state: 'up_to_date', local_version: '2.5.0' } satisfies HotDataStatus;
    case 'hot_data_install':
      return '2.5.0';
    case 'updater_check':
      return { info: null, status: 'up_to_date', error: '' } satisfies UpdateCheckResult;
    case 'updater_install_update':
      return {
        mode: 'installed',
        launched: true,
        installer_path: 'C:\\Users\\demo\\AppData\\Local\\PoE2ExaltOverlay\\updates\\PoE2-Exalt-Overlay-Setup.exe',
        backup_path: '',
        updated_from: '2.5.0',
      };
    case 'updater_cancel_install':
      return false;
    case 'updater_install_portable':
      return {
        exe_path: '',
        backup_path: '',
        updated_from: '2.5.0',
      } satisfies PortableSwapResponse;
    default:
      throw new Error(`Unknown mock IPC command: ${command}`);
  }
}
