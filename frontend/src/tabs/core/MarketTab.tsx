import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  ArrowLeftRight,
  Calculator,
  ExternalLink,
  MessageSquare,
  Navigation,
  RefreshCw,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react';
import {
  KpiCard,
  ResizableSplit,
  ResizableTable,
  SparklineSvg,
  StatusBanner,
  StepperNumberInput,
  type UniqueRollFilterValue,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  computeExchangeRoute,
  computeManualFlip,
  fetchEconomyQuotes,
  getFlipRadar,
  getUniqueStatOptions,
  priceCheckText,
  resolveIconUrl,
  searchEconomyItems,
  searchTradeContext,
} from '@/ipc/commands';
import type {
  ConversionRoute,
  EconomyQuote,
  FlipOpportunity,
  ManualFlipResult,
  PriceCheckContext,
  TradeFilterRow,
  TradeListing,
  TradeSearchResult,
  UniqueStatOption,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  KNOWN_MARKET_CATEGORIES,
  buildModSummary,
  categoryLabel,
  convertToLiveSearch,
  currencyLabel,
  emitHoverItemPreview,
  fmtChaos,
  fmtDiv,
  fmtEx,
  fmtNum,
  fmtPct,
  fmtVolume,
  getCurrencyOptions,
  runHideoutAction,
  runOpenExternal,
  runWhisperAction,
} from './shared';

type MarketSubTab = 'prices' | 'exchange';

function quoteRowId(q: EconomyQuote, idx: number): string {
  return `${q.category}|${q.name}|${q.variant}|${q.corrupted ? 'c' : 'u'}|${idx}`;
}

function buildSyntheticItemText(quote: EconomyQuote | null, query: string): string {
  const title = (quote?.name || query).trim();
  const base = (quote?.base_type || title).trim();
  const cat = (quote?.category || '').toLowerCase();
  const isUnique = cat.includes('unique');
  const isCurrency = cat.includes('currency') || cat.includes('rune') || cat.includes('essence');
  const rarity = isUnique ? 'Unique' : isCurrency ? 'Currency' : 'Rare';
  const itemClass = isCurrency ? 'Stackable Currency' : 'Equipment';
  if (title && base && title !== base) {
    return `Item Class: ${itemClass}\nRarity: ${rarity}\n${title}\n${base}`;
  }
  return `Item Class: ${itemClass}\nRarity: ${rarity}\n${title}`;
}

function trendClass(chg: number | null | undefined): string {
  if (chg === null || chg === undefined || !Number.isFinite(chg)) return 'text-text-muted';
  if (chg > 0.25) return 'text-status-success-text';
  if (chg < -0.25) return 'text-status-error-text';
  return 'text-gold-light';
}

export function MarketTab() {
  const lang = useAppStore((s) => s.language);
  const storeQuotes = useAppStore((s) => s.quotes);
  const rates = useAppStore((s) => s.rates);
  const league = useAppStore((s) => s.config?.league);
  const defaultInstant = useAppStore((s) => s.config?.instant_buyout_only ?? true);
  const showToast = useAppStore((s) => s.showToast);

  const [subTab, setSubTab] = useState<MarketSubTab>('prices');

  // --- Market Explorer state ---
  const [category, setCategory] = useState<string>('ALL');
  const [includeAll, setIncludeAll] = useState<boolean>(false);
  const [query, setQuery] = useState<string>('');
  const [quotes, setQuotes] = useState<EconomyQuote[]>(storeQuotes);
  const [loadingQuotes, setLoadingQuotes] = useState<boolean>(false);
  const [selectedQuoteId, setSelectedQuoteId] = useState<string | null>(null);
  const [selectedQuote, setSelectedQuote] = useState<EconomyQuote | null>(null);

  // Unique roll filters
  const [uniqueOptions, setUniqueOptions] = useState<UniqueStatOption[]>([]);
  const [rollValues, setRollValues] = useState<Record<string, UniqueRollFilterValue>>({});

  // Live Trade2 state
  const [instantOnly, setInstantOnly] = useState<boolean>(defaultInstant);
  const [liveSearching, setLiveSearching] = useState<boolean>(false);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveContext, setLiveContext] = useState<PriceCheckContext | null>(null);
  const [liveResult, setLiveResult] = useState<TradeSearchResult | null>(null);
  const [confirmHideoutId, setConfirmHideoutId] = useState<string | null>(null);

  // --- Exchange & Flip Radar state ---
  const currencyOptions = useMemo(() => getCurrencyOptions(rates), [rates]);
  const [routeAmount, setRouteAmount] = useState<number | null>(1);
  const [fromCurrency, setFromCurrency] = useState<string>('divine');
  const [toCurrency, setToCurrency] = useState<string>('exalted');
  const [routes, setRoutes] = useState<ConversionRoute[]>([]);
  const [loadingRoutes, setLoadingRoutes] = useState<boolean>(false);

  const [flipTopN, setFlipTopN] = useState<number | null>(25);
  const [flipRadar, setFlipRadar] = useState<FlipOpportunity[]>([]);
  const [loadingRadar, setLoadingRadar] = useState<boolean>(false);

  const [buyPriceEx, setBuyPriceEx] = useState<number | null>(140);
  const [sellPriceEx, setSellPriceEx] = useState<number | null>(155);
  const [flipQty, setFlipQty] = useState<number | null>(5);
  const [goldFeePerTrade, setGoldFeePerTrade] = useState<number | null>(3500);
  const [manualFlip, setManualFlip] = useState<ManualFlipResult | null>(null);

  // Sync quotes when store hydrates
  useEffect(() => {
    if (!query.trim() && category === 'ALL' && !includeAll && storeQuotes.length > 0) {
      setQuotes(storeQuotes);
    }
  }, [storeQuotes, query, category, includeAll]);

  // Keep selected quote initialized once data arrives
  useEffect(() => {
    if (!selectedQuote && quotes.length > 0) {
      const first = quotes[0]!;
      setSelectedQuote(first);
      setSelectedQuoteId(quoteRowId(first, 0));
    }
  }, [quotes, selectedQuote]);

  const loadQuotes = useCallback(
    async (opts?: { forceRefresh?: boolean; nextQuery?: string; nextCat?: string; nextAll?: boolean }) => {
      const q = (opts?.nextQuery ?? query).trim();
      const cat = opts?.nextCat ?? category;
      const incAll = opts?.nextAll ?? includeAll;
      setLoadingQuotes(true);
      try {
        if (opts?.forceRefresh) {
          const all = await fetchEconomyQuotes(league, incAll, true);
          if (!q && cat === 'ALL') {
            setQuotes(all);
          } else {
            const filtered = await searchEconomyItems(q, cat === 'ALL' ? null : cat, league, incAll);
            setQuotes(filtered);
          }
        } else if (q || cat !== 'ALL') {
          const filtered = await searchEconomyItems(q, cat === 'ALL' ? null : cat, league, incAll);
          setQuotes(filtered);
        } else {
          const all = await fetchEconomyQuotes(league, incAll, false);
          setQuotes(all);
        }
      } catch (err) {
        showToast(String(err), 'error');
      } finally {
        setLoadingQuotes(false);
      }
    },
    [query, category, includeAll, league, showToast],
  );

  // Debounced search when query/category/includeAll changes
  useEffect(() => {
    const timer = setTimeout(() => {
      void loadQuotes();
    }, 180);
    return () => clearTimeout(timer);
  }, [query, category, includeAll, loadQuotes]);

  // Load unique stat roll options when selected item changes
  useEffect(() => {
    const targetName = selectedQuote?.name || '';
    if (!targetName) {
      setUniqueOptions([]);
      return;
    }
    let active = true;
    const listings = liveResult?.listings ?? null;
    void getUniqueStatOptions(targetName, listings && listings.length > 0 ? listings : null)
      .then((opts) => {
        if (active) setUniqueOptions(opts);
      })
      .catch(() => {
        if (active) setUniqueOptions([]);
      });
    return () => {
      active = false;
    };
  }, [selectedQuote?.name, liveResult?.listings]);

  const handleSelectQuote = useCallback((quote: EconomyQuote, rowId: string) => {
    setSelectedQuote(quote);
    setSelectedQuoteId(rowId);
    setRollValues({});
    setLiveError(null);
  }, []);

  const runLiveTradeSearch = useCallback(
    async (overrideQuote?: EconomyQuote) => {
      const targetQuote = overrideQuote ?? selectedQuote;
      const targetName = (targetQuote?.name || query).trim();
      if (!targetName) {
        showToast(t('dash.mkt.live_need_query', undefined, lang), 'warning');
        return;
      }

      setLiveSearching(true);
      setLiveError(null);
      try {
        const synthetic = buildSyntheticItemText(targetQuote ?? null, targetName);
        const pcResp = await priceCheckText(synthetic, false);
        const ctx = pcResp.context;
        setLiveContext(ctx);

        const mergedRows: TradeFilterRow[] = [...ctx.filter_rows];
        for (const opt of uniqueOptions) {
          const val = rollValues[opt.stat_id];
          if (!val || (val.min_val === null && val.max_val === null)) continue;
          const existingIdx = mergedRows.findIndex((r) => r.stat_id === opt.stat_id);
          if (existingIdx >= 0) {
            const prev = mergedRows[existingIdx]!;
            mergedRows[existingIdx] = {
              ...prev,
              min_val: val.min_val,
              max_val: val.max_val,
              enabled: true,
            };
          } else {
            mergedRows.push({
              label: opt.label,
              stat_id: opt.stat_id,
              filter_kind: null,
              value: null,
              min_val: val.min_val,
              max_val: val.max_val,
              invert: false,
              enabled: true,
              origin_tag: opt.origin || 'explicit',
              tier_tag: '',
              note: '',
              is_key_mod: false,
              is_low_value: false,
            });
          }
        }

        const res = await searchTradeContext(ctx, mergedRows, false, false, instantOnly);
        setLiveResult(res);
        if (res.error) {
          setLiveError(res.error);
        } else if (res.listings.length > 0 && targetName) {
          void getUniqueStatOptions(targetName, res.listings)
            .then(setUniqueOptions)
            .catch(() => {});
        }
      } catch (err) {
        const msg = String(err);
        setLiveError(msg);
        showToast(t('dash.mkt.live_error', { err: msg }, lang), 'error');
      } finally {
        setLiveSearching(false);
      }
    },
    [selectedQuote, query, uniqueOptions, rollValues, instantOnly, lang, showToast],
  );

  // Exchange route loader
  const handleComputeRoute = useCallback(async () => {
    setLoadingRoutes(true);
    try {
      const res = await computeExchangeRoute(routeAmount ?? 1, fromCurrency, toCurrency);
      setRoutes(res);
    } catch (err) {
      showToast(String(err), 'error');
    } finally {
      setLoadingRoutes(false);
    }
  }, [routeAmount, fromCurrency, toCurrency, showToast]);

  // Flip radar loader
  const handleLoadRadar = useCallback(async () => {
    setLoadingRadar(true);
    try {
      const res = await getFlipRadar(flipTopN ?? 25);
      setFlipRadar(res);
    } catch (err) {
      showToast(String(err), 'error');
    } finally {
      setLoadingRadar(false);
    }
  }, [flipTopN, showToast]);

  // Manual flip ROI calculation
  const handleComputeManualFlip = useCallback(async () => {
    try {
      const res = await computeManualFlip(
        buyPriceEx ?? 0,
        sellPriceEx ?? 0,
        flipQty ?? 1,
        Math.round(goldFeePerTrade ?? 0),
      );
      setManualFlip(res);
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [buyPriceEx, sellPriceEx, flipQty, goldFeePerTrade, showToast]);

  useEffect(() => {
    if (subTab === 'exchange') {
      void handleComputeRoute();
      void handleLoadRadar();
      void handleComputeManualFlip();
    }
  }, [subTab, handleComputeRoute, handleLoadRadar, handleComputeManualFlip]);

  const quoteCategories = useMemo(() => {
    const set = new Set<string>(KNOWN_MARKET_CATEGORIES);
    for (const q of storeQuotes) {
      if (q.category) set.add(q.category);
    }
    return Array.from(set);
  }, [storeQuotes]);

  const historySummary = useMemo(() => {
    if (!selectedQuote) return null;
    const vals = (selectedQuote.sparkline ?? [])
      .filter((v): v is number => v !== null && Number.isFinite(v))
      .map((pct) => selectedQuote.exalted_value * (1 + pct / 100));
    if (vals.length === 0) return null;
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const avg = vals.reduce((acc, v) => acc + v, 0) / vals.length;
    return { min, avg, max };
  }, [selectedQuote]);

  const activeRollCount = useMemo(
    () => Object.values(rollValues).filter((v) => v.min_val !== null || v.max_val !== null).length,
    [rollValues],
  );

  const quoteColumns = useMemo<ColumnDef<EconomyQuote, unknown>[]>(
    () => [
      {
        id: 'item',
        accessorKey: 'name',
        header: t('dash.mkt.col.item', undefined, lang),
        size: 210,
        cell: ({ row }) => {
          const q = row.original;
          const src = resolveIconUrl(q.icon_url);
          return (
            <div className="flex items-center gap-2 min-w-0">
              {src ? (
                <img
                  src={src}
                  alt={q.name}
                  loading="lazy"
                  className="w-6 h-6 object-contain shrink-0 rounded bg-bg-void/60 border border-border-subtle p-0.5"
                />
              ) : (
                <div className="w-6 h-6 shrink-0 rounded bg-bg-mode border border-border-subtle flex items-center justify-center text-[9px] font-bold text-gold-mid">
                  {q.name.slice(0, 1).toUpperCase()}
                </div>
              )}
              <div className="min-w-0">
                <div className="text-[11px] font-semibold text-text-primary truncate flex items-center gap-1">
                  <span className="truncate">{q.name}</span>
                  {q.corrupted ? (
                    <span className="shrink-0 px-1 rounded bg-status-error-bg border border-status-error-border text-[8px] font-bold text-status-error-text">
                      C
                    </span>
                  ) : null}
                </div>
                {q.base_type && q.base_type !== q.name ? (
                  <div className="text-[10px] text-text-muted truncate">{q.base_type}</div>
                ) : null}
              </div>
            </div>
          );
        },
      },
      {
        id: 'category',
        accessorKey: 'category',
        header: t('dash.mkt.col.cat', undefined, lang),
        size: 115,
        cell: ({ row }) => (
          <span className="text-[10px] text-text-chip truncate">
            {categoryLabel(row.original.category, lang)}
          </span>
        ),
      },
      {
        id: 'ex',
        accessorKey: 'exalted_value',
        header: t('dash.mkt.col.ex', undefined, lang),
        size: 88,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">
            {fmtEx(row.original.exalted_value)}
          </span>
        ),
      },
      {
        id: 'div',
        accessorKey: 'divine_value',
        header: t('dash.mkt.col.div', undefined, lang),
        size: 82,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="text-text-secondary tabular-nums">{fmtDiv(row.original.divine_value)}</span>
        ),
      },
      {
        id: 'chaos',
        accessorKey: 'chaos_value',
        header: t('dash.mkt.col.chaos', undefined, lang),
        size: 76,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="text-text-muted tabular-nums">{fmtChaos(row.original.chaos_value)}</span>
        ),
      },
      {
        id: 'change_7d',
        accessorKey: 'change_7d',
        header: t('dash.mkt.col.chg', undefined, lang),
        size: 74,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className={`font-semibold tabular-nums ${trendClass(row.original.change_7d)}`}>
            {fmtPct(row.original.change_7d)}
          </span>
        ),
      },
      {
        id: 'sparkline',
        enableSorting: false,
        header: '7d',
        size: 96,
        meta: { align: 'center' },
        cell: ({ row }) => (
          <SparklineSvg
            data={row.original.sparkline}
            currentExalted={row.original.exalted_value}
            change7d={row.original.change_7d}
            width={82}
            height={24}
            showTooltip={false}
          />
        ),
      },
      {
        id: 'volume',
        accessorKey: 'volume_exalted',
        header: t('dash.mkt.col.vol', undefined, lang),
        size: 112,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="text-right tabular-nums leading-tight">
            <div className="text-[10px] font-semibold text-text-secondary">
              {row.original.volume_exalted !== null ? `${fmtVolume(row.original.volume_exalted)} Ex` : '—'}
            </div>
            <div className="text-[9px] text-text-muted">
              {row.original.listing_count !== null
                ? t('dash.mkt.listings', { n: row.original.listing_count }, lang)
                : '—'}
            </div>
          </div>
        ),
      },
    ],
    [lang],
  );

  const liveColumns = useMemo<ColumnDef<TradeListing, unknown>[]>(
    () => [
      {
        id: 'price',
        accessorKey: 'exalted_value',
        header: t('dash.mkt.live_col.price', undefined, lang),
        size: 105,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="text-right tabular-nums leading-tight">
            <div className="font-bold text-gold-bright">{fmtEx(row.original.exalted_value)}</div>
            <div className="text-[9px] text-text-muted">
              {row.original.original_amount} {row.original.original_currency}
            </div>
          </div>
        ),
      },
      {
        id: 'seller',
        accessorKey: 'seller',
        header: t('dash.mkt.live_col.seller', undefined, lang),
        size: 110,
        cell: ({ row }) => (
          <div className="min-w-0">
            <div className="truncate text-text-primary font-medium">{row.original.seller}</div>
            <div className="text-[9px] text-text-muted">
              {row.original.sale_type === 'securable'
                ? t('overlay.sale.instant', undefined, lang)
                : t('overlay.sale.whisper', undefined, lang)}
            </div>
          </div>
        ),
      },
      {
        id: 'age',
        accessorKey: 'age_text',
        header: t('dash.mkt.live_col.age', undefined, lang),
        size: 62,
        meta: { align: 'center' },
        cell: ({ row }) => <span className="text-text-muted tabular-nums">{row.original.age_text || '—'}</span>,
      },
      {
        id: 'summary',
        enableSorting: false,
        header: t('dash.mkt.live_col.summary', undefined, lang),
        size: 175,
        cell: ({ row }) => (
          <span className="text-[10px] text-text-secondary truncate">
            {buildModSummary(row.original.parsed_item) || row.original.item_name}
          </span>
        ),
      },
      {
        id: 'actions',
        enableSorting: false,
        header: t('dash.mkt.live_col.actions', undefined, lang),
        size: 215,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => {
          const lst = row.original;
          const isConfirm = confirmHideoutId === lst.listing_id;
          return (
            <div className="flex items-center justify-end gap-1">
              <button
                type="button"
                title={t('overlay.tip.row_trade', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void runOpenExternal(lst.seller_url || liveResult?.trade_url || '', lang);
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
                className="px-1.5 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-hover hover:text-text-primary cursor-pointer inline-flex items-center gap-0.5"
              >
                <MessageSquare size={10} />
              </button>
              <button
                type="button"
                title={t('dash.mkt.live_watch_tip', undefined, lang)}
                onClick={(e) => {
                  e.stopPropagation();
                  void convertToLiveSearch(
                    {
                      label: selectedQuote?.name || lst.item_name || query,
                      query_text: selectedQuote?.name || lst.item_name || query,
                      rarity: selectedQuote?.category.toLowerCase().includes('unique') ? 'unique' : '',
                      max_price: Math.ceil(lst.exalted_value * 1.1),
                      price_currency: 'exalted',
                      instant_only: instantOnly,
                    },
                    league,
                    lang,
                  );
                }}
                className="px-1.5 py-0.5 rounded border border-status-info/70 bg-status-info-bg text-[10px] font-semibold text-status-info-text hover:brightness-110 cursor-pointer inline-flex items-center gap-0.5"
              >
                <Zap size={10} />
              </button>
            </div>
          );
        },
      },
    ],
    [lang, confirmHideoutId, liveResult?.trade_url, selectedQuote, query, instantOnly, league],
  );

  const radarColumns = useMemo<ColumnDef<FlipOpportunity, unknown>[]>(
    () => [
      {
        id: 'name',
        accessorKey: 'name',
        header: t('dash.exchange.col.item', undefined, lang),
        size: 210,
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="font-semibold text-text-primary truncate">{row.original.name}</span>
            {row.original.estimated ? (
              <span className="shrink-0 px-1 py-0 rounded bg-gold-bg border border-border-gold text-[8px] font-bold text-gold-bright">
                {t('dash.exchange.est_badge', undefined, lang)}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: 'category',
        accessorKey: 'category',
        header: t('dash.exchange.col.cat', undefined, lang),
        size: 120,
        cell: ({ row }) => (
          <span className="text-[10px] text-text-chip truncate">
            {categoryLabel(row.original.category, lang)}
          </span>
        ),
      },
      {
        id: 'exalted_value',
        accessorKey: 'exalted_value',
        header: t('dash.exchange.col.ex', undefined, lang),
        size: 100,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">
            {fmtEx(row.original.exalted_value)}
          </span>
        ),
      },
      {
        id: 'change_7d',
        accessorKey: 'change_7d',
        header: t('dash.exchange.col.chg', undefined, lang),
        size: 90,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const val = row.original.change_7d;
          return (
            <span
              className={`inline-flex items-center gap-0.5 font-semibold tabular-nums ${trendClass(val)}`}
            >
              {val > 0 ? <TrendingUp size={11} /> : val < 0 ? <TrendingDown size={11} /> : null}
              <span>{fmtPct(val)}</span>
            </span>
          );
        },
      },
      {
        id: 'volume_exalted',
        accessorKey: 'volume_exalted',
        header: t('dash.exchange.col.vol', undefined, lang),
        size: 110,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="text-text-secondary tabular-nums">
            {fmtVolume(row.original.volume_exalted)} Ex
          </span>
        ),
      },
      {
        id: 'score',
        accessorKey: 'score',
        header: t('dash.exchange.col.score', undefined, lang),
        size: 90,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="px-2 py-0.5 rounded bg-gold-chip-bg border border-border-gold text-gold-bright font-bold tabular-nums">
            {fmtNum(row.original.score, 1)}
          </span>
        ),
      },
    ],
    [lang],
  );

  const selectedIcon = selectedQuote ? resolveIconUrl(selectedQuote.icon_url) : '';

  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5">
      {/* Sub-tab switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label={t('dash.tab.market', undefined, lang)}
          className="inline-flex items-center gap-1 p-0.5 rounded-md bg-bg-mode border border-border-default"
        >
          <button
            type="button"
            role="tab"
            id="mkt-subtab-prices"
            aria-selected={subTab === 'prices'}
            onClick={() => setSubTab('prices')}
            className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer transition-colors ${
              subTab === 'prices'
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                : 'border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated'
            }`}
          >
            {t('dash.mkt.sub.prices', undefined, lang)}
          </button>
          <button
            type="button"
            role="tab"
            id="mkt-subtab-exchange"
            aria-selected={subTab === 'exchange'}
            onClick={() => setSubTab('exchange')}
            className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer transition-colors ${
              subTab === 'exchange'
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                : 'border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated'
            }`}
          >
            {t('dash.mkt.sub.exchange', undefined, lang)}
          </button>
        </div>

        {rates ? (
          <div className="flex items-center gap-3 text-[11px] text-text-muted tabular-nums">
            <span>
              1 Div = <strong className="text-gold-bright">{fmtNum(rates.exalted_per_divine, 1)} Ex</strong>
            </span>
            <span>
              1 Chaos = <strong className="text-text-secondary">{fmtNum(rates.exalted_per_chaos, 2)} Ex</strong>
            </span>
          </div>
        ) : null}
      </div>

      {subTab === 'prices' ? (
        <div className="flex flex-col flex-1 min-h-0 gap-2.5">
          {/* Toolbar */}
          <div className="flex flex-wrap items-center gap-2 p-2.5 rounded-lg border border-border-default bg-bg-card">
            <select
              aria-label={t('dash.mkt.col.cat', undefined, lang)}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              {quoteCategories.map((cat) => (
                <option key={cat} value={cat}>
                  {categoryLabel(cat, lang)}
                </option>
              ))}
            </select>

            <div className="relative flex-1 min-w-[200px]">
              <Search
                size={13}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted"
              />
              <input
                id="market-search-input"
                type="text"
                value={query}
                placeholder={t('dash.mkt.ph', undefined, lang)}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    void runLiveTradeSearch();
                  }
                }}
                className="w-full h-7 pl-8 pr-3 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
              />
            </div>

            <label
              title={t('dash.mkt.all_cats_tip', undefined, lang)}
              className="inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer select-none"
            >
              <input
                type="checkbox"
                checked={includeAll}
                onChange={(e) => setIncludeAll(e.target.checked)}
                className="accent-gold-mid"
              />
              <span>{t('dash.mkt.all_cats', undefined, lang)}</span>
            </label>

            <button
              type="button"
              disabled={liveSearching}
              title={t('dash.mkt.live_tip', undefined, lang)}
              onClick={() => void runLiveTradeSearch()}
              className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid disabled:opacity-60 cursor-pointer inline-flex items-center gap-1.5"
            >
              <Search size={12} strokeWidth={2.4} />
              <span>
                {liveSearching
                  ? t('overlay.btn.searching', undefined, lang)
                  : t('dash.mkt.live_btn', undefined, lang)}
              </span>
            </button>

            <button
              type="button"
              disabled={loadingQuotes}
              title={t('dash.btn.refresh', undefined, lang)}
              onClick={() => void loadQuotes({ forceRefresh: true })}
              className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-text-secondary text-[11px] font-semibold hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
            >
              <RefreshCw size={12} className={loadingQuotes ? 'animate-spin' : ''} />
              <span>{t('dash.btn.refresh', undefined, lang)}</span>
            </button>
          </div>

          {/* Main Split */}
          <div className="flex-1 min-h-0">
            <ResizableSplit
              layoutKey="market.explorer"
              direction="horizontal"
              className="h-full"
              panels={[
                {
                  id: 'market-quotes-pane',
                  defaultSize: 55,
                  minSize: 32,
                  className: 'flex flex-col min-h-0 pr-1',
                  content: (
                    <ResizableTable
                      data={quotes}
                      columns={quoteColumns}
                      layoutKey="market.quotes"
                      getRowId={quoteRowId}
                      selectedRowId={selectedQuoteId}
                      onRowClick={(q) => {
                        const idx = quotes.indexOf(q);
                        handleSelectQuote(q, quoteRowId(q, Math.max(0, idx)));
                      }}
                      estimateRowHeight={40}
                      maxHeight="100%"
                      showResetButton
                      className="flex-1 min-h-0"
                    />
                  ),
                },
                {
                  id: 'market-detail-pane',
                  defaultSize: 45,
                  minSize: 30,
                  className: 'flex flex-col min-h-0 pl-1 gap-2.5 overflow-y-auto',
                  content: (
                    <div className="flex flex-col gap-2.5 min-h-0">
                      {/* Selected Quote Header & 7d History Chart */}
                      <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2.5">
                        {selectedQuote ? (
                          <>
                            <div className="flex items-start justify-between gap-3">
                              <div className="flex items-center gap-2.5 min-w-0">
                                {selectedIcon ? (
                                  <img
                                    src={selectedIcon}
                                    alt={selectedQuote.name}
                                    className="w-10 h-10 object-contain rounded border border-border-gold-dim bg-bg-void p-1 shrink-0"
                                  />
                                ) : (
                                  <div className="w-10 h-10 rounded border border-border-gold-dim bg-bg-mode flex items-center justify-center text-sm font-bold text-gold-bright shrink-0">
                                    {selectedQuote.name.slice(0, 1).toUpperCase()}
                                  </div>
                                )}
                                <div className="min-w-0">
                                  <h3 className="text-sm font-bold text-gold-pale truncate">
                                    {selectedQuote.name}
                                  </h3>
                                  <div className="text-[11px] text-text-muted truncate">
                                    {selectedQuote.base_type && selectedQuote.base_type !== selectedQuote.name
                                      ? `${selectedQuote.base_type} · `
                                      : ''}
                                    {categoryLabel(selectedQuote.category, lang)}
                                  </div>
                                </div>
                              </div>

                              <button
                                type="button"
                                title={t('dash.mkt.live_watch_tip', undefined, lang)}
                                onClick={() =>
                                  void convertToLiveSearch(
                                    {
                                      label: selectedQuote.name,
                                      query_text: selectedQuote.name,
                                      rarity: selectedQuote.category.toLowerCase().includes('unique')
                                        ? 'unique'
                                        : '',
                                      instant_only: instantOnly,
                                    },
                                    league,
                                    lang,
                                  )
                                }
                                className="px-2.5 py-1 rounded border border-status-info/70 bg-status-info-bg text-[11px] font-semibold text-status-info-text hover:brightness-110 cursor-pointer inline-flex items-center gap-1 shrink-0"
                              >
                                <Zap size={12} />
                                <span>{t('dash.mkt.live_watch_btn', undefined, lang)}</span>
                              </button>
                            </div>

                            <div className="grid grid-cols-3 gap-2">
                              <KpiCard
                                label={t('dash.mkt.col.ex', undefined, lang)}
                                value={fmtEx(selectedQuote.exalted_value)}
                                accent="gold"
                              />
                              <KpiCard
                                label={t('dash.mkt.col.div', undefined, lang)}
                                value={fmtDiv(selectedQuote.divine_value)}
                                accent="neutral"
                              />
                              <KpiCard
                                label={t('dash.mkt.col.chg', undefined, lang)}
                                value={fmtPct(selectedQuote.change_7d)}
                                accent={
                                  (selectedQuote.change_7d ?? 0) > 0
                                    ? 'success'
                                    : (selectedQuote.change_7d ?? 0) < 0
                                      ? 'danger'
                                      : 'neutral'
                                }
                              />
                            </div>

                            <div className="rounded-md border border-border-subtle bg-bg-studio p-2.5 space-y-1.5">
                              <div className="flex items-center justify-between gap-2 text-[10px]">
                                <span className="font-bold uppercase tracking-wider text-text-header">
                                  {t('dash.mkt.chart_title', undefined, lang)}
                                </span>
                                <span className="text-text-muted">
                                  {t('dash.mkt.chart_src_ninja', { src: selectedQuote.source || 'poe.ninja' }, lang)}
                                </span>
                              </div>
                              <SparklineSvg
                                data={selectedQuote.sparkline}
                                currentExalted={selectedQuote.exalted_value}
                                change7d={selectedQuote.change_7d}
                                width={420}
                                height={112}
                                showAxes
                                showTooltip
                                emptyLabel={t('dash.mkt.chart_no_data', undefined, lang)}
                              />
                              {historySummary ? (
                                <div className="flex items-center justify-between text-[10px] text-text-muted tabular-nums pt-0.5">
                                  <span>
                                    {t('dash.mkt.chart_min', undefined, lang)}:{' '}
                                    <strong className="text-text-secondary">{fmtEx(historySummary.min)}</strong>
                                  </span>
                                  <span>
                                    {t('dash.mkt.chart_avg', undefined, lang)}:{' '}
                                    <strong className="text-text-secondary">{fmtEx(historySummary.avg)}</strong>
                                  </span>
                                  <span>
                                    {t('dash.mkt.chart_max', undefined, lang)}:{' '}
                                    <strong className="text-text-secondary">{fmtEx(historySummary.max)}</strong>
                                  </span>
                                </div>
                              ) : null}
                            </div>
                          </>
                        ) : (
                          <div className="py-6 text-center text-xs text-text-muted">
                            {t('dash.mkt.chart_hint', undefined, lang)}
                          </div>
                        )}
                      </section>

                      {/* Unique Stat / Roll Filter Bar */}
                      <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <Sparkles size={13} className="text-gold-mid" />
                            <span className="text-[11px] font-bold text-gold-light">
                              {t('dash.mkt.roll.toggle_count', { n: uniqueOptions.length }, lang)}
                            </span>
                            {activeRollCount > 0 ? (
                              <span className="px-1.5 py-0 rounded-full bg-gold-bg border border-border-gold text-[9px] font-bold text-gold-bright tabular-nums">
                                {t('dash.mkt.roll.active_count', { n: activeRollCount }, lang)}
                              </span>
                            ) : null}
                          </div>

                          <div className="flex items-center gap-1.5">
                            {activeRollCount > 0 ? (
                              <button
                                type="button"
                                onClick={() => setRollValues({})}
                                className="px-2 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-muted hover:text-text-primary cursor-pointer"
                              >
                                {t('dash.mkt.roll.clear', undefined, lang)}
                              </button>
                            ) : null}
                            <button
                              type="button"
                              disabled={liveSearching}
                              title={t('dash.mkt.roll.apply_tip', undefined, lang)}
                              onClick={() => void runLiveTradeSearch()}
                              className="px-2.5 py-0.5 rounded border border-border-gold bg-gold-chip-bg text-[10px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer"
                            >
                              {t('dash.mkt.roll.apply', undefined, lang)}
                            </button>
                          </div>
                        </div>

                        {uniqueOptions.length > 0 ? (
                          <div className="grid grid-cols-1 gap-1.5 max-h-48 overflow-y-auto pr-1">
                            {uniqueOptions.map((opt) => {
                              const cur = rollValues[opt.stat_id] ?? {
                                stat_id: opt.stat_id,
                                min_val: null,
                                max_val: null,
                              };
                              const rangeTip =
                                opt.obs_min !== null && opt.obs_max !== null
                                  ? t('dash.mkt.roll.range_tip', { lo: opt.obs_min, hi: opt.obs_max }, lang)
                                  : undefined;
                              return (
                                <div
                                  key={opt.stat_id}
                                  title={rangeTip}
                                  className="flex flex-wrap items-center gap-1.5 px-2 py-1 rounded border border-rarity-unique-border/60 bg-rarity-unique-bg/30"
                                >
                                  <div className="flex-1 min-w-[140px]">
                                    <div className="flex items-center gap-1">
                                      <span className="text-[10px] font-medium text-text-primary truncate">
                                        {opt.label}
                                      </span>
                                      {opt.variable ? (
                                        <span className="shrink-0 px-1 rounded bg-gold-bg border border-border-gold text-[8px] font-bold text-gold-bright">
                                          VAR
                                        </span>
                                      ) : null}
                                    </div>
                                    {opt.obs_min !== null && opt.obs_max !== null ? (
                                      <div className="text-[9px] text-text-muted tabular-nums">
                                        {opt.obs_min} – {opt.obs_max}
                                      </div>
                                    ) : null}
                                  </div>
                                  <StepperNumberInput
                                    value={cur.min_val}
                                    onChange={(min_val) =>
                                      setRollValues((prev) => ({
                                        ...prev,
                                        [opt.stat_id]: { ...cur, min_val },
                                      }))
                                    }
                                    placeholder={t('dash.mkt.roll.min_ph', undefined, lang)}
                                    aria-label={`${opt.label} min`}
                                    clearable
                                  />
                                  <StepperNumberInput
                                    value={cur.max_val}
                                    onChange={(max_val) =>
                                      setRollValues((prev) => ({
                                        ...prev,
                                        [opt.stat_id]: { ...cur, max_val },
                                      }))
                                    }
                                    placeholder={t('dash.mkt.roll.max_ph', undefined, lang)}
                                    aria-label={`${opt.label} max`}
                                    clearable
                                  />
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="text-[11px] text-text-subtle">
                            {t('dash.mkt.roll.empty_hint', undefined, lang)}
                          </div>
                        )}
                      </section>

                      {/* Live Trade2 Search Listings */}
                      <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-text-header">
                            {t('dash.mkt.live_title', undefined, lang)}
                          </span>
                          <div className="flex items-center gap-2">
                            <label className="inline-flex items-center gap-1 text-[10px] text-text-secondary cursor-pointer">
                              <input
                                type="checkbox"
                                checked={instantOnly}
                                onChange={(e) => setInstantOnly(e.target.checked)}
                                className="accent-gold-mid"
                              />
                              <span>{t('dash.mkt.live_instant', undefined, lang)}</span>
                            </label>
                            {(liveResult?.trade_url || liveContext?.trade_url) ? (
                              <button
                                type="button"
                                title={t('dash.mkt.live_open_tip', undefined, lang)}
                                onClick={() =>
                                  void runOpenExternal(liveResult?.trade_url || liveContext?.trade_url || '', lang)
                                }
                                className="px-2 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
                              >
                                {t('dash.mkt.live_open_btn', undefined, lang)}
                              </button>
                            ) : null}
                          </div>
                        </div>

                        {liveError ? <StatusBanner kind="error" message={liveError} /> : null}
                        {liveResult?.warning ? <StatusBanner kind="warning" message={liveResult.warning} /> : null}

                        {liveResult && liveResult.listings.length > 0 ? (
                          <div className="text-[10px] text-text-muted tabular-nums">
                            {t(
                              'dash.mkt.live_summary',
                              {
                                total: liveResult.total,
                                min: fmtEx(liveResult.min_exalted),
                                med: fmtEx(liveResult.median_exalted),
                                max: fmtEx(liveResult.max_exalted),
                              },
                              lang,
                            )}
                          </div>
                        ) : null}

                        {liveSearching ? (
                          <div className="py-5 text-center text-xs text-text-muted">
                            {t('dash.mkt.live_searching', undefined, lang)}
                          </div>
                        ) : liveResult && liveResult.listings.length > 0 ? (
                          <ResizableTable
                            data={liveResult.listings}
                            columns={liveColumns}
                            layoutKey="market.live_listings"
                            getRowId={(r) => r.listing_id}
                            onRowHoverItem={(listing, rect) =>
                              emitHoverItemPreview(listing?.parsed_item ?? null, rect, listing)
                            }
                            estimateRowHeight={38}
                            maxHeight={260}
                          />
                        ) : (
                          <div className="py-4 text-center text-[11px] text-text-subtle">
                            {liveResult
                              ? t('dash.mkt.live_empty', undefined, lang)
                              : t('dash.mkt.live_idle', undefined, lang)}
                          </div>
                        )}
                      </section>
                    </div>
                  ),
                },
              ]}
            />
          </div>
        </div>
      ) : (
        /* Exchange & Ange Flip Radar Sub-Tab */
        <div className="flex flex-col flex-1 min-h-0 gap-3 overflow-y-auto pr-0.5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {/* Conversion Route Calculator */}
            <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ArrowLeftRight size={14} className="text-gold-bright" />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                    {t('dash.exchange.route_hdr', undefined, lang)}
                  </h3>
                </div>
                <button
                  type="button"
                  disabled={loadingRoutes}
                  onClick={() => void handleComputeRoute()}
                  className="px-2.5 py-1 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer"
                >
                  {t('dash.exchange.calc', undefined, lang)}
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto_1fr] gap-2 items-end">
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.amount', undefined, lang)}
                  </label>
                  <StepperNumberInput
                    value={routeAmount}
                    onChange={setRouteAmount}
                    min={0.01}
                    step={1}
                    precision={2}
                    size="md"
                    className="w-full"
                    aria-label={t('dash.exchange.amount', undefined, lang)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.from', undefined, lang)}
                  </label>
                  <select
                    value={fromCurrency}
                    onChange={(e) => setFromCurrency(e.target.value)}
                    className="w-full h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
                  >
                    {currencyOptions.map((cur) => (
                      <option key={cur} value={cur}>
                        {currencyLabel(cur)}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="button"
                  aria-label="Swap currencies"
                  onClick={() => {
                    const prevFrom = fromCurrency;
                    setFromCurrency(toCurrency);
                    setToCurrency(prevFrom);
                  }}
                  className="h-7 px-2 rounded border border-border-default bg-bg-chip text-gold-light hover:border-border-gold-focus cursor-pointer"
                >
                  <ArrowLeftRight size={13} />
                </button>
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.to', undefined, lang)}
                  </label>
                  <select
                    value={toCurrency}
                    onChange={(e) => setToCurrency(e.target.value)}
                    className="w-full h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
                  >
                    {currencyOptions.map((cur) => (
                      <option key={cur} value={cur}>
                        {currencyLabel(cur)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-1.5">
                {routes.length > 0 ? (
                  routes.map((rt, idx) => (
                    <div
                      key={`${rt.path}-${idx}`}
                      className={`rounded-md border px-3 py-2 flex items-center justify-between gap-3 ${
                        idx === 0
                          ? 'border-border-gold bg-gold-bg/50'
                          : 'border-border-subtle bg-bg-studio'
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-bold text-text-primary truncate">{rt.path}</div>
                        <div className="text-[10px] text-text-muted">
                          {rt.hops} hop · {rt.note || currencyLabel(toCurrency)}
                        </div>
                      </div>
                      <div className="text-right tabular-nums shrink-0">
                        <div className="text-sm font-bold text-gold-bright">
                          {fmtNum(rt.output_amount, rt.output_amount >= 100 ? 1 : 3)}
                        </div>
                        <div className="text-[10px] text-text-muted">
                          1 : {fmtNum(rt.effective_rate, 3)}
                        </div>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="text-[11px] text-text-subtle py-2 text-center">—</div>
                )}
              </div>
            </section>

            {/* Manual Ange Flip ROI Calculator */}
            <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Calculator size={14} className="text-gold-bright" />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                    {t('dash.exchange.manual_hdr', undefined, lang)}
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => void handleComputeManualFlip()}
                  className="px-2.5 py-1 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer"
                >
                  {t('dash.exchange.calc', undefined, lang)}
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.buy_ex', undefined, lang)}
                  </label>
                  <StepperNumberInput
                    value={buyPriceEx}
                    onChange={setBuyPriceEx}
                    min={0}
                    step={1}
                    precision={2}
                    size="md"
                    className="w-full"
                    aria-label={t('dash.exchange.buy_ex', undefined, lang)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.sell_ex', undefined, lang)}
                  </label>
                  <StepperNumberInput
                    value={sellPriceEx}
                    onChange={setSellPriceEx}
                    min={0}
                    step={1}
                    precision={2}
                    size="md"
                    className="w-full"
                    aria-label={t('dash.exchange.sell_ex', undefined, lang)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.qty', undefined, lang)}
                  </label>
                  <StepperNumberInput
                    value={flipQty}
                    onChange={setFlipQty}
                    min={1}
                    step={1}
                    size="md"
                    className="w-full"
                    aria-label={t('dash.exchange.qty', undefined, lang)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-semibold text-text-muted">
                    {t('dash.exchange.gold_fee', undefined, lang)}
                  </label>
                  <StepperNumberInput
                    value={goldFeePerTrade}
                    onChange={setGoldFeePerTrade}
                    min={0}
                    step={250}
                    size="md"
                    className="w-full"
                    aria-label={t('dash.exchange.gold_fee', undefined, lang)}
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                <KpiCard
                  label={t('dash.exchange.net_ex', undefined, lang)}
                  value={fmtEx(manualFlip?.net_profit_ex)}
                  accent={
                    (manualFlip?.net_profit_ex ?? 0) > 0
                      ? 'success'
                      : (manualFlip?.net_profit_ex ?? 0) < 0
                        ? 'danger'
                        : 'neutral'
                  }
                />
                <KpiCard
                  label={t('dash.exchange.roi_pct', undefined, lang)}
                  value={fmtPct(manualFlip?.roi_pct)}
                  accent={(manualFlip?.roi_pct ?? 0) >= 0 ? 'gold' : 'danger'}
                />
                <KpiCard
                  label="Gold"
                  value={manualFlip ? manualFlip.total_gold.toLocaleString() : '—'}
                  accent="neutral"
                />
                <KpiCard
                  label={t('dash.exchange.gold_roi', undefined, lang)}
                  value={manualFlip ? fmtNum(manualFlip.ex_per_10k_gold, 1) : '—'}
                  accent="info"
                />
              </div>
            </section>
          </div>

          {/* Flip Radar Table */}
          <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2 flex-1 min-h-[260px] flex flex-col">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                  {t('dash.exchange.radar_hdr', undefined, lang)}
                </h3>
                <span className="px-1.5 py-0.5 rounded bg-gold-bg border border-border-gold text-[9px] font-bold text-gold-bright">
                  {t('dash.exchange.est_badge', undefined, lang)}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <StepperNumberInput
                  value={flipTopN}
                  onChange={setFlipTopN}
                  min={5}
                  max={100}
                  step={5}
                  aria-label="Top N"
                />
                <button
                  type="button"
                  disabled={loadingRadar}
                  onClick={() => void handleLoadRadar()}
                  className="h-6 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
                >
                  <RefreshCw size={11} className={loadingRadar ? 'animate-spin' : ''} />
                  <span>{t('dash.btn.refresh', undefined, lang)}</span>
                </button>
              </div>
            </div>

            <ResizableTable
              data={flipRadar}
              columns={radarColumns}
              layoutKey="market.flip_radar"
              getRowId={(r, i) => `${r.name}-${i}`}
              onRowClick={(row) => {
                setBuyPriceEx(Math.max(0.1, Number((row.exalted_value * 0.96).toFixed(2))));
                setSellPriceEx(Math.max(0.1, Number((row.exalted_value * 1.06).toFixed(2))));
              }}
              estimateRowHeight={34}
              maxHeight={340}
              className="flex-1 min-h-0"
            />
          </section>
        </div>
      )}
    </div>
  );
}

export default MarketTab;
