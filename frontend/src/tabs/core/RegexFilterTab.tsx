import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Eraser,
  FileCode2,
  ShieldAlert,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  StatusBanner,
  StepperNumberInput,
  VerdictPill,
} from '@/components/ui';
import { t } from '@/i18n';
import {
  analyzeWaystone,
  applyFilterPatch,
  buildRegex,
  copyText,
  previewFilterPatch,
  stripFilterPatch,
} from '@/ipc/commands';
import type {
  FilterPatchPreview,
  StashRegexResult,
  WaystoneBadge,
} from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import {
  BUILD_PRESET_KEYS,
  REGEX_CHIP_GROUPS,
  SAMPLE_WAYSTONE_TEXT,
  trKey,
} from './shared';

type RegexSubTab = 'regex' | 'filter';

export function RegexFilterTab() {
  const lang = useAppStore((s) => s.language);
  const activePresetFromConfig = useAppStore((s) => s.config?.active_build_preset ?? 'deadeye_lightning');
  const showToast = useAppStore((s) => s.showToast);

  const [subTab, setSubTab] = useState<RegexSubTab>('regex');

  // --- RegEx & Waystone Checker state ---
  const [regexLang, setRegexLang] = useState<'en' | 'tr'>(lang === 'tr' ? 'tr' : 'en');
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [customTermsInput, setCustomTermsInput] = useState<string>('');
  const [regexResult, setRegexResult] = useState<StashRegexResult>({
    pattern: '',
    length: 0,
    limit: 250,
    exceeds_limit: false,
    active_keys: [],
  });
  const [copiedRegex, setCopiedRegex] = useState<boolean>(false);

  const [waystoneText, setWaystoneText] = useState<string>('');
  const [waystoneBadges, setWaystoneBadges] = useState<WaystoneBadge[]>([]);
  const [checkingWs, setCheckingWs] = useState<boolean>(false);

  // --- Loot Filter Patcher state ---
  const [presetKey, setPresetKey] = useState<string>(activePresetFromConfig);
  const [highDiv, setHighDiv] = useState<number | null>(1);
  const [midEx, setMidEx] = useState<number | null>(10);
  const [includeBuildBases, setIncludeBuildBases] = useState<boolean>(true);
  const [preview, setPreview] = useState<FilterPatchPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);

  const [sourcePath, setSourcePath] = useState<string>('');
  const [outputPath, setOutputPath] = useState<string>('');
  const [filterStatus, setFilterStatus] = useState<{ kind: 'success' | 'error'; message: string } | null>(null);
  const [applying, setApplying] = useState<boolean>(false);

  const customTerms = useMemo(
    () =>
      customTermsInput
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    [customTermsInput],
  );

  useEffect(() => {
    let active = true;
    void buildRegex(selectedKeys, regexLang, customTerms, 250)
      .then((res) => {
        if (active) setRegexResult(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [selectedKeys, regexLang, customTerms]);

  const toggleKey = (key: string) => {
    setSelectedKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const handleCopyRegex = async () => {
    if (!regexResult.pattern) return;
    try {
      await copyText(regexResult.pattern);
      setCopiedRegex(true);
      showToast(t('dash.regex.copied', undefined, lang), 'success');
      setTimeout(() => setCopiedRegex(false), 1800);
    } catch (err) {
      showToast(String(err), 'error');
    }
  };

  const handleAnalyzeWaystone = useCallback(
    async (overrideText?: string) => {
      const text = (overrideText ?? waystoneText).trim();
      if (!text) {
        setWaystoneBadges([]);
        return;
      }
      setCheckingWs(true);
      try {
        const badges = await analyzeWaystone(text);
        setWaystoneBadges(badges);
      } catch (err) {
        showToast(String(err), 'error');
      } finally {
        setCheckingWs(false);
      }
    },
    [waystoneText, showToast],
  );

  const loadFilterPreview = useCallback(async () => {
    setPreviewLoading(true);
    try {
      const res = await previewFilterPatch(presetKey, highDiv ?? 1, midEx ?? 10, includeBuildBases);
      setPreview(res);
    } catch (err) {
      showToast(String(err), 'error');
    } finally {
      setPreviewLoading(false);
    }
  }, [presetKey, highDiv, midEx, includeBuildBases, showToast]);

  useEffect(() => {
    if (subTab === 'filter') {
      void loadFilterPreview();
    }
  }, [subTab, loadFilterPreview]);

  const handleApplyPatch = async () => {
    const src = sourcePath.trim();
    if (!src) {
      setFilterStatus({ kind: 'error', message: t('dash.filter.src_lbl', undefined, lang) });
      return;
    }
    const out = outputPath.trim();
    if (out && out === src) {
      setFilterStatus({ kind: 'error', message: t('dash.filter.err_same', undefined, lang) });
      return;
    }
    setApplying(true);
    setFilterStatus(null);
    try {
      const writtenPath = await applyFilterPatch(
        src,
        out || null,
        presetKey,
        highDiv ?? 1,
        midEx ?? 10,
        includeBuildBases,
        false,
      );
      setFilterStatus({
        kind: 'success',
        message: `${t('dash.filter.saved', undefined, lang)} → ${writtenPath}`,
      });
    } catch (err) {
      setFilterStatus({ kind: 'error', message: String(err) });
    } finally {
      setApplying(false);
    }
  };

  const handleStripPatch = async () => {
    const target = (outputPath.trim() || sourcePath.trim());
    if (!target) {
      setFilterStatus({ kind: 'error', message: t('dash.filter.src_lbl', undefined, lang) });
      return;
    }
    setApplying(true);
    setFilterStatus(null);
    try {
      const cleaned = await stripFilterPatch(target);
      setFilterStatus({ kind: 'success', message: `Stripped → ${cleaned}` });
    } catch (err) {
      setFilterStatus({ kind: 'error', message: String(err) });
    } finally {
      setApplying(false);
    }
  };

  const pct = Math.min(100, (regexResult.length / Math.max(1, regexResult.limit)) * 100);
  const barColor = regexResult.exceeds_limit
    ? 'bg-status-error'
    : pct >= 85
      ? 'bg-status-warning'
      : 'bg-status-success';

  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5 overflow-y-auto pr-0.5">
      {/* Sub-tabs */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label={t('dash.tab.regex', undefined, lang)}
          className="inline-flex items-center gap-1 p-0.5 rounded-md bg-bg-mode border border-border-default"
        >
          <button
            type="button"
            role="tab"
            id="regex-subtab-regex"
            aria-selected={subTab === 'regex'}
            onClick={() => setSubTab('regex')}
            className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer ${
              subTab === 'regex'
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                : 'border-transparent text-text-muted hover:text-text-primary'
            }`}
          >
            {t('dash.regex.sub.regex', undefined, lang)}
          </button>
          <button
            type="button"
            role="tab"
            id="regex-subtab-filter"
            aria-selected={subTab === 'filter'}
            onClick={() => setSubTab('filter')}
            className={`px-3 py-1 rounded border text-[11px] font-semibold cursor-pointer ${
              subTab === 'filter'
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                : 'border-transparent text-text-muted hover:text-text-primary'
            }`}
          >
            {t('dash.regex.sub.filter', undefined, lang)}
          </button>
        </div>
      </div>

      {subTab === 'regex' ? (
        <div className="flex flex-col gap-2.5">
          {/* Header & Controls */}
          <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                {t('dash.regex.hdr', undefined, lang)}
              </h3>

              <div className="flex items-center gap-2">
                <span className="text-[11px] text-text-muted">
                  {t('dash.regex.lang_lbl', undefined, lang)}
                </span>
                <div className="inline-flex rounded border border-border-default bg-bg-mode p-0.5">
                  {(['en', 'tr'] as const).map((code) => (
                    <button
                      key={code}
                      type="button"
                      onClick={() => setRegexLang(code)}
                      className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase cursor-pointer ${
                        regexLang === code
                          ? 'bg-gold-chip-bg text-gold-bright border border-border-gold-focus'
                          : 'text-text-muted border border-transparent hover:text-text-primary'
                      }`}
                    >
                      {code}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedKeys([]);
                    setCustomTermsInput('');
                  }}
                  className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-hover cursor-pointer inline-flex items-center gap-1"
                >
                  <Eraser size={11} />
                  <span>{t('dash.regex.clear', undefined, lang)}</span>
                </button>
              </div>
            </div>

            {/* 28 Grouped Chips */}
            <div className="space-y-2.5">
              {REGEX_CHIP_GROUPS.map((grp) => (
                <div key={grp.group} className="space-y-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-text-header">
                    {t(grp.headerKey, undefined, lang)} ({grp.keys.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {grp.keys.map((chipKey) => {
                      const active = selectedKeys.includes(chipKey);
                      const isNeg = chipKey.startsWith('no_');
                      return (
                        <button
                          key={chipKey}
                          type="button"
                          aria-pressed={active}
                          onClick={() => toggleKey(chipKey)}
                          className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold cursor-pointer transition-colors ${
                            active
                              ? isNeg
                                ? 'bg-status-error-bg border-status-error-border text-status-error-text'
                                : 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                              : 'bg-bg-chip border-border-default text-text-chip hover:border-border-gold-dim hover:text-text-primary'
                          }`}
                        >
                          {trKey(`dash.regex.chip.${chipKey}`, chipKey, undefined, lang)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>

            {/* Custom terms */}
            <input
              type="text"
              value={customTermsInput}
              placeholder={t('dash.regex.custom_ph', undefined, lang)}
              onChange={(e) => setCustomTermsInput(e.target.value)}
              className="w-full h-7 px-3 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
            />

            {/* Live Pattern Output & 250-char bar */}
            <div className="rounded-md border border-border-gold-dim bg-bg-studio p-2.5 space-y-2">
              <div className="flex items-center gap-2">
                <code className="flex-1 font-mono text-xs text-gold-pale break-all min-h-[20px]">
                  {regexResult.pattern || '—'}
                </code>
                <button
                  type="button"
                  disabled={!regexResult.pattern}
                  onClick={() => void handleCopyRegex()}
                  className="shrink-0 h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid disabled:opacity-50 cursor-pointer inline-flex items-center gap-1"
                >
                  {copiedRegex ? <Check size={12} /> : <Copy size={12} />}
                  <span>
                    {copiedRegex
                      ? t('dash.regex.copied', undefined, lang)
                      : t('dash.regex.copy', undefined, lang)}
                  </span>
                </button>
              </div>

              <div className="space-y-1">
                <div className="h-2 w-full rounded-full bg-bg-void border border-border-subtle overflow-hidden">
                  <div
                    className={`h-full transition-all ${barColor}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <div className="flex items-center justify-between text-[10px] tabular-nums">
                  <span className={regexResult.exceeds_limit ? 'text-status-error-text font-bold' : 'text-text-muted'}>
                    {regexResult.length} / {regexResult.limit}
                  </span>
                  {regexResult.exceeds_limit ? (
                    <span className="inline-flex items-center gap-1 text-status-error-text font-bold">
                      <AlertTriangle size={11} />
                      <span>{t('dash.regex.limit_warn', undefined, lang)}</span>
                    </span>
                  ) : null}
                </div>
              </div>
            </div>
          </section>

          {/* Waystone Checker */}
          <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldAlert size={14} className="text-gold-bright" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                  {t('dash.regex.grp_waystone', undefined, lang)} Checker
                </h3>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setWaystoneText(SAMPLE_WAYSTONE_TEXT);
                    void handleAnalyzeWaystone(SAMPLE_WAYSTONE_TEXT);
                  }}
                  className="h-6 px-2.5 rounded border border-border-gold bg-gold-chip-bg text-[10px] font-semibold text-gold-light hover:border-border-gold-bright cursor-pointer"
                >
                  Waystone T15
                </button>
                <button
                  type="button"
                  disabled={checkingWs}
                  onClick={() => void handleAnalyzeWaystone()}
                  className="h-6 px-2.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
                >
                  <Sparkles size={10} />
                  <span>Check</span>
                </button>
              </div>
            </div>

            <textarea
              rows={4}
              value={waystoneText}
              onChange={(e) => {
                setWaystoneText(e.target.value);
                void handleAnalyzeWaystone(e.target.value);
              }}
              placeholder={t('dash.test.ph', undefined, lang)}
              className="w-full p-2.5 rounded border border-border-input bg-bg-input font-mono text-[11px] text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none resize-y"
            />

            {waystoneBadges.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {waystoneBadges.map((badge, idx) => (
                  <div
                    key={`${badge.code}-${idx}`}
                    className="flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-border-default bg-bg-studio"
                  >
                    <VerdictPill verdict={badge.level} label={badge.label} />
                    <span className="text-[11px] text-text-secondary">{badge.detail}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-[11px] text-text-subtle">
                {t('overlay.map.summary', undefined, lang)} —
              </div>
            )}
          </section>
        </div>
      ) : (
        /* Loot Filter Patcher Sub-Tab */
        <div className="flex flex-col gap-2.5">
          <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
            <div className="flex items-center gap-2">
              <FileCode2 size={15} className="text-gold-bright" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                {t('dash.filter.hdr', undefined, lang)}
              </h3>
            </div>

            <StatusBanner kind="info" message={t('dash.filter.safe_note', undefined, lang)} />

            <div className="grid grid-cols-1 md:grid-cols-4 gap-2.5 items-end">
              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.build.presets_hdr', undefined, lang)}
                </label>
                <select
                  value={presetKey}
                  onChange={(e) => setPresetKey(e.target.value)}
                  className="w-full h-7 px-2 rounded border border-border-input bg-bg-input text-xs text-text-primary focus:border-border-gold-focus outline-none"
                >
                  {BUILD_PRESET_KEYS.map((p) => (
                    <option key={p.key} value={p.key}>
                      {t(p.labelKey, undefined, lang)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.filter.s_div', undefined, lang)}
                </label>
                <StepperNumberInput
                  value={highDiv}
                  onChange={setHighDiv}
                  min={0.1}
                  step={0.5}
                  precision={1}
                  size="md"
                  className="w-full"
                  aria-label={t('dash.filter.s_div', undefined, lang)}
                />
              </div>

              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.filter.a_ex', undefined, lang)}
                </label>
                <StepperNumberInput
                  value={midEx}
                  onChange={setMidEx}
                  min={1}
                  step={5}
                  size="md"
                  className="w-full"
                  aria-label={t('dash.filter.a_ex', undefined, lang)}
                />
              </div>

              <label className="h-7 inline-flex items-center gap-1.5 text-[11px] text-text-secondary cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeBuildBases}
                  onChange={(e) => setIncludeBuildBases(e.target.checked)}
                  className="accent-gold-mid"
                />
                <span>{t('dash.filter.inc_bases', undefined, lang)}</span>
              </label>
            </div>

            {/* File Paths & Apply / Strip */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.filter.src_lbl', undefined, lang)}
                </label>
                <input
                  type="text"
                  value={sourcePath}
                  placeholder="/path/to/NeverSink.filter"
                  onChange={(e) => setSourcePath(e.target.value)}
                  className="w-full h-7 px-2.5 rounded border border-border-input bg-bg-input font-mono text-[11px] text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] font-semibold text-text-muted">
                  {t('dash.filter.out_lbl', undefined, lang)}
                </label>
                <input
                  type="text"
                  value={outputPath}
                  placeholder="/path/to/NeverSink_PoE2Exalt.filter"
                  onChange={(e) => setOutputPath(e.target.value)}
                  className="w-full h-7 px-2.5 rounded border border-border-input bg-bg-input font-mono text-[11px] text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={applying}
                onClick={() => void handleApplyPatch()}
                className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid disabled:opacity-60 cursor-pointer"
              >
                Apply · {t('dash.filter.generate', undefined, lang)}
              </button>
              <button
                type="button"
                disabled={applying}
                onClick={() => void handleStripPatch()}
                className="h-7 px-3 rounded border border-status-error-border bg-status-error-bg text-status-error-text text-[11px] font-semibold hover:brightness-110 disabled:opacity-60 cursor-pointer inline-flex items-center gap-1"
              >
                <Trash2 size={12} />
                <span>Strip Patch</span>
              </button>
              {preview ? (
                <div className="ml-auto flex items-center gap-2 text-[10px] tabular-nums text-text-muted">
                  <span className="px-2 py-0.5 rounded bg-grade-s-bg border border-border-gold text-grade-s-text font-bold">
                    S: {preview.stats.s_tier_count}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-status-success-bg border border-status-success-border text-status-success-bright font-bold">
                    A: {preview.stats.a_tier_count}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-status-info-bg border border-status-info text-status-info-text font-bold">
                    Bases: {preview.stats.build_base_count}
                  </span>
                </div>
              ) : null}
            </div>

            {filterStatus ? (
              <StatusBanner
                kind={filterStatus.kind}
                message={filterStatus.message}
                onDismiss={() => setFilterStatus(null)}
              />
            ) : null}
          </section>

          {/* Preview Block */}
          <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-gold-light">
                {t('dash.filter.preview_hdr', undefined, lang)}
              </h3>
              {preview?.block ? (
                <button
                  type="button"
                  onClick={() => {
                    void copyText(preview.block).then(() =>
                      showToast(t('dash.regex.copied', undefined, lang), 'success'),
                    );
                  }}
                  className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
                >
                  <Copy size={11} />
                  <span>Copy</span>
                </button>
              ) : null}
            </div>

            <pre className="p-3 rounded-md border border-border-subtle bg-bg-void font-mono text-[11px] text-text-secondary overflow-auto max-h-80 whitespace-pre">
              {previewLoading ? '...' : preview?.block || '—'}
            </pre>
          </section>
        </div>
      )}
    </div>
  );
}

export default RegexFilterTab;
