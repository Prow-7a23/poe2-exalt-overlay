import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpCircle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  GripVertical,
  Hammer,
  Home,
  LayoutDashboard,
  MessageSquare,
  Radio,
  ShieldCheck,
  Store,
  X,
  Zap,
} from 'lucide-react';
import { ExaltEmblem } from '@/components/ui';
import { t } from '@/i18n';
import {
  openDashboardTab as openDashboardTabCmd,
  openWindow,
  resizeWindow,
  sendHideoutAction,
  sendQuickReply,
} from '@/ipc/commands';
import { useAppStore } from '@/store/appStore';
import { useWindowDrag } from './useWindowDrag';
import {
  formatDurationClock,
  formatExValue,
  formatListingPrice,
  performHideoutAction,
} from './windowHelpers';

const DOCK_COLLAPSED_KEY = 'dock.collapsed';

interface HudChip {
  key: string;
  label: string;
  value: string;
  tone: string;
  visible: boolean;
}

export function IngameDockWindow() {
  const config = useAppStore((s) => s.config);
  const rates = useAppStore((s) => s.rates);
  const session = useAppStore((s) => s.sessionSnapshot);
  const buildProfile = useAppStore((s) => s.buildProfile);
  const liveWatches = useAppStore((s) => s.liveWatches);
  const liveHits = useAppStore((s) => s.liveHits);
  const unreadLiveHits = useAppStore((s) => s.unreadLiveHits);
  const uiLayout = useAppStore((s) => s.uiLayout);
  const toast = useAppStore((s) => s.toast);
  const setLayoutValue = useAppStore((s) => s.setLayoutValue);
  const markLiveHitsRead = useAppStore((s) => s.markLiveHitsRead);
  const showToast = useAppStore((s) => s.showToast);
  const clearToast = useAppStore((s) => s.clearToast);

  const dockDrag = useWindowDrag('ingame-dock');
  const storedCollapsed = uiLayout[DOCK_COLLAPSED_KEY];
  const [collapsed, setCollapsed] = useState<boolean>(storedCollapsed === true);
  const [showReplies, setShowReplies] = useState(false);
  const [dismissedSnipeId, setDismissedSnipeId] = useState<string | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const lastSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 });

  useEffect(() => {
    if (typeof storedCollapsed === 'boolean') {
      setCollapsed(storedCollapsed);
    }
  }, [storedCollapsed]);

  useEffect(() => {
    document.documentElement.classList.add('overlay-transparent');
    document.body.classList.add('overlay-transparent');
    return () => {
      document.documentElement.classList.remove('overlay-transparent');
      document.body.classList.remove('overlay-transparent');
    };
  }, []);

  const syncWindowSize = () => {
    if (dockDrag.draggingRef.current) return;
    const el = contentRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
    if (inTauri && (rect.width < 40 || rect.height < 20)) {
      return;
    }
    const w = Math.max(96, Math.ceil(rect.width) + 2);
    const h = Math.max(36, Math.ceil(rect.height) + 2);
    if (Math.abs(w - lastSizeRef.current.w) <= 1 && Math.abs(h - lastSizeRef.current.h) <= 1) {
      return;
    }
    lastSizeRef.current = { w, h };
    void resizeWindow('ingame-dock', w, h).catch(() => undefined);
  };

  useEffect(() => {
    const el = contentRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => syncWindowSize());
    ro.observe(el);
    return () => ro.disconnect();
  }, [collapsed]);

  useLayoutEffect(() => {
    syncWindowSize();
  }, [
    collapsed,
    showReplies,
    unreadLiveHits,
    liveWatches.length,
    session,
    config?.session_hud_enabled,
    toast?.id,
  ]);

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    setLayoutValue(DOCK_COLLAPSED_KEY, next);
  };

  const openWindowSafe = (label: string) => {
    void openWindow(label).catch((err: unknown) => {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    });
  };

  const openDashboardTab = (tab: number) => {
    void openDashboardTabCmd(tab).catch((err: unknown) => {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    });
  };

  const openLiveSearch = () => {
    markLiveHitsRead();
    openWindowSafe('live-search');
  };

  const handleHideoutF5 = () => {
    const inHo = session?.current_in_hideout ?? null;
    void sendHideoutAction(inHo).catch((err: unknown) => {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    });
  };

  const handleQuickReply = (text: string) => {
    if (!config?.chat_macros_enabled) {
      showToast(t('dock.replies_off'), 'warning');
      return;
    }
    void sendQuickReply(text)
      .then(() => showToast(text, 'info', 1800))
      .catch((err: unknown) => {
        showToast(err instanceof Error ? err.message : String(err), 'error');
      });
  };

  const buildOk = useMemo(() => {
    if (!buildProfile) return null;
    const pen = buildProfile.map_ele_penalty;
    return (
      buildProfile.fire_res - pen >= buildProfile.target_fire_res &&
      buildProfile.cold_res - pen >= buildProfile.target_cold_res &&
      buildProfile.lightning_res - pen >= buildProfile.target_lightning_res &&
      buildProfile.chaos_res >= buildProfile.target_chaos_res &&
      buildProfile.spirit_reserved <= buildProfile.spirit_total
    );
  }, [buildProfile]);

  const showHud = config?.session_hud_enabled !== false;
  const showChaos = config?.hud_show_chaos !== false;
  const showZone = config?.hud_show_zone !== false;
  const showDeaths = config?.hud_show_deaths !== false;
  const showBuild = config?.hud_show_build !== false;

  const zoneLabel = session?.current_in_hideout
    ? t('dock.hud.zone_hideout')
    : session?.current_in_town
      ? t('dock.hud.zone_town')
      : session?.active_map_name || session?.current_zone_name || t('dock.hud.zone_idle');

  const chips: HudChip[] = [
    {
      key: 'div_hr',
      label: 'Div/hr',
      value: session ? `${session.div_per_hour.toFixed(1)}` : '0.0',
      tone: 'text-gold-bright border-border-gold-dim bg-gold-bg/60',
      visible: showHud,
    },
    {
      key: 'maps_hr',
      label: 'Maps/hr',
      value: session ? t('dock.hud.maps_hr', { val: session.maps_per_hour.toFixed(1) }) : '0/sa',
      tone: 'text-status-info-text border-border-default bg-bg-chip',
      visible: showHud,
    },
    {
      key: 'ex_div',
      label: 'Ex/Div',
      value: rates?.exalted_per_divine ? `${Math.round(rates.exalted_per_divine)}` : '—',
      tone: 'text-gold-light border-border-default bg-bg-chip',
      visible: showHud,
    },
    {
      key: 'chaos',
      label: 'Chaos',
      value: rates?.exalted_per_chaos ? t('dock.hud.chaos', { val: rates.exalted_per_chaos.toFixed(1) }) : '—',
      tone: 'text-text-secondary border-border-default bg-bg-chip',
      visible: showHud && showChaos,
    },
    {
      key: 'zone',
      label: 'Zone',
      value: zoneLabel,
      tone: 'text-text-primary border-border-default bg-bg-chip',
      visible: showHud && showZone,
    },
    {
      key: 'ho_pct',
      label: 'HO',
      value: session ? t('dock.hud.hideout_pct', { val: Math.round(session.hideout_pct) }) : 'HO 0%',
      tone: 'text-text-chip border-border-default bg-bg-chip',
      visible: showHud && showZone,
    },
    {
      key: 'deaths',
      label: 'Deaths',
      value: t('dock.hud.deaths', { val: session?.deaths ?? 0 }),
      tone:
        (session?.deaths ?? 0) > 0
          ? 'text-status-error-text border-status-error-border bg-status-error-bg/70'
          : 'text-text-muted border-border-default bg-bg-chip',
      visible: showHud && showDeaths,
    },
    {
      key: 'levels',
      label: 'Lv+',
      value: `+${session?.levels_gained ?? 0}`,
      tone: 'text-status-success-text border-border-default bg-bg-chip',
      visible: showHud,
    },
    {
      key: 'earned',
      label: 'Earned',
      value: formatExValue(session?.exalted_earned ?? 0, 'Ex'),
      tone: 'text-gold-pale border-border-default bg-bg-chip',
      visible: showHud,
    },
    {
      key: 'build',
      label: 'Build',
      value: buildOk === null ? '—' : buildOk ? t('dock.hud.build_ok') : t('dock.hud.build_break'),
      tone:
        buildOk === null
          ? 'text-text-muted border-border-default bg-bg-chip'
          : buildOk
            ? 'text-status-success-bright border-status-success-border bg-status-success-bg/70'
            : 'text-status-warning-text border-status-warning-border bg-status-warning-bg/70',
      visible: showHud && showBuild,
    },
    {
      key: 'live',
      label: 'Live',
      value:
        unreadLiveHits > 0
          ? t('dock.live.unread', { count: unreadLiveHits })
          : liveWatches.length > 0
            ? t('dock.live.active', { count: liveWatches.length })
            : t('dock.live.idle'),
      tone:
        unreadLiveHits > 0
          ? 'text-text-inverse border-border-gold-bright bg-gold-bright font-extrabold'
          : liveWatches.length > 0
            ? 'text-status-success-text border-status-success-border bg-status-success-bg/60'
            : 'text-text-muted border-border-default bg-bg-chip',
      visible: showHud,
    },
    {
      key: 'timer',
      label: 'Timer',
      value: formatDurationClock(session?.active_map_elapsed_s || session?.elapsed_s || 0),
      tone: 'text-text-secondary border-border-default bg-bg-chip font-mono',
      visible: showHud,
    },
  ];

  const visibleChips = chips.filter((c) => c.visible);
  const latestHit = liveHits[0] ?? null;
  const showSnipePopup =
    Boolean(latestHit) &&
    latestHit!.listing.listing_id !== dismissedSnipeId &&
    (unreadLiveHits > 0 || !collapsed);

  const quickReplies = config?.quick_replies ?? [];

  const toastBanner = toast ? (
    <div
      role="status"
      aria-live="polite"
      className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[10px] font-semibold max-w-[460px] ${
        toast.kind === 'error'
          ? 'bg-status-error-bg border-status-error-border text-status-error-text'
          : toast.kind === 'warning'
            ? 'bg-status-warning-bg border-status-warning-border text-status-warning-text'
            : toast.kind === 'success'
              ? 'bg-status-success-bg border-status-success-border text-status-success-text'
              : 'bg-bg-overlay border-border-gold-dim text-text-primary'
      }`}
    >
      <span className="flex-1 break-words leading-snug">{toast.message}</span>
      <button
        type="button"
        aria-label={t('overlay.close_tip')}
        onClick={clearToast}
        className="opacity-70 hover:opacity-100 cursor-pointer shrink-0"
      >
        <X size={11} />
      </button>
    </div>
  ) : null;

  if (collapsed) {
    return (
      <div
        ref={contentRef}
        className="w-fit inline-flex flex-col items-start justify-start gap-1.5 p-0 bg-transparent"
      >
        {/* Collapsed Mini-Strip Pill */}
        <div
          onPointerDown={dockDrag.onPointerDown}
          className="inline-flex items-center gap-1.5 px-2 py-1 rounded-full border border-border-gold bg-bg-overlay select-none whitespace-nowrap cursor-grab active:cursor-grabbing"
        >
          <div
            data-drag-handle="ingame-dock"
            title={t('dock.drag_tip')}
            className="inline-flex items-center gap-1 pr-1 cursor-grab active:cursor-grabbing"
          >
            <GripVertical size={12} className="text-text-subtle pointer-events-none" />
            <div className="pointer-events-none flex items-center">
              <ExaltEmblem size={16} />
            </div>
          </div>
          <button
            type="button"
            onClick={openLiveSearch}
            title={
              unreadLiveHits > 0
                ? t('dock.live.tip_unread', { count: unreadLiveHits })
                : t('dock.live.tip_active', { count: liveWatches.length })
            }
            className={`h-5 px-2 rounded-full border text-[10px] font-bold tabular-nums cursor-pointer inline-flex items-center gap-1 ${
              unreadLiveHits > 0
                ? 'bg-gold-bright border-border-gold-bright text-text-inverse animate-pulse'
                : 'bg-bg-chip border-border-default text-text-secondary hover:text-gold-bright'
            }`}
          >
            <Zap size={10} />
            <span>{unreadLiveHits > 0 ? unreadLiveHits : liveWatches.length}</span>
          </button>

          <button
            type="button"
            onClick={toggleCollapsed}
            title={t('dock.tip.collapse')}
            aria-label={t('dock.tip.collapse')}
            className="h-5 w-5 rounded-full border border-border-default bg-bg-chip text-text-muted hover:text-gold-bright inline-flex items-center justify-center cursor-pointer"
          >
            <ChevronRight size={11} />
          </button>
        </div>

        {/* Quick-Expand 1-Click Hideout Snipe Card on Live Hit */}
        {showSnipePopup && latestHit ? (
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-border-gold-bright bg-bg-overlay max-w-[340px]">
            <span className="text-[10px] font-bold text-gold-pale truncate">
              {latestHit.listing.item_name || latestHit.listing.parsed_item?.name || t('overlay.item_fallback')}
            </span>
            <span className="text-[10px] font-extrabold text-gold-bright tabular-nums shrink-0">
              {formatListingPrice(latestHit.listing)}
            </span>
            <button
              type="button"
              title={t('dock.live.tip_quick_hideout')}
              onClick={() => void performHideoutAction(latestHit.listing, showToast)}
              className="h-5 px-2 rounded bg-gold-button text-text-inverse text-[10px] font-extrabold hover:bg-gold-mid cursor-pointer shrink-0"
            >
              {t('dock.live.quick_hideout')}
            </button>
            <button
              type="button"
              aria-label={t('overlay.close_tip')}
              onClick={() => setDismissedSnipeId(latestHit.listing.listing_id)}
              className="text-text-muted hover:text-text-primary text-[10px] px-1 cursor-pointer shrink-0"
            >
              ×
            </button>
          </div>
        ) : null}

        {toastBanner}
      </div>
    );
  }

  return (
    <div
      ref={contentRef}
      className="w-fit inline-flex flex-col items-start justify-start gap-1.5 p-0 bg-transparent"
    >
      <div className="w-fit max-w-[680px] rounded-xl border border-border-gold bg-bg-overlay overflow-hidden">
        {/* Top Bar: Native 120Hz Drag Surface + Sibling Quick Launch Buttons + Collapse */}
        <div
          onPointerDown={dockDrag.onPointerDown}
          className="flex items-center gap-1.5 px-2.5 py-1.5 bg-bg-header border-b border-border-subtle select-none whitespace-nowrap cursor-grab active:cursor-grabbing"
        >
          <div
            data-drag-handle="ingame-dock"
            title={t('dock.drag_tip')}
            className="flex items-center gap-1.5 pr-1.5 py-0.5 cursor-grab active:cursor-grabbing shrink-0"
          >
            <GripVertical size={13} className="text-text-subtle pointer-events-none" />
            <div className="pointer-events-none flex items-center">
              <ExaltEmblem size={18} />
            </div>
          </div>

          <button
            type="button"
            title={t('dock.tip.toggle_panel', { hotkey: config?.hotkey_toggle_dashboard || 'F9' })}
            onClick={() => openWindowSafe('dashboard')}
            className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-primary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer inline-flex items-center gap-1"
          >
            <LayoutDashboard size={11} />
            <span>Panel</span>
          </button>

          <button
            type="button"
            title={
              unreadLiveHits > 0
                ? t('dock.live.tip_unread', { count: unreadLiveHits })
                : t('dock.live.tip_idle')
            }
            onClick={openLiveSearch}
            className={`h-6 px-2 rounded border text-[10px] font-bold cursor-pointer inline-flex items-center gap-1 tabular-nums ${
              unreadLiveHits > 0
                ? 'bg-gold-bright border-border-gold-bright text-text-inverse animate-pulse'
                : 'bg-gold-bg border-border-gold-dim text-gold-bright hover:border-border-gold-focus'
            }`}
          >
            <Radio size={11} />
            <span>
              {unreadLiveHits > 0
                ? t('dock.live.unread', { count: unreadLiveHits })
                : liveWatches.length > 0
                  ? t('dock.live.active', { count: liveWatches.length })
                  : t('dock.live.idle')}
            </span>
          </button>

          <button
            type="button"
            title={t('dock.tip.shop')}
            onClick={() => openDashboardTab(1)}
            className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer inline-flex items-center gap-1"
          >
            <Store size={11} />
            <span>{t('dock.btn.shop')}</span>
          </button>

          <button
            type="button"
            title={t('dock.tip.upgrade')}
            onClick={() => openDashboardTab(2)}
            className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-gold-bright hover:border-border-gold-dim cursor-pointer inline-flex items-center gap-1"
          >
            <ArrowUpCircle size={11} />
            <span>{t('dock.btn.upgrade')}</span>
          </button>

          <button
            type="button"
            title={t('dock.tip.craft')}
            onClick={() => openDashboardTab(3)}
            className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-status-craft-text hover:border-status-craft cursor-pointer inline-flex items-center gap-1"
          >
            <Hammer size={11} />
            <span>{t('dock.btn.craft')}</span>
          </button>

          <button
            type="button"
            title={t('dock.tip.cheat')}
            onClick={() => openWindowSafe('cheatsheet')}
            className="h-6 w-6 rounded border border-border-default bg-bg-chip text-[10px] font-bold text-text-secondary hover:text-gold-bright cursor-pointer inline-flex items-center justify-center"
          >
            <BookOpen size={11} />
          </button>

          <button
            type="button"
            title={config?.hotkey_hideout || 'F5'}
            onClick={handleHideoutF5}
            className="h-6 px-2 rounded border border-border-gold bg-gold-bg text-[10px] font-bold text-gold-bright hover:bg-gold-chip-bg cursor-pointer inline-flex items-center gap-1"
          >
            <Home size={11} />
            <span>HO</span>
          </button>

          <button
            type="button"
            title={t('dock.tip.replies')}
            aria-pressed={showReplies}
            onClick={() => setShowReplies((v) => !v)}
            className={`h-6 px-2 rounded border text-[10px] font-semibold cursor-pointer inline-flex items-center gap-1 ${
              showReplies
                ? 'bg-status-info-bg border-status-info text-status-info-text'
                : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
            }`}
          >
            <MessageSquare size={11} />
            <span>{t('dock.btn.replies')}</span>
          </button>

          <button
            type="button"
            title={t('dock.tip.collapse')}
            aria-label={t('dock.tip.collapse')}
            onClick={toggleCollapsed}
            className="h-6 w-6 rounded border border-border-default bg-bg-chip text-text-muted hover:text-gold-bright inline-flex items-center justify-center cursor-pointer"
          >
            <ChevronLeft size={12} />
          </button>
        </div>

        {/* 12-Chip Session Mini-HUD */}
        {visibleChips.length > 0 ? (
          <div className="px-2.5 py-1.5 flex flex-wrap items-center gap-1 bg-bg-base">
            {visibleChips.map((chip) => (
              <span
                key={chip.key}
                title={chip.label}
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums whitespace-nowrap ${chip.tone}`}
              >
                {chip.key === 'build' ? <ShieldCheck size={9} /> : null}
                <span>{chip.value}</span>
              </span>
            ))}
          </div>
        ) : null}

        {/* Quick Replies Bar */}
        {showReplies ? (
          <div className="px-2.5 py-1.5 bg-bg-card border-t border-border-subtle flex flex-wrap items-center gap-1">
            {!config?.chat_macros_enabled ? (
              <span className="text-[10px] text-text-muted italic">{t('dock.replies_off')}</span>
            ) : quickReplies.length === 0 ? (
              <span className="text-[10px] text-text-muted italic">—</span>
            ) : (
              quickReplies.map((reply) => (
                <button
                  key={reply}
                  type="button"
                  onClick={() => handleQuickReply(reply)}
                  className="h-5 px-2 rounded border border-border-default bg-bg-elevated text-[10px] font-medium text-text-primary hover:border-border-gold-focus hover:text-gold-bright cursor-pointer"
                >
                  {reply}
                </button>
              ))
            )}
          </div>
        ) : null}
      </div>

      {/* Latest Live Hit 1-Click Hideout Snipe Card */}
      {showSnipePopup && latestHit ? (
        <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-border-gold-bright bg-bg-overlay max-w-[420px]">
          <Zap size={12} className="text-gold-bright shrink-0" />
          <span className="text-[11px] font-bold text-gold-pale truncate">
            {latestHit.listing.item_name || latestHit.listing.parsed_item?.name || t('overlay.item_fallback')}
          </span>
          <span className="text-[11px] font-extrabold text-gold-bright tabular-nums shrink-0">
            {formatListingPrice(latestHit.listing)}
          </span>
          <button
            type="button"
            title={t('dock.live.tip_quick_hideout')}
            onClick={() => void performHideoutAction(latestHit.listing, showToast)}
            className="h-5 px-2 rounded bg-gold-button text-text-inverse text-[10px] font-extrabold hover:bg-gold-mid cursor-pointer shrink-0"
          >
            {t('dock.live.quick_hideout')}
          </button>
          <button
            type="button"
            aria-label={t('overlay.close_tip')}
            onClick={() => setDismissedSnipeId(latestHit.listing.listing_id)}
            className="text-text-muted hover:text-text-primary text-xs px-1 cursor-pointer shrink-0"
          >
            ×
          </button>
        </div>
      ) : null}

      {toastBanner}
    </div>
  );
}

export default IngameDockWindow;
