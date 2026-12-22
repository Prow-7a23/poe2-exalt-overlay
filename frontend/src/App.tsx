import { useEffect, useState } from 'react';
import {
  BookOpen,
  Crosshair,
  Eye,
  Grid2x2,
  LayoutDashboard,
  PanelBottom,
  Radio,
  type LucideIcon,
} from 'lucide-react';
import {
  DEFAULT_LANGUAGE,
  SUPPORTED_LANGUAGES,
  setLanguage,
  t,
  type LanguageCode,
} from '@/i18n';

export type AppRoute =
  | '#/dashboard'
  | '#/overlay'
  | '#/live-search'
  | '#/dock'
  | '#/item-preview'
  | '#/stash-highlight'
  | '#/cheatsheet';

interface RouteMeta {
  hash: AppRoute;
  label: string;
  description: string;
  icon: LucideIcon;
}

export const APP_ROUTES: ReadonlyArray<RouteMeta> = [
  {
    hash: '#/dashboard',
    label: 'Dashboard',
    description: 'Market explorer, shop auditor, upgrades, craft advisor, and settings.',
    icon: LayoutDashboard,
  },
  {
    hash: '#/overlay',
    label: 'Overlay',
    description: 'In-game price check overlay and filter studio.',
    icon: Crosshair,
  },
  {
    hash: '#/live-search',
    label: 'Live Search',
    description: 'Real-time trade stream watcher and alert feed.',
    icon: Radio,
  },
  {
    hash: '#/dock',
    label: 'Dock',
    description: 'Compact in-game command bar and live status dock.',
    icon: PanelBottom,
  },
  {
    hash: '#/item-preview',
    label: 'Item Preview',
    description: 'PoE 2 trade-style hover item tooltip window.',
    icon: Eye,
  },
  {
    hash: '#/stash-highlight',
    label: 'Stash Highlight',
    description: 'Transparent stash grid overlay for matched slots.',
    icon: Grid2x2,
  },
  {
    hash: '#/cheatsheet',
    label: 'Cheatsheet',
    description: 'Quick-reference mechanics, mods, and crafting cheatsheet.',
    icon: BookOpen,
  },
];

const ROUTE_SET = new Set<string>(APP_ROUTES.map((r) => r.hash));

function resolveHashRoute(rawHash: string): AppRoute {
  const normalized = rawHash.trim().toLowerCase();
  if (ROUTE_SET.has(normalized)) {
    return normalized as AppRoute;
  }
  return '#/dashboard';
}

function ExaltEmblem({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <defs>
        <linearGradient id="exalt-medallion" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#1E2331" />
          <stop offset="100%" stopColor="#0C0E14" />
        </linearGradient>
        <linearGradient id="exalt-diamond" x1="14" y1="14" x2="50" y2="50" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFE394" />
          <stop offset="55%" stopColor="#E6B84C" />
          <stop offset="100%" stopColor="#9C7221" />
        </linearGradient>
      </defs>
      <circle cx="32" cy="32" r="27" fill="url(#exalt-medallion)" stroke="#E6B84C" strokeWidth="3.2" />
      <polygon
        points="32,14 47.8,32 32,50 16.2,32"
        fill="url(#exalt-diamond)"
        stroke="#FFF0BF"
        strokeWidth="1.3"
      />
      <circle cx="32" cy="32" r="5" fill="#141822" />
    </svg>
  );
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => resolveHashRoute(window.location.hash));
  const [lang, setLang] = useState<LanguageCode>(DEFAULT_LANGUAGE);

  useEffect(() => {
    const onHashChange = () => {
      setRoute(resolveHashRoute(window.location.hash));
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const appTitle = t('app.tray.tooltip', undefined, lang);

  useEffect(() => {
    document.title = appTitle;
    document.documentElement.lang = lang;
  }, [appTitle, lang]);

  const handleLanguageChange = (nextLang: LanguageCode) => {
    const normalized = setLanguage(nextLang);
    setLang(normalized);
  };

  const activeRoute = APP_ROUTES.find((item) => item.hash === route) ?? APP_ROUTES[0]!;
  const ActiveIcon = activeRoute.icon;

  return (
    <div className="min-h-screen bg-bg-void text-text-primary flex flex-col">
      <header className="bg-bg-overlay border-b border-border-gold-dim px-5 py-3 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <ExaltEmblem size={28} />
          <div className="min-w-0">
            <h1 className="text-sm font-bold tracking-wide text-gold-bright truncate">
              {appTitle}
            </h1>
            <p className="text-[11px] text-text-muted font-mono truncate">{activeRoute.hash}</p>
          </div>
        </div>

        <nav aria-label="Language" className="flex items-center gap-1 bg-bg-mode border border-border-default rounded p-0.5">
          {SUPPORTED_LANGUAGES.map((entry) => {
            const active = entry.code === lang;
            return (
              <button
                key={entry.code}
                type="button"
                id={`lang-btn-${entry.code}`}
                onClick={() => handleLanguageChange(entry.code)}
                className={
                  active
                    ? 'px-2.5 py-1 rounded text-[11px] font-bold bg-gold-chip-bg border border-border-gold-focus text-gold-light cursor-pointer transition-colors'
                    : 'px-2.5 py-1 rounded text-[11px] font-semibold border border-transparent text-text-muted hover:text-text-primary hover:bg-bg-card cursor-pointer transition-colors'
                }
              >
                {entry.code.toUpperCase()}
              </button>
            );
          })}
        </nav>
      </header>

      <nav
        aria-label="Routes"
        className="bg-bg-base border-b border-border-subtle px-5 py-2 flex items-center gap-1.5 overflow-x-auto"
      >
        {APP_ROUTES.map((item) => {
          const Icon = item.icon;
          const active = item.hash === activeRoute.hash;
          return (
            <a
              key={item.hash}
              id={`route-link-${item.hash.slice(2)}`}
              href={item.hash}
              onClick={() => setRoute(item.hash)}
              className={
                active
                  ? 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border-gold-focus bg-gold-chip-bg text-gold-light text-[11px] font-semibold whitespace-nowrap transition-colors'
                  : 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border-default bg-bg-chip text-text-chip text-[11px] font-medium whitespace-nowrap hover:border-border-hover hover:text-text-primary hover:bg-bg-elevated transition-colors'
              }
            >
              <Icon size={13} strokeWidth={2} />
              <span>{item.label}</span>
            </a>
          );
        })}
      </nav>

      <main className="flex-1 p-6 flex items-center justify-center">
        <section className="w-full max-w-2xl bg-bg-gold-card border border-border-gold rounded-lg p-6">
          <div className="flex items-start gap-4">
            <div className="p-2.5 rounded-md bg-bg-overlay border border-border-gold-dim text-gold-bright">
              <ActiveIcon size={20} strokeWidth={1.8} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 mb-1.5">
                <h2 className="text-base font-bold text-text-primary">{activeRoute.label}</h2>
                <span className="px-2 py-0.5 rounded bg-gold-bg border border-border-gold-pill text-gold-bright font-mono text-[11px]">
                  {activeRoute.hash}
                </span>
              </div>
              <p className="text-xs text-text-secondary leading-relaxed">{activeRoute.description}</p>
            </div>
          </div>

          <div className="mt-5 pt-4 border-t border-border-subtle flex flex-wrap items-center justify-between gap-3 text-[11px]">
            <span className="text-text-muted">
              Locale: <span className="font-mono text-text-secondary">{lang}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-status-success-bg border border-status-success-border text-status-success-text font-semibold tabular-nums">
              {APP_ROUTES.length} routes ready
            </span>
          </div>
        </section>
      </main>
    </div>
  );
}
