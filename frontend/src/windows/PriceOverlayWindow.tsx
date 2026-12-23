import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  Check,
  Copy,
  Crosshair,
  ExternalLink,
  MessageSquare,
  Pin,
  Radio,
  Search,
  Sparkles,
  X,
  Zap,
} from 'lucide-react';
import {
  ComparatorToggle,
  CorruptToggle,
  GradePill,
  ItemIcon,
  ResizableTable,
  SearchStudio,
  SparklineSvg,
  StepperNumberInput,
  VerdictPill,
  type ComparatorMode,
  type CorruptFilterState,
  type SearchStudioStatRow,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  buildEvaluateItem,
  copyText,
  getLastPriceCheck,
  hideItemPreview,
  hideWindow,
  liveBuildQuery,
  liveStartWatch,
  openDashboardTab,
  openExternalUrl,
  openWindow,
  priceCheckText,
  saveConfig,
  setAlwaysOnTop,
  searchTradeContext,
  showItemPreview,
} from '@/ipc/commands';
import type {
  BuildEvalResult,
  EconomyQuote,
  TradeFilterRow,
  TradeListing,
  TradeSearchResult,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  buildBuyoutNote,
  formatDivValue,
  formatExValue,
  formatListingPrice,
  getItemDisplayName,
  getRarityStyle,
  normalizeHexColor,
  performHideoutAction,
  performWhisperAction,
} from './windowHelpers';
import { useWindowDrag } from './useWindowDrag';

interface EditableFilterRow extends TradeFilterRow {
  rowKey: string;
  comparator: ComparatorMode;
}

function rowToComparator(row: TradeFilterRow): ComparatorMode {
  if (row.min_val !== null && row.max_val !== null) return 'eq';
  if (row.min_val !== null) return 'gte';
  if (row.max_val !== null) return 'lte';
  if (row.value !== null) return 'gte';
  return 'none';
}

function buildInitialRows(rows: ReadonlyArray<TradeFilterRow>): EditableFilterRow[] {
  return rows.map((row, idx) => ({
    ...row,
    rowKey: `${row.stat_id ?? row.filter_kind ?? 'flt'}-${idx}`,
    comparator: rowToComparator(row),
  }));
}

function applyComparatorToRow(row: EditableFilterRow, mode: ComparatorMode): EditableFilterRow {
  const seed = row.min_val ?? row.max_val ?? row.value;
  if (mode === 'none') {
    return { ...row, comparator: mode, min_val: null, max_val: null };
  }
  if (mode === 'eq') {
    return { ...row, comparator: mode, min_val: seed, max_val: seed };
  }
  if (mode === 'lt' || mode === 'lte') {
    return { ...row, comparator: mode, min_val: null, max_val: seed };
  }
  return { ...row, comparator: mode, min_val: seed, max_val: null };
}

function deriveCorruptState(rows: ReadonlyArray<TradeFilterRow>): CorruptFilterState {
  const found = rows.find((r) => r.filter_kind === 'corrupted');
  if (!found || !found.enabled) return 'any';
  if (found.value === 1 || found.min_val === 1) return 'true';
  if (found.value === 0 || found.max_val === 0) return 'false';
  return 'any';
}

export function PriceOverlayWindow() {
  const priceCheck = useAppStore((s) => s.priceCheck);
  const setPriceCheck = useAppStore((s) => s.setPriceCheck);
  const config = useAppStore((s) => s.config);
  const rates = useAppStore((s) => s.rates);
  const quotes = useAppStore((s) => s.quotes);
  const showToast = useAppStore((s) => s.showToast);

  const overlayDrag = useWindowDrag('price-overlay');
  const [pinned, setPinned] = useState(true);
  const [opacity, setOpacity] = useState<number>(config?.overlay_opacity ?? 0.94);
  const [filterRows, setFilterRows] = useState<EditableFilterRow[]>([]);
  const [studioStatRows, setStudioStatRows] = useState<SearchStudioStatRow[]>([]);
  const [studioNameQuery, setStudioNameQuery] = useState('');
  const [showStatAdder, setShowStatAdder] = useState(false);
  const [corruptState, setCorruptState] = useState<CorruptFilterState>('any');
  const [useBaseType, setUseBaseType] = useState(false);
  const [matchAll, setMatchAll] = useState(true);
  const [instantOnly, setInstantOnly] = useState(config?.instant_buyout_only ?? true);
  const [tradeResult, setTradeResult] = useState<TradeSearchResult | null>(null);
  const [searching, setSearching] = useState(false);
  const [selectedCandidate, setSelectedCandidate] = useState<EconomyQuote | null>(null);
  const [buildEval, setBuildEval] = useState<BuildEvalResult | null>(null);
  const [copiedBo, setCopiedBo] = useState(false);
  const [confirmHideoutIds, setConfirmHideoutIds] = useState<Record<string, boolean>>({});
  const [convertingLive, setConvertingLive] = useState(false);
  const [loadingSample, setLoadingSample] = useState(false);

  // Transparent floating surface setup.
  useEffect(() => {
    document.documentElement.classList.add('overlay-transparent');
    document.body.classList.add('overlay-transparent');
    return () => {
      document.documentElement.classList.remove('overlay-transparent');
      document.body.classList.remove('overlay-transparent');
    };
  }, []);

  // Sync config opacity / instant defaults.
  useEffect(() => {
    if (config?.overlay_opacity !== undefined) {
      setOpacity(Math.max(0.45, Math.min(1, config.overlay_opacity)));
    }
    if (config?.instant_buyout_only !== undefined) {
      setInstantOnly(config.instant_buyout_only);
    }
  }, [config?.overlay_opacity, config?.instant_buyout_only]);

  // Keyboard Escape hides overlay & clears hover preview; blur clears preview too.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        void hideItemPreview().catch(() => undefined);
        void hideWindow('price-overlay');
      }
    };
    const onBlur = () => {
      void hideItemPreview().catch(() => undefined);
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('blur', onBlur);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('blur', onBlur);
    };
  }, []);

  // Hydrate latest price check in case Ctrl+D fired before this WebView mounted.
  useEffect(() => {
    if (priceCheck) return;
    let active = true;
    void getLastPriceCheck()
      .then((cached) => {
        if (active && cached) setPriceCheck(cached);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [priceCheck, setPriceCheck]);

  // Sync incoming PriceCheckResponse into editable state.
  useEffect(() => {
    if (!priceCheck) {
      setFilterRows([]);
      setStudioStatRows([]);
      setTradeResult(null);
      setSelectedCandidate(null);
      setBuildEval(null);
      return;
    }
    const ctx = priceCheck.context;
    setFilterRows(buildInitialRows(ctx.filter_rows));
    setStudioStatRows([]);
    setStudioNameQuery(ctx.item.name || ctx.item.base_type || '');
    setCorruptState(deriveCorruptState(ctx.filter_rows));
    setTradeResult(priceCheck.trade_result);
    setSelectedCandidate(ctx.unidentified_candidates[0] ?? null);
    setConfirmHideoutIds({});

    let active = true;
    void buildEvaluateItem(ctx.item.raw_text)
      .then((res) => {
        if (active) setBuildEval(res);
      })
      .catch(() => {
        if (active) setBuildEval(null);
      });
    return () => {
      active = false;
    };
  }, [priceCheck]);

  const context = priceCheck?.context ?? null;
  const item = context?.item ?? null;
  const grade = priceCheck?.grade ?? null;
  const activeRates = context?.rates ?? rates;
  const effectiveQuote = selectedCandidate ?? context?.economy_quote ?? null;
  const rarityStyle = getRarityStyle(item?.rarity ?? 'normal');
  const iconRaw = priceCheck?.icon_url || item?.icon_url || '';
  const displayName = getItemDisplayName(item);

  const nameSuggestions = useMemo(
    () => quotes.map((q) => (q.base_type && q.base_type !== q.name ? `${q.name} [${q.base_type}]` : q.name)),
    [quotes],
  );

  const handleTogglePin = () => {
    const next = !pinned;
    setPinned(next);
    void setAlwaysOnTop('price-overlay', next).catch(() => undefined);
  };

  const handleOpacityChange = (next: number) => {
    const clamped = Math.max(0.45, Math.min(1, next));
    setOpacity(clamped);
    void saveConfig({ overlay_opacity: clamped }).catch(() => undefined);
  };

  const handleClose = () => {
    void hideItemPreview().catch(() => undefined);
    void hideWindow('price-overlay');
  };

  const buildMergedFilterRows = useCallback((): TradeFilterRow[] => {
    const base: TradeFilterRow[] = filterRows
      .filter((r) => r.filter_kind !== 'corrupted')
      .map(({ rowKey: _rk, comparator: _cmp, ...rest }) => rest);

    if (corruptState !== 'any') {
      base.push({
        label: corruptState === 'true' ? t('studio.corrupt.yes') : t('studio.corrupt.no'),
        stat_id: null,
        filter_kind: 'corrupted',
        value: corruptState === 'true' ? 1 : 0,
        min_val: corruptState === 'true' ? 1 : 0,
        max_val: corruptState === 'true' ? 1 : 0,
        invert: false,
        enabled: true,
        origin_tag: 'MISC',
        tier_tag: '',
        note: '',
        is_key_mod: false,
        is_low_value: false,
      });
    }

    for (const row of studioStatRows) {
      if (base.some((b) => b.stat_id === row.stat_id && b.enabled)) continue;
      base.push({
        label: row.display,
        stat_id: row.stat_id,
        filter_kind: 'stat',
        value: row.min_val ?? row.max_val,
        min_val: row.min_val,
        max_val: row.max_val,
        invert: false,
        enabled: true,
        origin_tag: row.tag.toUpperCase(),
        tier_tag: '',
        note: '',
        is_key_mod: false,
        is_low_value: false,
      });
    }
    return base;
  }, [filterRows, corruptState, studioStatRows]);

  const handleSearch = useCallback(async () => {
    if (!context) return;
    setSearching(true);
    try {
      const merged = buildMergedFilterRows();
      const result = await searchTradeContext(context, merged, useBaseType, matchAll, instantOnly);
      setTradeResult(result);
      if (result.error) {
        showToast(result.error, 'error');
      } else if (result.warning) {
        showToast(result.warning, 'warning');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      showToast(msg, 'error');
    } finally {
      setSearching(false);
    }
  }, [context, buildMergedFilterRows, useBaseType, matchAll, instantOnly, showToast]);

  const handleConvertToLive = async () => {
    if (!context || !item) return;
    setConvertingLive(true);
    try {
      const merged = buildMergedFilterRows();
      const statSpecs = merged
        .filter((r) => r.enabled && Boolean(r.stat_id))
        .map((r) => ({
          stat_id: r.stat_id!,
          min_val: r.min_val,
          max_val: r.max_val,
          display: r.label,
        }));
      const queryText =
        useBaseType && item.base_type ? item.base_type : item.name || item.base_type || '';
      const payload = await liveBuildQuery({
        query_text: queryText,
        item_class: item.item_class,
        rarity: item.rarity.toLowerCase(),
        min_price: 0,
        max_price: 0,
        price_currency: 'exalted',
        instant_only: instantOnly,
        hide_above_cap: false,
        min_ilvl: item.item_level ?? 0,
        max_req_level: 0,
        min_dps: 0,
        corrupt_state: corruptState,
        stats: statSpecs,
        preserved_filters: {},
      });
      const watchId = `ovl-${Date.now()}`;
      await liveStartWatch({
        watch_id: watchId,
        label: queryText || item.item_class,
        league: context.league,
        payload,
        hide_above_cap: false,
      });
      showToast(t('app.live.started'), 'success');
      await openWindow('live-search');
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      showToast(msg, 'error');
    } finally {
      setConvertingLive(false);
    }
  };

  const handleCopyBuyout = async () => {
    const val = tradeResult?.suggested_exalted ?? effectiveQuote?.exalted_value ?? null;
    if (val === null || val <= 0) return;
    const { note } = buildBuyoutNote(val, activeRates);
    await copyText(note).catch(() => undefined);
    setCopiedBo(true);
    showToast(t('overlay.bo.copied'), 'success', 2000);
    setTimeout(() => setCopiedBo(false), 1800);
  };

  const handleLoadSample = async () => {
    setLoadingSample(true);
    try {
      const resp = await priceCheckText('Item Class: Bows\nRarity: Rare\nGale Song\nDualstring Bow', true);
      setPriceCheck(resp);
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    } finally {
      setLoadingSample(false);
    }
  };

  const handleRowHover = useCallback(
    (listing: TradeListing | null, rect: DOMRect | null) => {
      if (!listing || !listing.parsed_item) {
        void hideItemPreview().catch(() => undefined);
        return;
      }
      void showItemPreview({
        item: listing.parsed_item,
        listing,
        anchor_x: rect ? Math.round(rect.right + 12) : undefined,
        anchor_y: rect ? Math.round(rect.top) : undefined,
        anchor_width: rect ? Math.round(rect.width) : undefined,
        anchor_height: rect ? Math.round(rect.height) : undefined,
        visible: true,
      }).catch(() => undefined);
    },
    [],
  );

  const handleHideout = useCallback(
    async (listing: TradeListing) => {
      const res = await performHideoutAction(listing, showToast);
      if (res && (res.status.toLowerCase() === 'in_demand' || res.status.toLowerCase() === 'confirm')) {
        setConfirmHideoutIds((prev) => ({ ...prev, [listing.listing_id]: true }));
      } else {
        setConfirmHideoutIds((prev) => {
          if (!prev[listing.listing_id]) return prev;
          const next = { ...prev };
          delete next[listing.listing_id];
          return next;
        });
      }
    },
    [showToast],
  );

  const handleWhisper = useCallback(
    async (listing: TradeListing) => {
      await performWhisperAction(listing, showToast);
    },
    [showToast],
  );

  const listingsColumns = useMemo<ColumnDef<TradeListing, unknown>[]>(
    () => [
      {
        id: 'exalted',
        accessorKey: 'exalted_value',
        header: () => t('overlay.listings.col.ex'),
        size: 86,
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">
            {formatExValue(row.original.exalted_value, 'Ex')}
          </span>
        ),
      },
      {
        id: 'original',
        accessorFn: (row) => row.original_amount,
        header: () => t('overlay.listings.col.orig'),
        size: 84,
        cell: ({ row }) => (
          <span className="text-text-secondary tabular-nums">{formatListingPrice(row.original)}</span>
        ),
      },
      {
        id: 'sale_type',
        accessorKey: 'sale_type',
        header: () => t('overlay.listings.col.type'),
        size: 74,
        cell: ({ row }) => {
          const instant = row.original.sale_type.toLowerCase() === 'securable';
          return (
            <span
              className={`px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase ${
                instant
                  ? 'bg-gold-bg border-border-gold text-gold-bright'
                  : 'bg-bg-chip border-border-default text-text-muted'
              }`}
            >
              {instant ? t('overlay.sale.instant') : t('overlay.sale.whisper')}
            </span>
          );
        },
      },
      {
        id: 'age',
        accessorKey: 'age_text',
        header: () => t('overlay.listings.col.age'),
        size: 58,
        cell: ({ row }) => (
          <span className="text-text-muted tabular-nums">{row.original.age_text || '—'}</span>
        ),
      },
      {
        id: 'seller',
        accessorKey: 'seller',
        header: () => t('overlay.listings.col.seller'),
        size: 130,
        cell: ({ row }) => (
          <span className="truncate text-text-primary">{row.original.seller || t('trade.unknown_seller')}</span>
        ),
      },
      {
        id: 'actions',
        header: () => t('overlay.listings.col.actions'),
        size: 230,
        enableSorting: false,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => {
          const lst = row.original;
          const isConfirm = Boolean(confirmHideoutIds[lst.listing_id]);
          return (
            <div className="inline-flex items-center gap-1" data-is-action="true">
              <button
                type="button"
                title={t('overlay.tip.row_hideout')}
                onClick={(e) => {
                  e.stopPropagation();
                  void handleHideout(lst);
                }}
                className={`h-5 px-1.5 rounded border text-[10px] font-bold cursor-pointer transition-colors ${
                  isConfirm
                    ? 'bg-status-warning-bg border-status-warning-border text-status-warning-text'
                    : 'bg-gold-bg border-border-gold text-gold-bright hover:bg-gold-chip-bg'
                }`}
              >
                {isConfirm ? t('overlay.btn.row_confirm') : t('overlay.btn.row_hideout')}
              </button>
              <button
                type="button"
                title={t('overlay.tip.row_whisper')}
                onClick={(e) => {
                  e.stopPropagation();
                  void handleWhisper(lst);
                }}
                className="h-5 px-1.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-text-primary hover:bg-bg-elevated cursor-pointer inline-flex items-center gap-0.5"
              >
                <MessageSquare size={9} />
                <span>{t('overlay.btn.row_whisper')}</span>
              </button>
              <button
                type="button"
                title={t('overlay.tip.row_trade')}
                onClick={(e) => {
                  e.stopPropagation();
                  if (lst.seller_url || tradeResult?.trade_url) {
                    void openExternalUrl(lst.seller_url || tradeResult?.trade_url || '');
                  }
                }}
                className="h-5 px-1.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer inline-flex items-center gap-0.5"
              >
                <span>{t('overlay.btn.row_trade')}</span>
              </button>
            </div>
          );
        },
      },
    ],
    [confirmHideoutIds, handleHideout, handleWhisper, tradeResult?.trade_url],
  );

  const heroValue = tradeResult?.median_exalted ?? effectiveQuote?.exalted_value ?? null;
  const heroBuyout = heroValue !== null && heroValue > 0 ? buildBuyoutNote(heroValue, activeRates) : null;
  const activeTradeUrl = tradeResult?.trade_url || context?.trade_url || '';

  return (
    <div className="h-full w-full p-0 flex items-start justify-center bg-transparent overflow-hidden">
      <div
        className="w-full max-w-[740px] max-h-full flex flex-col rounded-xl border border-border-gold bg-bg-overlay overflow-hidden"
        style={{ opacity }}
      >
        {/* Frameless Draggable Header */}
        <header className="shrink-0 flex items-center justify-between gap-2 px-3 py-2 bg-bg-header border-b border-border-gold-dim select-none">
          <div
            data-drag-handle="price-overlay"
            onPointerDown={overlayDrag.onPointerDown}
            title={t('overlay.tip.drag_header')}
            className="flex-1 flex items-center gap-2 min-w-0 cursor-grab active:cursor-grabbing"
          >
            <Crosshair size={14} className="text-gold-bright shrink-0 pointer-events-none" />
            <span className="text-xs font-bold tracking-wide text-gold-bright truncate pointer-events-none">
              PoE2 Exalt Overlay
            </span>
            {context?.league ? (
              <span className="px-1.5 py-0.5 rounded bg-bg-mode border border-border-default text-[10px] font-medium text-text-secondary truncate pointer-events-none">
                {t('overlay.pill.league')}: {context.league}
              </span>
            ) : null}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <label
              className="hidden sm:flex items-center gap-1.5 text-[10px] text-text-muted"
              title={t('dash.set.lbl.ovl_opac')}
            >
              <span className="tabular-nums w-7 text-right">{Math.round(opacity * 100)}%</span>
              <input
                type="range"
                min={0.45}
                max={1}
                step={0.05}
                value={opacity}
                onChange={(e) => handleOpacityChange(Number(e.target.value))}
                className="w-16 accent-[#e6b84c] cursor-pointer"
              />
            </label>

            <button
              type="button"
              onClick={handleTogglePin}
              aria-pressed={pinned}
              title={t('live.btn.pin')}
              className={`h-6 w-6 rounded border inline-flex items-center justify-center cursor-pointer transition-colors ${
                pinned
                  ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                  : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
              }`}
            >
              <Pin size={12} />
            </button>

            <button
              type="button"
              onClick={handleClose}
              title={t('overlay.close_tip')}
              aria-label={t('overlay.close_tip')}
              className="h-6 w-6 rounded border border-border-default bg-bg-chip text-text-muted hover:text-status-error-text hover:bg-status-error-bg hover:border-status-error-border inline-flex items-center justify-center cursor-pointer transition-colors"
            >
              <X size={13} />
            </button>
          </div>
        </header>

        {/* Scrollable Body */}
        <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3">
          {!item || !context ? (
            <div className="py-12 px-4 flex flex-col items-center justify-center text-center space-y-3">
              <div className="p-3 rounded-full bg-gold-bg border border-border-gold text-gold-bright">
                <Crosshair size={22} />
              </div>
              <p className="text-xs text-text-secondary max-w-sm">{t('overlay.sub.default')}</p>
              <button
                type="button"
                disabled={loadingSample}
                onClick={() => void handleLoadSample()}
                className="h-7 px-3 rounded border border-border-gold-focus bg-gold-chip-bg text-gold-bright text-[11px] font-semibold hover:bg-gold-bg cursor-pointer disabled:opacity-50"
              >
                {loadingSample ? t('overlay.btn.searching') : t('sample.rare_bow')}
              </button>
            </div>
          ) : (
            <>
              {/* Rarity-colored Item Header */}
              <section className={`rounded-lg border ${rarityStyle.border} ${rarityStyle.headerBg} p-3 space-y-2`}>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    {iconRaw ? (
                      <div className="w-11 h-11 rounded-md border border-border-default bg-bg-void/60 flex items-center justify-center shrink-0">
                        <ItemIcon src={iconRaw} alt={displayName} className="w-9 h-9 object-contain" />
                      </div>
                    ) : null}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <h1 className={`text-sm font-bold tracking-wide truncate ${rarityStyle.titleText}`}>
                          {displayName}
                        </h1>
                        {grade ? <GradePill grade={grade.grade} score={grade.score} /> : null}
                        {grade?.verdict ? <VerdictPill verdict={grade.verdict} /> : null}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-text-secondary tabular-nums mt-0.5">
                        {item.base_type && item.base_type !== item.name ? <span>{item.base_type}</span> : null}
                        {item.item_level !== null ? <span>iLvl {item.item_level}</span> : null}
                        {item.quality > 0 ? <span>Q+{item.quality}%</span> : null}
                        {item.rune_sockets > 0 ? <span>{t('overlay.sockets_meta', { n: item.rune_sockets })}</span> : null}
                        {item.weapon ? (
                          <span className="text-gold-pale font-semibold">
                            {t('overlay.wpn.total', { val: item.weapon.total_dps })}
                          </span>
                        ) : null}
                        {item.corrupted ? (
                          <span className="px-1.5 py-0 rounded bg-status-error-bg border border-status-error-border text-[9px] font-bold text-status-error-text uppercase">
                            {t('preview.corrupted')}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      title={t('overlay.tip.find_upgrade')}
                      onClick={() => {
                        void openDashboardTab(2);
                      }}
                      className="h-6 px-2 rounded border border-border-default bg-bg-void/60 text-[10px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer"
                    >
                      {t('overlay.btn.find_upgrade')}
                    </button>
                    <button
                      type="button"
                      title={t('overlay.tip.craft_advice')}
                      onClick={() => {
                        void openDashboardTab(3);
                      }}
                      className="h-6 px-2 rounded border border-border-default bg-bg-void/60 text-[10px] font-semibold text-text-secondary hover:text-status-craft-text hover:border-status-craft cursor-pointer"
                    >
                      {t('overlay.btn.craft_advice')}
                    </button>
                  </div>
                </div>

                {/* Hero Mods, Equipped Delta Chips, Build Cap-Break Chips */}
                {(grade?.hero_mods.length ?? 0) > 0 ||
                (grade?.equipped_deltas.length ?? 0) > 0 ||
                (buildEval?.chips.length ?? 0) > 0 ? (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-white/10">
                    {grade?.hero_mods.map((mod, idx) => (
                      <span
                        key={`hero-${idx}`}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-gold-bg border border-border-gold-pill text-[10px] font-semibold text-gold-pale"
                      >
                        <Sparkles size={9} />
                        {mod}
                      </span>
                    ))}

                    {grade?.equipped_deltas.map(([sym, label, hex], idx) => (
                      <span
                        key={`eq-${idx}`}
                        style={{ borderColor: normalizeHexColor(hex, '#556386'), color: normalizeHexColor(hex, '#e7eaf2') }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-bg-void/70 border text-[10px] font-bold tabular-nums"
                      >
                        <span>{sym}</span>
                        <span>{label}</span>
                      </span>
                    ))}

                    {buildEval?.chips.map(([sym, label, hex], idx) => (
                      <span
                        key={`bld-${idx}`}
                        style={{ borderColor: normalizeHexColor(hex, '#3ddc84'), color: normalizeHexColor(hex, '#e7eaf2') }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-bg-void/70 border text-[10px] font-bold tabular-nums"
                      >
                        <span>{sym}</span>
                        <span>{label}</span>
                      </span>
                    ))}

                    {buildEval?.cap_breaks.map((cb, idx) => (
                      <span
                        key={`cb-${idx}`}
                        className="px-2 py-0.5 rounded bg-status-error-bg border border-status-error-border text-[10px] font-bold text-status-error-text"
                      >
                        {t('overlay.build.cap_break')} {cb}
                      </span>
                    ))}

                    {buildEval?.req_fails.map((rf, idx) => (
                      <span
                        key={`rf-${idx}`}
                        className="px-2 py-0.5 rounded bg-status-danger-bg border border-status-danger text-[10px] font-bold text-status-danger-text"
                      >
                        {t('overlay.build.req_fail')} {rf}
                      </span>
                    ))}
                  </div>
                ) : null}
              </section>

              {/* Economy Quote + 7d Sparkline */}
              <section className="rounded-lg border border-border-default bg-bg-gold-card p-3 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-text-muted">
                    {tradeResult
                      ? t('overlay.live.cap', {
                          total: tradeResult.total,
                          sellers: tradeResult.unique_seller_count,
                        })
                      : effectiveQuote
                        ? t('overlay.eco.cap', {
                            src: effectiveQuote.source || 'poe.ninja',
                            cat: effectiveQuote.category || item.item_class,
                          })
                        : t('overlay.hero.caption')}
                  </div>

                  <div className="flex flex-wrap items-baseline gap-2 tabular-nums">
                    <span className="text-2xl font-extrabold text-gold-bright">
                      {heroValue !== null ? formatExValue(heroValue, 'Ex') : t('overlay.rare.val')}
                    </span>
                    {heroValue !== null && activeRates?.exalted_per_divine ? (
                      <span className="text-xs font-semibold text-text-secondary">
                        ≈ {formatDivValue(heroValue / activeRates.exalted_per_divine, 'Div')}
                      </span>
                    ) : null}
                    {effectiveQuote?.change_7d !== null && effectiveQuote?.change_7d !== undefined ? (
                      <span
                        className={`text-[11px] font-bold ${
                          effectiveQuote.change_7d >= 0 ? 'text-status-success-text' : 'text-status-error-text'
                        }`}
                      >
                        {t('overlay.trend_7d', {
                          sign: effectiveQuote.change_7d >= 0 ? '+' : '',
                          pct: effectiveQuote.change_7d,
                        })}
                      </span>
                    ) : null}
                  </div>

                  {tradeResult && (tradeResult.min_exalted !== null || tradeResult.max_exalted !== null) ? (
                    <div className="text-[10px] text-text-muted tabular-nums">
                      {t('overlay.live.cross', {
                        min: formatExValue(tradeResult.min_exalted, 'Ex'),
                        div:
                          tradeResult.median_exalted !== null && activeRates?.exalted_per_divine
                            ? formatDivValue(tradeResult.median_exalted / activeRates.exalted_per_divine, 'Div')
                            : '—',
                        max: formatExValue(tradeResult.max_exalted, 'Ex'),
                      })}
                    </div>
                  ) : null}
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {effectiveQuote ? (
                    <SparklineSvg
                      data={effectiveQuote.sparkline}
                      currentExalted={effectiveQuote.exalted_value}
                      change7d={effectiveQuote.change_7d}
                      width={136}
                      height={42}
                      showAxes
                    />
                  ) : null}

                  <div className="flex flex-col gap-1">
                    <button
                      type="button"
                      disabled={!heroBuyout}
                      onClick={() => void handleCopyBuyout()}
                      className="h-6 px-2.5 rounded border border-border-gold bg-gold-bg text-[10px] font-bold text-gold-bright hover:bg-gold-chip-bg cursor-pointer disabled:opacity-40 inline-flex items-center justify-center gap-1"
                    >
                      {copiedBo ? <Check size={11} /> : <Copy size={11} />}
                      <span>
                        {copiedBo
                          ? t('overlay.bo.copied')
                          : heroBuyout
                            ? t('overlay.bo.btn', { short: heroBuyout.short })
                            : t('overlay.btn.copy_bo_default')}
                      </span>
                    </button>

                    <button
                      type="button"
                      disabled={!activeTradeUrl}
                      onClick={() => activeTradeUrl && void openExternalUrl(activeTradeUrl)}
                      className="h-6 px-2.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer disabled:opacity-40 inline-flex items-center justify-center gap-1"
                    >
                      <ExternalLink size={10} />
                      <span>{t('overlay.btn.open_trade')}</span>
                    </button>
                  </div>
                </div>
              </section>

              {/* Unidentified Unique Candidates Selector */}
              {context.unidentified_candidates.length > 0 ? (
                <section className="rounded-lg border border-rarity-unique-border/70 bg-rarity-unique-bg/30 p-2.5 space-y-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-rarity-unique">
                    {t('overlay.unid.hdr')}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {context.unidentified_candidates.map((cand) => {
                      const active = selectedCandidate?.name === cand.name;
                      return (
                        <button
                          key={cand.name}
                          type="button"
                          onClick={() => setSelectedCandidate(cand)}
                          className={`px-2 py-1 rounded border text-[10px] font-semibold cursor-pointer transition-colors tabular-nums ${
                            active
                              ? 'bg-rarity-unique-bg border-rarity-unique text-gold-pale'
                              : 'bg-bg-card border-border-default text-text-secondary hover:border-rarity-unique-border'
                          }`}
                        >
                          {cand.name} · {formatExValue(cand.exalted_value, 'Ex')}
                        </button>
                      );
                    })}
                  </div>
                </section>
              ) : null}

              {/* Interactive Filter Rows */}
              <section className="rounded-lg border border-border-default bg-bg-card p-2.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <CorruptToggle value={corruptState} onChange={setCorruptState} id="ovl-corrupt" />

                    <button
                      type="button"
                      aria-pressed={useBaseType}
                      onClick={() => setUseBaseType((v) => !v)}
                      className={`h-6 px-2 rounded border text-[10px] font-semibold cursor-pointer ${
                        useBaseType
                          ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                          : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
                      }`}
                    >
                      {t('overlay.chip.base')}
                    </button>

                    <button
                      type="button"
                      aria-pressed={instantOnly}
                      onClick={() => setInstantOnly((v) => !v)}
                      className={`h-6 px-2 rounded border text-[10px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
                        instantOnly
                          ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                          : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
                      }`}
                    >
                      <Zap size={10} />
                      <span>{t('overlay.chip.instant')}</span>
                    </button>

                    <button
                      type="button"
                      aria-pressed={matchAll}
                      onClick={() => setMatchAll((v) => !v)}
                      className={`h-6 px-2 rounded border text-[10px] font-semibold cursor-pointer ${
                        matchAll
                          ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                          : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
                      }`}
                    >
                      {t('overlay.chip.match_all')}
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => setShowStatAdder((v) => !v)}
                    className={`h-6 px-2 rounded border text-[10px] font-semibold cursor-pointer ${
                      showStatAdder
                        ? 'bg-status-info-bg border-status-info text-status-info-text'
                        : 'bg-bg-chip border-border-default text-text-chip hover:text-gold-bright'
                    }`}
                  >
                    {t('live.flt.add_stat')}
                  </button>
                </div>

                <div className="space-y-1 max-h-48 overflow-y-auto pr-1">
                  {filterRows
                    .filter((r) => r.filter_kind !== 'corrupted')
                    .map((row) => (
                      <div
                        key={row.rowKey}
                        className={`flex flex-wrap items-center gap-1.5 px-2 py-1 rounded border text-[11px] transition-colors ${
                          row.enabled
                            ? 'bg-bg-elevated/80 border-border-strong'
                            : 'bg-bg-table/60 border-border-subtle opacity-65'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={row.enabled}
                          onChange={(e) => {
                            const checked = e.target.checked;
                            setFilterRows((prev) =>
                              prev.map((r) => (r.rowKey === row.rowKey ? { ...r, enabled: checked } : r)),
                            );
                          }}
                          className="accent-[#e6b84c] cursor-pointer shrink-0"
                        />

                        {row.origin_tag ? (
                          <span className="px-1 py-0 rounded bg-bg-mode border border-border-default text-[9px] font-bold uppercase text-text-muted shrink-0">
                            {row.tier_tag ? `${row.origin_tag}·${row.tier_tag}` : row.origin_tag}
                          </span>
                        ) : null}

                        <span className="flex-1 min-w-[140px] truncate text-text-primary" title={row.label}>
                          {row.label}
                        </span>

                        <ComparatorToggle
                          idPrefix={`ovl-cmp-${row.rowKey}`}
                          value={row.comparator}
                          onChange={(next) => {
                            setFilterRows((prev) =>
                              prev.map((r) =>
                                r.rowKey === row.rowKey ? applyComparatorToRow(r, next) : r,
                              ),
                            );
                          }}
                          disabled={!row.enabled}
                        />

                        <StepperNumberInput
                          value={row.min_val}
                          disabled={!row.enabled}
                          placeholder={t('live.flt.min_ph')}
                          aria-label={`${row.label} min`}
                          clearable
                          onChange={(min_val) => {
                            setFilterRows((prev) =>
                              prev.map((r) => (r.rowKey === row.rowKey ? { ...r, min_val } : r)),
                            );
                          }}
                        />

                        <StepperNumberInput
                          value={row.max_val}
                          disabled={!row.enabled}
                          placeholder={t('live.flt.max_ph')}
                          aria-label={`${row.label} max`}
                          clearable
                          onChange={(max_val) => {
                            setFilterRows((prev) =>
                              prev.map((r) => (r.rowKey === row.rowKey ? { ...r, max_val } : r)),
                            );
                          }}
                        />
                      </div>
                    ))}
                </div>

                {showStatAdder ? (
                  <SearchStudio
                    compact
                    idPrefix="ovl-studio"
                    itemClass={item.item_class}
                    rarity={item.rarity}
                    uniqueName={item.rarity.toLowerCase() === 'unique' ? item.name : ''}
                    nameQuery={studioNameQuery}
                    onNameQueryChange={setStudioNameQuery}
                    nameSuggestions={nameSuggestions}
                    showCorruptToggle={false}
                    statRows={studioStatRows}
                    onStatRowsChange={setStudioStatRows}
                  />
                ) : null}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={searching}
                      onClick={() => void handleSearch()}
                      className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer disabled:opacity-50 inline-flex items-center gap-1.5"
                    >
                      <Search size={12} strokeWidth={2.4} />
                      <span>{searching ? t('overlay.btn.searching') : t('overlay.btn.search_live')}</span>
                    </button>

                    <button
                      type="button"
                      disabled={convertingLive}
                      title={t('overlay.tip.live_search')}
                      onClick={() => void handleConvertToLive()}
                      className="h-7 px-2.5 rounded border border-border-gold bg-gold-bg text-gold-bright text-[11px] font-bold hover:bg-gold-chip-bg cursor-pointer disabled:opacity-50 inline-flex items-center gap-1"
                    >
                      <Radio size={12} />
                      <span>{t('overlay.btn.live_search')}</span>
                    </button>
                  </div>

                  <button
                    type="button"
                    disabled={!activeTradeUrl}
                    onClick={() => activeTradeUrl && void openExternalUrl(activeTradeUrl)}
                    className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer disabled:opacity-40 inline-flex items-center gap-1"
                  >
                    <ExternalLink size={11} />
                    <span>{t('overlay.btn.trade_site')}</span>
                  </button>
                </div>
              </section>

              {/* Listings ResizableTable */}
              <section className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-[10px] font-bold uppercase tracking-wider text-text-muted">
                  <span>{t('overlay.listings.hdr')}</span>
                  {tradeResult ? (
                    <span className="tabular-nums text-gold-light">
                      {tradeResult.listings.length} / {tradeResult.total}
                    </span>
                  ) : null}
                </div>

                <ResizableTable
                  data={tradeResult?.listings ?? []}
                  columns={listingsColumns}
                  layoutKey="price-overlay-listings"
                  getRowId={(row) => row.listing_id}
                  onRowHoverItem={handleRowHover}
                  maxHeight={240}
                  estimateRowHeight={34}
                  emptyState={
                    tradeResult?.error ? (
                      <span className="text-status-error-text">{tradeResult.error}</span>
                    ) : (
                      t('trade.no_listings')
                    )
                  }
                />
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default PriceOverlayWindow;
