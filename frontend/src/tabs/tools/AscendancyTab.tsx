import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  CheckSquare,
  ExternalLink,
  Navigation,
  Radio,
  Search,
  ShieldAlert,
  Sparkles,
  Square,
} from 'lucide-react';
import {
  ResizableTable,
  StatusBanner,
  StepperNumberInput,
  VerdictPill,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  ascendancyAssessTrial,
  ascendancyGetMetadata,
  ascendancySearch,
  liveBuildQuery,
  liveListWatches,
  liveStartWatch,
  openExternalUrl,
  openWindow,
  tradeTravelHideout,
} from '@/ipc/commands';
import type {
  AscendancyMetadata,
  AscendancyPresetDto,
  AscendancySearchOptions,
  AscendancySearchResult,
  AscendancyStage,
  LiveSearchFilterSpec,
  TradeFilterRow,
  TradeListing,
  TrialAssessment,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

function formatPrice(listing: TradeListing): string {
  const amt = Number.isFinite(listing.original_amount) ? listing.original_amount : listing.exalted_value;
  const cur = listing.original_currency || 'exalted';
  return `${amt % 1 === 0 ? amt : amt.toFixed(1)} ${cur}`;
}

/** Tab 7: Ascendancy & Trials (4 stage cards, 10 quick presets, 7 relic selectors, live search, trial assessor). */
export function AscendancyTab() {
  const language = useAppStore((s) => s.language);
  const league = useAppStore((s) => s.config?.league ?? null);
  const setLiveWatches = useAppStore((s) => s.setLiveWatches);
  const showToast = useAppStore((s) => s.showToast);

  const [metadata, setMetadata] = useState<AscendancyMetadata | null>(null);
  const [activePresetKey, setActivePresetKey] = useState<string>('');
  const [selectedRelics, setSelectedRelics] = useState<string[]>([]);

  const [kind, setKind] = useState<string>('barya');
  const [minAreaLv, setMinAreaLv] = useState<number | null>(45);
  const [maxAreaLv, setMaxAreaLv] = useState<number | null>(null);
  const [minTrials, setMinTrials] = useState<number | null>(2);
  const [maxTrials, setMaxTrials] = useState<number | null>(null);
  const [minBudget, setMinBudget] = useState<number | null>(0);
  const [maxBudget, setMaxBudget] = useState<number | null>(0);
  const [budgetCurrency, setBudgetCurrency] = useState<string>('exalted_eq');
  const [instantOnly, setInstantOnly] = useState<boolean>(true);
  const [sortMode, setSortMode] = useState<string>('price_asc');
  const [nameQuery, setNameQuery] = useState<string>('Djinn Barya');
  const [rewardQuery, setRewardQuery] = useState<string>('');

  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<AscendancySearchResult | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [selectedListingId, setSelectedListingId] = useState<string | null>(null);

  const [assessText, setAssessText] = useState('');
  const [assessing, setAssessing] = useState(false);
  const [assessment, setAssessment] = useState<TrialAssessment | null>(null);
  const [assessError, setAssessError] = useState<string | null>(null);

  useEffect(() => {
    void ascendancyGetMetadata()
      .then((meta) => setMetadata(meta))
      .catch((err) => setSearchError(err instanceof Error ? err.message : String(err)));
  }, []);

  const buildRelicFilters = useCallback((): TradeFilterRow[] => {
    if (!metadata) return [];
    return metadata.relic_targets
      .filter((r) => selectedRelics.includes(r.key))
      .map((r) => ({
        label: t(r.name_key, undefined, language),
        stat_id: r.stat_hint || null,
        filter_kind: 'stat',
        value: null,
        min_val: null,
        max_val: r.cap ?? null,
        invert: false,
        enabled: true,
        origin_tag: 'relic',
        tier_tag: '',
        note: r.target_value,
        is_key_mod: true,
        is_low_value: false,
      }));
  }, [language, metadata, selectedRelics]);

  const currentOptions = useCallback((): AscendancySearchOptions => ({
    kind,
    min_area_level: minAreaLv,
    max_area_level: maxAreaLv,
    min_trials: minTrials,
    max_trials: maxTrials,
    min_budget: minBudget ?? 0,
    max_budget: maxBudget ?? 0,
    budget_currency: budgetCurrency,
    instant_only: instantOnly,
    sort_mode: sortMode,
    name_query: nameQuery.trim(),
    reward_query: rewardQuery.trim(),
    relic_filters: buildRelicFilters(),
  }), [
    budgetCurrency,
    buildRelicFilters,
    instantOnly,
    kind,
    maxAreaLv,
    maxBudget,
    maxTrials,
    minAreaLv,
    minBudget,
    minTrials,
    nameQuery,
    rewardQuery,
    sortMode,
  ]);

  const handleApplyStage = (stage: AscendancyStage) => {
    if (kind === 'ultimatum') {
      setMinAreaLv(stage.chaos_area_level);
      setMinTrials(stage.chaos_trials);
      setNameQuery('Inscribed Ultimatum');
    } else {
      setKind('barya');
      setMinAreaLv(stage.sekhema_area_level);
      setMinTrials(stage.sekhema_trials);
      setNameQuery('Djinn Barya');
    }
    setMaxAreaLv(null);
    setMaxTrials(null);
    setActivePresetKey('');
  };

  const handleApplyPreset = (preset: AscendancyPresetDto) => {
    setActivePresetKey(preset.key);
    setKind(preset.kind);
    setMinAreaLv(preset.min_area_level);
    setMaxAreaLv(preset.max_area_level);
    setMinTrials(preset.min_trials);
    setMaxTrials(preset.max_trials);
    setNameQuery(preset.name_query);
    if (preset.default_relic_stats.length > 0 && metadata) {
      const matched = metadata.relic_targets
        .filter((r) => preset.default_relic_stats.includes(r.key) || preset.default_relic_stats.includes(r.stat_hint))
        .map((r) => r.key);
      if (matched.length > 0) setSelectedRelics(matched);
    }
  };

  const toggleRelic = (key: string) => {
    setSelectedRelics((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const handleSearch = async () => {
    setSearching(true);
    setSearchError(null);
    try {
      const opts = currentOptions();
      const res = await ascendancySearch(opts, league);
      setSearchResult(res);
      if (res.error) setSearchError(res.error);
      setSelectedListingId(res.listings[0]?.listing_id ?? null);
    } catch (err) {
      setSearchError(t('app.asc.search_err', { err: err instanceof Error ? err.message : String(err) }, language));
    } finally {
      setSearching(false);
    }
  };

  const handleHideout = useCallback(async (listing: TradeListing) => {
    try {
      const res = await tradeTravelHideout(listing);
      if (res.status === 'ok') {
        showToast(t('trade.action.hideout_ok', { seller: listing.seller }, language), 'success');
      } else if (res.status === 'in_demand') {
        showToast(t('trade.action.in_demand', { seller: listing.seller }, language), 'warning');
      } else {
        showToast(res.message || t('trade.action.failed', { err: res.status }, language), 'warning');
        if (res.fallback_url) {
          await openExternalUrl(res.fallback_url);
        }
      }
    } catch (err) {
      showToast(t('trade.action.failed', { err: err instanceof Error ? err.message : String(err) }, language), 'error');
    }
  }, [language, showToast]);

  const handleConvertLive = useCallback(async (listing?: TradeListing) => {
    try {
      const spec: LiveSearchFilterSpec = {
        query_text: listing?.item_name || nameQuery || (kind === 'ultimatum' ? 'Inscribed Ultimatum' : 'Djinn Barya'),
        item_class: kind === 'relic' ? 'Relic' : '',
        rarity: 'any',
        min_price: minBudget ?? 0,
        max_price: maxBudget ?? 0,
        price_currency: budgetCurrency === 'exalted_eq' ? 'exalted' : budgetCurrency,
        instant_only: instantOnly,
        hide_above_cap: false,
        min_ilvl: minAreaLv ?? 0,
        max_req_level: 0,
        min_dps: 0,
        corrupt_state: 'any',
        stats: [],
        preserved_filters: {},
      };
      const payload = await liveBuildQuery(spec);
      const watchId = `asc-${kind}-${Date.now()}`;
      await liveStartWatch({
        watch_id: watchId,
        label: spec.query_text,
        league: league ?? undefined,
        payload,
      });
      const watches = await liveListWatches();
      setLiveWatches(watches);
      await openWindow('live-search');
      showToast(`${t('dash.asc.live_search_btn', undefined, language)}: ${spec.query_text}`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  }, [budgetCurrency, instantOnly, kind, language, league, maxBudget, minAreaLv, minBudget, nameQuery, setLiveWatches, showToast]);

  const handleAssess = async () => {
    const raw = assessText.trim();
    if (!raw) return;
    setAssessing(true);
    setAssessError(null);
    try {
      const res = await ascendancyAssessTrial(raw);
      setAssessment(res);
    } catch (err) {
      setAssessError(err instanceof Error ? err.message : String(err));
    } finally {
      setAssessing(false);
    }
  };

  const columns = useMemo<ColumnDef<TradeListing, unknown>[]>(
    () => [
      {
        id: 'price',
        accessorKey: 'exalted_value',
        header: () => t('dash.asc.col.price', undefined, language),
        size: 105,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">{formatPrice(row.original)}</span>
        ),
      },
      {
        id: 'type',
        accessorFn: (row) => searchResult?.assessments[row.listing_id]?.kind ?? kind,
        header: () => t('dash.asc.col.type', undefined, language),
        size: 86,
        cell: ({ getValue }) => {
          const val = String(getValue() ?? kind);
          return (
            <span className="px-1.5 py-0 rounded bg-bg-chip border border-border-default text-[10px] font-semibold text-text-secondary">
              {t(`dash.asc.type.${val}`, undefined, language)}
            </span>
          );
        },
      },
      {
        id: 'item_name',
        accessorKey: 'item_name',
        header: () => t('dash.asc.col.name', undefined, language),
        size: 180,
        cell: ({ row }) => (
          <span className="truncate font-semibold text-text-primary">{row.original.item_name}</span>
        ),
      },
      {
        id: 'area_lv',
        accessorFn: (row) => searchResult?.assessments[row.listing_id]?.area_level ?? row.item_level ?? 0,
        header: () => t('dash.asc.col.area_lv', undefined, language),
        size: 72,
        meta: { align: 'center' },
        cell: ({ getValue }) => {
          const lv = Number(getValue() ?? 0);
          return <span className="tabular-nums text-text-secondary">{lv > 0 ? lv : '—'}</span>;
        },
      },
      {
        id: 'trials',
        accessorFn: (row) => searchResult?.assessments[row.listing_id]?.num_trials ?? 0,
        header: () => t('dash.asc.col.trials', undefined, language),
        size: 64,
        meta: { align: 'center' },
        cell: ({ getValue }) => {
          const n = Number(getValue() ?? 0);
          return <span className="tabular-nums text-text-secondary">{n > 0 ? n : '—'}</span>;
        },
      },
      {
        id: 'verdict',
        accessorFn: (row) => searchResult?.assessments[row.listing_id]?.verdict ?? 'SAFE',
        header: () => t('dash.asc.col.verdict', undefined, language),
        size: 92,
        meta: { align: 'center' },
        cell: ({ getValue }) => <VerdictPill verdict={String(getValue() ?? 'SAFE')} />,
      },
      {
        id: 'seller',
        accessorKey: 'seller',
        header: () => t('dash.asc.col.seller', undefined, language),
        size: 120,
        cell: ({ row }) => <span className="truncate text-text-muted">{row.original.seller || '—'}</span>,
      },
      {
        id: 'actions',
        enableSorting: false,
        header: () => t('dash.asc.col.act', undefined, language),
        size: 215,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => (
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                if (row.original.seller_url || searchResult?.trade_url) {
                  void openExternalUrl(row.original.seller_url || searchResult?.trade_url || '');
                }
              }}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[10px] font-semibold text-text-secondary cursor-pointer"
            >
              <span>{t('dash.asc.btn.trade', undefined, language)}</span>
            </button>
            <button
              type="button"
              title={t('dash.asc.tip.hideout_btn', undefined, language)}
              onClick={(e) => {
                e.stopPropagation();
                void handleHideout(row.original);
              }}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-border-gold bg-gold-bg hover:border-border-gold-bright text-[10px] font-bold text-gold-bright cursor-pointer"
            >
              <Navigation size={9} />
              <span>{t('dash.asc.btn.hideout', undefined, language)}</span>
            </button>
            <button
              type="button"
              title={t('dash.asc.live_search_tip', undefined, language)}
              onClick={(e) => {
                e.stopPropagation();
                void handleConvertLive(row.original);
              }}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-status-info bg-status-info-bg hover:opacity-90 text-[10px] font-bold text-status-info-text cursor-pointer"
            >
              <Radio size={9} />
              <span>{t('dash.asc.live_search_btn', undefined, language)}</span>
            </button>
          </div>
        ),
      },
    ],
    [handleConvertLive, handleHideout, kind, language, searchResult],
  );

  const selectedAssessment =
    selectedListingId && searchResult ? searchResult.assessments[selectedListingId] ?? null : null;

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      {/* Header */}
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-gold-bright">{t('dash.asc.hdr', undefined, language)}</h2>
          <p className="text-[11px] text-text-muted">{t('dash.asc.sub_hdr', undefined, language)}</p>
        </div>
        <button
          type="button"
          onClick={() => void handleConvertLive()}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-status-info bg-status-info-bg hover:opacity-90 text-status-info-text text-[11px] font-bold cursor-pointer"
        >
          <Radio size={12} />
          <span>{t('dash.asc.live_search_btn', undefined, language)}</span>
        </button>
      </section>

      {/* 4 Ascendancy Stage Cards */}
      {metadata && metadata.stages.length > 0 ? (
        <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
          {metadata.stages.map((stage) => (
            <button
              key={stage.stage}
              type="button"
              onClick={() => handleApplyStage(stage)}
              className="text-left rounded-lg border border-border-default bg-bg-card hover:border-border-gold-focus p-3 space-y-1.5 cursor-pointer transition-colors"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-gold-bright">Stage {stage.stage}</span>
                <span className="px-2 py-0.5 rounded bg-gold-bg border border-border-gold-pill text-[10px] font-bold text-gold-pale tabular-nums">
                  {t('dash.asc.pts_fmt', { pts: stage.points_label }, language)}
                </span>
              </div>
              <div className="text-[11px] text-text-secondary tabular-nums">
                <strong className="text-prop-lightning">Sekhema:</strong>{' '}
                {stage.sekhema_trials ?? '—'}F · Lv {stage.sekhema_area_level ?? '—'} · {stage.sekhema_boss}
              </div>
              <div className="text-[11px] text-text-secondary tabular-nums">
                <strong className="text-prop-chaos">Chaos:</strong>{' '}
                {stage.chaos_trials ?? '—'}T · Lv {stage.chaos_area_level ?? '—'} · {stage.chaos_boss}
              </div>
              <div className="text-[10px] text-text-muted leading-snug">
                {t(stage.tip_key, undefined, language)}
              </div>
            </button>
          ))}
        </section>
      ) : null}

      {/* 10 Quick Preset Chips */}
      {metadata && metadata.presets.length > 0 ? (
        <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-text-header flex items-center gap-1.5">
            <Sparkles size={12} className="text-gold-mid" />
            <span>{t('dash.asc.presets_lbl', undefined, language)}</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {metadata.presets.map((preset) => {
              const active = activePresetKey === preset.key;
              return (
                <button
                  key={preset.key}
                  type="button"
                  title={t(preset.desc_key, undefined, language)}
                  onClick={() => handleApplyPreset(preset)}
                  className={`px-2.5 py-1 rounded border text-[11px] font-semibold cursor-pointer transition-colors ${
                    active
                      ? 'border-border-gold-focus bg-gold-chip-bg text-gold-light'
                      : 'border-border-default bg-bg-chip text-text-chip hover:border-border-hover hover:text-text-primary'
                  }`}
                >
                  {t(preset.label_key, undefined, language)}
                </button>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* Search Form */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-2.5 items-end">
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.asc.col.type', undefined, language)}</span>
            <select
              value={kind}
              onChange={(e) => {
                const next = e.target.value;
                setKind(next);
                setNameQuery(
                  next === 'ultimatum' ? 'Inscribed Ultimatum' : next === 'barya' ? 'Djinn Barya' : '',
                );
              }}
              className="h-7 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              <option value="barya">{t('dash.asc.mode.barya', undefined, language)}</option>
              <option value="ultimatum">{t('dash.asc.mode.ultimatum', undefined, language)}</option>
              <option value="relic">{t('dash.asc.mode.relic', undefined, language)}</option>
            </select>
          </label>

          <div className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.asc.area_lv_lbl', undefined, language)}</span>
            <div className="flex items-center gap-1">
              <StepperNumberInput
                value={minAreaLv}
                min={1}
                max={100}
                clearable
                placeholder={t('dash.asc.min_ph', undefined, language)}
                aria-label="Min area level"
                onChange={setMinAreaLv}
              />
              <span className="text-text-subtle">–</span>
              <StepperNumberInput
                value={maxAreaLv}
                min={1}
                max={100}
                clearable
                placeholder={t('dash.asc.max_ph', undefined, language)}
                aria-label="Max area level"
                onChange={setMaxAreaLv}
              />
            </div>
          </div>

          <div className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.asc.trials_lbl', undefined, language)}</span>
            <div className="flex items-center gap-1">
              <StepperNumberInput
                value={minTrials}
                min={1}
                max={10}
                clearable
                placeholder={t('dash.asc.min_ph', undefined, language)}
                aria-label="Min trials"
                onChange={setMinTrials}
              />
              <span className="text-text-subtle">–</span>
              <StepperNumberInput
                value={maxTrials}
                min={1}
                max={10}
                clearable
                placeholder={t('dash.asc.max_ph', undefined, language)}
                aria-label="Max trials"
                onChange={setMaxTrials}
              />
            </div>
          </div>

          <div className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.asc.budget_range_lbl', undefined, language)}</span>
            <div className="flex items-center gap-1">
              <StepperNumberInput
                value={minBudget}
                min={0}
                max={99999}
                step={5}
                aria-label="Min budget"
                onChange={setMinBudget}
              />
              <StepperNumberInput
                value={maxBudget}
                min={0}
                max={99999}
                step={5}
                aria-label="Max budget"
                onChange={setMaxBudget}
              />
            </div>
          </div>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Currency</span>
            <select
              value={budgetCurrency}
              onChange={(e) => setBudgetCurrency(e.target.value)}
              className="h-7 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              <option value="exalted_eq">{t('dash.asc.cur.ex_eq', undefined, language)}</option>
              <option value="exalted">{t('dash.asc.cur.ex_only', undefined, language)}</option>
              <option value="divine">{t('dash.asc.cur.div', undefined, language)}</option>
              <option value="chaos">{t('dash.asc.cur.chaos', undefined, language)}</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.asc.sort_lbl', undefined, language)}</span>
            <select
              value={sortMode}
              onChange={(e) => setSortMode(e.target.value)}
              className="h-7 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              <option value="price_asc">{t('dash.asc.sort.price_asc', undefined, language)}</option>
              <option value="price_desc">{t('dash.asc.sort.price_desc', undefined, language)}</option>
              <option value="ilvl_desc">{t('dash.asc.sort.ilvl_desc', undefined, language)}</option>
              <option value="newest">{t('dash.asc.sort.newest', undefined, language)}</option>
              <option value="profit_desc">{t('dash.asc.sort.profit_desc', undefined, language)}</option>
            </select>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <input
            type="text"
            value={nameQuery}
            onChange={(e) => setNameQuery(e.target.value)}
            placeholder="Djinn Barya / Inscribed Ultimatum"
            className="h-8 flex-1 min-w-[180px] rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
          <input
            type="text"
            value={rewardQuery}
            onChange={(e) => setRewardQuery(e.target.value)}
            placeholder={t(kind === 'relic' ? 'dash.asc.reward_ph_relic' : 'dash.asc.reward_ph', undefined, language)}
            className="h-8 flex-1 min-w-[180px] rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
          <label className="inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer whitespace-nowrap">
            <input
              type="checkbox"
              checked={instantOnly}
              onChange={(e) => setInstantOnly(e.target.checked)}
              className="accent-[#e6b84c]"
            />
            <span>{t('dash.asc.instant_chk', undefined, language)}</span>
          </label>
          <button
            type="button"
            disabled={searching}
            onClick={() => void handleSearch()}
            className="h-8 inline-flex items-center gap-1.5 px-4 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <Search size={13} />
            <span>{t(searching ? 'dash.asc.searching_btn' : 'dash.asc.search_btn', undefined, language)}</span>
          </button>
          {searchResult?.trade_url ? (
            <button
              type="button"
              onClick={() => void openExternalUrl(searchResult.trade_url)}
              className="h-8 inline-flex items-center gap-1 px-2.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer"
            >
              <ExternalLink size={12} />
              <span>{t('dash.asc.open_trade_btn', undefined, language)}</span>
            </button>
          ) : null}
        </div>

        {/* 7 Relic Target Selectors */}
        {metadata && metadata.relic_targets.length > 0 ? (
          <div className="pt-2 border-t border-border-subtle space-y-2">
            <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-text-header">
              <span>{t('dash.asc.relic.hdr', undefined, language)}</span>
              <span className="tabular-nums text-gold-bright">
                {t('dash.asc.relic.check_count', { done: selectedRelics.length, total: metadata.relic_targets.length }, language)}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-1.5">
              {metadata.relic_targets.map((relic) => {
                const checked = selectedRelics.includes(relic.key);
                return (
                  <button
                    key={relic.key}
                    type="button"
                    title={t(relic.tip_key, undefined, language)}
                    onClick={() => toggleRelic(relic.key)}
                    className={`flex items-start gap-2 rounded border p-2 text-left cursor-pointer transition-colors ${
                      checked
                        ? 'border-border-gold-focus bg-gold-chip-bg'
                        : 'border-border-subtle bg-bg-input hover:border-border-hover'
                    }`}
                  >
                    {checked ? (
                      <CheckSquare size={13} className="text-gold-bright shrink-0 mt-0.5" />
                    ) : (
                      <Square size={13} className="text-text-subtle shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <div className="text-[11px] font-semibold text-text-primary truncate">
                        {t(relic.name_key, undefined, language)}
                      </div>
                      <div className="text-[10px] text-text-muted truncate">{relic.target_value}</div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}
      </section>

      {searchError ? (
        <StatusBanner kind="error" message={searchError} onDismiss={() => setSearchError(null)} />
      ) : null}

      {/* Results Table + Selected Detail */}
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_320px] gap-3 min-w-0">
        <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2 min-w-0">
          <div className="text-[11px] text-text-muted tabular-nums">
            {searchResult
              ? t(
                  'dash.asc.status.results',
                  {
                    shown: searchResult.listings.length,
                    total: searchResult.total,
                    league: searchResult.league,
                  },
                  language,
                )
              : t('dash.asc.status.ready', undefined, language)}
          </div>

          <ResizableTable
            data={searchResult?.listings ?? []}
            columns={columns}
            layoutKey="ascendancy_results"
            getRowId={(row) => row.listing_id}
            selectedRowId={selectedListingId}
            onRowClick={(row) => setSelectedListingId(row.listing_id)}
            maxHeight={340}
            showResetButton
            emptyState={t('dash.asc.table_empty', undefined, language)}
          />
        </section>

        <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light">
            {t('dash.asc.detail.hdr', undefined, language)}
          </h3>
          {selectedAssessment ? (
            <div className="space-y-2 text-[11px]">
              <div className="flex items-center justify-between gap-2">
                <VerdictPill verdict={selectedAssessment.verdict} />
                <span className="tabular-nums font-bold text-gold-bright">
                  {selectedAssessment.asc_points_eligible > 0
                    ? t('dash.asc.pts_fmt', { pts: selectedAssessment.asc_points_eligible }, language)
                    : t('dash.asc.pts_none', undefined, language)}
                </span>
              </div>
              {selectedAssessment.reward_text ? (
                <div className="text-text-secondary">
                  {t('dash.asc.detail.reward', { val: selectedAssessment.reward_text }, language)}
                </div>
              ) : null}
              {selectedAssessment.sacrifice_text ? (
                <div className="text-status-danger-text">
                  {t('dash.asc.detail.sacrifice', { val: selectedAssessment.sacrifice_text }, language)}
                </div>
              ) : null}
              {selectedAssessment.estimated_profit_ex !== null ? (
                <div className="text-status-success-text font-bold tabular-nums">
                  {t('dash.asc.detail.profit', { val: `${selectedAssessment.estimated_profit_ex.toFixed(1)} Ex` }, language)}
                </div>
              ) : null}
              <div className="pt-1.5 border-t border-border-subtle space-y-1">
                <div className="text-[10px] font-bold uppercase text-text-header">
                  {t('dash.asc.detail.dangers', undefined, language)}
                </div>
                {selectedAssessment.danger_tags.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {selectedAssessment.danger_tags.map((tag) => (
                      <span
                        key={tag}
                        className="px-1.5 py-0.5 rounded bg-status-error-bg border border-status-error-border text-[10px] font-semibold text-status-error-text"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                ) : (
                  <div className="text-text-muted">{t('dash.asc.detail.no_dangers', undefined, language)}</div>
                )}
              </div>
              {selectedAssessment.tips.length > 0 ? (
                <div className="pt-1.5 border-t border-border-subtle space-y-1">
                  <div className="text-[10px] font-bold uppercase text-text-header">
                    {t('dash.asc.detail.tips', undefined, language)}
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-text-secondary">
                    {selectedAssessment.tips.map((tip, idx) => (
                      <li key={idx}>{tip}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : (
            <p className="text-[11px] text-text-muted">{t('dash.asc.detail.empty', undefined, language)}</p>
          )}
        </section>
      </div>

      {/* Trial Item Assessor */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <ShieldAlert size={13} />
            <span>Trial Item Assessor</span>
          </h3>
          <button
            type="button"
            disabled={assessing || !assessText.trim()}
            onClick={() => void handleAssess()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50"
          >
            <Search size={12} />
            <span>Assess Trial</span>
          </button>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <textarea
            value={assessText}
            onChange={(e) => setAssessText(e.target.value)}
            rows={4}
            placeholder="Paste Djinn Barya or Inscribed Ultimatum text (Ctrl+C)..."
            className="w-full rounded border border-border-input bg-bg-input p-2.5 text-[11px] font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none resize-y"
          />

          <div className="rounded border border-border-subtle bg-bg-input p-3 space-y-2">
            {assessError ? (
              <StatusBanner kind="error" message={assessError} onDismiss={() => setAssessError(null)} />
            ) : assessment ? (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <VerdictPill verdict={assessment.verdict} />
                  <span className="text-[11px] font-semibold text-text-secondary tabular-nums">
                    Lv {assessment.area_level ?? '—'} · {assessment.num_trials ?? '—'}T ·{' '}
                    {assessment.asc_points_eligible > 0
                      ? t('dash.asc.pts_fmt', { pts: assessment.asc_points_eligible }, language)
                      : t('dash.asc.pts_none', undefined, language)}
                  </span>
                  {assessment.estimated_profit_ex !== null ? (
                    <span className="ml-auto text-xs font-bold text-status-success-text tabular-nums">
                      ≈ {assessment.estimated_profit_ex.toFixed(1)} Ex
                    </span>
                  ) : null}
                </div>
                {assessment.danger_tags.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {assessment.danger_tags.map((tag) => (
                      <span
                        key={tag}
                        className="px-1.5 py-0.5 rounded bg-status-error-bg border border-status-error-border text-[10px] font-semibold text-status-error-text"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-status-success-text">
                    {t('dash.asc.detail.no_dangers', undefined, language)}
                  </div>
                )}
                {assessment.tips.length > 0 ? (
                  <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-text-secondary">
                    {assessment.tips.map((tip, idx) => (
                      <li key={idx}>{tip}</li>
                    ))}
                  </ul>
                ) : null}
              </>
            ) : (
              <div className="text-[11px] text-text-muted">{t('dash.asc.detail.empty', undefined, language)}</div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

export default AscendancyTab;
