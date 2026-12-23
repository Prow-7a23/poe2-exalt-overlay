import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  ExternalLink,
  MessageSquare,
  Pin,
  Play,
  Radio,
  RotateCcw,
  Search,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  X,
  Zap,
} from 'lucide-react';
import {
  CorruptToggle,
  SearchStudio,
  StepperNumberInput,
  stripSuggestionSuffix,
  type CorruptFilterState,
  type SearchStudioStatRow,
  type UniqueRollFilterValue,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  getUniqueStatOptions,
  hideItemPreview,
  hideWindow,
  liveBuildQuery,
  liveClearHits,
  liveListWatches,
  liveStartWatch,
  liveStopAll,
  liveStopWatch,
  openExternalUrl,
  saveConfig,
  setAlwaysOnTop,
  showItemPreview,
} from '@/ipc/commands';
import type {
  JsonObject,
  LiveHitRecord,
  LiveSearchFilterSpec,
  LiveWatchState,
  TradeListing,
  UniqueStatOption,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  formatExValue,
  formatListingPrice,
  formatUnixClock,
  performHideoutAction,
  performWhisperAction,
  resolveWatchStatus,
} from './windowHelpers';

const ITEM_CLASS_OPTIONS: ReadonlyArray<{ value: string; labelKey: string }> = [
  { value: '', labelKey: 'live.flt.cat_all' },
  { value: 'Bows', labelKey: 'dash.upg.cls.bows' },
  { value: 'Crossbows', labelKey: 'dash.upg.cls.crossbows' },
  { value: 'One Hand Swords', labelKey: 'dash.upg.cls.one_swords' },
  { value: 'Two Hand Swords', labelKey: 'dash.upg.cls.two_swords' },
  { value: 'Quarterstaves', labelKey: 'dash.upg.cls.quarterstaves' },
  { value: 'Wands', labelKey: 'dash.upg.cls.wands' },
  { value: 'Sceptres', labelKey: 'dash.upg.cls.sceptres' },
  { value: 'Staves', labelKey: 'dash.upg.cls.staves' },
  { value: 'Body Armours', labelKey: 'dash.upg.cls.body_armours' },
  { value: 'Helmets', labelKey: 'dash.upg.cls.helmets' },
  { value: 'Gloves', labelKey: 'dash.upg.cls.gloves' },
  { value: 'Boots', labelKey: 'dash.upg.cls.boots' },
  { value: 'Amulets', labelKey: 'dash.upg.cls.amulets' },
  { value: 'Rings', labelKey: 'dash.upg.cls.rings' },
  { value: 'Belts', labelKey: 'dash.upg.cls.belts' },
  { value: 'Jewels', labelKey: 'dash.upg.cls.jewels' },
];

const CURRENCY_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: 'exalted', label: 'Exalted' },
  { value: 'divine', label: 'Divine' },
  { value: 'chaos', label: 'Chaos' },
  { value: 'regal', label: 'Regal' },
  { value: 'alchemy', label: 'Alchemy' },
  { value: 'vaal', label: 'Vaal' },
];

export function LiveSearchWindow() {
  const config = useAppStore((s) => s.config);
  const setConfig = useAppStore((s) => s.setConfig);
  const quotes = useAppStore((s) => s.quotes);
  const liveWatches = useAppStore((s) => s.liveWatches);
  const setLiveWatches = useAppStore((s) => s.setLiveWatches);
  const liveHits = useAppStore((s) => s.liveHits);
  const clearLiveHitsLocal = useAppStore((s) => s.clearLiveHitsLocal);
  const markLiveHitsRead = useAppStore((s) => s.markLiveHitsRead);
  const liveStatuses = useAppStore((s) => s.liveStatuses);
  const showToast = useAppStore((s) => s.showToast);

  const [pinned, setPinned] = useState(false);
  const [soundEnabled, setSoundEnabled] = useState<boolean>(config?.alerts_enabled ?? true);
  const hoveredListingIdRef = useRef<string | null>(null);

  // Filter Studio state
  const [nameQuery, setNameQuery] = useState('');
  const [nameDropdownOpen, setNameDropdownOpen] = useState(false);
  const [itemClass, setItemClass] = useState('');
  const [rarity, setRarity] = useState('');
  const [corruptState, setCorruptState] = useState<CorruptFilterState>('any');
  const [instantOnly, setInstantOnly] = useState<boolean>(config?.instant_buyout_only ?? true);
  const [hideAboveCap, setHideAboveCap] = useState(true);
  const [minPrice, setMinPrice] = useState<number | null>(null);
  const [maxPrice, setMaxPrice] = useState<number | null>(null);
  const [priceCurrency, setPriceCurrency] = useState('exalted');
  const [minIlvl, setMinIlvl] = useState<number | null>(null);
  const [maxIlvl, setMaxIlvl] = useState<number | null>(null);
  const [statRows, setStatRows] = useState<SearchStudioStatRow[]>([]);
  const [uniqueOptions, setUniqueOptions] = useState<UniqueStatOption[]>([]);
  const [uniqueRollValues, setUniqueRollValues] = useState<Record<string, UniqueRollFilterValue>>({});
  const [starting, setStarting] = useState(false);
  const [collapsedWatches, setCollapsedWatches] = useState<Record<string, boolean>>({});
  const [clearedWatchIds, setClearedWatchIds] = useState<Record<string, number>>({});

  useEffect(() => {
    const clearPreview = () => {
      hoveredListingIdRef.current = null;
      void hideItemPreview().catch(() => undefined);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        clearPreview();
      }
    };
    window.addEventListener('blur', clearPreview);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('blur', clearPreview);
      window.removeEventListener('keydown', onKeyDown);
      clearPreview();
    };
  }, []);

  useEffect(() => {
    if (config?.alerts_enabled !== undefined) {
      setSoundEnabled(config.alerts_enabled);
    }
  }, [config?.alerts_enabled]);

  // Initial watch sync & clear unread counter when viewing live-search window.
  useEffect(() => {
    markLiveHitsRead();
    let active = true;
    void liveListWatches()
      .then((list) => {
        if (active) setLiveWatches(list);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [markLiveHitsRead, setLiveWatches]);

  // Load unique roll filter bar options when name/rarity indicates a unique item.
  useEffect(() => {
    const cleanName = stripSuggestionSuffix(nameQuery);
    if (!cleanName || (rarity && rarity !== 'unique' && rarity !== '')) {
      setUniqueOptions([]);
      return;
    }
    let active = true;
    void getUniqueStatOptions(cleanName, null)
      .then((opts) => {
        if (active) setUniqueOptions(opts);
      })
      .catch(() => {
        if (active) setUniqueOptions([]);
      });
    return () => {
      active = false;
    };
  }, [nameQuery, rarity]);

  const nameSuggestions = useMemo(
    () =>
      quotes.map((q) =>
        q.base_type && q.base_type !== q.name ? `${q.name} [${q.base_type}]` : q.name,
      ),
    [quotes],
  );

  const filteredSuggestions = useMemo(() => {
    const q = stripSuggestionSuffix(nameQuery).toLowerCase();
    return nameSuggestions.filter((entry) => !q || entry.toLowerCase().includes(q)).slice(0, 10);
  }, [nameSuggestions, nameQuery]);

  const handleTogglePin = () => {
    const next = !pinned;
    setPinned(next);
    void setAlwaysOnTop('live-search', next).catch(() => undefined);
  };

  const handleToggleSound = () => {
    const next = !soundEnabled;
    setSoundEnabled(next);
    void saveConfig({ alerts_enabled: next })
      .then((updated) => setConfig(updated))
      .catch(() => undefined);
  };

  const buildFilterSpec = useCallback((): LiveSearchFilterSpec => {
    const combinedStats = statRows.map((r) => ({
      stat_id: r.stat_id,
      min_val: r.min_val,
      max_val: r.max_val,
      display: r.display,
    }));

    for (const val of Object.values(uniqueRollValues)) {
      if (val.min_val === null && val.max_val === null) continue;
      if (combinedStats.some((s) => s.stat_id === val.stat_id)) continue;
      combinedStats.push({
        stat_id: val.stat_id,
        min_val: val.min_val,
        max_val: val.max_val,
        display: val.stat_id,
      });
    }

    const preserved: JsonObject = {};
    if (maxIlvl !== null && maxIlvl > 0) {
      preserved['max_ilvl'] = maxIlvl;
    }

    return {
      query_text: stripSuggestionSuffix(nameQuery),
      item_class: itemClass,
      rarity,
      min_price: minPrice ?? 0,
      max_price: maxPrice ?? 0,
      price_currency: priceCurrency,
      instant_only: instantOnly,
      hide_above_cap: hideAboveCap,
      min_ilvl: minIlvl ?? 0,
      max_req_level: 0,
      min_dps: 0,
      corrupt_state: corruptState,
      stats: combinedStats,
      preserved_filters: preserved,
    };
  }, [
    nameQuery,
    itemClass,
    rarity,
    minPrice,
    maxPrice,
    priceCurrency,
    instantOnly,
    hideAboveCap,
    minIlvl,
    maxIlvl,
    corruptState,
    statRows,
    uniqueRollValues,
  ]);

  const handleStartWatch = async () => {
    setStarting(true);
    try {
      const spec = buildFilterSpec();
      const payload = await liveBuildQuery(spec);
      const watchId = `watch-${Date.now()}`;
      const priceTag =
        spec.min_price > 0 || spec.max_price > 0
          ? ` ${spec.min_price || 0}–${spec.max_price || '∞'} ${spec.price_currency}`
          : '';
      const label = `${spec.query_text || spec.item_class || t('live.flt.cat_all')}${priceTag}`.trim();
      await liveStartWatch({
        watch_id: watchId,
        label,
        league: config?.league,
        payload,
        hide_above_cap: spec.hide_above_cap,
      });
      const updated = await liveListWatches().catch(() => liveWatches);
      setLiveWatches(updated);
      showToast(t('app.live.started'), 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    } finally {
      setStarting(false);
    }
  };

  const handleInstantBrowserSearch = () => {
    const clean = stripSuggestionSuffix(nameQuery);
    const league = encodeURIComponent(config?.league || 'Standard');
    const url = clean
      ? `https://www.pathofexile.com/trade2/search/poe2/${league}?q=${encodeURIComponent(clean)}`
      : `https://www.pathofexile.com/trade2/search/poe2/${league}`;
    void openExternalUrl(url);
  };

  const handleClearFilters = () => {
    setNameQuery('');
    setItemClass('');
    setRarity('');
    setCorruptState('any');
    setMinPrice(null);
    setMaxPrice(null);
    setMinIlvl(null);
    setMaxIlvl(null);
    setStatRows([]);
    setUniqueRollValues({});
  };

  const handleStopWatch = async (watchId: string) => {
    try {
      await liveStopWatch(watchId);
      const updated = await liveListWatches().catch(() =>
        liveWatches.filter((w) => w.watch_id !== watchId),
      );
      setLiveWatches(updated);
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  };

  const handleStopAll = async () => {
    try {
      await liveStopAll();
      setLiveWatches([]);
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  };

  const handleClearWatchHits = async (watchId: string) => {
    await liveClearHits(watchId).catch(() => undefined);
    setClearedWatchIds((prev) => ({ ...prev, [watchId]: Date.now() / 1000 }));
  };

  const handleClearAllHits = async () => {
    await liveClearHits(null).catch(() => undefined);
    clearLiveHitsLocal();
    setClearedWatchIds({});
  };

  const handleHoverListing = (listing: TradeListing | null) => {
    if (!listing?.parsed_item) {
      if (hoveredListingIdRef.current !== null) {
        hoveredListingIdRef.current = null;
        void hideItemPreview().catch(() => undefined);
      }
      return;
    }
    if (hoveredListingIdRef.current === listing.listing_id) {
      return;
    }
    hoveredListingIdRef.current = listing.listing_id;
    void showItemPreview({
      item: listing.parsed_item,
      listing,
      visible: true,
    }).catch(() => undefined);
  };

  const latestHit: LiveHitRecord | null = liveHits[0] ?? null;

  const hitsByWatch = useMemo(() => {
    const map = new Map<string, LiveHitRecord[]>();
    for (const hit of liveHits) {
      const clearedAt = clearedWatchIds[hit.watch_id] ?? 0;
      if (hit.received_at <= clearedAt) continue;
      const arr = map.get(hit.watch_id) ?? [];
      arr.push(hit);
      map.set(hit.watch_id, arr);
    }
    return map;
  }, [liveHits, clearedWatchIds]);

  const totalDisplayedHits = useMemo(() => {
    let total = 0;
    for (const watch of liveWatches) {
      const liveArr = hitsByWatch.get(watch.watch_id) ?? [];
      total += Math.max(liveArr.length, clearedWatchIds[watch.watch_id] ? 0 : watch.listings.length);
    }
    return Math.max(total, liveHits.length);
  }, [liveWatches, hitsByWatch, clearedWatchIds, liveHits.length]);

  const updateUniqueRoll = (statId: string, patch: Partial<UniqueRollFilterValue>) => {
    const prev = uniqueRollValues[statId] ?? { stat_id: statId, min_val: null, max_val: null };
    setUniqueRollValues((cur) => ({
      ...cur,
      [statId]: { ...prev, ...patch },
    }));
  };

  const renderQuerySummary = (watch: LiveWatchState): string => {
    const parts: string[] = [];
    if (watch.cap_exalted > 0) parts.push(`≤ ${formatExValue(watch.cap_exalted, 'Ex')}`);
    if (watch.min_exalted > 0) parts.push(`≥ ${formatExValue(watch.min_exalted, 'Ex')}`);
    if (watch.league) parts.push(watch.league);
    return parts.join(' · ') || watch.query_id || watch.watch_id;
  };

  return (
    <div className="h-screen w-full flex flex-col bg-bg-void text-text-primary overflow-hidden">
      {/* Top Toolbar */}
      <header className="shrink-0 flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 bg-bg-header border-b border-border-gold-dim select-none">
        <div
          data-tauri-drag-region
          className="flex items-center gap-2 min-w-0 cursor-grab active:cursor-grabbing"
        >
          <Radio size={15} className="text-gold-bright shrink-0 pointer-events-none" />
          <h1 className="text-xs font-bold tracking-wide text-gold-bright truncate pointer-events-none">
            {t('live.title')}
          </h1>
          <span className="px-2 py-0.5 rounded-full bg-bg-mode border border-border-default text-[10px] font-semibold text-text-secondary tabular-nums whitespace-nowrap pointer-events-none">
            {t('live.watch.summary', { watches: liveWatches.length, count: totalDisplayedHits })}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {/* Unmistakable Active/Passive Always-on-Top Pill */}
          <button
            type="button"
            aria-pressed={pinned}
            onClick={handleTogglePin}
            className={`h-7 px-2.5 rounded-full border text-[10px] font-bold cursor-pointer transition-all inline-flex items-center gap-1.5 ${
              pinned
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright shadow-[0_0_10px_rgba(230,184,76,0.22)]'
                : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
            }`}
          >
            <Pin size={11} />
            <span>{t('live.btn.pin')}</span>
            <span
              className={`px-1 rounded text-[9px] uppercase ${
                pinned ? 'bg-gold-button text-text-inverse' : 'bg-bg-mode text-text-subtle'
              }`}
            >
              {pinned ? t('live.toggle.on') : t('live.toggle.off')}
            </span>
          </button>

          {/* Unmistakable Active/Passive Alert Sound Pill */}
          <button
            type="button"
            aria-pressed={soundEnabled}
            onClick={handleToggleSound}
            className={`h-7 px-2.5 rounded-full border text-[10px] font-bold cursor-pointer transition-all inline-flex items-center gap-1.5 ${
              soundEnabled
                ? 'bg-status-success-bg border-status-success-border text-status-success-bright'
                : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
            }`}
          >
            {soundEnabled ? <Volume2 size={11} /> : <VolumeX size={11} />}
            <span>{t('live.btn.sound')}</span>
            <span
              className={`px-1 rounded text-[9px] uppercase ${
                soundEnabled
                  ? 'bg-status-success text-text-inverse'
                  : 'bg-bg-mode text-text-subtle'
              }`}
            >
              {soundEnabled ? t('live.toggle.on') : t('live.toggle.off')}
            </span>
          </button>

          <button
            type="button"
            title={t('live.tip.clear')}
            onClick={() => void handleClearAllHits()}
            className="h-7 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-text-primary hover:bg-bg-elevated cursor-pointer inline-flex items-center gap-1"
          >
            <Trash2 size={11} />
            <span>{t('live.btn.clear')}</span>
          </button>

          <button
            type="button"
            title={t('overlay.close_tip')}
            aria-label={t('overlay.close_tip')}
            onClick={() => void hideWindow('live-search')}
            className="h-7 w-7 rounded border border-border-default bg-bg-chip text-text-muted hover:text-status-error-text hover:bg-status-error-bg hover:border-status-error-border inline-flex items-center justify-center cursor-pointer"
          >
            <X size={13} />
          </button>
        </div>
      </header>

      {/* Quick-Snipe Latest Hit Banner */}
      {latestHit ? (
        <div
          onMouseEnter={() => handleHoverListing(latestHit.listing)}
          onMouseLeave={() => handleHoverListing(null)}
          className="shrink-0 px-3.5 py-2 bg-gradient-to-r from-gold-bg via-bg-gold-card to-bg-overlay border-b border-border-gold-focus/70 flex flex-wrap items-center justify-between gap-2"
        >
          <div className="flex items-center gap-2 min-w-0">
            <span className="px-1.5 py-0.5 rounded bg-gold-button text-text-inverse text-[9px] font-extrabold uppercase tracking-wider shrink-0 inline-flex items-center gap-1">
              <Zap size={9} />
              {t('live.snipe.prefix')}
            </span>
            <span className="text-xs font-bold text-gold-pale truncate">
              {latestHit.listing.item_name || latestHit.listing.parsed_item?.name || t('overlay.item_fallback')}
            </span>
            <span className="text-xs font-bold text-gold-bright tabular-nums shrink-0">
              {formatListingPrice(latestHit.listing)}
            </span>
            <span className="text-[11px] text-text-muted truncate">
              · {latestHit.listing.seller || t('trade.unknown_seller')}
            </span>
          </div>

          <div className="flex items-center gap-1.5 shrink-0" data-is-action="true">
            <button
              type="button"
              onClick={() => void performHideoutAction(latestHit.listing, showToast)}
              className="h-6 px-2.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[10px] font-extrabold hover:bg-gold-mid cursor-pointer"
            >
              {t('live.snipe.hideout')}
            </button>
            <button
              type="button"
              onClick={() => void performWhisperAction(latestHit.listing, showToast)}
              className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-primary hover:bg-bg-elevated cursor-pointer inline-flex items-center gap-1"
            >
              <MessageSquare size={10} />
              <span>{t('overlay.btn.row_whisper')}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                if (latestHit.listing.seller_url) {
                  void openExternalUrl(latestHit.listing.seller_url);
                }
              }}
              className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
            >
              <ExternalLink size={10} />
              <span>{t('overlay.btn.row_trade')}</span>
            </button>
          </div>
        </div>
      ) : null}

      {/* Scrollable Body */}
      <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
        {/* 3-Row Responsive Filter Studio */}
        <section className="rounded-lg border border-border-default bg-bg-overlay p-3 space-y-2.5">
          {/* Row 1: Item/Base/Category + Rarity + CorruptToggle + Instant Buyout */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search
                size={13}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted"
              />
              <input
                type="text"
                value={nameQuery}
                placeholder={t('live.flt.name_ph')}
                onFocus={() => setNameDropdownOpen(true)}
                onBlur={() => setTimeout(() => setNameDropdownOpen(false), 120)}
                onChange={(e) => {
                  setNameQuery(e.target.value);
                  setNameDropdownOpen(true);
                }}
                className="w-full h-7 pl-8 pr-7 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
              />
              {nameQuery ? (
                <button
                  type="button"
                  aria-label={t('live.flt.clear_flt')}
                  onClick={() => setNameQuery('')}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 text-text-muted hover:text-text-primary cursor-pointer"
                >
                  <X size={12} />
                </button>
              ) : null}

              {nameDropdownOpen && filteredSuggestions.length > 0 ? (
                <ul
                  role="listbox"
                  className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-y-auto rounded-md border border-border-gold-dim bg-bg-elevated shadow-2xl py-1"
                >
                  {filteredSuggestions.map((entry) => (
                    <li key={entry}>
                      <button
                        type="button"
                        onMouseDown={(e) => {
                          e.preventDefault();
                          setNameQuery(stripSuggestionSuffix(entry));
                          setNameDropdownOpen(false);
                        }}
                        className="w-full px-3 py-1.5 text-left text-[11px] text-text-primary hover:bg-gold-chip-bg hover:text-gold-bright cursor-pointer"
                      >
                        {entry}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>

            <select
              aria-label="Category"
              value={itemClass}
              onChange={(e) => setItemClass(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary focus:border-border-gold-focus outline-none cursor-pointer"
            >
              {ITEM_CLASS_OPTIONS.map((opt) => (
                <option key={opt.value || 'all'} value={opt.value}>
                  {t(opt.labelKey)}
                </option>
              ))}
            </select>

            <select
              aria-label="Rarity"
              value={rarity}
              onChange={(e) => setRarity(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary focus:border-border-gold-focus outline-none cursor-pointer"
            >
              <option value="">{t('live.flt.rarity_all')}</option>
              <option value="unique">{t('live.flt.rarity_unique')}</option>
              <option value="rare">{t('live.flt.rarity_rare')}</option>
              <option value="magic">{t('live.flt.rarity_magic')}</option>
              <option value="normal">{t('live.flt.rarity_normal')}</option>
              <option value="nonunique">{t('live.flt.rarity_nonunique')}</option>
            </select>

            <CorruptToggle value={corruptState} onChange={setCorruptState} id="live-corrupt" />

            <button
              type="button"
              aria-pressed={instantOnly}
              onClick={() => setInstantOnly((v) => !v)}
              className={`h-7 px-2.5 rounded border text-[11px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
                instantOnly
                  ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                  : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
              }`}
            >
              <Zap size={11} />
              <span>{t('live.flt.instant')}</span>
            </button>
          </div>

          {/* Row 2: Buyout Price Min-Max + Currency + Item Level Min-Max + Unique Roll Bar */}
          <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-border-subtle">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase tracking-wider text-text-muted">
                {t('live.flt.price_lbl')}
              </span>
              <StepperNumberInput
                value={minPrice}
                min={0}
                onChange={setMinPrice}
                placeholder={t('live.flt.min_ph')}
                aria-label="Min price"
                clearable
              />
              <span className="text-text-subtle text-[11px]">–</span>
              <StepperNumberInput
                value={maxPrice}
                min={0}
                onChange={setMaxPrice}
                placeholder={t('live.flt.max_ph')}
                aria-label="Max price"
                clearable
              />
              <select
                aria-label="Price currency"
                value={priceCurrency}
                onChange={(e) => setPriceCurrency(e.target.value)}
                className="h-6 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary focus:border-border-gold-focus outline-none cursor-pointer"
              >
                {CURRENCY_OPTIONS.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-bold uppercase tracking-wider text-text-muted">
                {t('live.flt.ilvl_min')}
              </span>
              <StepperNumberInput
                value={minIlvl}
                min={0}
                max={100}
                onChange={setMinIlvl}
                placeholder={t('live.flt.min_ph')}
                aria-label="Min iLvl"
                clearable
              />
              <span className="text-text-subtle text-[11px]">–</span>
              <StepperNumberInput
                value={maxIlvl}
                min={0}
                max={100}
                onChange={setMaxIlvl}
                placeholder={t('live.flt.max_ph')}
                aria-label="Max iLvl"
                clearable
              />
            </div>

            <label
              className="inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer ml-auto"
              title={t('live.flt.hide_over_tip')}
            >
              <input
                type="checkbox"
                checked={hideAboveCap}
                onChange={(e) => setHideAboveCap(e.target.checked)}
                className="accent-[#e6b84c] cursor-pointer"
              />
              <span>{t('live.flt.hide_over')}</span>
            </label>
          </div>

          {uniqueOptions.length > 0 ? (
            <div className="pt-2 border-t border-rarity-unique-border/40 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider text-rarity-unique">
                  {t('dash.mkt.roll.toggle_count', { n: uniqueOptions.length })}
                </span>
                {Object.keys(uniqueRollValues).length > 0 ? (
                  <button
                    type="button"
                    onClick={() => setUniqueRollValues({})}
                    className="text-[10px] font-semibold text-text-muted hover:text-gold-bright cursor-pointer"
                  >
                    {t('dash.mkt.roll.clear')}
                  </button>
                ) : null}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
                {uniqueOptions.map((opt) => {
                  const cur = uniqueRollValues[opt.stat_id];
                  return (
                    <div
                      key={opt.stat_id}
                      className="flex flex-wrap items-center gap-1.5 px-2 py-1 rounded border border-rarity-unique-border/60 bg-rarity-unique-bg/30"
                    >
                      <span className="flex-1 min-w-[120px] text-[10px] font-medium text-text-primary truncate">
                        {opt.label}
                      </span>
                      <StepperNumberInput
                        value={cur?.min_val ?? null}
                        onChange={(min_val) => updateUniqueRoll(opt.stat_id, { min_val })}
                        placeholder={t('live.flt.min_ph')}
                        aria-label={`${opt.label} min`}
                        clearable
                      />
                      <StepperNumberInput
                        value={cur?.max_val ?? null}
                        onChange={(max_val) => updateUniqueRoll(opt.stat_id, { max_val })}
                        placeholder={t('live.flt.max_ph')}
                        aria-label={`${opt.label} max`}
                        clearable
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          {/* Row 3: Shared SearchStudio stat rows + Start Watch / Instant Search / Clear */}
          <div className="space-y-2">
            <SearchStudio
              compact
              idPrefix="live-studio"
              itemClass={itemClass}
              rarity={rarity}
              uniqueName={rarity === 'unique' ? stripSuggestionSuffix(nameQuery) : ''}
              nameQuery={nameQuery}
              onNameQueryChange={(next) => setNameQuery(stripSuggestionSuffix(next))}
              nameSuggestions={nameSuggestions}
              showCorruptToggle={false}
              statRows={statRows}
              onStatRowsChange={setStatRows}
            />

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={starting}
                  onClick={() => void handleStartWatch()}
                  className="h-7 px-3.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer disabled:opacity-50 inline-flex items-center gap-1.5"
                >
                  <Play size={12} fill="currentColor" />
                  <span>{starting ? t('live.status.connecting') : t('live.flt.apply')}</span>
                </button>

                <button
                  type="button"
                  onClick={handleInstantBrowserSearch}
                  className="h-7 px-3 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer inline-flex items-center gap-1"
                >
                  <ExternalLink size={11} />
                  <span>{t('live.btn.browser')}</span>
                </button>
              </div>

              <button
                type="button"
                onClick={handleClearFilters}
                className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-muted hover:text-text-primary cursor-pointer inline-flex items-center gap-1"
              >
                <RotateCcw size={11} />
                <span>{t('live.flt.clear_flt')}</span>
              </button>
            </div>
          </div>
        </section>

        {/* Active Multi-Watch Panel */}
        <section className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
              {t('dash.watcher.rules_hdr')} ({liveWatches.length})
            </h2>
            {liveWatches.length > 0 ? (
              <button
                type="button"
                onClick={() => void handleStopAll()}
                className="h-6 px-2.5 rounded border border-status-error-border bg-status-error-bg text-[10px] font-bold text-status-error-text hover:brightness-110 cursor-pointer inline-flex items-center gap-1"
              >
                <Square size={10} fill="currentColor" />
                <span>{t('live.btn.stop')} ({liveWatches.length})</span>
              </button>
            ) : null}
          </div>

          {liveWatches.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border-default bg-bg-card/50 py-10 px-4 text-center text-xs text-text-muted">
              {t('live.empty_watches')}
            </div>
          ) : (
            <div className="space-y-2">
              {liveWatches.map((watch) => {
                const statusEv = liveStatuses[watch.watch_id];
                const pres = resolveWatchStatus(
                  watch.status,
                  statusEv?.status,
                  watch.connected,
                  watch.auth_ok,
                );
                const isCollapsed = Boolean(collapsedWatches[watch.watch_id]);
                const clearedAt = clearedWatchIds[watch.watch_id] ?? 0;

                const streamHits = hitsByWatch.get(watch.watch_id) ?? [];
                const fallbackListings = clearedAt ? [] : watch.listings;
                const displayItems: Array<{ key: string; listing: TradeListing; timestamp?: number }> =
                  streamHits.length > 0
                    ? streamHits.map((h) => ({
                        key: `${h.watch_id}-${h.listing.listing_id}`,
                        listing: h.listing,
                        timestamp: h.received_at,
                      }))
                    : fallbackListings.map((l) => ({
                        key: `${watch.watch_id}-${l.listing_id}`,
                        listing: l,
                      }));

                return (
                  <article
                    key={watch.watch_id}
                    className="rounded-lg border border-border-default bg-bg-card overflow-hidden"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 bg-bg-header border-b border-border-subtle">
                      <button
                        type="button"
                        onClick={() =>
                          setCollapsedWatches((prev) => ({
                            ...prev,
                            [watch.watch_id]: !prev[watch.watch_id],
                          }))
                        }
                        className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer"
                      >
                        {isCollapsed ? (
                          <ChevronRight size={14} className="text-text-muted shrink-0" />
                        ) : (
                          <ChevronDown size={14} className="text-text-muted shrink-0" />
                        )}
                        <span
                          className={`w-2.5 h-2.5 rounded-full shrink-0 ${pres.dotClass}`}
                          title={pres.label}
                        />
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-text-primary truncate">
                            {watch.label || watch.watch_id}
                          </div>
                          <div className="text-[10px] text-text-muted truncate tabular-nums">
                            {renderQuerySummary(watch)}
                          </div>
                        </div>
                      </button>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        <span
                          className={`px-2 py-0.5 rounded border text-[9px] font-bold uppercase whitespace-nowrap ${pres.badgeClass}`}
                        >
                          {pres.label}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-bg-mode border border-border-default text-[10px] font-bold text-gold-light tabular-nums">
                          {t('live.count', { count: displayItems.length })}
                        </span>

                        {watch.live_url ? (
                          <button
                            type="button"
                            title={t('live.tip.browser')}
                            onClick={() => void openExternalUrl(watch.live_url)}
                            className="h-6 px-1.5 rounded border border-border-default bg-bg-chip text-text-muted hover:text-gold-bright cursor-pointer"
                          >
                            <ExternalLink size={11} />
                          </button>
                        ) : null}

                        <button
                          type="button"
                          title={t('live.btn.clear')}
                          onClick={() => void handleClearWatchHits(watch.watch_id)}
                          className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-text-primary cursor-pointer"
                        >
                          {t('live.btn.clear')}
                        </button>

                        <button
                          type="button"
                          title={t('live.watch.remove_tip')}
                          onClick={() => void handleStopWatch(watch.watch_id)}
                          className="h-6 px-2 rounded border border-status-error-border bg-status-error-bg text-[10px] font-bold text-status-error-text hover:brightness-110 cursor-pointer"
                        >
                          {t('live.btn.stop')}
                        </button>
                      </div>
                    </div>

                    {!isCollapsed ? (
                      <div className="divide-y divide-border-subtle">
                        {displayItems.length === 0 ? (
                          <div className="px-3 py-4 text-[11px] text-text-subtle italic">
                            {t('live.watch.waiting')}
                          </div>
                        ) : (
                          displayItems.map(({ key, listing, timestamp }) => {
                            const isSold = watch.sold_ids.includes(listing.listing_id);
                            return (
                              <div
                                key={key}
                                onMouseEnter={() => handleHoverListing(listing)}
                                onMouseLeave={() => handleHoverListing(null)}
                                className={`px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] hover:bg-bg-hover transition-colors ${
                                  isSold ? 'opacity-50 line-through' : ''
                                }`}
                              >
                                <div className="flex items-center gap-2 min-w-0 flex-1">
                                  <span className="text-[10px] font-mono text-text-subtle tabular-nums w-14 shrink-0">
                                    {timestamp ? formatUnixClock(timestamp) : listing.age_text || '—'}
                                  </span>
                                  <span className="font-semibold text-text-primary truncate">
                                    {listing.item_name || listing.parsed_item?.name || t('overlay.item_fallback')}
                                  </span>
                                  {isSold ? (
                                    <span className="px-1 rounded bg-status-error-bg border border-status-error-border text-[9px] font-bold text-status-error-text no-underline">
                                      {t('live.sold_tag')}
                                    </span>
                                  ) : null}
                                  <span className="font-bold text-gold-bright tabular-nums shrink-0">
                                    {formatListingPrice(listing)}
                                  </span>
                                  <span className="text-[10px] text-text-muted truncate">
                                    {listing.seller || t('trade.unknown_seller')}
                                  </span>
                                </div>

                                <div
                                  className="flex items-center gap-1 shrink-0"
                                  data-is-action="true"
                                  onMouseEnter={() => handleHoverListing(null)}
                                >
                                  <button
                                    type="button"
                                    disabled={isSold}
                                    onClick={() => void performHideoutAction(listing, showToast)}
                                    className="h-5 px-2 rounded border border-border-gold bg-gold-bg text-[10px] font-bold text-gold-bright hover:bg-gold-chip-bg cursor-pointer disabled:opacity-40"
                                  >
                                    {t('live.snipe.hideout')}
                                  </button>
                                  <button
                                    type="button"
                                    disabled={isSold}
                                    onClick={() => void performWhisperAction(listing, showToast)}
                                    className="h-5 px-1.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-text-primary cursor-pointer disabled:opacity-40"
                                  >
                                    {t('overlay.btn.row_whisper')}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      if (listing.seller_url || watch.live_url) {
                                        void openExternalUrl(listing.seller_url || watch.live_url);
                                      }
                                    }}
                                    className="h-5 px-1.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright cursor-pointer"
                                  >
                                    {t('overlay.btn.row_trade')}
                                  </button>
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default LiveSearchWindow;
