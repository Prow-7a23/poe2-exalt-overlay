import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  Bell,
  Check,
  ExternalLink,
  Flame,
  Grid2x2,
  Layers,
  Navigation,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Square,
  Trash2,
  TrendingUp,
} from 'lucide-react';
import {
  KpiCard,
  ResizableTable,
  StatusBanner,
  StepperNumberInput,
  VerdictPill,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  shopGetHistory,
  shopGetProfitLedger,
  shopGetRepriceLadder,
  shopScan,
  shopSetCraftCost,
  stashToggleOverlay,
  triageDump,
  watcherDeleteRule,
  watcherListRules,
  watcherSaveRule,
  watcherSetInterval,
  watcherToggle,
} from '@/ipc/commands';
import { emitEvent } from '@/ipc/events';
import type {
  ProfitLedger,
  RepriceRecommendation,
  ShopItemAudit,
  ShopScanResult,
  SoldShopEvent,
  StashOverlayCellHighlight,
  TriageDumpResponse,
  TriageResult,
  WatchHit,
  WatchRule,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  emitHoverItemPreview,
  fmtDiv,
  fmtDurationHours,
  fmtEx,
  fmtNum,
  fmtPct,
  runHideoutAction,
  runOpenExternal,
  trKey,
} from './shared';

type ShopSubTab = 'listings' | 'ledger' | 'watcher';

interface CategoryRow {
  category: string;
  count: number;
  exalted: number;
}

interface RuleDraft {
  rule_id: string | null;
  name: string;
  max_price_ex: number | null;
  interval_s: number | null;
  query_text: string;
  enabled: boolean;
}

const EMPTY_DRAFT: RuleDraft = {
  rule_id: null,
  name: '',
  max_price_ex: 50,
  interval_s: 60,
  query_text: '',
  enabled: true,
};

function verdictTone(action: string): string {
  switch (action) {
    case 'raise':
      return 'text-status-success-text';
    case 'lower':
      return 'text-status-warning-text';
    case 'disenchant':
      return 'text-text-muted';
    case 'recheck':
      return 'text-status-info-text';
    default:
      return 'text-text-secondary';
  }
}

export function ShopTab() {
  const lang = useAppStore((s) => s.language);
  const config = useAppStore((s) => s.config);
  const league = config?.league;
  const gridSize = config?.stash_highlight_grid ?? 12;
  const showToast = useAppStore((s) => s.showToast);

  const [subTab, setSubTab] = useState<ShopSubTab>('listings');

  // --- Listings & Triage state ---
  const [accountName, setAccountName] = useState<string>(config?.account_name ?? '');
  const [scanResult, setScanResult] = useState<ShopScanResult | null>(null);
  const [scanning, setScanning] = useState<boolean>(false);
  const [tabFilter, setTabFilter] = useState<string>('ALL');
  const [repriceMap, setRepriceMap] = useState<Record<string, RepriceRecommendation>>({});
  const [repriceBanner, setRepriceBanner] = useState<string | null>(null);
  const [triageRes, setTriageRes] = useState<TriageDumpResponse | null>(null);
  const [overlayOn, setOverlayOn] = useState<boolean>(config?.stash_highlight_enabled ?? false);
  const [heatmapOn, setHeatmapOn] = useState<boolean>(config?.stash_heatmap_enabled ?? false);
  const [triageOn, setTriageOn] = useState<boolean>(false);
  const [selectedListingId, setSelectedListingId] = useState<string | null>(null);

  // --- Profit Ledger state ---
  const [ledger, setLedger] = useState<ProfitLedger | null>(null);
  const [soldHistory, setSoldHistory] = useState<SoldShopEvent[]>([]);
  const [loadingLedger, setLoadingLedger] = useState<boolean>(false);
  const [craftCostDrafts, setCraftCostDrafts] = useState<Record<string, number | null>>({});

  // --- Watcher state ---
  const [watcherEnabled, setWatcherEnabled] = useState<boolean>(false);
  const [watcherInterval, setWatcherInterval] = useState<number | null>(60);
  const [rules, setRules] = useState<WatchRule[]>([]);
  const [hits, setHits] = useState<WatchHit[]>([]);
  const [ruleDraft, setRuleDraft] = useState<RuleDraft>(EMPTY_DRAFT);
  const [editingRule, setEditingRule] = useState<boolean>(false);

  useEffect(() => {
    if (config?.account_name && !accountName) {
      setAccountName(config.account_name);
    }
  }, [config?.account_name, accountName]);

  const emitStashOverlay = useCallback(
    (cells: StashOverlayCellHighlight[], opts?: { visible?: boolean; heatmap?: boolean; tab?: string }) => {
      void emitEvent('stash-overlay-update', {
        visible: opts?.visible ?? overlayOn,
        grid_size: gridSize === 24 ? 24 : 12,
        cells,
        tab_name: opts?.tab ?? (tabFilter === 'ALL' ? undefined : tabFilter),
        heatmap: opts?.heatmap ?? heatmapOn,
      });
    },
    [overlayOn, gridSize, tabFilter, heatmapOn],
  );

  const handleScan = useCallback(async () => {
    const acct = accountName.trim() || config?.account_name || '';
    if (!acct) {
      showToast(t('trade.enter_account', undefined, lang), 'warning');
      return;
    }
    setScanning(true);
    try {
      const [res, ladder] = await Promise.all([
        shopScan(acct, league, null),
        shopGetRepriceLadder().catch(() => ({} as Record<string, RepriceRecommendation>)),
      ]);
      setScanResult(res);
      setRepriceMap(ladder);
      if (res.error) {
        showToast(t('app.shop.scan_err', { err: res.error }, lang), 'error');
      }
      if (res.sold_events.length > 0) {
        setSoldHistory(res.sold_events);
      }
    } catch (err) {
      showToast(t('app.shop.scan_err', { err: String(err) }, lang), 'error');
    } finally {
      setScanning(false);
    }
  }, [accountName, config?.account_name, league, lang, showToast]);

  const handleLoadReprice = useCallback(async () => {
    try {
      const ladder = await shopGetRepriceLadder();
      setRepriceMap(ladder);
      let raise_n = 0;
      let lower_n = 0;
      let recheck_n = 0;
      let disenchant_n = 0;
      let hold_n = 0;
      for (const rec of Object.values(ladder)) {
        if (rec.action === 'raise') raise_n += 1;
        else if (rec.action === 'lower') lower_n += 1;
        else if (rec.action === 'disenchant') disenchant_n += 1;
        else if (rec.action === 'recheck') recheck_n += 1;
        else hold_n += 1;
      }
      setRepriceBanner(
        t('dash.shop.reprice.summary', { raise_n, lower_n, recheck_n, disenchant_n, hold_n }, lang),
      );
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [lang, showToast]);

  const handleToggleStashOverlay = useCallback(async () => {
    try {
      const next = await stashToggleOverlay();
      setOverlayOn(next);
      const items = scanResult?.items ?? [];
      const cells: StashOverlayCellHighlight[] = items
        .filter((it) => it.stash_x !== null && it.stash_y !== null)
        .filter((it) => tabFilter === 'ALL' || it.tab_name === tabFilter)
        .map((it) => ({
          col: it.stash_x ?? 0,
          row: it.stash_y ?? 0,
          tier: it.verdict === 'very_low' || it.verdict === 'low' ? 'gold' : 'match',
          label: it.item.name || it.item.base_type,
        }));
      emitStashOverlay(cells, { visible: next });
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [scanResult?.items, tabFilter, emitStashOverlay, showToast]);

  const handleToggleHeatmap = useCallback(() => {
    const next = !heatmapOn;
    setHeatmapOn(next);
    if (next) setTriageOn(false);
    const items = scanResult?.items ?? [];
    const cells: StashOverlayCellHighlight[] = items
      .filter((it) => it.stash_x !== null && it.stash_y !== null)
      .filter((it) => tabFilter === 'ALL' || it.tab_name === tabFilter)
      .map((it) => ({
        col: it.stash_x ?? 0,
        row: it.stash_y ?? 0,
        color:
          it.verdict === 'very_low' || it.verdict === 'low'
            ? '#f46060'
            : it.verdict === 'fair'
              ? '#3ddc84'
              : '#c864e8',
        label: it.item.name || it.item.base_type,
      }));
    emitStashOverlay(cells, { visible: next, heatmap: next });
    if (next) setOverlayOn(true);
  }, [heatmapOn, scanResult?.items, tabFilter, emitStashOverlay]);

  const handleToggleTriage = useCallback(async () => {
    const next = !triageOn;
    setTriageOn(next);
    if (!next) {
      emitStashOverlay([], { visible: false, heatmap: false });
      return;
    }
    setHeatmapOn(false);
    try {
      const res = await triageDump(null, null);
      setTriageRes(res);
      const cells: StashOverlayCellHighlight[] = res.results
        .filter((r) => r.stash_x !== null && r.stash_y !== null)
        .filter((r) => tabFilter === 'ALL' || r.tab_name === tabFilter)
        .map((r) => ({
          col: r.stash_x ?? 0,
          row: r.stash_y ?? 0,
          tier: r.tier,
          label: r.est_exalted !== null ? fmtEx(r.est_exalted) : r.tier.toUpperCase(),
        }));
      emitStashOverlay(cells, { visible: true, heatmap: false });
      setOverlayOn(true);
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [triageOn, tabFilter, emitStashOverlay, showToast]);

  const handleRowSelect = useCallback(
    (item: ShopItemAudit) => {
      setSelectedListingId(item.listing_id);
      if (item.stash_x === null || item.stash_y === null) {
        showToast(t('dash.shop.hl.no_coords', undefined, lang), 'info');
        return;
      }
      setOverlayOn(true);
      emitStashOverlay(
        [
          {
            col: item.stash_x,
            row: item.stash_y,
            tier: 'gold',
            label: t(
              'dash.shop.hl.cell_badge',
              {
                tab: item.tab_name,
                title: item.item.name || item.item.base_type,
                x: item.stash_x,
                y: item.stash_y,
              },
              lang,
            ),
          },
        ],
        { visible: true, tab: item.tab_name },
      );
    },
    [emitStashOverlay, lang, showToast],
  );

  const loadLedger = useCallback(async () => {
    setLoadingLedger(true);
    try {
      const acct = accountName.trim() || config?.account_name || null;
      const [led, hist] = await Promise.all([
        shopGetProfitLedger(acct, league),
        shopGetHistory(acct, league),
      ]);
      setLedger(led);
      setSoldHistory(hist);
      const drafts: Record<string, number | null> = {};
      for (const ev of hist) {
        drafts[ev.listing_id] = ev.craft_cost_exalted;
      }
      setCraftCostDrafts(drafts);
    } catch (err) {
      showToast(String(err), 'error');
    } finally {
      setLoadingLedger(false);
    }
  }, [accountName, config?.account_name, league, showToast]);

  const handleSaveCraftCost = useCallback(
    async (listingId: string, nextCost: number | null) => {
      try {
        const acct = accountName.trim() || config?.account_name || null;
        await shopSetCraftCost(league, acct, listingId, nextCost);
        showToast(t('dash.set.saved_ok', undefined, lang), 'success');
        void loadLedger();
      } catch (err) {
        showToast(String(err), 'error');
      }
    },
    [accountName, config?.account_name, league, lang, loadLedger, showToast],
  );

  const loadWatcher = useCallback(async () => {
    try {
      const state = await watcherListRules();
      setWatcherEnabled(state.enabled);
      setWatcherInterval(state.interval_s);
      setRules(state.rules);
      setHits(state.hits);
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [showToast]);

  const handleToggleWatcher = useCallback(async () => {
    try {
      const next = await watcherToggle(!watcherEnabled);
      setWatcherEnabled(next);
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [watcherEnabled, showToast]);

  const handleWatcherIntervalChange = useCallback(
    async (val: number | null) => {
      const clamped = Math.max(45, Math.min(300, Math.round(val ?? 60)));
      setWatcherInterval(clamped);
      try {
        const confirmed = await watcherSetInterval(clamped);
        setWatcherInterval(confirmed);
      } catch (err) {
        showToast(String(err), 'error');
      }
    },
    [showToast],
  );

  const handleSaveRule = useCallback(async () => {
    const trimmedName = ruleDraft.name.trim();
    if (!trimmedName) {
      showToast(t('dash.watcher.col.name', undefined, lang), 'warning');
      return;
    }
    const existing = rules.find((r) => r.rule_id === ruleDraft.rule_id);
    const rule: WatchRule = {
      rule_id: ruleDraft.rule_id ?? `rule-${Date.now()}`,
      name: trimmedName,
      league: league ?? 'Dawn of the Hunt',
      query_payload: ruleDraft.query_text.trim()
        ? { query: { name: ruleDraft.query_text.trim() } }
        : existing?.query_payload ?? {},
      max_price_ex: ruleDraft.max_price_ex,
      interval_s: Math.max(45, Math.min(300, Math.round(ruleDraft.interval_s ?? watcherInterval ?? 60))),
      enabled: ruleDraft.enabled,
      last_seen_ids: existing?.last_seen_ids ?? [],
      last_checked_at: existing?.last_checked_at ?? 0,
      hit_count: existing?.hit_count ?? 0,
      status: ruleDraft.enabled ? 'active' : 'paused',
    };
    try {
      await watcherSaveRule(rule);
      setEditingRule(false);
      setRuleDraft(EMPTY_DRAFT);
      await loadWatcher();
    } catch (err) {
      showToast(String(err), 'error');
    }
  }, [ruleDraft, rules, league, watcherInterval, lang, loadWatcher, showToast]);

  const handleDeleteRule = useCallback(
    async (ruleId: string) => {
      try {
        await watcherDeleteRule(ruleId);
        await loadWatcher();
      } catch (err) {
        showToast(String(err), 'error');
      }
    },
    [loadWatcher, showToast],
  );

  useEffect(() => {
    if (subTab === 'ledger') {
      void loadLedger();
    } else if (subTab === 'watcher') {
      void loadWatcher();
    }
  }, [subTab, loadLedger, loadWatcher]);

  const triageByListing = useMemo(() => {
    const map = new Map<string, TriageResult>();
    for (const r of triageRes?.results ?? []) {
      map.set(r.listing_id, r);
    }
    return map;
  }, [triageRes]);

  const filteredItems = useMemo(() => {
    const list = scanResult?.items ?? [];
    if (tabFilter === 'ALL') return list;
    return list.filter((it) => it.tab_name === tabFilter);
  }, [scanResult, tabFilter]);

  const shopKpis = useMemo(() => {
    const items = filteredItems;
    let totalEx = 0;
    let underCount = 0;
    let overStaleCount = 0;
    for (const it of items) {
      totalEx += it.listed_exalted || 0;
      if (it.verdict === 'very_low' || it.verdict === 'low') underCount += 1;
      if (it.verdict === 'high' || it.verdict === 'very_high' || it.stale) overStaleCount += 1;
    }
    return { count: items.length, totalEx, underCount, overStaleCount };
  }, [filteredItems]);

  const categoryRows = useMemo<CategoryRow[]>(() => {
    if (!ledger) return [];
    return Object.entries(ledger.by_category).map(([category, [count, exalted]]) => ({
      category,
      count,
      exalted,
    }));
  }, [ledger]);

  const listingColumns = useMemo<ColumnDef<ShopItemAudit, unknown>[]>(
    () => [
      {
        id: 'tab',
        accessorKey: 'tab_name',
        header: t('dash.shop.col.tab', undefined, lang),
        size: 92,
        cell: ({ row }) => <span className="text-[10px] text-text-chip truncate">{row.original.tab_name}</span>,
      },
      {
        id: 'item',
        accessorFn: (row) => row.item.name || row.item.base_type,
        header: t('dash.shop.col.item', undefined, lang),
        size: 210,
        cell: ({ row }) => {
          const it = row.original;
          const tri = triageByListing.get(it.listing_id);
          return (
            <div className="flex items-center gap-1.5 min-w-0">
              <div className="min-w-0 flex-1">
                <div className="text-[11px] font-semibold text-text-primary truncate">
                  {it.item.name || it.item.base_type}
                </div>
                <div className="text-[9px] text-text-muted truncate">
                  {it.item.base_type}
                  {it.stash_x !== null && it.stash_y !== null ? ` · (${it.stash_x},${it.stash_y})` : ''}
                </div>
              </div>
              {triageOn && tri ? <VerdictPill verdict={tri.tier} /> : null}
            </div>
          );
        },
      },
      {
        id: 'listed',
        accessorKey: 'listed_exalted',
        header: t('dash.shop.col.listed', undefined, lang),
        size: 100,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="text-right tabular-nums leading-tight">
            <div className="font-bold text-gold-bright">{fmtEx(row.original.listed_exalted)}</div>
            <div className="text-[9px] text-text-muted">
              {row.original.listed_amount} {row.original.listed_currency}
            </div>
          </div>
        ),
      },
      {
        id: 'market',
        accessorKey: 'market_exalted',
        header: t('dash.shop.col.market', undefined, lang),
        size: 92,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="tabular-nums text-text-secondary">
            {fmtEx(row.original.market_exalted)}
          </span>
        ),
      },
      {
        id: 'diff',
        accessorKey: 'diff_pct',
        header: t('dash.shop.col.diff', undefined, lang),
        size: 74,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const diff = row.original.diff_pct;
          const cls =
            diff === null
              ? 'text-text-muted'
              : diff < -15
                ? 'text-status-error-text'
                : diff > 20
                  ? 'text-status-warning-text'
                  : 'text-status-success-text';
          return <span className={`font-semibold tabular-nums ${cls}`}>{fmtPct(diff)}</span>;
        },
      },
      {
        id: 'verdict',
        accessorKey: 'verdict',
        header: t('dash.shop.col.status', undefined, lang),
        size: 112,
        meta: { align: 'center' },
        cell: ({ row }) => (
          <VerdictPill
            verdict={row.original.stale ? 'stale' : row.original.verdict}
            label={row.original.verdict_label || undefined}
          />
        ),
      },
      {
        id: 'age',
        accessorKey: 'age_hours',
        header: t('dash.shop.col.age', undefined, lang),
        size: 74,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className={`tabular-nums ${row.original.stale ? 'text-status-warning-text font-semibold' : 'text-text-muted'}`}>
            {row.original.age_text || fmtDurationHours(row.original.age_hours, lang)}
          </span>
        ),
      },
      {
        id: 'reprice',
        enableSorting: false,
        header: t('dash.shop.col.sug', undefined, lang),
        size: 185,
        cell: ({ row }) => {
          const rec = repriceMap[row.original.listing_id];
          if (!rec) {
            return (
              <span className="text-text-muted tabular-nums">
                {row.original.suggested_exalted !== null ? fmtEx(row.original.suggested_exalted) : '—'}
              </span>
            );
          }
          const recPrice = fmtEx(rec.recommended_exalted);
          const text =
            rec.action === 'raise'
              ? t('dash.shop.reprice.raise', { price: recPrice }, lang)
              : rec.action === 'lower'
                ? t('dash.shop.reprice.lower', { pct: Math.round(rec.cut_pct), price: recPrice }, lang)
                : rec.action === 'disenchant'
                  ? t('dash.shop.reprice.disenchant', undefined, lang)
                  : rec.action === 'recheck'
                    ? t('dash.shop.reprice.recheck', undefined, lang)
                    : t('dash.shop.reprice.hold', undefined, lang);
          return <span className={`text-[10px] font-semibold truncate ${verdictTone(rec.action)}`}>{text}</span>;
        },
      },
    ],
    [lang, repriceMap, triageByListing, triageOn],
  );

  const soldColumns = useMemo<ColumnDef<SoldShopEvent, unknown>[]>(
    () => [
      {
        id: 'title',
        accessorKey: 'title',
        header: t('dash.ledger.col.item', undefined, lang),
        size: 185,
        cell: ({ row }) => <span className="font-semibold text-text-primary truncate">{row.original.title}</span>,
      },
      {
        id: 'tab',
        accessorKey: 'tab_name',
        header: t('dash.ledger.col.tab', undefined, lang),
        size: 86,
        cell: ({ row }) => <span className="text-text-chip text-[10px]">{row.original.tab_name}</span>,
      },
      {
        id: 'cat',
        accessorKey: 'item_class',
        header: t('dash.ledger.col.cat', undefined, lang),
        size: 100,
        cell: ({ row }) => <span className="text-text-muted text-[10px] truncate">{row.original.item_class}</span>,
      },
      {
        id: 'price',
        accessorKey: 'listed_exalted',
        header: t('dash.ledger.col.price', undefined, lang),
        size: 98,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">
            {fmtEx(row.original.listed_exalted)}
          </span>
        ),
      },
      {
        id: 'craft_cost',
        enableSorting: false,
        header: t('dash.ledger.col.craft_cost', undefined, lang),
        size: 175,
        meta: { isAction: true, align: 'center' },
        cell: ({ row }) => {
          const ev = row.original;
          const hasDraft = Object.prototype.hasOwnProperty.call(craftCostDrafts, ev.listing_id);
          const draft = hasDraft ? (craftCostDrafts[ev.listing_id] ?? null) : ev.craft_cost_exalted;
          const dirty = draft !== ev.craft_cost_exalted;
          return (
            <div className="flex items-center gap-1">
              <StepperNumberInput
                value={draft}
                onChange={(val) => {
                  setCraftCostDrafts((prev) => ({ ...prev, [ev.listing_id]: val }));
                }}
                min={0}
                step={1}
                clearable
                aria-label={`${ev.title} craft cost`}
              />
              {dirty ? (
                <button
                  type="button"
                  title={t('dash.shop.hl.cal_save', undefined, lang)}
                  aria-label={t('dash.shop.hl.cal_save', undefined, lang)}
                  onClick={() => void handleSaveCraftCost(ev.listing_id, draft)}
                  className="h-6 w-6 shrink-0 inline-flex items-center justify-center rounded border border-border-gold-focus bg-gold-chip-bg text-gold-bright hover:brightness-110 cursor-pointer"
                >
                  <Check size={11} strokeWidth={2.5} />
                </button>
              ) : null}
            </div>
          );
        },
      },
      {
        id: 'net',
        accessorFn: (row) => row.listed_exalted - (row.craft_cost_exalted ?? 0),
        header: t('dash.ledger.col.net', undefined, lang),
        size: 98,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const ev = row.original;
          const hasDraft = Object.prototype.hasOwnProperty.call(craftCostDrafts, ev.listing_id);
          const cost = hasDraft ? (craftCostDrafts[ev.listing_id] ?? 0) : (ev.craft_cost_exalted ?? 0);
          const net = ev.listed_exalted - cost;
          return (
            <span className={`font-bold tabular-nums ${net >= 0 ? 'text-status-success-text' : 'text-status-error-text'}`}>
              {fmtEx(net)}
            </span>
          );
        },
      },
      {
        id: 'dur',
        accessorKey: 'duration_hours',
        header: t('dash.ledger.col.dur', undefined, lang),
        size: 76,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="text-text-muted tabular-nums">
            {row.original.duration_text || fmtDurationHours(row.original.duration_hours, lang)}
          </span>
        ),
      },
      {
        id: 'date',
        accessorKey: 'sold_detected_at',
        header: t('dash.ledger.col.date', undefined, lang),
        size: 132,
        cell: ({ row }) => (
          <span className="text-[10px] text-text-muted tabular-nums truncate">
            {row.original.sold_detected_at ? row.original.sold_detected_at.slice(0, 16).replace('T', ' ') : '—'}
          </span>
        ),
      },
    ],
    [lang, craftCostDrafts, handleSaveCraftCost],
  );

  const categoryColumns = useMemo<ColumnDef<CategoryRow, unknown>[]>(
    () => [
      {
        id: 'category',
        accessorKey: 'category',
        header: t('dash.ledger.col.cat', undefined, lang),
        size: 160,
        cell: ({ row }) => <span className="font-semibold text-text-primary">{row.original.category}</span>,
      },
      {
        id: 'count',
        accessorKey: 'count',
        header: '#',
        size: 64,
        meta: { align: 'right' },
        cell: ({ row }) => <span className="tabular-nums text-text-secondary">{row.original.count}</span>,
      },
      {
        id: 'exalted',
        accessorKey: 'exalted',
        header: 'Exalted',
        size: 110,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">{fmtEx(row.original.exalted)}</span>
        ),
      },
    ],
    [lang],
  );

  const ruleColumns = useMemo<ColumnDef<WatchRule, unknown>[]>(
    () => [
      {
        id: 'name',
        accessorKey: 'name',
        header: t('dash.watcher.col.name', undefined, lang),
        size: 190,
        cell: ({ row }) => <span className="font-semibold text-text-primary truncate">{row.original.name}</span>,
      },
      {
        id: 'max_ex',
        accessorKey: 'max_price_ex',
        header: t('dash.watcher.col.max_ex', undefined, lang),
        size: 92,
        meta: { align: 'right' },
        cell: ({ row }) => <span className="tabular-nums text-gold-light">{fmtEx(row.original.max_price_ex)}</span>,
      },
      {
        id: 'int',
        accessorKey: 'interval_s',
        header: t('dash.watcher.col.int', undefined, lang),
        size: 72,
        meta: { align: 'right' },
        cell: ({ row }) => <span className="tabular-nums text-text-muted">{row.original.interval_s}s</span>,
      },
      {
        id: 'status',
        accessorKey: 'status',
        header: t('dash.watcher.col.status', undefined, lang),
        size: 96,
        meta: { align: 'center' },
        cell: ({ row }) => (
          <VerdictPill
            verdict={row.original.enabled ? 'safe' : 'neutral'}
            label={row.original.enabled ? t('live.toggle.on', undefined, lang) : t('live.toggle.off', undefined, lang)}
          />
        ),
      },
      {
        id: 'hits',
        accessorKey: 'hit_count',
        header: t('dash.watcher.col.hits', undefined, lang),
        size: 72,
        meta: { align: 'right' },
        cell: ({ row }) => <span className="tabular-nums font-bold text-text-primary">{row.original.hit_count}</span>,
      },
      {
        id: 'actions',
        enableSorting: false,
        header: t('dash.watcher.col.act', undefined, lang),
        size: 110,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => {
          const rule = row.original;
          return (
            <div className="flex items-center justify-end gap-1">
              <button
                type="button"
                aria-label="Edit rule"
                onClick={() => {
                  const qObj = rule.query_payload?.['query'] as Record<string, unknown> | undefined;
                  setRuleDraft({
                    rule_id: rule.rule_id,
                    name: rule.name,
                    max_price_ex: rule.max_price_ex,
                    interval_s: rule.interval_s,
                    query_text: typeof qObj?.['name'] === 'string' ? qObj['name'] : '',
                    enabled: rule.enabled,
                  });
                  setEditingRule(true);
                }}
                className="p-1 rounded border border-border-default bg-bg-chip text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
              >
                <Pencil size={11} />
              </button>
              <button
                type="button"
                aria-label="Delete rule"
                onClick={() => void handleDeleteRule(rule.rule_id)}
                className="p-1 rounded border border-border-default bg-bg-chip text-text-muted hover:border-status-error-border hover:bg-status-error-bg hover:text-status-error-text cursor-pointer"
              >
                <Trash2 size={11} />
              </button>
            </div>
          );
        },
      },
    ],
    [lang, handleDeleteRule],
  );

  const hitColumns = useMemo<ColumnDef<WatchHit, unknown>[]>(
    () => [
      {
        id: 'rule',
        accessorKey: 'rule_name',
        header: t('dash.watcher.hcol.rule', undefined, lang),
        size: 140,
        cell: ({ row }) => <span className="text-[10px] font-semibold text-gold-light truncate">{row.original.rule_name}</span>,
      },
      {
        id: 'item',
        accessorFn: (row) => row.listing.item_name,
        header: t('dash.watcher.hcol.item', undefined, lang),
        size: 210,
        cell: ({ row }) => <span className="font-semibold text-text-primary truncate">{row.original.listing.item_name}</span>,
      },
      {
        id: 'price',
        accessorFn: (row) => row.listing.exalted_value,
        header: t('dash.watcher.hcol.price', undefined, lang),
        size: 100,
        meta: { align: 'right' },
        cell: ({ row }) => <span className="font-bold text-gold-bright tabular-nums">{fmtEx(row.original.listing.exalted_value)}</span>,
      },
      {
        id: 'seller',
        accessorFn: (row) => row.listing.seller,
        header: t('dash.watcher.hcol.seller', undefined, lang),
        size: 120,
        cell: ({ row }) => <span className="text-text-secondary truncate">{row.original.listing.seller}</span>,
      },
      {
        id: 'act',
        enableSorting: false,
        header: t('dash.watcher.hcol.act', undefined, lang),
        size: 150,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => (
          <div className="flex items-center justify-end gap-1">
            <button
              type="button"
              onClick={() => void runHideoutAction(row.original.listing, lang)}
              className="px-2 py-0.5 rounded border border-border-gold bg-gold-chip-bg text-[10px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer inline-flex items-center gap-0.5"
            >
              <Navigation size={10} />
              <span>{t('overlay.btn.row_hideout', undefined, lang)}</span>
            </button>
            <button
              type="button"
              onClick={() => void runOpenExternal(row.original.listing.seller_url, lang)}
              className="px-2 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-0.5"
            >
              <ExternalLink size={10} />
              <span>{t('overlay.btn.row_trade', undefined, lang)}</span>
            </button>
          </div>
        ),
      },
    ],
    [lang],
  );

  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5">
      {/* Sub-tab bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label={t('dash.tab.shop', undefined, lang)}
          className="inline-flex items-center gap-1 p-0.5 rounded-md bg-bg-mode border border-border-default"
        >
          {([
            ['listings', 'dash.shop.sub.listings'],
            ['ledger', 'dash.shop.sub.ledger'],
            ['watcher', 'dash.shop.sub.watcher'],
          ] as const).map(([key, labelKey]) => (
            <button
              key={key}
              type="button"
              role="tab"
              id={`shop-subtab-${key}`}
              aria-selected={subTab === key}
              onClick={() => setSubTab(key)}
              className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer transition-colors ${
                subTab === key
                  ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                  : 'border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated'
              }`}
            >
              {t(labelKey, undefined, lang)}
            </button>
          ))}
        </div>
      </div>

      {subTab === 'listings' ? (
        <div className="flex flex-col flex-1 min-h-0 gap-2.5">
          {/* Controls bar */}
          <div className="flex flex-wrap items-center gap-2 p-2.5 rounded-lg border border-border-default bg-bg-card">
            <label className="text-[11px] font-semibold text-text-muted">
              {t('dash.shop.acct_lbl', undefined, lang)}
            </label>
            <input
              type="text"
              value={accountName}
              placeholder={t('dash.shop.acct_ph', undefined, lang)}
              onChange={(e) => setAccountName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void handleScan();
              }}
              className="h-7 w-52 px-2.5 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
            />

            <button
              type="button"
              disabled={scanning}
              onClick={() => void handleScan()}
              className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid disabled:opacity-60 cursor-pointer inline-flex items-center gap-1.5"
            >
              <RefreshCw size={12} className={scanning ? 'animate-spin' : ''} />
              <span>
                {scanning
                  ? t('dash.shop.scanning', undefined, lang)
                  : t('dash.shop.scan', undefined, lang)}
              </span>
            </button>

            <select
              aria-label={t('dash.shop.col.tab', undefined, lang)}
              value={tabFilter}
              onChange={(e) => setTabFilter(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              <option value="ALL">{t('dash.shop.all_tabs', undefined, lang)}</option>
              {(scanResult?.tabs ?? []).map((tab) => (
                <option key={tab} value={tab}>
                  {t('dash.shop.tab_prefix', { name: tab }, lang)}
                </option>
              ))}
            </select>

            <button
              type="button"
              title={t('dash.shop.btn.reprice_tip', undefined, lang)}
              onClick={() => void handleLoadReprice()}
              className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
            >
              <TrendingUp size={12} />
              <span>{t('dash.shop.btn.reprice', undefined, lang)}</span>
            </button>

            <button
              type="button"
              title={t('dash.shop.btn.highlight_tip', undefined, lang)}
              onClick={() => void handleToggleStashOverlay()}
              className={`h-7 px-2.5 rounded border text-[11px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
                overlayOn
                  ? 'border-border-gold-focus bg-gold-chip-bg text-gold-bright'
                  : 'border-border-default bg-bg-chip text-text-secondary hover:border-border-hover'
              }`}
            >
              <Grid2x2 size={12} />
              <span>{t('dash.shop.btn.highlight', undefined, lang)}</span>
            </button>

            <button
              type="button"
              title={t('dash.shop.btn.heatmap_tip', undefined, lang)}
              onClick={handleToggleHeatmap}
              className={`h-7 px-2.5 rounded border text-[11px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
                heatmapOn
                  ? 'border-status-warning-border bg-status-warning-bg text-status-warning-text'
                  : 'border-border-default bg-bg-chip text-text-secondary hover:border-border-hover'
              }`}
            >
              <Flame size={12} />
              <span>{t('dash.shop.btn.heatmap', undefined, lang)}</span>
            </button>

            <button
              type="button"
              title={t('dash.shop.btn.triage_tip', undefined, lang)}
              onClick={() => void handleToggleTriage()}
              className={`h-7 px-2.5 rounded border text-[11px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
                triageOn
                  ? 'border-status-info bg-status-info-bg text-status-info-text'
                  : 'border-border-default bg-bg-chip text-text-secondary hover:border-border-hover'
              }`}
            >
              <Layers size={12} />
              <span>{t('dash.shop.btn.triage', undefined, lang)}</span>
            </button>

            {scanResult?.shop_trade_url ? (
              <button
                type="button"
                onClick={() => void runOpenExternal(scanResult.shop_trade_url, lang)}
                className="ml-auto h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
              >
                <ExternalLink size={11} />
                <span>{t('dash.shop.site', undefined, lang)}</span>
              </button>
            ) : null}
          </div>

          {/* KPI Summary Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2">
            <KpiCard
              label={t('dash.shop.kpi.total_cap', undefined, lang)}
              value={fmtEx(shopKpis.totalEx)}
              subtext={t('dash.shop.kpi.items_n', { n: shopKpis.count }, lang)}
              accent="gold"
            />
            <KpiCard
              label={t('dash.shop.kpi.under_cap', undefined, lang)}
              value={t('dash.shop.kpi.items_n', { n: shopKpis.underCount }, lang)}
              accent={shopKpis.underCount > 0 ? 'danger' : 'neutral'}
            />
            <KpiCard
              label={t('dash.shop.kpi.over_cap', undefined, lang)}
              value={t('dash.shop.kpi.items_n', { n: shopKpis.overStaleCount }, lang)}
              accent={shopKpis.overStaleCount > 0 ? 'info' : 'neutral'}
            />
            <KpiCard
              label={t('dash.shop.kpi.sold_cap', undefined, lang)}
              value={t('dash.shop.kpi.sales_n', { n: scanResult?.sold_events.length ?? soldHistory.length }, lang)}
              accent="success"
            />
          </div>

          {repriceBanner ? (
            <StatusBanner kind="info" message={repriceBanner} onDismiss={() => setRepriceBanner(null)} />
          ) : null}
          {triageOn && triageRes ? (
            <StatusBanner
              kind="success"
              message={`${t('dash.shop.btn.triage', undefined, lang)}: GOLD ${triageRes.summary.gold} · BLUE ${triageRes.summary.blue} · DIM ${triageRes.summary.dim} (${triageRes.summary.total})`}
            />
          ) : null}
          {scanResult?.warning ? <StatusBanner kind="warning" message={scanResult.warning} /> : null}
          {scanResult?.error ? <StatusBanner kind="error" message={scanResult.error} /> : null}

          <ResizableTable
            data={filteredItems}
            columns={listingColumns}
            layoutKey="shop.listings"
            getRowId={(r) => r.listing_id}
            selectedRowId={selectedListingId}
            onRowClick={handleRowSelect}
            onRowHoverItem={(audit, rect) =>
              emitHoverItemPreview(audit?.item ?? null, rect)
            }
            estimateRowHeight={40}
            maxHeight="100%"
            showResetButton
            emptyState={t('dash.shop.hint_default', undefined, lang)}
            className="flex-1 min-h-0"
          />
        </div>
      ) : subTab === 'ledger' ? (
        <div className="flex flex-col flex-1 min-h-0 gap-2.5 overflow-y-auto">
          <div className="flex items-center justify-end">
            <button
              type="button"
              disabled={loadingLedger}
              onClick={() => void loadLedger()}
              className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
            >
              <RefreshCw size={12} className={loadingLedger ? 'animate-spin' : ''} />
              <span>{t('dash.btn.refresh', undefined, lang)}</span>
            </button>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-6 gap-2">
            <KpiCard
              label={t('dash.ledger.kpi.today', undefined, lang)}
              value={fmtEx(ledger?.today_exalted)}
              subtext={`${fmtDiv(ledger?.today_divines_current)} · ${ledger?.today_count ?? 0}`}
              accent="gold"
            />
            <KpiCard
              label={t('dash.ledger.kpi.week', undefined, lang)}
              value={fmtEx(ledger?.week_exalted)}
              subtext={`${fmtDiv(ledger?.week_divines_current)} · ${ledger?.week_count ?? 0}`}
              accent="neutral"
            />
            <KpiCard
              label={t('dash.ledger.kpi.league', undefined, lang)}
              value={fmtEx(ledger?.league_exalted)}
              subtext={`${fmtDiv(ledger?.league_divines_current)} · ${ledger?.sold_count ?? 0}`}
              accent="gold"
            />
            <KpiCard
              label={t('dash.ledger.col.craft_cost', undefined, lang)}
              value={fmtEx(ledger?.total_craft_cost_exalted)}
              accent="danger"
            />
            <KpiCard
              label={t('dash.ledger.kpi.net', undefined, lang)}
              value={fmtEx(ledger?.net_profit_exalted)}
              subtext={fmtDiv(ledger?.net_profit_divines_current)}
              accent="success"
            />
            <KpiCard
              label={t('dash.ledger.kpi.avg_time', undefined, lang)}
              value={fmtDurationHours(ledger?.avg_sell_hours, lang)}
              accent="info"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-2.5 flex-1 min-h-0">
            <section className="rounded-lg border border-border-default bg-bg-card p-3 flex flex-col gap-2 min-h-[220px]">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                {t('dash.ledger.cat_hdr', undefined, lang)}
              </h3>
              <ResizableTable
                data={categoryRows}
                columns={categoryColumns}
                layoutKey="shop.ledger_categories"
                getRowId={(r) => r.category}
                estimateRowHeight={32}
                maxHeight={300}
                emptyState={t('dash.ledger.empty', undefined, lang)}
              />
            </section>

            <section className="lg:col-span-2 rounded-lg border border-border-default bg-bg-card p-3 flex flex-col gap-2 min-h-[260px]">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                {t('dash.shop.sold_hdr', undefined, lang)}
              </h3>
              <ResizableTable
                data={soldHistory}
                columns={soldColumns}
                layoutKey="shop.ledger_sold"
                getRowId={(r) => r.listing_id}
                estimateRowHeight={38}
                maxHeight={360}
                emptyState={t('dash.ledger.empty', undefined, lang)}
              />
            </section>
          </div>
        </div>
      ) : (
        /* Passive Watcher Sub-Tab */
        <div className="flex flex-col flex-1 min-h-0 gap-2.5 overflow-y-auto">
          <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg border border-border-default bg-bg-card">
            <div className="flex items-center gap-2">
              <Bell size={14} className={watcherEnabled ? 'text-status-success-text' : 'text-text-muted'} />
              <span className="text-xs font-bold text-text-primary">
                {t('dash.watcher.hdr', undefined, lang)}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => void handleToggleWatcher()}
                className={`h-7 px-3 rounded border text-[11px] font-bold cursor-pointer inline-flex items-center gap-1.5 ${
                  watcherEnabled
                    ? 'border-status-warning-border bg-status-warning-bg text-status-warning-text'
                    : 'border-status-success-border bg-status-success-bg text-status-success-text'
                }`}
              >
                {watcherEnabled ? <Square size={11} /> : <Play size={11} />}
                <span>
                  {watcherEnabled
                    ? t('dash.watcher.pause', undefined, lang)
                    : t('dash.watcher.start', undefined, lang)}
                </span>
              </button>

              <div className="flex items-center gap-1.5">
                <span className="text-[11px] text-text-muted">
                  {t('dash.watcher.interval', undefined, lang)}
                </span>
                <StepperNumberInput
                  value={watcherInterval}
                  onChange={(val) => void handleWatcherIntervalChange(val)}
                  min={45}
                  max={300}
                  step={15}
                  suffix="s"
                  aria-label={t('dash.watcher.interval', undefined, lang)}
                />
              </div>

              <button
                type="button"
                onClick={() => {
                  setRuleDraft(EMPTY_DRAFT);
                  setEditingRule(true);
                }}
                className="h-7 px-2.5 rounded border border-border-gold bg-gold-chip-bg text-[11px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer inline-flex items-center gap-1"
              >
                <Plus size={12} />
                <span>{trKey('dash.watcher.add_sample', '+ Rule', undefined, lang)}</span>
              </button>
            </div>
          </div>

          {editingRule ? (
            <section className="rounded-lg border border-border-gold-dim bg-bg-gold-card p-3 flex flex-wrap items-end gap-2.5">
              <div className="flex-1 min-w-[160px] space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.watcher.col.name', undefined, lang)}
                </label>
                <input
                  type="text"
                  value={ruleDraft.name}
                  onChange={(e) => setRuleDraft((d) => ({ ...d, name: e.target.value }))}
                  className="w-full h-7 px-2.5 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
                />
              </div>
              <div className="flex-1 min-w-[160px] space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.mkt.col.item', undefined, lang)}
                </label>
                <input
                  type="text"
                  value={ruleDraft.query_text}
                  onChange={(e) => setRuleDraft((d) => ({ ...d, query_text: e.target.value }))}
                  placeholder="Widowhail..."
                  className="w-full h-7 px-2.5 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.watcher.col.max_ex', undefined, lang)}
                </label>
                <StepperNumberInput
                  value={ruleDraft.max_price_ex}
                  onChange={(max_price_ex) => setRuleDraft((d) => ({ ...d, max_price_ex }))}
                  min={0}
                  step={5}
                  clearable
                  size="md"
                  aria-label="Max Ex"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.watcher.col.int', undefined, lang)}
                </label>
                <StepperNumberInput
                  value={ruleDraft.interval_s}
                  onChange={(interval_s) => setRuleDraft((d) => ({ ...d, interval_s }))}
                  min={45}
                  max={300}
                  step={15}
                  suffix="s"
                  size="md"
                  aria-label="Interval"
                />
              </div>
              <label className="h-7 inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer">
                <input
                  type="checkbox"
                  checked={ruleDraft.enabled}
                  onChange={(e) => setRuleDraft((d) => ({ ...d, enabled: e.target.checked }))}
                  className="accent-gold-mid"
                />
                <span>{t('live.toggle.on', undefined, lang)}</span>
              </label>
              <button
                type="button"
                onClick={() => void handleSaveRule()}
                className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer"
              >
                {t('dash.shop.hl.cal_save', undefined, lang)}
              </button>
              <button
                type="button"
                onClick={() => setEditingRule(false)}
                className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary cursor-pointer"
              >
                {t('dash.shop.hl.cal_cancel', undefined, lang)}
              </button>
            </section>
          ) : null}

          <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
              {t('dash.watcher.rules_hdr', undefined, lang)} ({fmtNum(rules.length, 0)})
            </h3>
            <ResizableTable
              data={rules}
              columns={ruleColumns}
              layoutKey="shop.watcher_rules"
              getRowId={(r) => r.rule_id}
              estimateRowHeight={36}
              maxHeight={220}
            />
          </section>

          <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2 flex-1 min-h-[200px]">
            <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
              {t('dash.watcher.hits_hdr', undefined, lang)} ({hits.length})
            </h3>
            <ResizableTable
              data={hits}
              columns={hitColumns}
              layoutKey="shop.watcher_hits"
              getRowId={(r, i) => `${r.rule_id}-${r.listing.listing_id}-${i}`}
              onRowHoverItem={(hit, rect) =>
                emitHoverItemPreview(hit?.listing.parsed_item ?? null, rect, hit?.listing ?? null)
              }
              estimateRowHeight={36}
              maxHeight={280}
            />
          </section>
        </div>
      )}
    </div>
  );
}

export default ShopTab;
