import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  CheckCircle2,
  FileCode2,
  RefreshCw,
  Save,
  Shield,
  ShieldAlert,
  Sparkles,
  Upload,
} from 'lucide-react';
import { StatusBanner, StepperNumberInput } from '@/components/ui';
import { t } from '@/i18n';
import {
  buildApplyPreset,
  buildEvaluateItem,
  buildGetProfile,
  buildImportPob2,
  buildListPresets,
  buildSaveProfile,
  buildSyncEquipped,
} from '@/ipc/commands';
import type { BuildEvalResult, BuildPreset, BuildProfile, JsonObject } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

const MAX_IMPORT_BYTES = 2 * 1024 * 1024;
const SAFE_HEX_RE = /^#[0-9a-fA-F]{3,8}$/;

interface VitalsTargets {
  life: number;
  es: number;
}

const DEFAULT_PROFILE: BuildProfile = {
  name: 'Main Build',
  preset_key: 'custom',
  char_class: '',
  level: 85,
  weapon_set: 1,
  map_ele_penalty: -60,
  target_fire_res: 75,
  target_cold_res: 75,
  target_lightning_res: 75,
  target_chaos_res: 75,
  fire_res: 75,
  cold_res: 75,
  lightning_res: 75,
  chaos_res: 0,
  req_str: 0,
  req_dex: 0,
  req_int: 0,
  spirit_total: 100,
  spirit_reserved: 0,
  source: 'manual',
};

function readVitals(raw: unknown): VitalsTargets {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return { life: 2500, es: 0 };
  }
  const rec = raw as Record<string, unknown>;
  return {
    life: typeof rec['life'] === 'number' && Number.isFinite(rec['life']) ? rec['life'] : 2500,
    es: typeof rec['es'] === 'number' && Number.isFinite(rec['es']) ? rec['es'] : 0,
  };
}

function sanitizeHexColor(raw: string): string {
  return SAFE_HEX_RE.test(raw.trim()) ? raw.trim() : '#e7eaf2';
}

interface ResCardMeta {
  key: 'fire' | 'cold' | 'lightning' | 'chaos';
  label: string;
  currentField: 'fire_res' | 'cold_res' | 'lightning_res' | 'chaos_res';
  targetField: 'target_fire_res' | 'target_cold_res' | 'target_lightning_res' | 'target_chaos_res';
  penalty: number;
  accentCls: string;
}

/** Tab 6: Build Profile, 6 Presets, Equipped Sync, PoE 2 -60%/0% Resistance Panel, PoB2 Import & Item Evaluator. */
export function BuildTab() {
  const language = useAppStore((s) => s.language);
  const storeProfile = useAppStore((s) => s.buildProfile);
  const setBuildProfile = useAppStore((s) => s.setBuildProfile);
  const storedVitals = useAppStore((s) => s.uiLayout['build.targets.vitals']);
  const setLayoutValue = useAppStore((s) => s.setLayoutValue);
  const showToast = useAppStore((s) => s.showToast);

  const [draft, setDraft] = useState<BuildProfile>(storeProfile ?? DEFAULT_PROFILE);
  const [vitals, setVitals] = useState<VitalsTargets>(() => readVitals(storedVitals));
  const [presets, setPresets] = useState<BuildPreset[]>([]);
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [applyingPreset, setApplyingPreset] = useState<string | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [bannerSuccess, setBannerSuccess] = useState<string | null>(null);

  const [pobCode, setPobCode] = useState('');
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [evalText, setEvalText] = useState('');
  const [replacedText, setReplacedText] = useState('');
  const [showReplaced, setShowReplaced] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [evalResult, setEvalResult] = useState<BuildEvalResult | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);

  useEffect(() => {
    setVitals(readVitals(storedVitals));
  }, [storedVitals]);

  const loadInitial = useCallback(async () => {
    try {
      const [profileRes, presetsRes] = await Promise.allSettled([
        buildGetProfile(),
        buildListPresets(),
      ]);
      if (profileRes.status === 'fulfilled') {
        setBuildProfile(profileRes.value);
        setDraft(profileRes.value);
      }
      if (presetsRes.status === 'fulfilled') {
        setPresets(presetsRes.value);
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err));
    }
  }, [setBuildProfile]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const resCards = useMemo<ResCardMeta[]>(
    () => [
      {
        key: 'fire',
        label: 'Fire',
        currentField: 'fire_res',
        targetField: 'target_fire_res',
        penalty: draft.map_ele_penalty,
        accentCls: 'text-prop-fire',
      },
      {
        key: 'cold',
        label: 'Cold',
        currentField: 'cold_res',
        targetField: 'target_cold_res',
        penalty: draft.map_ele_penalty,
        accentCls: 'text-prop-cold',
      },
      {
        key: 'lightning',
        label: 'Lightning',
        currentField: 'lightning_res',
        targetField: 'target_lightning_res',
        penalty: draft.map_ele_penalty,
        accentCls: 'text-prop-lightning',
      },
      {
        key: 'chaos',
        label: 'Chaos',
        currentField: 'chaos_res',
        targetField: 'target_chaos_res',
        penalty: 0,
        accentCls: 'text-prop-chaos',
      },
    ],
    [draft.map_ele_penalty],
  );

  const spiritOk = draft.spirit_reserved <= draft.spirit_total;
  const allResOk = resCards.every((card) => {
    const effective = draft[card.currentField] + card.penalty;
    return effective >= draft[card.targetField];
  });
  const profileHealthy = allResOk && spiritOk;

  const handleSave = async () => {
    setSaving(true);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const saved = await buildSaveProfile(draft);
      setBuildProfile(saved);
      setDraft(saved);
      const vitalPayload: JsonObject = { life: vitals.life, es: vitals.es };
      setLayoutValue('build.targets.vitals', vitalPayload);
      setBannerSuccess(t('dash.set.saved_ok', undefined, language));
      showToast(t('dash.set.saved_ok', undefined, language), 'success');
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleApplyPreset = async (presetKey: string) => {
    setApplyingPreset(presetKey);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const updated = await buildApplyPreset(presetKey);
      setBuildProfile(updated);
      setDraft(updated);
      const label = t(`dash.build.preset.${presetKey}`, undefined, language);
      setBannerSuccess(`${label} ✓`);
      showToast(`${label} ✓`, 'success');
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err));
    } finally {
      setApplyingPreset(null);
    }
  };

  const handleSyncEquipped = async () => {
    setSyncing(true);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const synced = await buildSyncEquipped();
      setBuildProfile(synced);
      setDraft(synced);
      setBannerSuccess(`${t('dash.build.sync_gear', undefined, language)} ✓`);
      showToast(`${t('dash.build.sync_gear', undefined, language)} ✓`, 'success');
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncing(false);
    }
  };

  const handleImportPob = async (payloadOverride?: string) => {
    const payload = (payloadOverride ?? pobCode).trim();
    if (!payload) {
      setImportError(t('dash.build.import_ph', undefined, language));
      return;
    }
    setImporting(true);
    setImportError(null);
    setBannerSuccess(null);
    try {
      const imported = await buildImportPob2(payload, true);
      setBuildProfile(imported);
      setDraft(imported);
      setPobCode('');
      setBannerSuccess(`${t('dash.build.import_hdr', undefined, language)}: ${imported.name} ✓`);
      showToast(`${imported.name} ✓`, 'success');
    } catch (err) {
      setImportError(err instanceof Error ? err.message : String(err));
    } finally {
      setImporting(false);
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (file.size > MAX_IMPORT_BYTES) {
      setImportError('File exceeds 2 MB safety limit.');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const content = typeof reader.result === 'string' ? reader.result : '';
      setPobCode(content);
      void handleImportPob(content);
    };
    reader.onerror = () => {
      setImportError('Failed to read selected file.');
    };
    reader.readAsText(file);
  };

  const handleEvaluate = async () => {
    const raw = evalText.trim();
    if (!raw) return;
    setEvaluating(true);
    setEvalError(null);
    try {
      const result = await buildEvaluateItem(
        raw,
        showReplaced && replacedText.trim() ? replacedText.trim() : null,
      );
      setEvalResult(result);
    } catch (err) {
      setEvalError(err instanceof Error ? err.message : String(err));
    } finally {
      setEvaluating(false);
    }
  };

  const patchDraft = <K extends keyof BuildProfile>(key: K, value: BuildProfile[K]) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      {/* Profile Header */}
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          {profileHealthy ? (
            <Shield size={18} className="text-status-success shrink-0" />
          ) : (
            <ShieldAlert size={18} className="text-status-error shrink-0" />
          )}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-gold-bright truncate">{draft.name || 'Build Profile'}</h2>
              <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-semibold uppercase text-text-secondary">
                {draft.source || 'manual'}
              </span>
              {draft.char_class ? (
                <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-semibold text-text-chip">
                  {draft.char_class} · Lv {draft.level}
                </span>
              ) : null}
            </div>
            <p className="text-[11px] text-text-muted">
              {t('dash.build.penalty_lbl', undefined, language)}:{' '}
              <span className="font-bold text-status-danger-text tabular-nums">-60%</span> Elemental ·{' '}
              <span className="font-bold text-status-success-text tabular-nums">0%</span> Chaos (PoE 2)
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-bold ${
              profileHealthy
                ? 'bg-status-success-bg border-status-success-border text-status-success-text'
                : 'bg-status-error-bg border-status-error-border text-status-error-text'
            }`}
          >
            {profileHealthy ? <CheckCircle2 size={12} /> : <ShieldAlert size={12} />}
            <span>{t(profileHealthy ? 'dash.build.status_ok' : 'dash.build.status_break', undefined, language)}</span>
          </span>

          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSyncEquipped()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <RefreshCw size={13} className={syncing ? 'animate-spin' : ''} />
            <span>{t('dash.build.sync_gear', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <Save size={13} />
            <span>{t('dash.set.poesessid_save_btn', undefined, language)}</span>
          </button>
        </div>
      </section>

      {bannerError ? <StatusBanner kind="error" message={bannerError} onDismiss={() => setBannerError(null)} /> : null}
      {bannerSuccess ? <StatusBanner kind="success" message={bannerSuccess} onDismiss={() => setBannerSuccess(null)} /> : null}

      {/* Build Presets */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <Sparkles size={13} />
            <span>{t('dash.build.presets_hdr', undefined, language)}</span>
          </h3>
          <span className="text-[10px] text-text-muted">{t('dash.build.apply_preset', undefined, language)}</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
          {presets.map((preset) => {
            const active = draft.preset_key === preset.key;
            const label = t(`dash.build.preset.${preset.key}`, undefined, language);
            return (
              <button
                key={preset.key}
                type="button"
                disabled={applyingPreset === preset.key}
                onClick={() => void handleApplyPreset(preset.key)}
                className={`text-left rounded-md border p-2.5 cursor-pointer transition-colors disabled:opacity-50 ${
                  active
                    ? 'border-border-gold-focus bg-gold-chip-bg'
                    : 'border-border-default bg-bg-input hover:border-border-hover hover:bg-bg-elevated'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className={`text-xs font-bold ${active ? 'text-gold-bright' : 'text-text-primary'}`}>
                    {label}
                  </span>
                  {active ? (
                    <span className="px-1.5 py-0 rounded bg-gold-bg border border-border-gold-pill text-[9px] font-bold text-gold-pale">
                      ACTIVE
                    </span>
                  ) : null}
                </div>
                {preset.hero_hints.length > 0 ? (
                  <div className="flex flex-wrap gap-1 mb-1">
                    {preset.hero_hints.slice(0, 3).map((hint) => (
                      <span
                        key={hint}
                        className="px-1.5 py-0 rounded bg-bg-chip border border-border-subtle text-[9px] text-text-chip"
                      >
                        {hint}
                      </span>
                    ))}
                  </div>
                ) : null}
                {preset.danger_chips.length > 0 ? (
                  <div className="text-[10px] text-text-muted truncate">
                    {preset.danger_chips.join(' · ')}
                  </div>
                ) : null}
              </button>
            );
          })}
        </div>
      </section>

      {/* PoE 2 Resistance Panel & Editable Profile Targets */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light">
            {t('dash.build.penalty_lbl', undefined, language)} — PoE 2 (-60% Ele / 0% Chaos)
          </h3>
          <div className="flex flex-wrap items-center gap-2 text-[10px] font-bold tabular-nums">
            <span className="px-2 py-0.5 rounded border border-status-danger bg-status-danger-bg text-status-danger-text">
              Elemental: {draft.map_ele_penalty}%
            </span>
            <span className="px-2 py-0.5 rounded border border-status-success-border bg-status-success-bg text-status-success-text">
              Chaos: 0%
            </span>
          </div>
        </div>

        {/* 4 Resistance Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
          {resCards.map((card) => {
            const rawVal = draft[card.currentField];
            const targetVal = draft[card.targetField];
            const effective = rawVal + card.penalty;
            const ok = effective >= targetVal;
            const diff = effective - targetVal;
            return (
              <div
                key={card.key}
                className={`rounded-md border p-2.5 space-y-2 ${
                  ok
                    ? 'border-status-success-border bg-status-success-bg/50'
                    : 'border-status-error-border bg-status-error-bg/60'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={`text-[11px] font-bold uppercase tracking-wider ${card.accentCls}`}>
                    {card.label}
                  </span>
                  <span
                    className={`px-1.5 py-0 rounded border text-[9px] font-bold ${
                      ok
                        ? 'border-status-success-border bg-status-success-bg text-status-success-text'
                        : 'border-status-error-border bg-status-error-bg text-status-error-text'
                    }`}
                  >
                    {t(ok ? 'dash.build.cap_ok' : 'dash.build.cap_break', undefined, language)}
                  </span>
                </div>

                <div className="flex items-baseline justify-between tabular-nums">
                  <span className="text-lg font-bold text-text-primary">{effective}%</span>
                  <span className="text-[10px] text-text-muted">
                    raw {rawVal}% ({card.penalty === 0 ? '0%' : `${card.penalty}%`})
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-1.5 pt-1 border-t border-border-subtle">
                  <label className="flex flex-col gap-0.5 text-[9px] text-text-muted">
                    <span>Raw %</span>
                    <StepperNumberInput
                      value={rawVal}
                      min={-100}
                      max={300}
                      step={5}
                      aria-label={`${card.label} raw`}
                      onChange={(v) => patchDraft(card.currentField, v ?? 0)}
                    />
                  </label>
                  <label className="flex flex-col gap-0.5 text-[9px] text-text-muted">
                    <span>Target ({diff >= 0 ? `+${diff}` : diff}%)</span>
                    <StepperNumberInput
                      value={targetVal}
                      min={-60}
                      max={90}
                      step={5}
                      aria-label={`${card.label} target`}
                      onChange={(v) => patchDraft(card.targetField, v ?? 75)}
                    />
                  </label>
                </div>
              </div>
            );
          })}
        </div>

        {/* Profile Identity, Attributes, Spirit & Life/ES Targets */}
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-2.5 pt-2 border-t border-border-subtle">
          <label className="flex flex-col gap-1 text-[10px] text-text-muted col-span-2">
            <span>Name</span>
            <input
              type="text"
              value={draft.name}
              onChange={(e) => patchDraft('name', e.target.value)}
              className="h-7 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Level</span>
            <StepperNumberInput
              value={draft.level}
              min={1}
              max={100}
              aria-label="Build level"
              onChange={(v) => patchDraft('level', v ?? 1)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.build.weapon_set', undefined, language)}</span>
            <select
              value={draft.weapon_set}
              onChange={(e) => patchDraft('weapon_set', Number(e.target.value) || 1)}
              className="h-6 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
            >
              <option value={1}>Set 1</option>
              <option value={2}>Set 2</option>
              <option value={3}>Set 3</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.build.penalty_lbl', undefined, language)}</span>
            <StepperNumberInput
              value={draft.map_ele_penalty}
              min={-120}
              max={0}
              step={10}
              suffix="%"
              aria-label="Map ele penalty"
              onChange={(v) => patchDraft('map_ele_penalty', v ?? -60)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.build.spirit_lbl', undefined, language)}</span>
            <div className="flex items-center gap-1 tabular-nums text-[10px]">
              <StepperNumberInput
                value={draft.spirit_reserved}
                min={0}
                max={1000}
                step={10}
                aria-label="Spirit reserved"
                onChange={(v) => patchDraft('spirit_reserved', v ?? 0)}
              />
              <span className="text-text-subtle">/</span>
              <StepperNumberInput
                value={draft.spirit_total}
                min={0}
                max={1000}
                step={10}
                aria-label="Spirit total"
                onChange={(v) => patchDraft('spirit_total', v ?? 0)}
              />
            </div>
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Req Str</span>
            <StepperNumberInput
              value={draft.req_str}
              min={0}
              max={999}
              step={5}
              aria-label="Required Strength"
              onChange={(v) => patchDraft('req_str', v ?? 0)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Req Dex</span>
            <StepperNumberInput
              value={draft.req_dex}
              min={0}
              max={999}
              step={5}
              aria-label="Required Dexterity"
              onChange={(v) => patchDraft('req_dex', v ?? 0)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Req Int</span>
            <StepperNumberInput
              value={draft.req_int}
              min={0}
              max={999}
              step={5}
              aria-label="Required Intelligence"
              onChange={(v) => patchDraft('req_int', v ?? 0)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('upg.stat.life', undefined, language)} Target</span>
            <StepperNumberInput
              value={vitals.life}
              min={0}
              max={25000}
              step={100}
              aria-label="Target Life"
              onChange={(v) => setVitals((prev) => ({ ...prev, life: v ?? 0 }))}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>Energy Shield Target</span>
            <StepperNumberInput
              value={vitals.es}
              min={0}
              max={50000}
              step={100}
              aria-label="Target Energy Shield"
              onChange={(v) => setVitals((prev) => ({ ...prev, es: v ?? 0 }))}
            />
          </label>
          <div className="flex items-end">
            <span
              className={`inline-flex items-center justify-center w-full h-6 px-2 rounded border text-[10px] font-bold tabular-nums ${
                spiritOk
                  ? 'border-status-success-border bg-status-success-bg text-status-success-text'
                  : 'border-status-error-border bg-status-error-bg text-status-error-text'
              }`}
            >
              {spiritOk
                ? `Spirit ${draft.spirit_reserved}/${draft.spirit_total} ✓`
                : t('dash.build.spirit_short', undefined, language)}
            </span>
          </div>
        </div>
      </section>

      {/* Bottom Grid: PoB2 Import + Item Evaluator */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        {/* PoB2 Import */}
        <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5 flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
              <FileCode2 size={13} />
              <span>{t('dash.build.import_hdr', undefined, language)}</span>
            </h3>
            <div className="flex items-center gap-1.5">
              <input
                ref={fileInputRef}
                type="file"
                accept=".build,.xml,.txt"
                onChange={handleFileChange}
                className="hidden"
              />
              <button
                type="button"
                disabled={importing}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 px-2 py-1 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[10px] font-semibold text-text-secondary cursor-pointer disabled:opacity-50"
              >
                <Upload size={11} />
                <span>{t('dash.build.import_file', undefined, language)}</span>
              </button>
            </div>
          </div>

          <textarea
            value={pobCode}
            onChange={(e) => setPobCode(e.target.value)}
            rows={5}
            placeholder={t('dash.build.import_ph', undefined, language)}
            className="w-full rounded border border-border-input bg-bg-input p-2.5 text-[11px] font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none resize-y"
          />

          {importError ? (
            <StatusBanner kind="error" message={importError} onDismiss={() => setImportError(null)} />
          ) : null}

          <div className="flex items-center justify-end gap-2 mt-auto">
            <button
              type="button"
              disabled={importing || !pobCode.trim()}
              onClick={() => void handleImportPob()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
            >
              <Upload size={13} />
              <span>{t('dash.build.import_btn', undefined, language)}</span>
            </button>
          </div>
        </section>

        {/* Item Evaluator */}
        <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5 flex flex-col">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
              <Shield size={13} />
              <span>Item Evaluator</span>
            </h3>
            <label className="inline-flex items-center gap-1.5 text-[10px] text-text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={showReplaced}
                onChange={(e) => setShowReplaced(e.target.checked)}
                className="accent-[#e6b84c]"
              />
              <span>Compare replaced item</span>
            </label>
          </div>

          <textarea
            value={evalText}
            onChange={(e) => setEvalText(e.target.value)}
            rows={showReplaced ? 3 : 5}
            placeholder={t('dash.test.ph', undefined, language)}
            className="w-full rounded border border-border-input bg-bg-input p-2.5 text-[11px] font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none resize-y"
          />

          {showReplaced ? (
            <textarea
              value={replacedText}
              onChange={(e) => setReplacedText(e.target.value)}
              rows={2}
              placeholder="Optional: currently equipped item text..."
              className="w-full rounded border border-border-input bg-bg-input p-2 text-[11px] font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none resize-y"
            />
          ) : null}

          {evalError ? (
            <StatusBanner kind="error" message={evalError} onDismiss={() => setEvalError(null)} />
          ) : null}

          {evalResult ? (
            <div className="rounded border border-border-subtle bg-bg-input p-2.5 space-y-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                    evalResult.ok
                      ? 'border-status-success-border bg-status-success-bg text-status-success-text'
                      : 'border-status-error-border bg-status-error-bg text-status-error-text'
                  }`}
                >
                  {t(evalResult.ok ? 'overlay.build.ok' : 'dash.build.status_break', undefined, language)}
                </span>
                {evalResult.chips.map(([symbol, label, colorHex], idx) => (
                  <span
                    key={`${label}-${idx}`}
                    style={{ color: sanitizeHexColor(colorHex), borderColor: sanitizeHexColor(colorHex) }}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded border bg-bg-card text-[10px] font-bold"
                  >
                    <span>{symbol}</span>
                    <span>{label}</span>
                  </span>
                ))}
              </div>
              {evalResult.cap_breaks.length > 0 ? (
                <div className="text-[11px] text-status-error-text">
                  <strong>{t('dash.build.cap_break', undefined, language)}:</strong>{' '}
                  {evalResult.cap_breaks.join(' · ')}
                </div>
              ) : null}
              {evalResult.req_fails.length > 0 ? (
                <div className="text-[11px] text-status-danger-text">
                  <strong>{t('dash.build.req_fail', undefined, language)}:</strong>{' '}
                  {evalResult.req_fails.join(' · ')}
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="flex items-center justify-end mt-auto">
            <button
              type="button"
              disabled={evaluating || !evalText.trim()}
              onClick={() => void handleEvaluate()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
            >
              <CheckCircle2 size={13} />
              <span>Evaluate</span>
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}

export default BuildTab;
