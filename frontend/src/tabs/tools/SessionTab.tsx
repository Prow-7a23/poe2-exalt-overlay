import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import {
  Activity,
  Clock,
  Coins,
  Compass,
  FolderSearch,
  MapPin,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  Skull,
  Timer,
} from 'lucide-react';
import { KpiCard, ResizableTable, StatusBanner } from '@/components/ui';
import { t } from '@/i18n';
import {
  sessionDetectLogs,
  sessionGetSnapshot,
  sessionGetZoneStatus,
  sessionReset,
  sessionSetLogPath,
  sessionToggle,
} from '@/ipc/commands';
import type { MapRun, ZoneStatus } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  const hrs = Math.floor(safe / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  const secs = safe % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function formatClock(unixSeconds: number): string {
  if (!Number.isFinite(unixSeconds) || unixSeconds <= 0) return '—';
  const date = new Date(unixSeconds > 1e12 ? unixSeconds : unixSeconds * 1000);
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

function formatExalted(amount: number): string {
  if (!Number.isFinite(amount)) return '0 Ex';
  if (Math.abs(amount) >= 100) return `${Math.round(amount).toLocaleString()} Ex`;
  return `${amount.toFixed(1)} Ex`;
}

/** Tab 5: Session Telemetry, Maps/hr, Div/hr, Client.txt auto-detection & recent map runs. */
export function SessionTab() {
  const language = useAppStore((s) => s.language);
  const snapshot = useAppStore((s) => s.sessionSnapshot);
  const setSessionSnapshot = useAppStore((s) => s.setSessionSnapshot);
  const configLogPath = useAppStore((s) => s.config?.client_log_path ?? '');
  const showToast = useAppStore((s) => s.showToast);

  const [detectedLogs, setDetectedLogs] = useState<string[]>([]);
  const [logPathDraft, setLogPathDraft] = useState<string>(configLogPath);
  const [zoneStatus, setZoneStatus] = useState<ZoneStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [savingPath, setSavingPath] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLogPathDraft(configLogPath);
  }, [configLogPath]);

  const refreshTelemetry = useCallback(async (customPath?: string) => {
    setDetecting(true);
    setError(null);
    try {
      const [snap, logs, zStatus] = await Promise.allSettled([
        sessionGetSnapshot(),
        sessionDetectLogs(),
        sessionGetZoneStatus(customPath?.trim() ? customPath.trim() : null),
      ]);
      if (snap.status === 'fulfilled') {
        setSessionSnapshot(snap.value);
      }
      if (logs.status === 'fulfilled') {
        setDetectedLogs(logs.value);
      }
      if (zStatus.status === 'fulfilled') {
        setZoneStatus(zStatus.value);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDetecting(false);
    }
  }, [setSessionSnapshot]);

  useEffect(() => {
    void refreshTelemetry(configLogPath);
  }, [configLogPath, refreshTelemetry]);

  const handleToggle = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await sessionToggle(!(snapshot?.is_running ?? false));
      setSessionSnapshot(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await sessionReset();
      setSessionSnapshot(next);
      showToast(t('dash.session.reset', undefined, language), 'info');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveLogPath = async (pathOverride?: string) => {
    const target = (pathOverride ?? logPathDraft).trim();
    setSavingPath(true);
    setError(null);
    try {
      const confirmed = await sessionSetLogPath(target);
      setLogPathDraft(confirmed);
      const zStatus = await sessionGetZoneStatus(confirmed || null);
      setZoneStatus(zStatus);
      showToast(confirmed ? `Client.txt: ${confirmed}` : 'Client.txt auto-detect', 'success');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingPath(false);
    }
  };

  const isRunning = snapshot?.is_running ?? false;
  const elapsedS = snapshot?.elapsed_s ?? 0;
  const activeMap = snapshot?.active_map_name || '';
  const activeMapElapsed = snapshot?.active_map_elapsed_s ?? 0;
  const currentZone = snapshot?.current_zone_name || zoneStatus?.current_area || '';
  const inHideout = snapshot?.current_in_hideout ?? zoneStatus?.in_hideout ?? false;
  const inTown = snapshot?.current_in_town ?? false;
  const lastTown = snapshot?.last_town || zoneStatus?.last_town || '';
  const resolvedLogPath = zoneStatus?.log_path || logPathDraft;
  const hasLogPath = Boolean(resolvedLogPath.trim()) || detectedLogs.length > 0;

  const divEarned =
    snapshot && snapshot.divine_rate > 0 ? snapshot.exalted_earned / snapshot.divine_rate : 0;

  const zoneBadge = inHideout
    ? { label: t('dock.hud.zone_hideout', undefined, language), cls: 'bg-status-info-bg border-status-info text-status-info-text' }
    : inTown
      ? { label: t('dock.hud.zone_town', undefined, language), cls: 'bg-gold-bg border-border-gold-pill text-gold-bright' }
      : activeMap
        ? { label: t('dash.session.kpi.map', undefined, language), cls: 'bg-status-success-bg border-status-success-border text-status-success-text' }
        : { label: t('dock.hud.zone_idle', undefined, language), cls: 'bg-bg-chip border-border-default text-text-muted' };

  const columns = useMemo<ColumnDef<MapRun, unknown>[]>(
    () => [
      {
        id: 'entered_at',
        accessorKey: 'entered_at',
        header: () => t('dash.session.col.time', undefined, language),
        size: 76,
        cell: ({ getValue }) => (
          <span className="tabular-nums text-text-muted">{formatClock(Number(getValue() ?? 0))}</span>
        ),
      },
      {
        id: 'zone_name',
        accessorKey: 'zone_name',
        header: () => t('dash.session.col.zone', undefined, language),
        size: 240,
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="truncate font-semibold text-text-primary">{row.original.zone_name || row.original.area_id || '—'}</span>
            {row.original.is_hideout ? (
              <span className="shrink-0 px-1.5 py-0 rounded border border-status-info bg-status-info-bg text-[9px] font-bold text-status-info-text">
                {t('dock.hud.zone_hideout', undefined, language)}
              </span>
            ) : row.original.is_town ? (
              <span className="shrink-0 px-1.5 py-0 rounded border border-border-gold-pill bg-gold-bg text-[9px] font-bold text-gold-bright">
                {t('dock.hud.zone_town', undefined, language)}
              </span>
            ) : row.original.completed ? (
              <span className="shrink-0 px-1.5 py-0 rounded border border-status-success-border bg-status-success-bg text-[9px] font-bold text-status-success-text">
                ✓
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: 'area_level',
        accessorKey: 'area_level',
        header: () => t('dash.session.col.lv', undefined, language),
        size: 64,
        meta: { align: 'center' },
        cell: ({ getValue }) => {
          const lv = getValue() as number | null;
          return <span className="tabular-nums text-text-secondary">{lv ?? '—'}</span>;
        },
      },
      {
        id: 'duration_s',
        accessorKey: 'duration_s',
        header: () => t('dash.session.col.dur', undefined, language),
        size: 92,
        meta: { align: 'right' },
        cell: ({ getValue }) => (
          <span className="tabular-nums font-semibold text-gold-light">
            {formatDuration(Number(getValue() ?? 0))}
          </span>
        ),
      },
      {
        id: 'deaths',
        accessorKey: 'deaths',
        header: () => t('dash.session.col.deaths', undefined, language),
        size: 72,
        meta: { align: 'center' },
        cell: ({ getValue }) => {
          const deaths = Number(getValue() ?? 0);
          return (
            <span className={`tabular-nums font-bold ${deaths > 0 ? 'text-status-error-text' : 'text-text-subtle'}`}>
              {deaths > 0 ? `☠ ${deaths}` : '0'}
            </span>
          );
        },
      },
    ],
    [language],
  );

  const recentRuns = snapshot?.recent_zones ?? [];

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      {/* Control Bar */}
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded border border-border-gold-dim bg-bg-void/70">
            <Timer size={14} className={isRunning ? 'text-status-success' : 'text-text-muted'} />
            <span className="text-sm font-bold text-gold-bright tabular-nums">
              {formatDuration(elapsedS)}
            </span>
          </div>

          <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-bold ${zoneBadge.cls}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${isRunning ? 'bg-status-success animate-pulse' : 'bg-text-subtle'}`} />
            {zoneBadge.label}
            {currentZone ? <span className="font-semibold opacity-90">· {currentZone}</span> : null}
          </span>

          {snapshot && snapshot.maps_completed > 0 ? (
            <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[11px] text-text-secondary tabular-nums">
              {snapshot.maps_completed} maps
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleToggle()}
            className={
              isRunning
                ? 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-status-warning-border bg-status-warning-bg text-status-warning-text text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors'
                : 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors'
            }
          >
            {isRunning ? <Pause size={13} /> : <Play size={13} />}
            <span>{t(isRunning ? 'dash.session.pause' : 'dash.session.start', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={() => void handleReset()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-status-error-border hover:text-status-error-text text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <RotateCcw size={13} />
            <span>{t('dash.session.reset', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={detecting}
            onClick={() => void refreshTelemetry(logPathDraft)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <RefreshCw size={13} className={detecting ? 'animate-spin' : ''} />
            <span>{t('dash.btn.refresh', undefined, language)}</span>
          </button>
        </div>
      </section>

      {error ? (
        <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {!hasLogPath ? (
        <StatusBanner kind="warning" message={t('dash.set.client_log_ph', undefined, language)} />
      ) : null}

      {/* KPI Grid */}
      <section className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2.5">
        <KpiCard
          label={t('dash.session.kpi.maps_hr', undefined, language)}
          value={(snapshot?.maps_per_hour ?? 0).toFixed(1)}
          subtext={`${snapshot?.maps_completed ?? 0} total`}
          icon={<Activity size={13} />}
          accent="gold"
        />
        <KpiCard
          label={t('dash.session.kpi.div_hr', undefined, language)}
          value={(snapshot?.div_per_hour ?? 0).toFixed(2)}
          subtext={snapshot?.divine_rate ? `1 Div = ${Math.round(snapshot.divine_rate)} Ex` : '—'}
          icon={<Coins size={13} />}
          accent="success"
        />
        <KpiCard
          label={t('dash.session.kpi.hideout', undefined, language)}
          value={`${(snapshot?.hideout_pct ?? 0).toFixed(1)}%`}
          subtext={formatDuration(snapshot?.hideout_s ?? 0)}
          icon={<Clock size={13} />}
          accent="info"
        />
        <KpiCard
          label={t('dash.session.kpi.deaths', undefined, language)}
          value={snapshot?.deaths ?? 0}
          subtext={snapshot?.levels_gained ? `+${snapshot.levels_gained} Lv` : undefined}
          icon={<Skull size={13} />}
          accent={(snapshot?.deaths ?? 0) > 0 ? 'danger' : 'neutral'}
        />
        <KpiCard
          label={t('dash.session.col.zone', undefined, language)}
          value={currentZone || '—'}
          subtext={activeMap ? `${t('dash.session.kpi.map', undefined, language)}: ${formatDuration(activeMapElapsed)}` : zoneBadge.label}
          icon={<Compass size={13} />}
          accent={inHideout ? 'info' : activeMap ? 'success' : 'neutral'}
        />
        <KpiCard
          label={t('dock.hud.zone_town', undefined, language)}
          value={lastTown || '—'}
          icon={<MapPin size={13} />}
          accent="neutral"
        />
        <KpiCard
          label="Profit"
          value={formatExalted(snapshot?.exalted_earned ?? 0)}
          subtext={divEarned > 0 ? `≈ ${divEarned.toFixed(2)} Div` : undefined}
          icon={<Coins size={13} />}
          accent={(snapshot?.exalted_earned ?? 0) > 0 ? 'gold' : 'neutral'}
        />
      </section>

      {/* Client.txt Path & Auto-Detect */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light flex items-center gap-1.5">
            <FolderSearch size={13} />
            <span>{t('dash.set.client_log_lbl', undefined, language)}</span>
          </h3>
          {resolvedLogPath ? (
            <span className="px-2 py-0.5 rounded border border-status-success-border bg-status-success-bg text-[10px] font-semibold text-status-success-text font-mono truncate max-w-[420px]">
              {resolvedLogPath}
            </span>
          ) : (
            <span className="px-2 py-0.5 rounded border border-status-warning-border bg-status-warning-bg text-[10px] font-semibold text-status-warning-text">
              {t('dash.session.log_missing', undefined, language)}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr_auto_auto] gap-2 items-center">
          <select
            aria-label="Detected Client.txt"
            value={detectedLogs.includes(logPathDraft) ? logPathDraft : ''}
            onChange={(e) => {
              const val = e.target.value;
              if (val) {
                setLogPathDraft(val);
                void handleSaveLogPath(val);
              }
            }}
            className="h-8 rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary focus:border-border-gold-focus outline-none"
          >
            <option value="">
              {detectedLogs.length > 0
                ? `${detectedLogs.length} Client.txt detected...`
                : t('dash.session.log_missing', undefined, language)}
            </option>
            {detectedLogs.map((logPath) => (
              <option key={logPath} value={logPath}>
                {logPath}
              </option>
            ))}
          </select>

          <input
            type="text"
            value={logPathDraft}
            onChange={(e) => setLogPathDraft(e.target.value)}
            placeholder={t('dash.set.client_log_ph', undefined, language)}
            className="h-8 rounded border border-border-input bg-bg-input px-2.5 text-xs text-text-primary font-mono placeholder:text-text-subtle placeholder:font-sans focus:border-border-gold-focus outline-none min-w-0"
          />

          <button
            type="button"
            disabled={detecting}
            onClick={() => void refreshTelemetry(logPathDraft)}
            className="h-8 inline-flex items-center justify-center gap-1.5 px-3 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-text-secondary text-[11px] font-semibold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <FolderSearch size={13} />
            <span>{t('dash.session.browse', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={savingPath}
            onClick={() => void handleSaveLogPath()}
            className="h-8 inline-flex items-center justify-center gap-1.5 px-3 rounded border border-border-gold-focus bg-gold-button hover:bg-gold-hover text-text-inverse text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
          >
            <Save size={13} />
            <span>{t('dash.set.poesessid_save_btn', undefined, language)}</span>
          </button>
        </div>
      </section>

      {/* Recent Map Runs Table */}
      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 space-y-2.5 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gold-light">
            {t('dash.session.col.zone', undefined, language)} ({recentRuns.length})
          </h3>
          {activeMap ? (
            <span className="text-[11px] text-status-success-text font-semibold tabular-nums">
              {t('dock.hud.map', { time: formatDuration(activeMapElapsed) }, language)} · {activeMap}
            </span>
          ) : null}
        </div>

        <ResizableTable
          data={recentRuns}
          columns={columns}
          layoutKey="session_runs"
          getRowId={(row, idx) => `${row.instance_key || row.area_id}-${row.entered_at}-${idx}`}
          maxHeight={340}
          showResetButton
          emptyState={t('dock.hud.zone_idle', undefined, language)}
        />
      </section>
    </div>
  );
}

export default SessionTab;
