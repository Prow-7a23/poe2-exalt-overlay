import { t, type LanguageCode, type LocaleKey, type TemplateParams } from '@/i18n';
import {
  copyText,
  hideItemPreview,
  liveBuildQuery,
  liveStartWatch,
  openExternalUrl,
  openWindow,
  showItemPreview,
  tradeTravelHideout,
  tradeWhisper,
} from '@/ipc/commands';
import type {
  CurrencyRates,
  LiveSearchFilterSpec,
  ParsedItem,
  TradeListing,
} from '@/ipc/types';
import { showToast } from '@/store/appStore';

/** Safe locale lookup supporting dynamic key names without risking missing key displays. */
export function trKey(
  key: string,
  fallback: string,
  params?: TemplateParams,
  lang?: LanguageCode,
): string {
  const value = t(key as LocaleKey, params, lang);
  return value === key ? fallback : value;
}

export function fmtNum(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtEx(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const digits = Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2;
  return `${fmtNum(value, digits)} Ex`;
}

export function fmtDiv(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const digits = Math.abs(value) >= 10 ? 2 : Math.abs(value) >= 1 ? 2 : 3;
  return `${fmtNum(value, digits)} Div`;
}

export function fmtChaos(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const digits = Math.abs(value) >= 100 ? 0 : Math.abs(value) >= 10 ? 1 : 2;
  return `${fmtNum(value, digits)} C`;
}

export function fmtPct(value: number | null | undefined, signed = true, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const prefix = signed && value > 0 ? '+' : '';
  return `${prefix}${value.toFixed(digits)}%`;
}

export function fmtDurationHours(hours: number | null | undefined, lang?: LanguageCode): string {
  if (hours === null || hours === undefined || !Number.isFinite(hours) || hours < 0) return '—';
  if (hours < 1 / 60) return t('shop.dur.lt1m', undefined, lang);
  if (hours < 1) return t('shop.dur.m', { val: Math.round(hours * 60) }, lang);
  if (hours < 48) return t('shop.dur.h', { val: hours }, lang);
  return t('shop.dur.d', { val: hours / 24 }, lang);
}

export function fmtVolume(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return value.toFixed(0);
}

const CATEGORY_ALIAS_MAP: Record<string, string> = {
  'unique weapon': 'UniqueWeapons',
  'unique weapons': 'UniqueWeapons',
  'unique armour': 'UniqueArmours',
  'unique armours': 'UniqueArmours',
  'unique accessory': 'UniqueAccessories',
  'unique accessories': 'UniqueAccessories',
  'unique flask': 'UniqueFlasks',
  'unique flasks': 'UniqueFlasks',
  'unique charm': 'UniqueCharms',
  'unique charms': 'UniqueCharms',
  'unique jewel': 'UniqueJewels',
  'unique jewels': 'UniqueJewels',
  'unique relic': 'UniqueSanctumRelics',
  'unique relics': 'UniqueSanctumRelics',
  'unique tablet': 'UniqueTablets',
  'unique tablets': 'UniqueTablets',
  'soul cores': 'SoulCores',
  'uncut gems': 'UncutGems',
  'lineage support gems': 'LineageSupportGems',
  'precursor tablets': 'PrecursorTablets',
};

export function categoryLabel(category: string, lang?: LanguageCode): string {
  if (!category || category === 'ALL') return t('cat.ALL', undefined, lang);
  const directKey = `cat.${category}`;
  const direct = t(directKey as LocaleKey, undefined, lang);
  if (direct !== directKey) return direct;
  const alias = CATEGORY_ALIAS_MAP[category.trim().toLowerCase()];
  if (alias) {
    const aliasKey = `cat.${alias}`;
    const resolved = t(aliasKey as LocaleKey, undefined, lang);
    if (resolved !== aliasKey) return resolved;
  }
  return category;
}

export const KNOWN_MARKET_CATEGORIES: ReadonlyArray<string> = [
  'ALL',
  'Currency',
  'Runes',
  'SoulCores',
  'Fragments',
  'Essences',
  'Ritual',
  'Breach',
  'Delirium',
  'Expedition',
  'UncutGems',
  'LineageSupportGems',
  'Abyss',
  'Idols',
  'Verisium',
  'Forgemarks',
  'UniqueWeapons',
  'UniqueArmours',
  'UniqueAccessories',
  'UniqueFlasks',
  'UniqueCharms',
  'UniqueJewels',
  'UniqueSanctumRelics',
  'UniqueTablets',
  'PrecursorTablets',
];

/** Exact 29 backend sort modes from `crates/poe2-analysis/src/upgrade_finder.rs::SORT_MODES`. */
export const SORT_MODE_OPTIONS: ReadonlyArray<{ value: string; labelKey: LocaleKey }> = [
  { value: 'best_in_budget', labelKey: 'dash.upg.sort.best' },
  { value: 'power_desc', labelKey: 'dash.upg.sort.power_desc' },
  { value: 'price_asc', labelKey: 'dash.upg.sort.price_asc' },
  { value: 'price_desc', labelKey: 'dash.upg.sort.price_desc' },
  { value: 'cheapest_upgrade', labelKey: 'dash.upg.sort.cheap' },
  { value: 'value_ratio', labelKey: 'dash.upg.sort.value_ratio' },
  { value: 'ilvl_desc', labelKey: 'dash.upg.sort.ilvl' },
  { value: 'newest', labelKey: 'dash.upg.sort.newest' },
  { value: 'dps_desc', labelKey: 'dash.upg.sort.dps' },
  { value: 'pdps_desc', labelKey: 'dash.upg.sort.pdps' },
  { value: 'edps_desc', labelKey: 'dash.upg.sort.edps' },
  { value: 'aps_desc', labelKey: 'dash.upg.sort.aps' },
  { value: 'crit_desc', labelKey: 'dash.upg.sort.crit' },
  { value: 'spell_desc', labelKey: 'dash.upg.sort.spell' },
  { value: 'cast_desc', labelKey: 'dash.upg.sort.cast' },
  { value: 'skill_desc', labelKey: 'dash.upg.sort.skill' },
  { value: 'def_desc', labelKey: 'dash.upg.sort.def' },
  { value: 'ar_desc', labelKey: 'dash.upg.sort.ar' },
  { value: 'ev_desc', labelKey: 'dash.upg.sort.ev' },
  { value: 'es_desc', labelKey: 'dash.upg.sort.es' },
  { value: 'block_desc', labelKey: 'dash.upg.sort.block' },
  { value: 'life_desc', labelKey: 'dash.upg.sort.life' },
  { value: 'res_desc', labelKey: 'dash.upg.sort.res' },
  { value: 'chaos_res_desc', labelKey: 'dash.upg.sort.chaos_res' },
  { value: 'spirit_desc', labelKey: 'dash.upg.sort.spirit' },
  { value: 'attr_desc', labelKey: 'dash.upg.sort.attr' },
  { value: 'move_desc', labelKey: 'dash.upg.sort.move' },
  { value: 'sockets_desc', labelKey: 'dash.upg.sort.sockets' },
  { value: 'req_lvl_asc', labelKey: 'dash.upg.sort.req_lvl_asc' },
];

export const ITEM_CLASS_OPTIONS: ReadonlyArray<{ value: string; labelKey: LocaleKey }> = [
  { value: 'all weapons', labelKey: 'dash.upg.cls.all_weapons' },
  { value: 'one hand', labelKey: 'dash.upg.cls.one_hand' },
  { value: 'one hand melee', labelKey: 'dash.upg.cls.one_melee' },
  { value: 'two hand melee', labelKey: 'dash.upg.cls.two_melee' },
  { value: 'all armour', labelKey: 'dash.upg.cls.all_armour' },
  { value: 'all accessories', labelKey: 'dash.upg.cls.all_acc' },
  { value: 'Bows', labelKey: 'dash.upg.cls.bows' },
  { value: 'Crossbows', labelKey: 'dash.upg.cls.crossbows' },
  { value: 'Two Hand Swords', labelKey: 'dash.upg.cls.two_swords' },
  { value: 'One Hand Swords', labelKey: 'dash.upg.cls.one_swords' },
  { value: 'Two Hand Maces', labelKey: 'dash.upg.cls.two_maces' },
  { value: 'One Hand Maces', labelKey: 'dash.upg.cls.one_maces' },
  { value: 'Two Hand Axes', labelKey: 'dash.upg.cls.two_axes' },
  { value: 'One Hand Axes', labelKey: 'dash.upg.cls.one_axes' },
  { value: 'Quarterstaves', labelKey: 'dash.upg.cls.quarterstaves' },
  { value: 'Spears', labelKey: 'dash.upg.cls.spears' },
  { value: 'Wands', labelKey: 'dash.upg.cls.wands' },
  { value: 'Sceptres', labelKey: 'dash.upg.cls.sceptres' },
  { value: 'Staves', labelKey: 'dash.upg.cls.staves' },
  { value: 'Claws', labelKey: 'dash.upg.cls.claws' },
  { value: 'Daggers', labelKey: 'dash.upg.cls.daggers' },
  { value: 'Flails', labelKey: 'dash.upg.cls.flails' },
  { value: 'Talismans', labelKey: 'dash.upg.cls.talismans' },
  { value: 'Body Armours', labelKey: 'dash.upg.cls.body_armours' },
  { value: 'Helmets', labelKey: 'dash.upg.cls.helmets' },
  { value: 'Gloves', labelKey: 'dash.upg.cls.gloves' },
  { value: 'Boots', labelKey: 'dash.upg.cls.boots' },
  { value: 'Shields', labelKey: 'dash.upg.cls.shields' },
  { value: 'Bucklers', labelKey: 'dash.upg.cls.bucklers' },
  { value: 'Targes', labelKey: 'dash.upg.cls.targes' },
  { value: 'Foci', labelKey: 'dash.upg.cls.foci' },
  { value: 'Quivers', labelKey: 'dash.upg.cls.quivers' },
  { value: 'Amulets', labelKey: 'dash.upg.cls.amulets' },
  { value: 'Rings', labelKey: 'dash.upg.cls.rings' },
  { value: 'Belts', labelKey: 'dash.upg.cls.belts' },
  { value: 'Jewels', labelKey: 'dash.upg.cls.jewels' },
  { value: 'Life Flasks', labelKey: 'dash.upg.cls.life_flasks' },
  { value: 'Mana Flasks', labelKey: 'dash.upg.cls.mana_flasks' },
  { value: 'Charms', labelKey: 'dash.upg.cls.charms' },
];

export const REGEX_CHIP_GROUPS: ReadonlyArray<{
  group: 'waystone' | 'tablet' | 'gear';
  headerKey: LocaleKey;
  keys: ReadonlyArray<string>;
}> = [
  {
    group: 'waystone',
    headerKey: 'dash.regex.grp_waystone',
    keys: [
      'no_max_res',
      'no_ele_pen',
      'no_ele_weak',
      'no_temp_chains',
      'no_less_recovery',
      'no_crit',
      'no_ground_dmg',
      't15_16',
      'rare_only',
      'high_rarity',
      'high_packsize',
      'nexus_4mod',
    ],
  },
  {
    group: 'tablet',
    headerKey: 'dash.regex.grp_tablet',
    keys: [
      'breach',
      'ritual',
      'delirium',
      'expedition',
      'abyss',
      'overseer',
      'irradiated',
      'temple',
    ],
  },
  {
    group: 'gear',
    headerKey: 'dash.regex.grp_gear',
    keys: [
      'ms_25',
      'life_70',
      'dual_res',
      'spirit',
      'plus_skill',
      'rarity',
      'open_socket',
      'magic_rare',
    ],
  },
];

export const BUILD_PRESET_KEYS: ReadonlyArray<{ key: string; labelKey: LocaleKey }> = [
  { key: 'deadeye_lightning', labelKey: 'dash.build.preset.deadeye_lightning' },
  { key: 'titan_slam', labelKey: 'dash.build.preset.titan_slam' },
  { key: 'witch_minions', labelKey: 'dash.build.preset.witch_minions' },
  { key: 'stormweaver_es', labelKey: 'dash.build.preset.stormweaver_es' },
  { key: 'invoker_crit', labelKey: 'dash.build.preset.invoker_crit' },
  { key: 'custom', labelKey: 'dash.build.preset.custom' },
];

let lastHoverPreviewKey: string | null = null;

export function resetHoverPreviewDedup(): void {
  lastHoverPreviewKey = null;
}

export function emitHoverItemPreview(
  item: ParsedItem | null,
  rect: DOMRect | null,
  listing?: TradeListing | null,
  equippedSlot?: string,
): void {
  if (!item || !rect) {
    lastHoverPreviewKey = null;
    void hideItemPreview().catch(() => undefined);
    return;
  }
  const key = listing?.listing_id
    ? `lst:${listing.listing_id}`
    : `item:${equippedSlot ?? ''}:${item.raw_text || `${item.name}|${item.base_type}|${item.item_level}`}`;
  if (key === lastHoverPreviewKey) {
    return;
  }
  lastHoverPreviewKey = key;
  void showItemPreview({
    item,
    listing: listing ?? null,
    anchor_x: Math.round(rect.right + 12),
    anchor_y: Math.round(rect.top),
    anchor_width: Math.round(rect.width),
    anchor_height: Math.round(rect.height),
    equipped_slot: equippedSlot,
    visible: true,
  }).catch(() => undefined);
}

export async function runWhisperAction(listing: TradeListing, lang?: LanguageCode): Promise<void> {
  try {
    const res = await tradeWhisper(listing);
    if (res.whisper_text) {
      await copyText(res.whisper_text).catch(() => {});
    }
    showToast(
      res.message || t('trade.action.whisper_copied', { seller: listing.seller }, lang),
      'success',
    );
  } catch (err) {
    showToast(t('trade.action.failed', { err: String(err) }, lang), 'error');
  }
}

export async function runHideoutAction(
  listing: TradeListing,
  lang?: LanguageCode,
): Promise<'ok' | 'confirm' | 'fallback'> {
  try {
    const res = await tradeTravelHideout(listing);
    if (res.status === 'in_demand' || res.status === 'confirm') {
      showToast(t('trade.action.in_demand', { seller: listing.seller }, lang), 'warning');
      return 'confirm';
    }
    if (res.status === 'ok' || res.status === 'mock') {
      showToast(
        res.message || t('trade.action.hideout_ok', { seller: listing.seller }, lang),
        'success',
      );
      return 'ok';
    }
    const targetUrl = res.fallback_url || res.seller_url || listing.seller_url;
    if (targetUrl) {
      await openExternalUrl(targetUrl).catch(() => {});
    }
    showToast(res.message || t('trade.action.failed', { err: res.status }, lang), 'warning');
    return 'fallback';
  } catch (err) {
    showToast(t('trade.action.failed', { err: String(err) }, lang), 'error');
    return 'fallback';
  }
}

export async function runOpenExternal(url: string, lang?: LanguageCode): Promise<void> {
  if (!url) return;
  try {
    await openExternalUrl(url);
  } catch (err) {
    showToast(t('trade.action.failed', { err: String(err) }, lang), 'error');
  }
}

export async function convertToLiveSearch(
  spec: Partial<LiveSearchFilterSpec> & { label: string },
  league?: string,
  lang?: LanguageCode,
): Promise<void> {
  try {
    const fullSpec: LiveSearchFilterSpec = {
      query_text: spec.query_text ?? '',
      item_class: spec.item_class ?? '',
      rarity: spec.rarity ?? '',
      min_price: spec.min_price ?? 0,
      max_price: spec.max_price ?? 0,
      price_currency: spec.price_currency ?? 'exalted',
      instant_only: spec.instant_only ?? true,
      hide_above_cap: spec.hide_above_cap ?? false,
      min_ilvl: spec.min_ilvl ?? 0,
      max_req_level: spec.max_req_level ?? 0,
      min_dps: spec.min_dps ?? 0,
      corrupt_state: spec.corrupt_state ?? 'any',
      stats: spec.stats ?? [],
      preserved_filters: spec.preserved_filters ?? {},
    };
    const payload = await liveBuildQuery(fullSpec);
    const watchId = `watch-${Date.now()}`;
    await liveStartWatch({
      watch_id: watchId,
      label: spec.label,
      league,
      payload,
      hide_above_cap: fullSpec.hide_above_cap,
    });
    await openWindow('live-search').catch(() => {});
    showToast(t('app.live.started', undefined, lang), 'success');
  } catch (err) {
    showToast(t('live.err.generic', { err: String(err) }, lang), 'error');
  }
}

export async function readClipboardSafe(): Promise<string> {
  try {
    if (typeof navigator === 'undefined' || !navigator.clipboard?.readText) {
      return '';
    }
    return (await navigator.clipboard.readText()).trim();
  } catch {
    return '';
  }
}

export function currencyLabel(code: string): string {
  const map: Record<string, string> = {
    exalted: 'Exalted Orb',
    divine: 'Divine Orb',
    chaos: 'Chaos Orb',
    regal: 'Regal Orb',
    alchemy: 'Orb of Alchemy',
    vaal: 'Vaal Orb',
    annulment: 'Orb of Annulment',
    artificer: "Artificer's Orb",
    glassblower: "Glassblower's Bauble",
    gemcutter: "Gemcutter's Prism",
    mirror: 'Mirror of Kalandra',
  };
  return map[code.toLowerCase()] ?? code;
}

export function getCurrencyOptions(rates: CurrencyRates | null): string[] {
  const keys = rates ? Object.keys(rates.currency_to_exalted) : [];
  if (keys.length === 0) {
    return ['exalted', 'divine', 'chaos', 'regal', 'alchemy', 'vaal', 'annulment'];
  }
  return keys;
}

export function buildModSummary(item: ParsedItem | null): string {
  if (!item) return '—';
  const parts: string[] = [];
  if (item.weapon) {
    parts.push(`DPS ${item.weapon.total_dps.toFixed(0)}`);
    if (item.weapon.phys_dps > 0) parts.push(`pDPS ${item.weapon.phys_dps.toFixed(0)}`);
  }
  if (item.armour) {
    if (item.armour.armour > 0) parts.push(`AR ${item.armour.armour}`);
    if (item.armour.evasion > 0) parts.push(`EV ${item.armour.evasion}`);
    if (item.armour.energy_shield > 0) parts.push(`ES ${item.armour.energy_shield}`);
    if (item.armour.spirit > 0) parts.push(`Spirit ${item.armour.spirit}`);
  }
  const explicit = item.mods
    .filter((m) => m.origin === 'explicit' || m.origin === 'desecrated')
    .slice(0, 2)
    .map((m) => m.raw_text || m.clean_text);
  parts.push(...explicit);
  return parts.length > 0 ? parts.join(' · ') : '—';
}

export const SAMPLE_LEVELING_SWORD_TEXT = `Item Class: Two Hand Swords
Rarity: Rare
Eagle Skewer
Flourished Longsword
Quality: +10% (augmented)
Physical Damage: 86-142 (augmented)
Critical Hit Chance: 6.20%
Attacks per Second: 1.45
Requirements:
Level: 33
Str: 48
Dex: 48
Sockets: S
Item Level: 34
--------
88% increased Physical Damage
Adds 12 to 24 Physical Damage
14% increased Attack Speed
+21% to Fire Resistance`;

export const SAMPLE_DESECRATED_SWORD_TEXT = `Item Class: Two Hand Swords
Rarity: Rare
Dusk Brand
Flourished Longsword
Quality: +14% (augmented)
Physical Damage: 120-210 (augmented)
Critical Hit Chance: 7.10%
Attacks per Second: 1.42
Requirements:
Level: 48
Str: 68
Dex: 68
Sockets: S S
Item Level: 52
--------
Unrevealed Desecrated Modifier (desecrated)
--------
104% increased Physical Damage
Adds 18 to 34 Physical Damage
16% increased Attack Speed
+28% to Cold Resistance`;

export const SAMPLE_WAYSTONE_TEXT = `Item Class: Waystones
Rarity: Rare
Blood Wastes
Waystone (Tier 15)
Waystone Tier: 15
Revives Available: 2
Item Quantity: +42% (augmented)
Item Rarity: +88% (augmented)
Monster Pack Size: +28% (augmented)
Item Level: 80
--------
Players have -12% to all maximum Resistances
Monsters deal 24% extra Damage as Chaos
Temporal Chains
Monsters have 38% increased Critical Hit Chance`;
