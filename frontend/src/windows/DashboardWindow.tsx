import { Component, Suspense, lazy, useEffect, useRef, type ComponentType, type ErrorInfo, type ReactNode } from 'react';
import {
  Activity,
  ArrowUpCircle,
  BookOpen,
  ClipboardCheck,
  Download,
  Hammer,
  History,
  PanelBottom,
  Radio,
  RefreshCw,
  Regex,
  Search,
  Settings,
  Shield,
  Sparkles,
  Store,
  Swords,
  TrendingUp,
  X,
  type LucideIcon,
} from 'lucide-react';
import { ExaltEmblem } from '@/components/ui';
import { SUPPORTED_LANGUAGES, t, type LanguageCode } from '@/i18n';
import { consumePendingUiActions, hideItemPreview, openWindow } from '@/ipc/commands';
import type { AppModalKind } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { QuickSearchModal, UpdateDialogModal, WhatsNewModal } from './modals';

const MarketTab = lazy(() => import('@/tabs/core/MarketTab'));
const ShopTab = lazy(() => import('@/tabs/core/ShopTab'));
const UpgradeTab = lazy(() => import('@/tabs/core/UpgradeTab'));
const CraftTab = lazy(() => import('@/tabs/core/CraftTab'));
const RegexFilterTab = lazy(() => import('@/tabs/core/RegexFilterTab'));
const SessionTab = lazy(() => import('@/tabs/tools/SessionTab'));
const BuildTab = lazy(() => import('@/tabs/tools/BuildTab'));
const AscendancyTab = lazy(() => import('@/tabs/tools/AscendancyTab'));
const TestTab = lazy(() => import('@/tabs/tools/TestTab'));
const HistoryTab = lazy(() => import('@/tabs/tools/HistoryTab'));
const SettingsTab = lazy(() => import('@/tabs/tools/SettingsTab'));

interface TabDescriptor {
  index: number;
  id: string;
  labelKey: string;
  icon: LucideIcon;
  component: ComponentType;
}

/** Exact 11-tab ordering matching v1.47.0 dashboard_window.py and src-tauri/src/tray.rs. */
export const DASHBOARD_TABS: ReadonlyArray<TabDescriptor> = [
  { index: 0, id: 'market', labelKey: 'dash.tab.market', icon: TrendingUp, component: MarketTab },
  { index: 1, id: 'shop', labelKey: 'dash.tab.shop', icon: Store, component: ShopTab },
  { index: 2, id: 'upgrade', labelKey: 'dash.tab.upgrade', icon: ArrowUpCircle, component: UpgradeTab },
  { index: 3, id: 'craft', labelKey: 'dash.tab.craft', icon: Hammer, component: CraftTab },
  { index: 4, id: 'regex', labelKey: 'dash.tab.regex', icon: Regex, component: RegexFilterTab },
  { index: 5, id: 'session', labelKey: 'dash.tab.session', icon: Activity, component: SessionTab },
  { index: 6, id: 'build', labelKey: 'dash.tab.build', icon: Shield, component: BuildTab },
  { index: 7, id: 'ascendancy', labelKey: 'dash.tab.ascendancy', icon: Swords, component: AscendancyTab },
  { index: 8, id: 'test', labelKey: 'dash.tab.test', icon: ClipboardCheck, component: TestTab },
  { index: 9, id: 'history', labelKey: 'dash.tab.history', icon: History, component: HistoryTab },
  { index: 10, id: 'settings', labelKey: 'dash.tab.settings', icon: Settings, component: SettingsTab },
];

function formatRate(value: number | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) return '—';
  return value >= 100 ? value.toFixed(0) : value.toFixed(1);
}

function toastToneClass(kind: 'info' | 'success' | 'warning' | 'error'): string {
  switch (kind) {
    case 'success':
      return 'bg-status-success-bg border-status-success-border text-status-success-text';
    case 'warning':
      return 'bg-status-warning-bg border-status-warning-border text-status-warning-text';
    case 'error':
      return 'bg-status-error-bg border-status-error-border text-status-error-text';
    default:
      return 'bg-bg-elevated border-border-gold-dim text-text-primary';
  }
}

interface TabErrorBoundaryProps {
  resetKey: number;
  language: LanguageCode;
  children: ReactNode;
}

interface TabErrorBoundaryState {
  error: Error | null;
}

class TabErrorBoundary extends Component<TabErrorBoundaryProps, TabErrorBoundaryState> {
  state: TabErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): TabErrorBoundaryState {
    return { error };
  }

  componentDidUpdate(prevProps: TabErrorBoundaryProps): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Error is rendered in the fallback card; avoid crashing sibling Dashboard tabs.
  }

  render(): ReactNode {
    if (this.state.error) {
      return (
        <div className="h-full flex items-center justify-center p-6">
          <div className="max-w-md w-full rounded-lg border border-status-error-border bg-status-error-bg/40 p-4 space-y-2.5 text-center">
            <div className="text-xs font-bold text-status-error-text">
              {t('dash.ticker.loading', undefined, this.props.language)} — Error
            </div>
            <p className="text-[11px] text-text-secondary break-words">
              {this.state.error.message || 'Failed to render tab.'}
            </p>
            <button
              type="button"
              onClick={() => this.setState({ error: null })}
              className="h-7 px-3 rounded border border-border-gold bg-gold-chip-bg text-gold-bright text-[11px] font-semibold hover:bg-gold-bg cursor-pointer"
            >
              {t('dash.btn.refresh', undefined, this.props.language)}
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export function DashboardWindow() {
  const appInfo = useAppStore((s) => s.appInfo);
  const config = useAppStore((s) => s.config);
  const language = useAppStore((s) => s.language);
  const rates = useAppStore((s) => s.rates);
  const activeTab = useAppStore((s) => s.activeTab);
  const activeModal = useAppStore((s) => s.activeModal);
  const unreadLiveHits = useAppStore((s) => s.unreadLiveHits);
  const isRefreshingMarket = useAppStore((s) => s.isRefreshingMarket);
  const updateInfo = useAppStore((s) => s.updateInfo);
  const toast = useAppStore((s) => s.toast);

  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const setActiveModal = useAppStore((s) => s.setActiveModal);
  const setLanguageAndPersist = useAppStore((s) => s.setLanguageAndPersist);
  const refreshMarket = useAppStore((s) => s.refreshMarket);
  const markLiveHitsRead = useAppStore((s) => s.markLiveHitsRead);
  const clearToast = useAppStore((s) => s.clearToast);

  // Consume any queued tab/modal action dispatched while Dashboard was opening.
  useEffect(() => {
    let active = true;
    void consumePendingUiActions()
      .then((pending) => {
        if (!active || !pending) return;
        if (typeof pending.tab === 'number') {
          setActiveTab(pending.tab);
        }
        if (pending.modal) {
          setActiveModal(pending.modal as AppModalKind);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [setActiveTab, setActiveModal]);

  // Hide any floating hover preview when switching tabs, opening modals, or losing focus.
  useEffect(() => {
    void hideItemPreview().catch(() => undefined);
  }, [activeTab, activeModal]);

  useEffect(() => {
    const onBlur = () => {
      void hideItemPreview().catch(() => undefined);
    };
    window.addEventListener('blur', onBlur);
    return () => window.removeEventListener('blur', onBlur);
  }, []);

  const whatsNewAutoOpenedRef = useRef(false);
  const updateAutoOpenedRef = useRef(false);

  // Open What's New automatically once after upgrading when enabled.
  useEffect(() => {
    if (
      !whatsNewAutoOpenedRef.current &&
      appInfo?.updated_from &&
      config?.show_whats_new &&
      activeModal === null
    ) {
      whatsNewAutoOpenedRef.current = true;
      setActiveModal('whats-new');
    }
  }, [appInfo?.updated_from, config?.show_whats_new, activeModal, setActiveModal]);

  // Prompt once on startup when an update is available (and not showing What's New after relaunch).
  useEffect(() => {
    if (
      !updateAutoOpenedRef.current &&
      !appInfo?.updated_from &&
      config?.auto_check_updates !== false &&
      updateInfo?.is_update_available &&
      activeModal === null
    ) {
      updateAutoOpenedRef.current = true;
      setActiveModal('update');
    }
  }, [
    appInfo?.updated_from,
    config?.auto_check_updates,
    updateInfo?.is_update_available,
    activeModal,
    setActiveModal,
  ]);

  const activeDescriptor = DASHBOARD_TABS[activeTab] ?? DASHBOARD_TABS[0]!;
  const ActiveTabComponent = activeDescriptor.component;

  const activeLeague = rates?.league || config?.league || 'Standard';
  const divRate = rates?.exalted_per_divine;
  const chaosRate = rates?.exalted_per_chaos;
  const isFallback = Boolean(rates?.source && rates.source.toLowerCase().includes('poe2db'));

  const handleOpenLiveSearch = () => {
    markLiveHitsRead();
    void openWindow('live-search');
  };

  const handleLangClick = (code: LanguageCode) => {
    void setLanguageAndPersist(code);
  };

  return (
    <div className="min-h-screen h-screen bg-bg-void text-text-primary flex flex-col overflow-hidden">
      {/* Top Obsidian + Exalted Gold Header */}
      <header className="shrink-0 bg-bg-overlay border-b border-border-gold-dim px-4 py-2 flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2.5 min-w-0">
          <ExaltEmblem size={26} />
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-[13px] font-bold tracking-wide text-gold-bright truncate">
                {t('dash.brand', undefined, language)}
              </h1>
              <span className="px-1.5 py-0.5 rounded bg-gold-bg border border-border-gold-pill text-[10px] font-mono text-gold-light tabular-nums">
                v{appInfo?.version ?? '2.4.0'}
              </span>
            </div>
            <div className="flex items-center gap-2 text-[10px] text-text-muted tabular-nums">
              <span className="truncate">
                {t('dash.league_badge', { league: activeLeague }, language)}
              </span>
              <span className="text-border-strong">|</span>
              {rates ? (
                <span className="font-mono text-text-secondary">
                  1 Div = <span className="text-gold-bright">{formatRate(divRate)}</span> Ex
                  {' · '}
                  1 Chaos = <span className="text-text-primary">{formatRate(chaosRate)}</span> Ex
                </span>
              ) : (
                <span>{t('dash.ticker.loading', undefined, language)}</span>
              )}
              {isFallback ? (
                <span className="px-1.5 py-0.2 rounded bg-status-warning-bg border border-status-warning-border text-status-warning-text text-[9px]">
                  {t('dash.ticker.fallback_tag', undefined, language)}
                </span>
              ) : null}
            </div>
          </div>
        </div>

        {/* Quick-launch actions & language selector */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            id="dash-btn-refresh"
            disabled={isRefreshingMarket}
            onClick={() => void refreshMarket(true, true)}
            className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-dim hover:bg-bg-elevated text-[11px] font-medium text-text-chip hover:text-gold-light disabled:opacity-50 cursor-pointer transition-colors"
            title={t('app.tray.refresh', undefined, language)}
          >
            <RefreshCw size={12} className={isRefreshingMarket ? 'animate-spin' : undefined} />
            <span className="hidden xl:inline">{t('dash.btn.refresh', undefined, language)}</span>
          </button>

          <button
            type="button"
            id="dash-btn-quick-search"
            onClick={() => setActiveModal('quick-search')}
            className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-dim hover:bg-bg-elevated text-[11px] font-medium text-text-chip hover:text-gold-light cursor-pointer transition-colors"
            title={t('app.tray.quick', undefined, language)}
          >
            <Search size={12} />
          </button>

          <button
            type="button"
            id="dash-btn-live-search"
            onClick={handleOpenLiveSearch}
            className="relative inline-flex items-center gap-1.5 h-7 px-2.5 rounded border border-border-gold-dim bg-gold-chip-bg hover:border-border-gold-bright text-[11px] font-semibold text-gold-light cursor-pointer transition-colors"
            title="Live Search"
          >
            <Radio size={12} />
            <span className="hidden lg:inline">Live</span>
            {unreadLiveHits > 0 ? (
              <span className="ml-0.5 px-1.5 rounded-full bg-status-error text-text-inverse text-[9px] font-bold tabular-nums">
                {unreadLiveHits > 99 ? '99+' : unreadLiveHits}
              </span>
            ) : null}
          </button>

          <button
            type="button"
            id="dash-btn-dock"
            onClick={() => void openWindow('ingame-dock')}
            className="inline-flex items-center justify-center h-7 w-7 rounded border border-border-default bg-bg-chip hover:border-border-hover hover:bg-bg-elevated text-text-chip hover:text-text-primary cursor-pointer transition-colors"
            title={t('app.tray.dock', undefined, language)}
          >
            <PanelBottom size={13} />
          </button>

          <button
            type="button"
            id="dash-btn-cheatsheet"
            onClick={() => void openWindow('cheatsheet')}
            className="inline-flex items-center justify-center h-7 w-7 rounded border border-border-default bg-bg-chip hover:border-border-hover hover:bg-bg-elevated text-text-chip hover:text-text-primary cursor-pointer transition-colors"
            title="Cheatsheet"
          >
            <BookOpen size={13} />
          </button>

          {updateInfo?.is_update_available ? (
            <button
              type="button"
              id="dash-btn-update-available"
              onClick={() => setActiveModal('update')}
              className="inline-flex items-center gap-1 h-7 px-2 rounded border border-status-success-border bg-status-success-bg hover:brightness-110 text-[10px] font-bold text-status-success-bright cursor-pointer transition-all tabular-nums"
              title={t('upd.dlg.title', { ver: updateInfo.latest_version }, language)}
            >
              <Download size={12} />
              <span>v{updateInfo.latest_version}</span>
            </button>
          ) : null}

          <button
            type="button"
            id="dash-btn-whats-new"
            onClick={() => setActiveModal('whats-new')}
            className="relative inline-flex items-center justify-center h-7 w-7 rounded border border-border-default bg-bg-chip hover:border-border-gold-dim hover:bg-bg-elevated text-gold-mid hover:text-gold-bright cursor-pointer transition-colors"
            title={t('app.tray.whats_new', undefined, language)}
          >
            <Sparkles size={13} />
            {updateInfo?.is_update_available ? (
              <span
                className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-status-success"
                aria-label="Update available"
              />
            ) : null}
          </button>

          <div
            role="group"
            aria-label="Language"
            className="flex items-center gap-0.5 bg-bg-mode border border-border-default rounded p-0.5"
          >
            {SUPPORTED_LANGUAGES.map((entry) => {
              const active = entry.code === language;
              return (
                <button
                  key={entry.code}
                  type="button"
                  id={`dash-lang-${entry.code}`}
                  onClick={() => handleLangClick(entry.code)}
                  className={
                    active
                      ? 'px-2 py-0.5 rounded text-[10px] font-bold bg-gold-chip-bg border border-border-gold-focus text-gold-light cursor-pointer transition-colors'
                      : 'px-2 py-0.5 rounded text-[10px] font-semibold border border-transparent text-text-muted hover:text-text-primary hover:bg-bg-card cursor-pointer transition-colors'
                  }
                >
                  {entry.code.toUpperCase()}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            id="dash-btn-settings"
            onClick={() => setActiveTab(10)}
            className={
              activeTab === 10
                ? 'inline-flex items-center justify-center h-7 w-7 rounded border border-border-gold-focus bg-gold-chip-bg text-gold-bright cursor-pointer transition-colors'
                : 'inline-flex items-center justify-center h-7 w-7 rounded border border-border-default bg-bg-chip hover:border-border-hover hover:bg-bg-elevated text-text-chip hover:text-text-primary cursor-pointer transition-colors'
            }
            title={t('dash.tab.settings', undefined, language)}
          >
            <Settings size={13} />
          </button>
        </div>
      </header>

      {/* 11-Tab Navigation Bar */}
      <nav
        aria-label="Dashboard tabs"
        className="shrink-0 bg-bg-base border-b border-border-subtle px-3 py-1.5 flex items-center gap-1 overflow-x-auto"
      >
        {DASHBOARD_TABS.map((tab) => {
          const Icon = tab.icon;
          const active = tab.index === activeDescriptor.index;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              id={`dash-tab-btn-${tab.id}`}
              onClick={() => setActiveTab(tab.index)}
              className={
                active
                  ? 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border border-border-gold-focus bg-gold-chip-bg text-gold-light text-[11px] font-semibold whitespace-nowrap cursor-pointer transition-colors shrink-0'
                  : 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border border-transparent text-text-chip text-[11px] font-medium whitespace-nowrap hover:border-border-default hover:text-text-primary hover:bg-bg-card cursor-pointer transition-colors shrink-0'
              }
            >
              <Icon size={12} strokeWidth={2} />
              <span>{t(tab.labelKey, undefined, language)}</span>
            </button>
          );
        })}
      </nav>

      {/* Lazy-Mounted Active Tab Content */}
      <main className="flex-1 min-h-0 overflow-auto bg-bg-void p-3">
        <TabErrorBoundary resetKey={activeDescriptor.index} language={language}>
          <Suspense
            fallback={
              <div className="h-full flex items-center justify-center text-xs text-text-muted">
                {t('dash.ticker.loading', undefined, language)}
              </div>
            }
          >
            <ActiveTabComponent />
          </Suspense>
        </TabErrorBoundary>
      </main>

      {/* Global Modals */}
      <WhatsNewModal open={activeModal === 'whats-new'} onClose={() => setActiveModal(null)} />
      <UpdateDialogModal open={activeModal === 'update'} onClose={() => setActiveModal(null)} />
      <QuickSearchModal open={activeModal === 'quick-search'} onClose={() => setActiveModal(null)} />

      {/* Global Toast */}
      {toast ? (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-4 right-4 z-50 max-w-sm px-3 py-2 rounded-md border shadow-xl flex items-center gap-2 text-xs ${toastToneClass(toast.kind)}`}
        >
          <span className="flex-1 break-words">{toast.message}</span>
          <button
            type="button"
            onClick={clearToast}
            aria-label="Dismiss"
            className="opacity-70 hover:opacity-100 cursor-pointer shrink-0"
          >
            <X size={13} />
          </button>
        </div>
      ) : null}
    </div>
  );
}

export default DashboardWindow;
