import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  AlertTriangle,
  ClipboardPaste,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Wrench,
} from 'lucide-react';
import {
  ItemTooltipCard,
  KpiCard,
  ResizableTable,
  StatusBanner,
  VerdictPill,
} from '@/components/ui';
import { t } from '@/i18n';
import { RichText } from '@/i18n/RichText';
import {
  craftAnalyzeItem,
  craftBuildPlan,
  craftComputeEv,
  craftGradeWaystone,
} from '@/ipc/commands';
import type {
  CraftEVOption,
  CraftItemAnalysis,
  CraftPlanResult,
  CraftRecommendation,
  WaystoneGradeResult,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  SAMPLE_DESECRATED_SWORD_TEXT,
  SAMPLE_LEVELING_SWORD_TEXT,
  SAMPLE_WAYSTONE_TEXT,
  fmtEx,
  fmtPct,
  readClipboardSafe,
  trKey,
} from './shared';

const BUDGET_OPTIONS = [
  { value: 'auto', key: 'dash.craft.budget.auto' },
  { value: 'budget', key: 'dash.craft.budget.budget' },
  { value: 'mid', key: 'dash.craft.budget.mid' },
  { value: 'endgame', key: 'dash.craft.budget.endgame' },
] as const;

const GOAL_OPTIONS = [
  { value: 'auto', key: 'dash.craft.goal.auto' },
  { value: 'phys_dps', key: 'dash.craft.goal.phys_dps' },
  { value: 'ele_dps', key: 'dash.craft.goal.ele_dps' },
  { value: 'caster', key: 'dash.craft.goal.caster' },
  { value: 'defence', key: 'dash.craft.goal.defence' },
  { value: 'life_res', key: 'dash.craft.goal.life_res' },
] as const;

function riskToVerdict(risk: string): string {
  const norm = risk.trim().toLowerCase();
  if (norm === 'safe') return 'safe';
  if (norm === 'medium' || norm === 'warn') return 'caution';
  if (norm === 'high' || norm === 'danger') return 'danger';
  return 'neutral';
}

function formatCostEst(cost: number | null | undefined, freeLabel: string): string {
  if (cost === null || cost === undefined || !Number.isFinite(cost)) return '?';
  if (cost === 0) return freeLabel;
  return `~${fmtEx(cost)}`;
}

export function CraftTab() {
  const lang = useAppStore((s) => s.language);
  const league = useAppStore((s) => s.config?.league);
  const equippedGear = useAppStore((s) => s.equippedGear);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const showToast = useAppStore((s) => s.showToast);

  const [rawText, setRawText] = useState<string>('');
  const [selectedGearSlot, setSelectedGearSlot] = useState<string>('');
  const [budgetMode, setBudgetMode] = useState<string>('auto');
  const [goal, setGoal] = useState<string>('auto');
  const [showExpensive, setShowExpensive] = useState<boolean>(true);

  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<CraftItemAnalysis | null>(null);
  const [plan, setPlan] = useState<CraftPlanResult | null>(null);
  const [evOptions, setEvOptions] = useState<CraftEVOption[]>([]);
  const [waystoneGrade, setWaystoneGrade] = useState<WaystoneGradeResult | null>(null);

  const runAnalysis = useCallback(
    async (overrideText?: string, overrideBudget?: string, overrideGoal?: string) => {
      const text = (overrideText ?? rawText).trim();
      if (!text) {
        showToast(t('dash.craft.need_item', undefined, lang), 'warning');
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const b = overrideBudget ?? budgetMode;
        const g = overrideGoal ?? goal;
        const [itemAnalysis, craftPlan, evList, wsGrade] = await Promise.all([
          craftAnalyzeItem(text),
          craftBuildPlan(text, b, g, league),
          craftComputeEv(text, g, league),
          craftGradeWaystone(text),
        ]);
        setAnalysis(itemAnalysis);
        setPlan(craftPlan);
        setEvOptions(evList.length > 0 ? evList : craftPlan.ev_options);
        setWaystoneGrade(wsGrade ?? craftPlan.waystone_grade);
      } catch (err) {
        const msg = String(err);
        setError(msg);
        showToast(t('app.craft.plan_err', { err: msg }, lang), 'error');
      } finally {
        setLoading(false);
      }
    },
    [rawText, budgetMode, goal, league, lang, showToast],
  );

  // Re-run when budget or goal changes if an item is already loaded
  useEffect(() => {
    if (rawText.trim() && analysis) {
      void runAnalysis(rawText, budgetMode, goal);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [budgetMode, goal]);

  const handlePasteClipboard = async () => {
    const clip = await readClipboardSafe();
    if (!clip) {
      showToast(t('app.craft.no_clip', undefined, lang), 'warning');
      return;
    }
    setRawText(clip);
    setSelectedGearSlot('');
    void runAnalysis(clip);
  };

  const handleSelectGear = (slot: string) => {
    setSelectedGearSlot(slot);
    const entry = equippedGear.find(([s]) => s === slot);
    if (!entry) return;
    const text = entry[1].raw_text;
    setRawText(text);
    void runAnalysis(text);
  };

  const filteredRecommendations = useMemo<CraftRecommendation[]>(() => {
    const list = plan?.recommendations ?? [];
    if (showExpensive) return list;
    return list.filter((rec) => rec.risk !== 'high' && rec.budget_tier !== 'endgame');
  }, [plan, showExpensive]);

  const groupedPhases = useMemo(() => {
    const map = new Map<string, { label: string; steps: CraftRecommendation[] }>();
    for (const rec of filteredRecommendations) {
      const existing = map.get(rec.phase);
      if (existing) {
        existing.steps.push(rec);
      } else {
        map.set(rec.phase, { label: rec.phase_label || rec.phase, steps: [rec] });
      }
    }
    return Array.from(map.entries());
  }, [filteredRecommendations]);

  const evColumns = useMemo<ColumnDef<CraftEVOption, unknown>[]>(
    () => [
      {
        id: 'label',
        accessorKey: 'label',
        header: t('dash.craft.col.curr', undefined, lang),
        size: 195,
        cell: ({ row }) => (
          <div className="min-w-0">
            <div className="font-semibold text-text-primary truncate">{row.original.label}</div>
            <div className="text-[9px] text-text-muted truncate">{row.original.currencies.join(' + ')}</div>
          </div>
        ),
      },
      {
        id: 'cost',
        accessorKey: 'total_cost_ex',
        header: t('dash.craft.col.price', undefined, lang),
        size: 98,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">
            {row.original.total_cost_ex !== null ? `Est. ${fmtEx(row.original.total_cost_ex)}` : '?'}
          </span>
        ),
      },
      {
        id: 'chance',
        accessorKey: 'est_hit_chance_pct',
        header: 'Hit %',
        size: 94,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div className="flex items-center justify-end gap-1 tabular-nums">
            <span className="font-semibold text-text-primary">
              {row.original.est_hit_chance_pct !== null
                ? fmtPct(row.original.est_hit_chance_pct, false, 1)
                : '?'}
            </span>
            {(row.original.estimated || row.original.odds_marker) ? (
              <span className="px-1 rounded bg-gold-bg border border-border-gold text-[8px] font-bold text-gold-bright">
                {row.original.odds_marker || 'EST'}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: 'ev',
        accessorKey: 'expected_cost_per_hit_ex',
        header: 'EV / Hit',
        size: 100,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-status-info-text tabular-nums">
            {row.original.expected_cost_per_hit_ex !== null
              ? fmtEx(row.original.expected_cost_per_hit_ex)
              : '?'}
          </span>
        ),
      },
      {
        id: 'risk',
        accessorKey: 'risk',
        header: t('dash.craft.col.risk', undefined, lang),
        size: 90,
        meta: { align: 'center' },
        cell: ({ row }) => <VerdictPill verdict={riskToVerdict(row.original.risk)} />,
      },
      {
        id: 'note',
        accessorKey: 'note',
        header: t('dash.craft.col.summary', undefined, lang),
        size: 220,
        cell: ({ row }) => (
          <span className="text-[10px] text-text-secondary truncate">{row.original.note || '—'}</span>
        ),
      },
    ],
    [lang],
  );

  const isForgemarkLowIlvl =
    analysis !== null &&
    analysis.item.item_level !== null &&
    analysis.item.item_level <= 35 &&
    analysis.item_category !== 'waystone';

  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5 overflow-y-auto pr-0.5">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center gap-2 p-2.5 rounded-lg border border-border-default bg-bg-card">
        <button
          type="button"
          onClick={() => void handlePasteClipboard()}
          className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer inline-flex items-center gap-1.5"
        >
          <ClipboardPaste size={12} />
          <span>{t('dash.craft.paste_btn', undefined, lang)}</span>
        </button>

        <select
          aria-label={t('dash.craft.gear_placeholder', undefined, lang)}
          value={selectedGearSlot}
          onChange={(e) => handleSelectGear(e.target.value)}
          className="h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none max-w-[220px]"
        >
          <option value="">{t('dash.craft.gear_placeholder', undefined, lang)}</option>
          {equippedGear.map(([slot, item]) => (
            <option key={slot} value={slot}>
              {trKey(`slot.${slot}`, slot, undefined, lang)} — {item.name || item.base_type}
            </option>
          ))}
        </select>

        <button
          type="button"
          title={t('dash.craft.sample_tip', undefined, lang)}
          onClick={() => {
            setRawText(SAMPLE_DESECRATED_SWORD_TEXT);
            setSelectedGearSlot('');
            void runAnalysis(SAMPLE_DESECRATED_SWORD_TEXT);
          }}
          className="h-7 px-2.5 rounded border border-border-gold bg-gold-chip-bg text-[11px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer"
        >
          {t('dash.craft.sample_btn', undefined, lang)}
        </button>

        <button
          type="button"
          onClick={() => {
            setRawText(SAMPLE_LEVELING_SWORD_TEXT);
            setSelectedGearSlot('');
            void runAnalysis(SAMPLE_LEVELING_SWORD_TEXT);
          }}
          className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
        >
          iLv 34
        </button>

        <button
          type="button"
          onClick={() => {
            setRawText(SAMPLE_WAYSTONE_TEXT);
            setSelectedGearSlot('');
            void runAnalysis(SAMPLE_WAYSTONE_TEXT);
          }}
          className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
        >
          Waystone T15
        </button>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1">
            <span className="text-[10px] font-semibold text-text-muted">
              {t('dash.craft.budget_lbl', undefined, lang)}
            </span>
            <select
              value={budgetMode}
              onChange={(e) => setBudgetMode(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary outline-none"
            >
              {BUDGET_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {t(opt.key, undefined, lang)}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[10px] font-semibold text-text-muted">
              {t('dash.craft.goal_lbl', undefined, lang)}
            </span>
            <select
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              className="h-7 px-2 rounded border border-border-input bg-bg-input text-[11px] text-text-primary outline-none"
            >
              {GOAL_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {t(opt.key, undefined, lang)}
                </option>
              ))}
            </select>
          </div>

          <label
            title={t('dash.craft.show_expensive_tip', undefined, lang)}
            className="inline-flex items-center gap-1 text-[11px] text-text-secondary cursor-pointer"
          >
            <input
              type="checkbox"
              checked={showExpensive}
              onChange={(e) => setShowExpensive(e.target.checked)}
              className="accent-gold-mid"
            />
            <span>{t('dash.craft.show_expensive', undefined, lang)}</span>
          </label>

          <button
            type="button"
            disabled={loading}
            onClick={() => void runAnalysis()}
            className="h-7 px-2.5 rounded border border-border-default bg-bg-chip text-[11px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
          >
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            <span>{t('dash.craft.refresh_btn', undefined, lang)}</span>
          </button>
        </div>
      </div>

      {/* Paste Box */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-2.5">
        <section className="lg:col-span-2 rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-text-header">
              {t('dash.craft.mods_hdr', undefined, lang)}
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                title={t('dash.craft.to_upgrade_tip', undefined, lang)}
                onClick={() => setActiveTab(2)}
                className="px-2 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
              >
                {t('dash.craft.to_upgrade_btn', undefined, lang)}
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => void runAnalysis()}
                className="px-2.5 py-0.5 rounded border border-border-gold bg-gold-chip-bg text-[10px] font-bold text-gold-light hover:border-border-gold-bright cursor-pointer inline-flex items-center gap-1"
              >
                <Wrench size={10} />
                <span>{t('dash.tab.craft', undefined, lang)}</span>
              </button>
            </div>
          </div>

          <textarea
            rows={4}
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder={t('dash.test.ph', undefined, lang)}
            className="w-full p-2.5 rounded border border-border-input bg-bg-input font-mono text-[11px] text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none resize-y"
          />

          {/* Analysis Summary Pills */}
          {analysis ? (
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[11px] text-text-secondary tabular-nums">
                <RichText
                  text={t(
                    'dash.craft.affix_dist',
                    { pre: analysis.prefix_count, suf: analysis.suffix_count },
                    lang,
                  )}
                />
                {analysis.unknown_side_count > 0
                  ? t('craft.affix_unk', { unk: analysis.unknown_side_count }, lang)
                  : ''}
                {!analysis.affix_counts_exact
                  ? t('dash.craft.affix_est', undefined, lang)
                  : ''}
              </span>

              <span className="px-2 py-0.5 rounded bg-gold-bg border border-border-gold text-[11px] font-semibold text-gold-bright tabular-nums">
                {t(
                  'dash.craft.slots_val',
                  {
                    approx: analysis.affix_counts_exact ? '' : '~',
                    occ: analysis.occupied_affixes,
                    maxa: analysis.max_affixes,
                    open: analysis.open_affixes,
                  },
                  lang,
                )}
              </span>

              {analysis.missing_quality > 0 ? (
                <span className="px-2 py-0.5 rounded bg-status-info-bg border border-status-info text-[10px] font-bold text-status-info-text tabular-nums">
                  {t('dash.craft.kpi.quality', undefined, lang)}: {analysis.current_quality}% → {analysis.max_quality}%
                </span>
              ) : null}

              {analysis.missing_sockets > 0 ? (
                <span className="px-2 py-0.5 rounded bg-status-info-bg border border-status-info text-[10px] font-bold text-status-info-text tabular-nums">
                  {t('dash.craft.kpi.sockets', undefined, lang)}: {analysis.current_sockets}/{analysis.max_sockets}
                </span>
              ) : null}

              {analysis.unrevealed_desecrated ? (
                <span className="px-2 py-0.5 rounded bg-status-success-bg border border-status-success-border text-[10px] font-bold text-status-success-bright">
                  {t('dash.craft.st.well', undefined, lang)}
                </span>
              ) : null}

              {isForgemarkLowIlvl ? (
                <span className="px-2 py-0.5 rounded bg-status-warning-bg border border-status-warning-border text-[10px] font-bold text-status-warning-text inline-flex items-center gap-1 tabular-nums">
                  <AlertTriangle size={11} />
                  <span>Forgemark (iLv ≤ 35) · iLv {analysis.item.item_level}</span>
                </span>
              ) : null}

              {waystoneGrade ? (
                <span
                  className={`px-2 py-0.5 rounded border text-[10px] font-bold inline-flex items-center gap-1 tabular-nums ${
                    waystoneGrade.nexus_ready
                      ? 'bg-status-success-bg border-status-success-border text-status-success-bright'
                      : 'bg-status-warning-bg border-status-warning-border text-status-warning-text'
                  }`}
                >
                  <Sparkles size={11} />
                  <span>
                    {waystoneGrade.nexus_ready
                      ? t('overlay.grade.ws_nexus_ready', undefined, lang)
                      : `Waystone ${waystoneGrade.mod_count}/4 mods`}
                    {` · Juice ${waystoneGrade.juice_score}`}
                  </span>
                </span>
              ) : null}
            </div>
          ) : null}
        </section>

        {/* Item Tooltip Card */}
        <section className="rounded-lg border border-border-default bg-bg-card p-3 flex items-center justify-center">
          {analysis ? (
            <ItemTooltipCard item={analysis.item} compact />
          ) : (
            <div className="text-center space-y-1 py-6">
              <div className="text-xs font-bold text-text-secondary">
                {t('dash.craft.no_item_title', undefined, lang)}
              </div>
              <div className="text-[11px] text-text-muted">
                {t('dash.craft.no_item_meta', undefined, lang)}
              </div>
            </div>
          )}
        </section>
      </div>

      {error ? <StatusBanner kind="error" message={error} /> : null}

      {/* Forgemark / Waystone / Plan Warnings */}
      {isForgemarkLowIlvl ? (
        <StatusBanner
          kind="warning"
          title="Forgemark / iLv ≤ 35"
          message={t(
            'craft.warn.leveling',
            { lvl_txt: `iLv ${analysis?.item.item_level ?? 0}` },
            lang,
          )}
        />
      ) : null}

      {waystoneGrade ? (
        <StatusBanner
          kind={waystoneGrade.danger_count > 0 ? 'warning' : 'success'}
          title={
            waystoneGrade.nexus_ready
              ? t('overlay.grade.ws_nexus_ready', undefined, lang)
              : `Waystone (${waystoneGrade.bucket})`
          }
          message={`${waystoneGrade.action} — ${waystoneGrade.reason} (Mods: ${waystoneGrade.mod_count}, Danger: ${waystoneGrade.danger_count}, Juice: ${waystoneGrade.juice_score})`}
        />
      ) : null}

      {(plan?.warnings ?? []).map((w, idx) => (
        <StatusBanner key={idx} kind="warning" message={w} />
      ))}

      {/* KPI Summary Strip */}
      {analysis && plan ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-2">
            <KpiCard
              label={t('dash.craft.kpi.slots', undefined, lang)}
              value={`${analysis.occupied_affixes}/${analysis.max_affixes}`}
              subtext={`${analysis.open_affixes} open · ${analysis.prefix_count}P/${analysis.suffix_count}S`}
              accent="gold"
            />
            <KpiCard
              label={t('dash.craft.kpi.quality', undefined, lang)}
              value={`${analysis.current_quality}%`}
              subtext={`/ ${analysis.max_quality}%`}
              accent={analysis.missing_quality > 0 ? 'info' : 'success'}
            />
            <KpiCard
              label={t('dash.craft.kpi.sockets', undefined, lang)}
              value={`${analysis.current_sockets}/${analysis.max_sockets}`}
              subtext={t('dash.craft.sock_val', {
                cur: analysis.current_sockets,
                maxs: analysis.max_sockets,
                filled: analysis.filled_rune_mods,
              }, lang)}
              accent={analysis.missing_sockets > 0 ? 'info' : 'success'}
            />
            <KpiCard
              label={t('dash.craft.kpi.abyss', undefined, lang)}
              value={
                analysis.is_locked
                  ? t('dash.craft.st.locked', undefined, lang)
                  : analysis.unrevealed_desecrated
                    ? t('dash.craft.st.well', undefined, lang)
                    : t('dash.craft.st.ready', undefined, lang)
              }
              subtext={analysis.lock_reason || analysis.item_tier_hint || undefined}
              accent={analysis.is_locked ? 'danger' : analysis.unrevealed_desecrated ? 'success' : 'neutral'}
            />
            <KpiCard
              label={t('dash.craft.verdict_cap', undefined, lang)}
              value={
                analysis.is_locked
                  ? t('dash.craft.safe_cost_locked', undefined, lang)
                  : plan.safe_total_ex > 0
                    ? fmtEx(plan.safe_total_ex)
                    : t('dash.craft.safe_cost_free', undefined, lang)
              }
              subtext={plan.verdict_headline}
              accent="gold"
            />
          </div>

          {/* Phased Recommendation Cards */}
          <section className="space-y-2">
            {groupedPhases.length > 0 ? (
              groupedPhases.map(([phaseKey, group]) => (
                <div key={phaseKey} className="space-y-1.5">
                  <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light px-1">
                    {group.label}
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {group.steps.map((step) => (
                      <article
                        key={`${step.step_order}-${step.currency_name}`}
                        className="rounded-lg border border-border-default bg-bg-card p-3 flex flex-col gap-1.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="px-1.5 py-0 rounded bg-bg-mode border border-border-gold-dim text-[10px] font-bold text-gold-bright tabular-nums">
                                #{step.step_order}
                              </span>
                              <span className="text-xs font-bold text-text-primary truncate">
                                {step.action_title}
                              </span>
                            </div>
                            <div className="text-[10px] text-text-muted mt-0.5 tabular-nums">
                              {step.quantity}x {step.currency_name} ·{' '}
                              <span className="text-gold-light font-semibold">
                                {step.total_cost_ex === null
                                  ? 'Est. ?'
                                  : `Est. ${formatCostEst(step.total_cost_ex, t('dash.craft.free', undefined, lang))}`}
                              </span>
                            </div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <VerdictPill
                              verdict={riskToVerdict(step.risk)}
                              label={step.risk_label || undefined}
                            />
                            <span className="px-1.5 py-0.5 rounded bg-bg-chip border border-border-default text-[9px] font-semibold text-text-chip">
                              {step.budget_label || step.budget_tier}
                            </span>
                          </div>
                        </div>

                        <p className="text-[11px] text-text-secondary leading-relaxed">
                          {step.why}
                        </p>

                        {step.synergy_with ? (
                          <div className="text-[10px] text-status-info-text">
                            {step.synergy_with}
                          </div>
                        ) : null}

                        {step.warning ? (
                          <div className="flex items-start gap-1 text-[10px] text-status-warning-text bg-status-warning-bg border border-status-warning-border/60 rounded px-2 py-1">
                            <ShieldAlert size={11} className="shrink-0 mt-0.5" />
                            <span>{step.warning}</span>
                          </div>
                        ) : null}
                      </article>
                    ))}
                  </div>
                </div>
              ))
            ) : (
              <StatusBanner
                kind="info"
                title={t('dash.craft.no_steps_title', undefined, lang)}
                message={t('dash.craft.no_steps_body', undefined, lang)}
              />
            )}
          </section>

          {/* Craft EV Table */}
          <section className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
              Craft EV
            </h3>
            <ResizableTable
              data={evOptions}
              columns={evColumns}
              layoutKey="craft.ev_options"
              getRowId={(r) => r.option_id}
              estimateRowHeight={38}
              maxHeight={260}
            />
          </section>
        </>
      ) : (
        <StatusBanner kind="info" message={t('dash.craft.warn_default', undefined, lang)} />
      )}
    </div>
  );
}

export default CraftTab;
