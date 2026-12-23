import { useCallback, useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  Globe,
  Grid2x2,
  Keyboard,
  KeyRound,
  Layers,
  MessageSquare,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { StatusBanner, StepperNumberInput } from '@/components/ui';
import { SUPPORTED_LANGUAGES, t } from '@/i18n';
import { RichText } from '@/i18n/RichText';
import {
  fetchLeagues,
  getConfig,
  hotDataCheck,
  hotDataInstall,
  hotDataRollback,
  openExternalUrl,
  openWindow,
  reregisterHotkeys,
  saveConfig,
  updaterCheck,
} from '@/ipc/commands';
import { emitEvent } from '@/ipc/events';
import type { ConfigResponse, HotDataStatus, SaveConfigPatch } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

/** Tab 10: Complete organized settings panel for Language, League, Hotkeys, Overlays/HUD, Stash, POESESSID, Quick Replies, Hot Data & Updates. */
export function SettingsTab() {
  const language = useAppStore((s) => s.language);
  const appInfo = useAppStore((s) => s.appInfo);
  const storeConfig = useAppStore((s) => s.config);
  const leagues = useAppStore((s) => s.leagues);
  const setConfig = useAppStore((s) => s.setConfig);
  const setLanguageAndPersist = useAppStore((s) => s.setLanguageAndPersist);
  const setActiveModal = useAppStore((s) => s.setActiveModal);
  const setUpdateStatus = useAppStore((s) => s.setUpdateStatus);
  const resetLayout = useAppStore((s) => s.resetLayout);
  const showToast = useAppStore((s) => s.showToast);

  const [draft, setDraft] = useState<ConfigResponse | null>(storeConfig);
  const [leagueOptions, setLeagueOptions] = useState(leagues);
  const [loadingLeagues, setLoadingLeagues] = useState(false);

  // Security: NEVER prefill or display raw saved POESESSID. Input always starts empty.
  const [poesessidInput, setPoesessidInput] = useState('');
  const [showPoeGuide, setShowPoeGuide] = useState(false);
  const [savingSess, setSavingSess] = useState(false);

  const [newReply, setNewReply] = useState('');
  const [saving, setSaving] = useState(false);
  const [reregistering, setReregistering] = useState(false);
  const [resettingLayout, setResettingLayout] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ kind: 'success' | 'error' | 'info'; text: string } | null>(null);

  const [hotDataStatus, setHotDataStatus] = useState<HotDataStatus | null>(null);
  const [hotDataMsg, setHotDataMsg] = useState<string>('');
  const [hotDataBusy, setHotDataBusy] = useState(false);
  const [updateMsg, setUpdateMsg] = useState<string>('');
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  useEffect(() => {
    setLeagueOptions(leagues);
  }, [leagues]);

  useEffect(() => {
    if (storeConfig) {
      setDraft(storeConfig);
      return;
    }
    void getConfig()
      .then((cfg) => {
        setConfig(cfg);
        setDraft(cfg);
      })
      .catch((err) => setStatusMsg({ kind: 'error', text: err instanceof Error ? err.message : String(err) }));
  }, [setConfig, storeConfig]);

  const handleRefreshLeagues = useCallback(async () => {
    setLoadingLeagues(true);
    try {
      const list = await fetchLeagues(true);
      setLeagueOptions(list);
      useAppStore.setState({ leagues: list });
    } catch (err) {
      setStatusMsg({ kind: 'error', text: err instanceof Error ? err.message : String(err) });
    } finally {
      setLoadingLeagues(false);
    }
  }, []);

  useEffect(() => {
    if (leagueOptions.length === 0) {
      void handleRefreshLeagues();
    }
  }, [handleRefreshLeagues, leagueOptions.length]);

  const patchField = <K extends keyof ConfigResponse>(key: K, value: ConfigResponse[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const applyPatch = async (patch: SaveConfigPatch, okMessage?: string) => {
    setSaving(true);
    setStatusMsg(null);
    try {
      const updated = await saveConfig(patch);
      setConfig(updated);
      setDraft(updated);
      if (okMessage) {
        setStatusMsg({ kind: 'success', text: okMessage });
        showToast(okMessage, 'success');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setStatusMsg({ kind: 'error', text: msg });
      showToast(msg, 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveAll = async () => {
    if (!draft) return;
    const patch: SaveConfigPatch = {
      league: draft.league,
      language: draft.language,
      account_name: draft.account_name,
      character_level: draft.character_level,
      hotkey_price_check: draft.hotkey_price_check,
      hotkey_open_trade: draft.hotkey_open_trade,
      hotkey_quick_search: draft.hotkey_quick_search,
      hotkey_toggle_dashboard: draft.hotkey_toggle_dashboard,
      hotkey_hideout: draft.hotkey_hideout,
      hideout_f5_open_world_map: draft.hideout_f5_open_world_map,
      overlay_opacity: draft.overlay_opacity,
      dashboard_overlay_mode: draft.dashboard_overlay_mode,
      dashboard_opacity: draft.dashboard_opacity,
      show_dashboard_on_start: draft.show_dashboard_on_start,
      show_ingame_dock: draft.show_ingame_dock,
      instant_buyout_only: draft.instant_buyout_only,
      min_roll_ratio: draft.min_roll_ratio,
      session_hud_enabled: draft.session_hud_enabled,
      hud_show_chaos: draft.hud_show_chaos,
      hud_show_zone: draft.hud_show_zone,
      hud_show_deaths: draft.hud_show_deaths,
      hud_show_build: draft.hud_show_build,
      watcher_enabled: draft.watcher_enabled,
      watcher_interval_s: draft.watcher_interval_s,
      alerts_enabled: draft.alerts_enabled,
      alerts_mid_exalted: draft.alerts_mid_exalted,
      alerts_high_divines: draft.alerts_high_divines,
      chat_macros_enabled: draft.chat_macros_enabled,
      stash_highlight_enabled: draft.stash_highlight_enabled,
      stash_heatmap_enabled: draft.stash_heatmap_enabled,
      stash_highlight_grid: draft.stash_highlight_grid,
      auto_check_updates: draft.auto_check_updates,
      show_whats_new: draft.show_whats_new,
      quick_replies: draft.quick_replies,
    };
    if (poesessidInput.trim()) {
      patch.poesessid = poesessidInput.trim();
    }
    await applyPatch(patch, t('dash.set.saved_ok', undefined, language));
    if (poesessidInput.trim()) {
      setPoesessidInput('');
    }
  };

  const handleReregisterHotkeys = async () => {
    setReregistering(true);
    try {
      const count = await reregisterHotkeys();
      const msg = `${count} hotkeys registered ✓`;
      setStatusMsg({ kind: 'success', text: msg });
      showToast(msg, 'success');
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setStatusMsg({ kind: 'error', text: msg });
      showToast(msg, 'error');
    } finally {
      setReregistering(false);
    }
  };

  const handleSavePoesessid = async () => {
    const val = poesessidInput.trim();
    if (!val) return;
    setSavingSess(true);
    try {
      const updated = await saveConfig({ poesessid: val });
      setConfig(updated);
      setDraft(updated);
      setPoesessidInput('');
      const msg = t('dash.set.poesessid_saved', undefined, language);
      setStatusMsg({ kind: 'success', text: msg });
      showToast(msg, 'success');
    } catch (err) {
      setStatusMsg({ kind: 'error', text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSavingSess(false);
    }
  };

  const handleClearPoesessid = async () => {
    setSavingSess(true);
    try {
      const updated = await saveConfig({ clear_poesessid: true });
      setConfig(updated);
      setDraft(updated);
      setPoesessidInput('');
      const msg = t('dash.set.poesessid_cleared', undefined, language);
      setStatusMsg({ kind: 'success', text: msg });
      showToast(msg, 'success');
    } catch (err) {
      setStatusMsg({ kind: 'error', text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSavingSess(false);
    }
  };

  const handleCalibrateStash = async () => {
    const grid = draft?.stash_highlight_grid === 24 ? 24 : 12;
    try {
      await openWindow('stash-highlight');
      await emitEvent('stash-overlay-update', {
        visible: true,
        grid_size: grid,
        cells: [],
        tab_name: 'calibration',
        heatmap: false,
        mode: 'calibration',
      });
      showToast(`${t('dash.shop.btn.calibrate', undefined, language)} (${grid}×${grid})`, 'info');
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  };

  const handleAddReply = () => {
    const text = newReply.trim();
    if (!text || !draft) return;
    const next = [...draft.quick_replies, text];
    patchField('quick_replies', next);
    setNewReply('');
    void applyPatch({ quick_replies: next });
  };

  const handleUpdateReply = (idx: number, val: string) => {
    if (!draft) return;
    const next = draft.quick_replies.map((entry, i) => (i === idx ? val : entry));
    patchField('quick_replies', next);
  };

  const handleRemoveReply = (idx: number) => {
    if (!draft) return;
    const next = draft.quick_replies.filter((_, i) => i !== idx);
    patchField('quick_replies', next);
    void applyPatch({ quick_replies: next });
  };

  const handleCheckHotData = async () => {
    setHotDataBusy(true);
    setHotDataMsg(t('dash.set.data_upd_checking', undefined, language));
    try {
      const res = await hotDataCheck(true);
      setHotDataStatus(res);
      if (res.state === 'up_to_date') {
        setHotDataMsg(t('dash.set.data_upd_latest', { ver: res.local_version }, language));
      } else if (res.state === 'update_available') {
        setHotDataMsg(
          t('dash.set.data_upd_downloading', { ver: res.info.data_version }, language),
        );
      } else if (res.state === 'incompatible_app_version') {
        setHotDataMsg(
          `Data v${res.data_version} requires app v${res.min_app_version}+ (current v${res.current_app_version}).`,
        );
      } else {
        setHotDataMsg('No hot data bundle found.');
      }
    } catch (err) {
      setHotDataMsg(
        t('dash.set.data_upd_error', { err: err instanceof Error ? err.message : String(err) }, language),
      );
    } finally {
      setHotDataBusy(false);
    }
  };

  const handleInstallHotData = async () => {
    setHotDataBusy(true);
    try {
      const ver = await hotDataInstall();
      const count = hotDataStatus?.state === 'update_available' ? hotDataStatus.info.file_count : 0;
      setHotDataMsg(t('dash.set.data_upd_done', { ver, count }, language));
      setHotDataStatus({ state: 'up_to_date', local_version: ver });
    } catch (err) {
      setHotDataMsg(
        t('dash.set.data_upd_error', { err: err instanceof Error ? err.message : String(err) }, language),
      );
    } finally {
      setHotDataBusy(false);
    }
  };

  const handleRollbackHotData = async () => {
    setHotDataBusy(true);
    try {
      await hotDataRollback();
      setHotDataMsg(t('dash.set.data_upd_reset', undefined, language));
      setHotDataStatus(null);
    } catch (err) {
      setHotDataMsg(
        t('dash.set.data_upd_error', { err: err instanceof Error ? err.message : String(err) }, language),
      );
    } finally {
      setHotDataBusy(false);
    }
  };

  const handleCheckUpdates = async () => {
    setCheckingUpdate(true);
    setUpdateMsg(t('dash.set.upd_checking', undefined, language));
    try {
      const res = await updaterCheck(true);
      setUpdateStatus(res);
      if (res.status === 'update_available' && res.info) {
        setUpdateMsg(t('dash.set.upd_available', { ver: res.info.latest_version }, language));
        setActiveModal('update');
      } else if (res.status === 'skipped' && res.info) {
        setUpdateMsg(t('dash.set.upd_skipped', { ver: res.info.latest_version }, language));
      } else if (res.status === 'error') {
        setUpdateMsg(t('dash.set.upd_error', { err: res.error }, language));
      } else {
        setUpdateMsg(
          t('dash.set.upd_up_to_date', { ver: appInfo?.version ?? '—' }, language),
        );
      }
    } catch (err) {
      setUpdateMsg(
        t('dash.set.upd_error', { err: err instanceof Error ? err.message : String(err) }, language),
      );
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleResetAllLayouts = async () => {
    setResettingLayout(true);
    try {
      await resetLayout();
      const msg = t('dash.btn.reset_done', undefined, language);
      setStatusMsg({ kind: 'success', text: msg });
      showToast(msg, 'success');
    } catch (err) {
      setStatusMsg({ kind: 'error', text: err instanceof Error ? err.message : String(err) });
    } finally {
      setResettingLayout(false);
    }
  };

  if (!draft) {
    return (
      <div className="p-4 text-xs text-text-muted">Loading settings...</div>
    );
  }

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      {/* Header Save Bar */}
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-bold text-gold-bright">{t('dash.tab.settings', undefined, language)}</h2>
          <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-mono text-text-secondary">
            {t('dash.set.ver_badge', { ver: appInfo?.version ?? '—' }, language)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={resettingLayout}
            title={t('dash.set.reset_tip', undefined, language)}
            onClick={() => void handleResetAllLayouts()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer disabled:opacity-50"
          >
            <RotateCcw size={12} />
            <span>{t('dash.set.reset_btn', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSaveAll()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50"
          >
            <Save size={13} />
            <span>{t('dash.set.save_btn', undefined, language)}</span>
          </button>
        </div>
      </section>

      <StatusBanner kind="warning" message={t('dash.set.win_note', undefined, language)} />

      {statusMsg ? (
        <StatusBanner
          kind={statusMsg.kind}
          message={statusMsg.text}
          onDismiss={() => setStatusMsg(null)}
        />
      ) : null}

      {/* Section 1: Language & League */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
          <Globe size={13} />
          <span>{t('dash.set.lbl.language', undefined, language)} &amp; {t('dash.set.lbl.league', undefined, language)}</span>
        </h3>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 items-end">
          <div className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.lbl.language', undefined, language)}</span>
            <div className="flex items-center gap-1 bg-bg-mode border border-border-default rounded p-0.5">
              {SUPPORTED_LANGUAGES.map((entry) => {
                const active = language === entry.code;
                return (
                  <button
                    key={entry.code}
                    type="button"
                    onClick={() => {
                      void setLanguageAndPersist(entry.code).then((confirmed) => {
                        patchField('language', confirmed);
                      });
                    }}
                    className={`flex-1 px-2 py-1 rounded text-[11px] font-bold cursor-pointer transition-colors ${
                      active
                        ? 'bg-gold-chip-bg border border-border-gold-focus text-gold-light'
                        : 'border border-transparent text-text-muted hover:text-text-primary'
                    }`}
                  >
                    {entry.code.toUpperCase()}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.lbl.league', undefined, language)}</span>
            <div className="flex items-center gap-1.5">
              <select
                value={draft.league}
                onChange={(e) => patchField('league', e.target.value)}
                className="h-8 flex-1 min-w-0 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
              >
                <option value="">{t('dash.set.league_auto', undefined, language)}</option>
                {leagueOptions.map((lg) => (
                  <option key={lg.id} value={lg.id}>
                    {lg.name || lg.id}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={loadingLeagues}
                onClick={() => void handleRefreshLeagues()}
                aria-label="Refresh leagues"
                className="h-8 w-8 shrink-0 inline-flex items-center justify-center rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary cursor-pointer disabled:opacity-50"
              >
                <RefreshCw size={12} className={loadingLeagues ? 'animate-spin' : ''} />
              </button>
            </div>
          </div>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.lbl.acct', undefined, language)}</span>
            <input
              type="text"
              value={draft.account_name}
              onChange={(e) => patchField('account_name', e.target.value)}
              placeholder={t('dash.set.acct_ph', undefined, language)}
              className="h-8 rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
            />
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.lbl.char_lvl', undefined, language)}</span>
            <StepperNumberInput
              size="md"
              value={draft.character_level}
              min={0}
              max={100}
              aria-label="Character level"
              onChange={(v) => patchField('character_level', v ?? 0)}
            />
          </label>
        </div>
      </section>

      {/* Section 2: Hotkeys */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <Keyboard size={13} />
            <span>Hotkeys</span>
          </h3>
          <button
            type="button"
            disabled={reregistering}
            onClick={() => void handleReregisterHotkeys()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-border-gold bg-gold-bg hover:border-border-gold-bright text-[10px] font-bold text-gold-bright cursor-pointer disabled:opacity-50"
          >
            <RefreshCw size={11} className={reregistering ? 'animate-spin' : ''} />
            <span>Re-register Hotkeys</span>
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {([
            ['hotkey_price_check', 'dash.set.lbl.hk_check'],
            ['hotkey_open_trade', 'dash.set.lbl.hk_trade'],
            ['hotkey_quick_search', 'dash.set.lbl.hk_quick'],
            ['hotkey_toggle_dashboard', 'dash.set.lbl.hk_dash'],
            ['hotkey_hideout', 'dash.set.lbl.hk_hideout'],
          ] as const).map(([field, labelKey]) => (
            <label key={field} className="flex flex-col gap-1 text-[10px] text-text-muted">
              <span className="truncate">{t(labelKey, undefined, language)}</span>
              <input
                type="text"
                value={draft[field]}
                onChange={(e) => patchField(field, e.target.value)}
                className="h-8 rounded border border-border-input bg-bg-input px-2.5 text-xs font-mono text-gold-light focus:border-border-gold-focus outline-none"
              />
            </label>
          ))}
        </div>

        <label className="inline-flex items-center gap-2 text-xs text-text-secondary cursor-pointer">
          <input
            type="checkbox"
            checked={draft.hideout_f5_open_world_map}
            onChange={(e) => patchField('hideout_f5_open_world_map', e.target.checked)}
            className="accent-[#e6b84c]"
          />
          <span>{t('dash.set.chk.hideout_map', undefined, language)}</span>
        </label>
      </section>

      {/* Section 3: Overlays, HUD & Alerts */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
          <Layers size={13} />
          <span>Overlays, HUD &amp; {t('dash.set.alerts_hdr', undefined, language)}</span>
        </h3>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <div className="flex justify-between tabular-nums">
              <span>{t('dash.set.lbl.ovl_opac', undefined, language)}</span>
              <span className="font-bold text-gold-light">{Math.round(draft.overlay_opacity * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.25}
              max={1}
              step={0.05}
              value={draft.overlay_opacity}
              onChange={(e) => patchField('overlay_opacity', Number(e.target.value))}
              className="accent-[#e6b84c] cursor-pointer"
            />
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <div className="flex justify-between tabular-nums">
              <span>{t('dash.set.lbl.dash_opac', undefined, language)}</span>
              <span className="font-bold text-gold-light">{Math.round(draft.dashboard_opacity * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.25}
              max={1}
              step={0.05}
              value={draft.dashboard_opacity}
              onChange={(e) => patchField('dashboard_opacity', Number(e.target.value))}
              className="accent-[#e6b84c] cursor-pointer"
            />
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.alerts_mid', undefined, language)}</span>
            <StepperNumberInput
              value={draft.alerts_mid_exalted}
              min={1}
              max={10000}
              step={5}
              aria-label="Mid alert threshold"
              onChange={(v) => patchField('alerts_mid_exalted', v ?? 10)}
            />
          </label>

          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.alerts_high', undefined, language)}</span>
            <StepperNumberInput
              value={draft.alerts_high_divines}
              min={0.1}
              max={500}
              step={0.5}
              precision={1}
              aria-label="High alert threshold"
              onChange={(v) => patchField('alerts_high_divines', v ?? 1)}
            />
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-2 border-t border-border-subtle text-xs text-text-secondary">
          {([
            ['dashboard_overlay_mode', 'dash.set.chk.dash_ovl'],
            ['show_dashboard_on_start', 'dash.set.chk.start'],
            ['show_ingame_dock', 'dash.set.chk.dock'],
            ['instant_buyout_only', 'dash.set.chk.instant'],
            ['session_hud_enabled', 'dash.set.session_hud_en'],
            ['hud_show_chaos', 'dash.set.hud_chaos'],
            ['hud_show_zone', 'dash.set.hud_zone'],
            ['hud_show_deaths', 'dash.set.hud_deaths'],
            ['hud_show_build', 'dash.set.hud_build'],
            ['alerts_enabled', 'dash.set.alerts_en'],
            ['chat_macros_enabled', 'dash.set.macros_en'],
            ['watcher_enabled', 'dash.set.watcher_en'],
          ] as const).map(([field, labelKey]) => (
            <label key={field} className="inline-flex items-start gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={draft[field]}
                onChange={(e) => patchField(field, e.target.checked)}
                className="mt-0.5 accent-[#e6b84c]"
              />
              <span className="leading-snug">{t(labelKey, undefined, language)}</span>
            </label>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-border-subtle">
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.lbl.roll', undefined, language)}</span>
            <StepperNumberInput
              value={draft.min_roll_ratio}
              min={0.1}
              max={1}
              step={0.05}
              precision={2}
              aria-label="Min roll ratio"
              onChange={(v) => patchField('min_roll_ratio', v ?? 0.85)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[10px] text-text-muted">
            <span>{t('dash.set.watcher_int', undefined, language)}</span>
            <StepperNumberInput
              value={draft.watcher_interval_s}
              min={45}
              max={300}
              step={15}
              suffix="s"
              aria-label="Watcher interval"
              onChange={(v) => patchField('watcher_interval_s', v ?? 60)}
            />
          </label>
        </div>
      </section>

      {/* Section 4: Stash Highlight */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <Grid2x2 size={13} />
            <span>Stash Highlight</span>
          </h3>
          <button
            type="button"
            title={t('dash.shop.btn.calibrate_tip', undefined, language)}
            onClick={() => void handleCalibrateStash()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-bg hover:border-border-gold-bright text-[11px] font-bold text-gold-bright cursor-pointer"
          >
            <Grid2x2 size={12} />
            <span>{t('dash.shop.btn.calibrate', undefined, language)}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-text-secondary">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.stash_highlight_enabled}
              onChange={(e) => patchField('stash_highlight_enabled', e.target.checked)}
              className="accent-[#e6b84c]"
            />
            <span>{t('dash.shop.btn.highlight', undefined, language)}</span>
          </label>

          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.stash_heatmap_enabled}
              onChange={(e) => patchField('stash_heatmap_enabled', e.target.checked)}
              className="accent-[#e6b84c]"
            />
            <span>{t('dash.shop.btn.heatmap', undefined, language)}</span>
          </label>

          <div className="flex items-center gap-1.5">
            <span className="text-[11px] text-text-muted">Grid:</span>
            {([12, 24] as const).map((grid) => {
              const active = draft.stash_highlight_grid === grid;
              return (
                <button
                  key={grid}
                  type="button"
                  onClick={() => patchField('stash_highlight_grid', grid)}
                  className={`px-2.5 py-1 rounded border text-[11px] font-bold tabular-nums cursor-pointer ${
                    active
                      ? 'border-border-gold-focus bg-gold-chip-bg text-gold-light'
                      : 'border-border-default bg-bg-chip text-text-muted hover:text-text-primary'
                  }`}
                >
                  {grid}×{grid}
                </button>
              );
            })}
          </div>

          {draft.stash_highlight_rect && draft.stash_highlight_rect.length === 4 ? (
            <span className="text-[10px] font-mono text-text-muted tabular-nums">
              rect: [{draft.stash_highlight_rect.join(', ')}]
            </span>
          ) : null}
        </div>
      </section>

      {/* Section 5: POESESSID (Private Session) */}
      <section className="rounded-lg border border-border-gold-dim bg-bg-card p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <KeyRound size={13} />
            <span>{t('dash.set.lbl.poesessid', undefined, language)}</span>
          </h3>
          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-bold ${
                draft.poesessid_set
                  ? 'border-status-success-border bg-status-success-bg text-status-success-text'
                  : 'border-border-default bg-bg-chip text-text-muted'
              }`}
            >
              <ShieldCheck size={11} />
              <span>{draft.poesessid_set ? 'Connected' : 'Not Set'}</span>
            </span>

            <button
              type="button"
              onClick={() => setShowPoeGuide((prev) => !prev)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[10px] font-semibold text-text-secondary cursor-pointer"
            >
              <span>
                {t(showPoeGuide ? 'dash.set.poesessid_help_hide' : 'dash.set.poesessid_help_show', undefined, language)}
              </span>
              {showPoeGuide ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="password"
            autoComplete="off"
            value={poesessidInput}
            onChange={(e) => setPoesessidInput(e.target.value)}
            placeholder={
              draft.poesessid_set
                ? '•••••••••••••••• (stored locally — paste to replace)'
                : t('dash.set.poesessid_ph', undefined, language)
            }
            className="h-8 flex-1 min-w-[240px] rounded border border-border-input bg-bg-input px-2.5 text-xs font-mono text-text-primary placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none"
          />

          <button
            type="button"
            disabled={savingSess || !poesessidInput.trim()}
            onClick={() => void handleSavePoesessid()}
            className="h-8 inline-flex items-center gap-1.5 px-3 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-40"
          >
            <Save size={12} />
            <span>{t('dash.set.poesessid_save_btn', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={savingSess || !draft.poesessid_set}
            onClick={() => void handleClearPoesessid()}
            className="h-8 inline-flex items-center gap-1.5 px-3 rounded border border-status-error-border bg-status-error-bg hover:opacity-90 text-status-error-text text-[11px] font-bold cursor-pointer disabled:opacity-40"
          >
            <Trash2 size={12} />
            <span>{t('live.btn.clear', undefined, language)}</span>
          </button>
        </div>

        {showPoeGuide ? (
          <div className="rounded-md border border-border-gold-dim bg-bg-input p-3 space-y-2 text-[11px] text-text-secondary leading-relaxed">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-gold-light">
                {t('dash.set.poesessid_guide_title', undefined, language)}
              </strong>
              <button
                type="button"
                onClick={() => void openExternalUrl('https://pathofexile2.com')}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-gold bg-gold-bg text-[10px] font-bold text-gold-bright cursor-pointer"
              >
                <ExternalLink size={10} />
                <span>{t('dash.set.poesessid_open_site', undefined, language)}</span>
              </button>
            </div>
            <p className="text-text-muted">{t('dash.set.poesessid_guide_intro', undefined, language)}</p>
            <div className="text-text-primary">
              <RichText text={t('dash.set.poesessid_guide_steps', undefined, language)} />
            </div>
            <div className="text-[10px] text-status-warning-text">
              {t('dash.set.poesessid_guide_warn', undefined, language)}
            </div>
          </div>
        ) : null}
      </section>

      {/* Section 6: Quick Replies */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <MessageSquare size={13} />
            <span>{t('dash.set.macros_hdr', undefined, language)}</span>
          </h3>
          <span className="text-[10px] text-text-muted">{t('dash.set.macros_warn', undefined, language)}</span>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            value={newReply}
            onChange={(e) => setNewReply(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                handleAddReply();
              }
            }}
            placeholder={t('dash.set.macros_ph', undefined, language)}
            className="h-8 flex-1 min-w-0 rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
          <button
            type="button"
            disabled={!newReply.trim()}
            onClick={handleAddReply}
            className="h-8 inline-flex items-center gap-1 px-3 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-40"
          >
            <Plus size={13} />
            <span>Add</span>
          </button>
        </div>

        {draft.quick_replies.length > 0 ? (
          <div className="space-y-1.5">
            {draft.quick_replies.map((reply, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <input
                  type="text"
                  value={reply}
                  onChange={(e) => handleUpdateReply(idx, e.target.value)}
                  className="h-7 flex-1 min-w-0 rounded border border-border-subtle bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
                />
                <button
                  type="button"
                  aria-label="Remove quick reply"
                  onClick={() => handleRemoveReply(idx)}
                  className="h-7 w-7 shrink-0 inline-flex items-center justify-center rounded border border-border-default bg-bg-chip hover:border-status-error-border hover:text-status-error-text text-text-muted cursor-pointer"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-[11px] text-text-subtle">No quick replies configured.</p>
        )}
      </section>

      {/* Section 7: Hot Data Pack & App Updates */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <Download size={13} />
            <span>{t('dash.set.lbl.updates', undefined, language)} &amp; Hot Data Pack</span>
          </h3>
          <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-mono text-text-secondary">
            {hotDataStatus?.state === 'up_to_date' || hotDataStatus?.state === 'update_available'
              ? t('dash.set.data_badge_ver', { ver: hotDataStatus.local_version }, language)
              : t('dash.set.data_badge_bundled', undefined, language)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-text-secondary">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.auto_check_updates}
              onChange={(e) => patchField('auto_check_updates', e.target.checked)}
              className="accent-[#e6b84c]"
            />
            <span>{t('dash.set.chk.auto_update', undefined, language)}</span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.show_whats_new}
              onChange={(e) => patchField('show_whats_new', e.target.checked)}
              className="accent-[#e6b84c]"
            />
            <span>{t('dash.set.chk.whats_new', undefined, language)}</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={hotDataBusy}
            title={t('dash.set.data_upd_btn_tip', undefined, language)}
            onClick={() => void handleCheckHotData()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer disabled:opacity-50"
          >
            <RefreshCw size={12} className={hotDataBusy ? 'animate-spin' : ''} />
            <span>{t('dash.set.data_upd_btn', undefined, language)}</span>
          </button>

          {hotDataStatus?.state === 'update_available' ? (
            <button
              type="button"
              disabled={hotDataBusy}
              onClick={() => void handleInstallHotData()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50"
            >
              <Download size={12} />
              <span>Install v{hotDataStatus.info.data_version}</span>
            </button>
          ) : null}

          <button
            type="button"
            disabled={hotDataBusy}
            onClick={() => void handleRollbackHotData()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-status-warning-border hover:text-status-warning-text text-[11px] font-semibold text-text-secondary cursor-pointer disabled:opacity-50"
          >
            <RotateCcw size={12} />
            <span>{t('dash.set.data_reset_btn', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={checkingUpdate}
            onClick={() => void handleCheckUpdates()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold bg-gold-bg hover:border-border-gold-bright text-[11px] font-bold text-gold-bright cursor-pointer disabled:opacity-50"
          >
            <Download size={12} />
            <span>{t('dash.set.check_upd_btn', undefined, language)}</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveModal('whats-new')}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer"
          >
            <Sparkles size={12} />
            <span>{t('dash.set.whats_new_btn', undefined, language)}</span>
          </button>
        </div>

        {hotDataMsg ? <div className="text-[11px] text-text-secondary">{hotDataMsg}</div> : null}
        {updateMsg ? <div className="text-[11px] text-gold-light">{updateMsg}</div> : null}
      </section>
    </div>
  );
}

export default SettingsTab;
