import { useCallback, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  ClipboardPaste,
  ExternalLink,
  MessageSquare,
  Navigation,
  Search,
  Wrench,
  Zap,
} from 'lucide-react';
import {
  EquipmentPaperdoll,
  ResizableSplit,
  ResizableTable,
  SearchStudio,
  StatusBanner,
  StepperNumberInput,
  VerdictPill,
  type CanonicalSlot,
  type CorruptFilterState,
  type SearchStudioStatRow,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  customGearSearch,
  equippedList,
  equippedRemove,
  equippedSet,
  parseItemText,
  upgradeSearch,
} from '@/ipc/commands';
import type {
  ParsedItem,
  TradeFilterRow,
  UpgradeCandidate,
  UpgradeSearchOptions,
  UpgradeSearchResult,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  ITEM_CLASS_OPTIONS,
  SAMPLE_LEVELING_SWORD_TEXT,
  SORT_MODE_OPTIONS,
  convertToLiveSearch,
  emitHoverItemPreview,
  fmtEx,
  fmtNum,
  fmtPct,
  readClipboardSafe,
  runHideoutAction,
  runOpenExternal,
  runWhisperAction,
} from './shared';

type UpgradeMode = 'upgrade' | 'custom';

function inferSlotFromItem(item: ParsedItem): CanonicalSlot | null {
  const cls = item.item_class.toLowerCase();
  if (cls.includes('helm')) return 'Kask';
  if (cls.includes('body armour')) return 'Zırh';
  if (cls.includes('glove')) return 'Eldiven';
  if (cls.includes('boot')) return 'Çizme';
  if (cls.includes('amulet')) return 'Kolye';
  if (cls.includes('belt')) return 'Kemer';
  if (cls.includes('ring')) return 'Yüzük 1';
  if (cls.includes('jewel')) return 'Mücevher';
  if (cls.includes('life flask')) return 'Can Şişesi';
  if (cls.includes('mana flask')) return 'Mana Şişesi';
  if (cls.includes('charm')) return 'Tılsım 1';
  if (cls.includes('shield') || cls.includes('buckler') || cls.includes('targe') || cls.includes('foci') || cls.includes('focus') || cls.includes('quiver')) {
    return 'İkinci El';
  }
  if (
    cls.includes('bow') ||
    cls.includes('sword') ||
    cls.includes('mace') ||
    cls.includes('axe') ||
    cls.includes('staff') ||
    cls.includes('stave') ||
    cls.includes('wand') ||
    cls.includes('sceptre') ||
    cls.includes('spear') ||
    cls.includes('claw') ||
    cls.includes('dagger') ||
    cls.includes('flail') ||
    cls.includes('talisman')
  ) {
    return 'Silah (Ana El)';
  }
  return null;
}

function defaultClassForSlot(slot: CanonicalSlot): string {
  if (slot.startsWith('Silah')) return 'all weapons';
  if (slot.startsWith('İkinci El')) return 'Shields';
  if (slot === 'Kask') return 'Helmets';
  if (slot === 'Zırh') return 'Body Armours';
  if (slot === 'Eldiven') return 'Gloves';
  if (slot === 'Çizme') return 'Boots';
  if (slot === 'Kolye') return 'Amulets';
  if (slot === 'Kemer') return 'Belts';
  if (slot === 'Yüzük 1' || slot === 'Yüzük 2') return 'Rings';
  if (slot === 'Mücevher') return 'Jewels';
  if (slot === 'Can Şişesi') return 'Life Flasks';
  if (slot === 'Mana Şişesi') return 'Mana Flasks';
  if (slot.startsWith('Tılsım')) return 'Charms';
  return 'all weapons';
}

function studioRowsToTradeFilters(rows: ReadonlyArray<SearchStudioStatRow>): TradeFilterRow[] {
  return rows.map((r) => ({
    label: r.display,
    stat_id: r.stat_id,
    filter_kind: null,
    value: null,
    min_val: r.comparator === 'lt' || r.comparator === 'lte' ? null : r.min_val,
    max_val: r.comparator === 'lt' || r.comparator === 'lte' ? r.max_val ?? r.min_val : r.max_val,
    invert: false,
    enabled: true,
    origin_tag: r.tag || 'explicit',
    tier_tag: '',
    note: '',
    is_key_mod: false,
    is_low_value: false,
  }));
}

export function UpgradeTab() {
  const lang = useAppStore((s) => s.language);
  const config = useAppStore((s) => s.config);
  const league = config?.league;
  const equippedGear = useAppStore((s) => s.equippedGear);
  const setEquippedGear = useAppStore((s) => s.setEquippedGear);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const showToast = useAppStore((s) => s.showToast);

  const [mode, setMode] = useState<UpgradeMode>('upgrade');
  const [selectedSlot, setSelectedSlot] = useState<CanonicalSlot>('Silah (Ana El)');
  const [highlightedSlot, setHighlightedSlot] = useState<string | null>('Silah (Ana El)');

  // Search options
  const [maxBudget, setMaxBudget] = useState<number | null>(config?.upgrade_budget ?? 2);
  const [budgetCurrency, setBudgetCurrency] = useState<string>(config?.upgrade_budget_currency ?? 'divine');
  const [maxLevel, setMaxLevel] = useState<number | null>(config?.character_level ?? 0);
  const [minGainPct, setMinGainPct] = useState<number | null>(0);
  const [primaryMetric, setPrimaryMetric] = useState<string>('auto');
  const [sortMode, setSortMode] = useState<string>('best_in_budget');
  const [sameBaseOnly, setSameBaseOnly] = useState<boolean>(false);
  const [includeUniques, setIncludeUniques] = useState<boolean>(true);
  const [matchAllMods, setMatchAllMods] = useState<boolean>(true);
  const [instantOnly, setInstantOnly] = useState<boolean>(config?.instant_buyout_only ?? true);
  const [nameQuery, setNameQuery] = useState<string>('');
  const [rarityFilter, setRarityFilter] = useState<string>('any');
  const [itemClassOverride, setItemClassOverride] = useState<string>('all weapons');
  const [corruptState, setCorruptState] = useState<CorruptFilterState>('any');
  const [statRows, setStatRows] = useState<SearchStudioStatRow[]>([]);

  // Results
  const [searching, setSearching] = useState<boolean>(false);
  const [searchResult, setSearchResult] = useState<UpgradeSearchResult | null>(null);
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [confirmHideoutId, setConfirmHideoutId] = useState<string | null>(null);

  const slotMap = useMemo(() => new Map<string, ParsedItem>(equippedGear), [equippedGear]);
  const currentItem = slotMap.get(selectedSlot) ?? null;

  const selectedCandidate = useMemo(
    () => searchResult?.candidates.find((c) => c.listing.listing_id === selectedCandidateId) ?? null,
    [searchResult, selectedCandidateId],
  );

  const refreshEquipped = useCallback(async () => {
    try {
      const list = await equippedList();
      setEquippedGear(list);
    } catch {
      // Keep existing store state if backend refresh fails.
    }
  }, [setEquippedGear]);

  const handleSelectSlot = useCallback((slot: CanonicalSlot) => {
    setSelectedSlot(slot);
    setHighlightedSlot(slot);
    setItemClassOverride(defaultClassForSlot(slot));
  }, []);

  const handlePasteSlot = useCallback(
    async (slot: CanonicalSlot, weaponSet: 1 | 2 | 3) => {
      const clip = await readClipboardSafe();
      if (!clip) {
        showToast(t('app.upg.no_clip', undefined, lang), 'warning');
        return;
      }
      try {
        await parseItemText(clip);
        const [savedSlot, savedItem] = await equippedSet(clip, slot, weaponSet);
        await refreshEquipped();
        setSelectedSlot((savedSlot as CanonicalSlot) || slot);
        setHighlightedSlot(savedSlot || slot);
        showToast(
          t('app.upg.added_slot', { title: savedItem.name || savedItem.base_type, slot: savedSlot }, lang),
          'success',
        );
      } catch (err) {
        showToast(t('app.craft.parse_err', { err: String(err) }, lang), 'error');
      }
    },
    [refreshEquipped, lang, showToast],
  );

  const handleLoadSampleSword = useCallback(async () => {
    try {
      const [savedSlot, savedItem] = await equippedSet(SAMPLE_LEVELING_SWORD_TEXT, 'Silah (Ana El)', 1);
      await refreshEquipped();
      setSelectedSlot((savedSlot as CanonicalSlot) || 'Silah (Ana El)');
      setHighlightedSlot(savedSlot || 'Silah (Ana El)');
      showToast(t('app.upg.sample_loaded', undefined, lang), 'success');
      if (savedItem.base_type) {
        setItemClassOverride(savedItem.item_class || 'Two Hand Swords');
      }
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [refreshEquipped, lang, showToast]);

  const handleClearSlot = useCallback(
    async (slot: CanonicalSlot) => {
      try {
        await equippedRemove(slot);
        await refreshEquipped();
      } catch (err) {
        showToast(String(err), 'error');
      }
    },
    [refreshEquipped, showToast],
  );

  const handleRunSearch = useCallback(
    async (overrideMode?: UpgradeMode, overrideItem?: ParsedItem | null) => {
      const activeMode = overrideMode ?? mode;
      const itemToUpgrade = overrideItem !== undefined ? overrideItem : currentItem;

      if (activeMode === 'upgrade' && !itemToUpgrade) {
        showToast(t('dash.upg.need_gear', undefined, lang), 'warning');
        return;
      }

      const options: UpgradeSearchOptions = {
        max_budget: maxBudget ?? 0,
        budget_currency: budgetCurrency,
        max_level: maxLevel && maxLevel > 0 ? maxLevel : null,
        min_gain_pct: minGainPct ?? 0,
        primary_metric: primaryMetric,
        sort_mode: sortMode,
        instant_only: instantOnly,
        include_uniques: includeUniques,
        same_base_only: sameBaseOnly,
        name_query: nameQuery.trim(),
        search_mode: activeMode,
        item_class_override: activeMode === 'custom' ? itemClassOverride : '',
        rarity_filter: rarityFilter,
        match_all_mods: matchAllMods,
      };

      setSearching(true);
      try {
        const filters = studioRowsToTradeFilters(statRows);
        const res =
          activeMode === 'upgrade' && itemToUpgrade
            ? await upgradeSearch(itemToUpgrade, filters, options, league, true)
            : await customGearSearch(itemClassOverride, filters, options, league);
        setSearchResult(res);
        setSelectedCandidateId(res.candidates[0]?.listing.listing_id ?? null);
        if (res.error) {
          showToast(t('app.upg.search_err', { err: res.error }, lang), 'error');
        }
      } catch (err) {
        showToast(t('app.upg.search_err', { err: String(err) }, lang), 'error');
      } finally {
        setSearching(false);
      }
    },
    [
      mode,
      currentItem,
      maxBudget,
      budgetCurrency,
      maxLevel,
      minGainPct,
      primaryMetric,
      sortMode,
      instantOnly,
      includeUniques,
      sameBaseOnly,
      nameQuery,
      itemClassOverride,
      rarityFilter,
      matchAllMods,
      statRows,
      league,
      lang,
      showToast,
    ],
  );

  const candidateColumns = useMemo<ColumnDef<UpgradeCandidate, unknown>[]>(
    () => [
      {
        id: 'price',
        accessorFn: (row) => row.listing.exalted_value,
        header: t('dash.upg.col.price', undefined, lang),
        size: 98,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="text-right tabular-nums leading-tight">
            <div className="font-bold text-gold-bright">{fmtEx(row.original.listing.exalted_value)}</div>
            <div className="text-[9px] text-text-muted">
              {row.original.listing.original_amount} {row.original.listing.original_currency}
            </div>
          </div>
        ),
      },
      {
        id: 'score',
        accessorKey: 'score',
        header: 'Score',
        size: 68,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-pale tabular-nums">{fmtNum(row.original.score, 0)}</span>
        ),
      },
      {
        id: 'gain',
        accessorKey: 'primary_gain_pct',
        header: t('dash.upg.col.gain', undefined, lang),
        size: 76,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const g = row.original.primary_gain_pct;
          const cls =
            g === null
              ? 'text-text-muted'
              : g > 0
                ? 'text-status-success-text'
                : g < 0
                  ? 'text-status-error-text'
                  : 'text-text-secondary';
          return <span className={`font-bold tabular-nums ${cls}`}>{fmtPct(g)}</span>;
        },
      },
      {
        id: 'candidate',
        accessorFn: (row) => row.item.name || row.item.base_type,
        header: t('dash.upg.col.cand', undefined, lang),
        size: 190,
        cell: ({ row }) => (
          <div className="min-w-0">
            <div className="font-semibold text-text-primary truncate flex items-center gap-1.5">
              <span className="truncate">{row.original.item.name || row.original.item.base_type}</span>
              <VerdictPill verdict={row.original.verdict} label={row.original.verdict_label || undefined} />
            </div>
            <div className="text-[9px] text-text-muted truncate">
              {row.original.item.base_type} · iLv {row.original.item.item_level ?? '—'}
            </div>
          </div>
        ),
      },
      {
        id: 'primary',
        accessorKey: 'candidate_primary',
        header: t('dash.upg.col.primary', undefined, lang),
        size: 105,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="text-right tabular-nums leading-tight">
            <div className="font-semibold text-text-primary">
              {fmtNum(row.original.candidate_primary, 1)}
            </div>
            <div className="text-[9px] text-text-muted truncate">
              {row.original.primary_label}
            </div>
          </div>
        ),
      },
      {
        id: 'diff',
        enableSorting: false,
        header: t('dash.upg.col.diff', undefined, lang),
        size: 210,
        cell: ({ row }) => {
          const cand = row.original;
          const pros = cand.pros.slice(0, 2);
          const cons = cand.cons.slice(0, 1);
          return (
            <div className="flex flex-wrap items-center gap-1 min-w-0 overflow-hidden">
              {pros.map((p, idx) => (
                <span
                  key={`p-${idx}`}
                  className="px-1.5 py-0 rounded bg-status-success-bg border border-status-success-border/60 text-[9px] text-status-success-text truncate max-w-[120px]"
                >
                  +{p}
                </span>
              ))}
              {cons.map((c, idx) => (
                <span
                  key={`c-${idx}`}
                  className="px-1.5 py-0 rounded bg-status-error-bg border border-status-error-border/60 text-[9px] text-status-error-text truncate max-w-[120px]"
                >
                  -{c}
                </span>
              ))}
              {pros.length === 0 && cons.length === 0 ? (
                <span className="text-[10px] text-text-subtle">—</span>
              ) : null}
            </div>
          );
        },
      },
      {
        id: 'actions',
        enableSorting: false,
        header: t('dash.upg.col.actions', undefined, lang),
        size: 210,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => {
          const cand = row.original;
          const lst = cand.listing;
          const isConfirm = confirmHideoutId === lst.listing_id;
          return (
            <div className="flex items-center justify-end gap-1">
              <button
                type="button"
                title={t('overlay.tip.row_trade', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void runOpenExternal(lst.seller_url || searchResult?.trade_url || '', lang);
                }}
                className="px-1.5 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-0.5"
              >
                <ExternalLink size={10} />
                <span>{t('overlay.btn.row_trade', undefined, lang)}</span>
              </button>
              <button
                type="button"
                title={t('overlay.tip.row_hideout', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void runHideoutAction(lst, lang).then((status) => {
                    setConfirmHideoutId(status === 'confirm' ? lst.listing_id : null);
                  });
                }}
                className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold cursor-pointer inline-flex items-center gap-0.5 ${
                  isConfirm
                    ? 'border-status-warning-border bg-status-warning-bg text-status-warning-text'
                    : 'border-border-gold bg-gold-chip-bg text-gold-light hover:border-border-gold-bright'
                }`}
              >
                <Navigation size={10} />
                <span>
                  {isConfirm
                    ? t('overlay.btn.row_confirm', undefined, lang)
                    : t('overlay.btn.row_hideout', undefined, lang)}
                </span>
              </button>
              <button
                type="button"
                title={t('overlay.tip.row_whisper', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void runWhisperAction(lst, lang);
                }}
                className="px-1.5 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] text-text-secondary hover:border-border-hover cursor-pointer"
              >
                <MessageSquare size={10} />
              </button>
              <button
                type="button"
                title={t('dash.upg.live_search_tip', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void convertToLiveSearch(
                    {
                      label: cand.item.name || cand.item.base_type,
                      query_text: nameQuery.trim() || cand.item.base_type,
                      item_class: cand.item.item_class,
                      max_price: maxBudget ?? 0,
                      price_currency: budgetCurrency === 'divine' ? 'divine' : budgetCurrency === 'chaos' ? 'chaos' : 'exalted',
                      instant_only: instantOnly,
                      max_req_level: maxLevel ?? 0,
                    },
                    league,
                    lang,
                  );
                }}
                className="px-1.5 py-0.5 rounded border border-status-info/70 bg-status-info-bg text-[10px] text-status-info-text hover:brightness-110 cursor-pointer"
              >
                <Zap size={10} />
              </button>
            </div>
          );
        },
      },
    ],
    [lang, confirmHideoutId, searchResult?.trade_url, nameQuery, maxBudget, budgetCurrency, instantOnly, maxLevel, league],
  );

  return (
    <div className="flex flex-col h-full min-h-0">
      <ResizableSplit
        layoutKey="upgrade.split"
        direction="horizontal"
        className="h-full"
        panels={[
          {
            id: 'upgrade-paperdoll-pane',
            defaultSize: 32,
            minSize: 24,
            maxSize: 48,
            className: 'flex flex-col min-h-0 pr-1.5 gap-2 overflow-y-auto',
            content: (
              <div className="flex flex-col gap-2">
                <EquipmentPaperdoll
                  equipped={equippedGear}
                  selectedSlot={selectedSlot}
                  highlightedSlot={highlightedSlot}
                  onSelectSlot={handleSelectSlot}
                  onPasteSlot={(slot, ws) => void handlePasteSlot(slot, ws)}
                  onClearSlot={(slot) => void handleClearSlot(slot)}
                  onSearchUpgrade={(slot, item) => {
                    handleSelectSlot(slot);
                    if (item) {
                      setMode('upgrade');
                      void handleRunSearch('upgrade', item);
                    } else {
                      setMode('custom');
                    }
                  }}
                />

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void handlePasteSlot(selectedSlot, 1)}
                    className="flex-1 h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-primary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center justify-center gap-1"
                  >
                    <ClipboardPaste size={12} />
                    <span>{t('dash.upg.paste_btn', undefined, lang)}</span>
                  </button>
                  <button
                    type="button"
                    title={t('dash.upg.sample_tip', undefined, lang)}
                    onClick={() => void handleLoadSampleSword()}
                    className="h-7 px-2.5 rounded border border-border-gold bg-gold-chip-bg text-[11px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer"
                  >
                    {t('dash.upg.sample_btn', undefined, lang)}
                  </button>
                  {currentItem ? (
                    <button
                      type="button"
                      title={t('dash.upg.to_craft_tip', undefined, lang)}
                      onClick={() => setActiveTab(3)}
                      className="h-7 px-2.5 rounded border border-status-craft bg-status-craft-bg text-[11px] font-semibold text-status-craft-text hover:brightness-110 cursor-pointer inline-flex items-center gap-1"
                    >
                      <Wrench size={11} />
                      <span>{t('dash.upg.to_craft_btn', undefined, lang)}</span>
                    </button>
                  ) : null}
                </div>

                {selectedCandidate ? (
                  <div className="rounded-lg border border-border-gold-dim bg-bg-card p-2.5 space-y-1.5">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-gold-light">
                      {t('dash.upg.col.diff', undefined, lang)} · {selectedCandidate.item.name || selectedCandidate.item.base_type}
                    </div>
                    <div className="grid grid-cols-2 gap-1 text-[10px] tabular-nums">
                      {selectedCandidate.deltas.map((d, idx) => (
                        <div key={idx} className="flex items-center justify-between gap-1 px-1.5 py-0.5 rounded bg-bg-studio">
                          <span className="text-text-muted truncate">{d.label}</span>
                          <span className={d.delta > 0 ? 'text-status-success-text font-semibold' : d.delta < 0 ? 'text-status-error-text font-semibold' : 'text-text-secondary'}>
                            {d.delta > 0 ? '+' : ''}
                            {fmtNum(d.delta, 1)}
                            {d.unit}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ),
          },
          {
            id: 'upgrade-search-pane',
            defaultSize: 68,
            minSize: 45,
            className: 'flex flex-col min-h-0 pl-1.5 gap-2.5 overflow-y-auto',
            content: (
              <div className="flex flex-col gap-2.5 h-full min-h-0">
                {/* Mode switcher */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div
                    role="tablist"
                    aria-label={t('dash.tab.upgrade', undefined, lang)}
                    className="inline-flex items-center gap-1 p-0.5 rounded-md bg-bg-mode border border-border-default"
                  >
                    <button
                      type="button"
                      role="tab"
                      id="upg-mode-upgrade"
                      aria-selected={mode === 'upgrade'}
                      onClick={() => setMode('upgrade')}
                      className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer ${
                        mode === 'upgrade'
                          ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                          : 'border-transparent text-text-muted hover:text-text-primary'
                      }`}
                    >
                      {t('dash.upg.mode.upgrade', undefined, lang)}
                    </button>
                    <button
                      type="button"
                      role="tab"
                      id="upg-mode-custom"
                      aria-selected={mode === 'custom'}
                      onClick={() => setMode('custom')}
                      className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer ${
                        mode === 'custom'
                          ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                          : 'border-transparent text-text-muted hover:text-text-primary'
                      }`}
                    >
                      {t('dash.upg.mode.custom', undefined, lang)}
                    </button>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={searching}
                      onClick={() => void handleRunSearch()}
                      className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid disabled:opacity-60 cursor-pointer inline-flex items-center gap-1.5"
                    >
                      <Search size={12} strokeWidth={2.4} />
                      <span>
                        {searching
                          ? t('dash.upg.searching_btn', undefined, lang)
                          : mode === 'custom'
                            ? t('dash.upg.custom_search_btn', undefined, lang)
                            : t('dash.upg.search_btn', undefined, lang)}
                      </span>
                    </button>
                    {searchResult?.trade_url ? (
                      <button
                        type="button"
                        onClick={() => void runOpenExternal(searchResult.trade_url, lang)}
                        className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
                      >
                        {t('dash.upg.open_site_btn', undefined, lang)}
                      </button>
                    ) : null}
                  </div>
                </div>

                {/* Filters card */}
                <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2.5">
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 items-end">
                    <div className="space-y-1">
                      <label className="text-[10px] font-semibold text-text-muted">
                        {t('dash.upg.budget_lbl', undefined, lang)}
                      </label>
                      <div className="flex items-center gap-1">
                        <StepperNumberInput
                          value={maxBudget}
                          onChange={setMaxBudget}
                          min={0}
                          step={1}
                          precision={1}
                          className="flex-1"
                          aria-label={t('dash.upg.budget_lbl', undefined, lang)}
                        />
                        <select
                          aria-label="Currency"
                          value={budgetCurrency}
                          onChange={(e) => setBudgetCurrency(e.target.value)}
                          className="h-6 px-1.5 rounded border border-border-input bg-bg-input text-[10px] text-text-primary outline-none"
                        >
                          <option value="exalted_eq">{t('dash.upg.cur.ex_eq', undefined, lang)}</option>
                          <option value="exalted">{t('dash.upg.cur.ex_only', undefined, lang)}</option>
                          <option value="divine">{t('dash.upg.cur.div', undefined, lang)}</option>
                          <option value="chaos">{t('dash.upg.cur.chaos', undefined, lang)}</option>
                        </select>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-[10px] font-semibold text-text-muted">
                        {t('dash.upg.max_lvl_lbl', undefined, lang)}
                      </label>
                      <StepperNumberInput
                        value={maxLevel}
                        onChange={setMaxLevel}
                        min={0}
                        max={100}
                        step={1}
                        className="w-full"
                        aria-label={t('dash.upg.max_lvl_lbl', undefined, lang)}
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-[10px] font-semibold text-text-muted">
                        {t('dash.upg.sort_lbl', undefined, lang)}
                      </label>
                      <select
                        title={t('dash.upg.sort.tip', undefined, lang)}
                        value={sortMode}
                        onChange={(e) => setSortMode(e.target.value)}
                        className="w-full h-6 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary focus:border-border-gold-focus outline-none"
                      >
                        {SORT_MODE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {t(opt.labelKey, undefined, lang)}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <label className="text-[10px] font-semibold text-text-muted">
                        {t('dash.upg.rarity_lbl', undefined, lang)}
                      </label>
                      <select
                        value={rarityFilter}
                        onChange={(e) => setRarityFilter(e.target.value)}
                        className="w-full h-6 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary outline-none"
                      >
                        <option value="any">{t('dash.upg.rarity.any', undefined, lang)}</option>
                        <option value="nonunique">{t('dash.upg.rarity.nonunique', undefined, lang)}</option>
                        <option value="rare">{t('dash.upg.rarity.rare', undefined, lang)}</option>
                        <option value="magic">{t('dash.upg.rarity.magic', undefined, lang)}</option>
                        <option value="normal">{t('dash.upg.rarity.normal', undefined, lang)}</option>
                        <option value="unique">{t('dash.upg.rarity.unique', undefined, lang)}</option>
                      </select>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    {mode === 'upgrade' ? (
                      <>
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10px] font-semibold text-text-muted">
                            {t('dash.upg.metric_lbl', undefined, lang)}
                          </span>
                          <select
                            value={primaryMetric}
                            onChange={(e) => setPrimaryMetric(e.target.value)}
                            className="h-6 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary outline-none"
                          >
                            <option value="auto">{t('dash.upg.metric.auto', undefined, lang)}</option>
                            <option value="dps">{t('dash.upg.metric.dps', undefined, lang)}</option>
                            <option value="pdps">{t('dash.upg.metric.pdps', undefined, lang)}</option>
                            <option value="edps">{t('dash.upg.metric.edps', undefined, lang)}</option>
                            <option value="defence">{t('dash.upg.metric.defence', undefined, lang)}</option>
                            <option value="life_res">{t('dash.upg.metric.life_res', undefined, lang)}</option>
                          </select>
                        </div>

                        <div className="flex items-center gap-1.5">
                          <span className="text-[10px] font-semibold text-text-muted">
                            {t('dash.upg.min_gain_lbl', undefined, lang)}
                          </span>
                          <StepperNumberInput
                            value={minGainPct}
                            onChange={setMinGainPct}
                            min={-50}
                            max={500}
                            step={5}
                            suffix="%"
                            aria-label="Min gain"
                          />
                        </div>
                      </>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <span className="text-[10px] font-semibold text-text-muted">
                          {t('dash.upg.class_lbl', undefined, lang)}
                        </span>
                        <select
                          value={itemClassOverride}
                          onChange={(e) => setItemClassOverride(e.target.value)}
                          className="h-6 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary outline-none"
                        >
                          {ITEM_CLASS_OPTIONS.map((cls) => (
                            <option key={cls.value} value={cls.value}>
                              {t(cls.labelKey, undefined, lang)}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}

                    <label className="inline-flex items-center gap-1 text-[11px] text-text-secondary cursor-pointer">
                      <input
                        type="checkbox"
                        checked={instantOnly}
                        onChange={(e) => setInstantOnly(e.target.checked)}
                        className="accent-gold-mid"
                      />
                      <span>{t('dash.upg.instant_chk', undefined, lang)}</span>
                    </label>
                    <label className="inline-flex items-center gap-1 text-[11px] text-text-secondary cursor-pointer">
                      <input
                        type="checkbox"
                        checked={sameBaseOnly}
                        onChange={(e) => setSameBaseOnly(e.target.checked)}
                        className="accent-gold-mid"
                      />
                      <span>{t('dash.upg.same_base_chk', undefined, lang)}</span>
                    </label>
                    <label className="inline-flex items-center gap-1 text-[11px] text-text-secondary cursor-pointer">
                      <input
                        type="checkbox"
                        checked={includeUniques}
                        onChange={(e) => setIncludeUniques(e.target.checked)}
                        className="accent-gold-mid"
                      />
                      <span>{t('dash.upg.uniques_chk', undefined, lang)}</span>
                    </label>
                    <label className="inline-flex items-center gap-1 text-[11px] text-text-secondary cursor-pointer">
                      <input
                        type="checkbox"
                        checked={matchAllMods}
                        onChange={(e) => setMatchAllMods(e.target.checked)}
                        className="accent-gold-mid"
                      />
                      <span>{t('overlay.chip.match_all', undefined, lang)}</span>
                    </label>
                  </div>

                  {mode === 'upgrade' ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={nameQuery}
                        placeholder={t('dash.upg.name_ph', undefined, lang)}
                        onChange={(e) => setNameQuery(e.target.value)}
                        className="flex-1 h-7 px-2.5 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
                      />
                      {currentItem?.base_type ? (
                        <button
                          type="button"
                          title={t('dash.upg.fill_base_tip', undefined, lang)}
                          onClick={() => setNameQuery(currentItem.base_type)}
                          className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
                        >
                          {t('dash.upg.fill_base_btn', undefined, lang)}
                        </button>
                      ) : null}
                    </div>
                  ) : (
                    <SearchStudio
                      itemClass={itemClassOverride}
                      rarity={rarityFilter === 'any' ? '' : rarityFilter}
                      nameQuery={nameQuery}
                      onNameQueryChange={setNameQuery}
                      corruptState={corruptState}
                      onCorruptStateChange={setCorruptState}
                      statRows={statRows}
                      onStatRowsChange={setStatRows}
                      onSearch={() => void handleRunSearch('custom')}
                      searchLabel={t('dash.upg.custom_search_btn', undefined, lang)}
                      compact
                      idPrefix="upgrade-custom"
                    />
                  )}
                </section>

                {searchResult?.warning ? <StatusBanner kind="warning" message={searchResult.warning} /> : null}
                {searchResult?.error ? <StatusBanner kind="error" message={searchResult.error} /> : null}

                {searchResult ? (
                  <div className="text-[11px] text-text-muted tabular-nums">
                    {mode === 'custom'
                      ? t('dash.upg.found_custom', { total: searchResult.total, cand: searchResult.candidates.length }, lang)
                      : t(
                          'dash.upg.found',
                          {
                            total: searchResult.total,
                            cand: searchResult.candidates.length,
                            better: searchResult.candidates.filter((c) => (c.primary_gain_pct ?? 0) > 0).length,
                          },
                          lang,
                        )}
                  </div>
                ) : null}

                <ResizableTable
                  data={searchResult?.candidates ?? []}
                  columns={candidateColumns}
                  layoutKey="upgrade.candidates"
                  getRowId={(r) => r.listing.listing_id}
                  selectedRowId={selectedCandidateId}
                  onRowClick={(cand) => {
                    setSelectedCandidateId(cand.listing.listing_id);
                    const inferred = inferSlotFromItem(cand.item);
                    setHighlightedSlot(inferred ?? selectedSlot);
                  }}
                  onRowHoverItem={(cand, rect) =>
                    emitHoverItemPreview(
                      cand?.item ?? null,
                      rect,
                      cand?.listing ?? null,
                      cand ? inferSlotFromItem(cand.item) ?? selectedSlot : undefined,
                    )
                  }
                  estimateRowHeight={42}
                  maxHeight="100%"
                  showResetButton
                  emptyState={t('dash.upg.diff_default', undefined, lang)}
                  className="flex-1 min-h-[240px]"
                />
              </div>
            ),
          },
        ]}
      />
    </div>
  );
}

export default UpgradeTab;
