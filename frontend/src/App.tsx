import { Suspense, lazy, useEffect, useState, type ComponentType } from 'react';
import { t } from '@/i18n';
import { isTauriRuntime } from '@/ipc/commands';
import { subscribeAppEvents, useAppStore } from '@/store/appStore';

const DashboardWindow = lazy(() => import('@/windows/DashboardWindow'));
const PriceOverlayWindow = lazy(() => import('@/windows/PriceOverlayWindow'));
const LiveSearchWindow = lazy(() => import('@/windows/LiveSearchWindow'));
const IngameDockWindow = lazy(() => import('@/windows/IngameDockWindow'));
const ItemPreviewWindow = lazy(() => import('@/windows/ItemPreviewWindow'));
const StashHighlightWindow = lazy(() => import('@/windows/StashHighlightWindow'));
const CheatsheetWindow = lazy(() => import('@/windows/CheatsheetWindow'));

export type AppRoute =
  | '#/dashboard'
  | '#/overlay'
  | '#/live-search'
  | '#/dock'
  | '#/item-preview'
  | '#/stash-highlight'
  | '#/cheatsheet';

interface RouteEntry {
  hash: AppRoute;
  transparent: boolean;
  component: ComponentType;
}

export const APP_ROUTES: ReadonlyArray<RouteEntry> = [
  { hash: '#/dashboard', transparent: false, component: DashboardWindow },
  { hash: '#/overlay', transparent: true, component: PriceOverlayWindow },
  { hash: '#/live-search', transparent: false, component: LiveSearchWindow },
  { hash: '#/dock', transparent: true, component: IngameDockWindow },
  { hash: '#/item-preview', transparent: true, component: ItemPreviewWindow },
  { hash: '#/stash-highlight', transparent: true, component: StashHighlightWindow },
  { hash: '#/cheatsheet', transparent: false, component: CheatsheetWindow },
];

const ROUTE_MAP = new Map<string, RouteEntry>(APP_ROUTES.map((entry) => [entry.hash, entry]));

export function resolveHashRoute(rawHash: string): AppRoute {
  const normalized = rawHash.trim().toLowerCase();
  if (ROUTE_MAP.has(normalized)) {
    return normalized as AppRoute;
  }
  return '#/dashboard';
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => resolveHashRoute(window.location.hash));
  const language = useAppStore((s) => s.language);
  const hydrateApp = useAppStore((s) => s.hydrateApp);

  useEffect(() => {
    const onHashChange = () => {
      setRoute(resolveHashRoute(window.location.hash));
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  // Hydrate store and subscribe to backend/browser events once on mount.
  useEffect(() => {
    let active = true;
    let unlisten: (() => void) | null = null;

    void hydrateApp();
    void subscribeAppEvents().then((fn) => {
      if (active) {
        unlisten = fn;
      } else {
        fn();
      }
    });

    return () => {
      active = false;
      unlisten?.();
    };
  }, [hydrateApp]);

  const activeEntry = ROUTE_MAP.get(route) ?? APP_ROUTES[0]!;
  const ActiveWindow = activeEntry.component;

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = t('app.tray.tooltip', undefined, language);
  }, [language]);

  useEffect(() => {
    const shouldBeTransparent = activeEntry.transparent && isTauriRuntime();
    document.documentElement.classList.toggle('overlay-transparent', shouldBeTransparent);
    document.body.classList.toggle('overlay-transparent', shouldBeTransparent);
    return () => {
      document.documentElement.classList.remove('overlay-transparent');
      document.body.classList.remove('overlay-transparent');
    };
  }, [activeEntry.transparent]);

  return (
    <Suspense
      fallback={
        activeEntry.transparent ? null : (
          <div className="min-h-screen bg-bg-void text-text-muted flex items-center justify-center text-xs">
            {t('dash.ticker.loading', undefined, language)}
          </div>
        )
      }
    >
      <ActiveWindow />
    </Suspense>
  );
}

export default App;
