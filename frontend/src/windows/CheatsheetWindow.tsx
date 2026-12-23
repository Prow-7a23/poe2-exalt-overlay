import { useEffect, useMemo, useState } from 'react';
import { BookOpen, Keyboard, Pin, Search, X } from 'lucide-react';
import bundledCheatsheets from '@shared/data/cheatsheets.json';
import { t, type LanguageCode } from '@/i18n';
import { RichText } from '@/i18n/RichText';
import { getCheatsheets, hideWindow, setAlwaysOnTop } from '@/ipc/commands';
import type { JsonObject, JsonValue } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { normalizeHexColor } from './windowHelpers';
import { useWindowDrag } from './useWindowDrag';

interface CheatsheetCard {
  id: string;
  tag: string;
  accent: string;
  title: string;
  subtitle: string;
  bullets: string[];
  keywords: string[];
}

type LocalizedTextMap = Partial<Record<LanguageCode, string>>;
type LocalizedListMap = Partial<Record<LanguageCode, string[]>>;

type SheetSectionKey = 'acts' | 'bosses' | 'crafting' | 'glossary' | 'hotkeys';

function pickLocalizedString(raw: unknown, lang: LanguageCode): string {
  if (typeof raw === 'string') return raw;
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
    const map = raw as LocalizedTextMap;
    return map[lang] ?? map.en ?? map.tr ?? map.zh ?? '';
  }
  return '';
}

function pickLocalizedList(raw: unknown, lang: LanguageCode): string[] {
  if (Array.isArray(raw)) {
    return raw.filter((item): item is string => typeof item === 'string');
  }
  if (raw && typeof raw === 'object') {
    const map = raw as LocalizedListMap;
    const picked = map[lang] ?? map.en ?? map.tr ?? map.zh;
    return Array.isArray(picked) ? picked.filter((item): item is string => typeof item === 'string') : [];
  }
  return [];
}

function parseRawCards(rawItems: unknown, lang: LanguageCode): CheatsheetCard[] {
  if (!Array.isArray(rawItems)) return [];
  const cards: CheatsheetCard[] = [];
  for (let i = 0; i < rawItems.length; i += 1) {
    const item = rawItems[i];
    if (!item || typeof item !== 'object' || Array.isArray(item)) continue;
    const obj = item as JsonObject;
    const keywords = Array.isArray(obj['keywords'])
      ? obj['keywords'].filter((k): k is string => typeof k === 'string')
      : [];
    cards.push({
      id: typeof obj['id'] === 'string' ? obj['id'] : `card-${i}`,
      tag: typeof obj['tag'] === 'string' ? obj['tag'] : '',
      accent: normalizeHexColor(typeof obj['accent'] === 'string' ? obj['accent'] : undefined, '#e6b84c'),
      title: pickLocalizedString(obj['title'], lang),
      subtitle: pickLocalizedString(obj['subtitle'], lang),
      bullets: pickLocalizedList(obj['bullets'], lang),
      keywords,
    });
  }
  return cards;
}

function extractSectionsFromPayload(
  payload: JsonValue | unknown,
  lang: LanguageCode,
): Partial<Record<Exclude<SheetSectionKey, 'hotkeys'>, CheatsheetCard[]>> {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return {};
  }
  const root = payload as Record<string, unknown>;
  const sectionsRaw = root['sections'];
  if (!sectionsRaw || typeof sectionsRaw !== 'object' || Array.isArray(sectionsRaw)) {
    return {};
  }
  const sections = sectionsRaw as Record<string, unknown>;
  const out: Partial<Record<Exclude<SheetSectionKey, 'hotkeys'>, CheatsheetCard[]>> = {};

  const acts = parseRawCards(sections['acts'], lang);
  const bosses = parseRawCards(sections['bosses'], lang);
  const crafting = parseRawCards(sections['crafting'], lang);
  const glossary = parseRawCards(sections['glossary'], lang);

  if (acts.length > 0) out.acts = acts;
  if (bosses.length > 0) out.bosses = bosses;
  if (crafting.length > 0) out.crafting = crafting;
  if (glossary.length > 0) out.glossary = glossary;
  return out;
}

export function CheatsheetWindow() {
  const language = useAppStore((s) => s.language);
  const config = useAppStore((s) => s.config);

  const sheetDrag = useWindowDrag('cheatsheet');
  const [pinned, setPinned] = useState(true);
  const [activeTab, setActiveTab] = useState<SheetSectionKey>('acts');
  const [query, setQuery] = useState('');
  const [remoteData, setRemoteData] = useState<JsonValue | null>(null);

  useEffect(() => {
    let active = true;
    void getCheatsheets()
      .then((data) => {
        if (active) setRemoteData(data);
      })
      .catch(() => {
        if (active) setRemoteData(null);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        void hideWindow('cheatsheet');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const parsedSections = useMemo(() => {
    const fromRemote = extractSectionsFromPayload(remoteData, language);
    const hasRealRemote =
      (fromRemote.acts?.length ?? 0) > 0 ||
      (fromRemote.bosses?.length ?? 0) > 0 ||
      (fromRemote.crafting?.length ?? 0) > 0 ||
      (fromRemote.glossary?.length ?? 0) > 0;

    if (hasRealRemote) {
      return fromRemote;
    }
    return extractSectionsFromPayload(bundledCheatsheets, language);
  }, [remoteData, language]);

  const hotkeyCards = useMemo<CheatsheetCard[]>(
    () => [
      {
        id: 'hk-core',
        tag: 'HOTKEYS',
        accent: '#f3ca63',
        title: t('app.tray.tooltip'),
        subtitle: t('dash.set.win_note'),
        bullets: [
          `<b>${config?.hotkey_price_check || 'Ctrl+D'}</b> — ${t('app.tray.clip').replace(/:\s*$/, '')}`,
          `<b>${config?.hotkey_open_trade || 'Ctrl+Shift+D'}</b> — ${t('dash.set.lbl.hk_trade').replace(/:\s*$/, '')}`,
          `<b>${config?.hotkey_quick_search || 'Ctrl+Space'}</b> — ${t('app.tray.quick').replace(/:\s*$/, '')}`,
          `<b>${config?.hotkey_toggle_dashboard || 'F9'}</b> — ${t('dash.set.lbl.hk_dash').replace(/:\s*$/, '')}`,
          `<b>${config?.hotkey_hideout || 'F5'}</b> — ${t('dash.set.lbl.hk_hideout').replace(/:\s*$/, '')}`,
        ],
        keywords: ['hotkey', 'shortcut', 'ctrl', 'f5', 'f9', 'kısayol', '快捷键'],
      },
      {
        id: 'hk-overlay',
        tag: 'OVERLAY',
        accent: '#60a5fa',
        title: t('overlay.tab.price'),
        subtitle: t('overlay.listings.hdr'),
        bullets: [
          `<b>Esc</b> — ${t('overlay.close_tip')}`,
          `<b>↑ / ↓ / Enter</b> — ${t('dash.mkt.ph')}`,
        ],
        keywords: ['esc', 'close', 'overlay', 'preview', 'navigation'],
      },
    ],
    [config],
  );

  const cardsForTab = useMemo<CheatsheetCard[]>(() => {
    if (activeTab === 'hotkeys') return hotkeyCards;
    return parsedSections[activeTab] ?? [];
  }, [activeTab, hotkeyCards, parsedSections]);

  const filteredCards = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return cardsForTab;
    return cardsForTab.filter((card) => {
      if (card.title.toLowerCase().includes(q)) return true;
      if (card.subtitle.toLowerCase().includes(q)) return true;
      if (card.tag.toLowerCase().includes(q)) return true;
      if (card.bullets.some((b) => b.toLowerCase().includes(q))) return true;
      if (card.keywords.some((k) => k.toLowerCase().includes(q))) return true;
      return false;
    });
  }, [cardsForTab, query]);

  const handleTogglePin = () => {
    const next = !pinned;
    setPinned(next);
    void setAlwaysOnTop('cheatsheet', next).catch(() => undefined);
  };

  const tabs: ReadonlyArray<{ key: SheetSectionKey; label: string; count: number }> = [
    { key: 'acts', label: t('cs.tab.acts'), count: parsedSections.acts?.length ?? 0 },
    { key: 'bosses', label: t('cs.tab.bosses'), count: parsedSections.bosses?.length ?? 0 },
    { key: 'crafting', label: t('cs.tab.crafting'), count: parsedSections.crafting?.length ?? 0 },
    { key: 'glossary', label: t('cs.tab.glossary'), count: parsedSections.glossary?.length ?? 0 },
    { key: 'hotkeys', label: 'Hotkeys', count: hotkeyCards.length },
  ];

  return (
    <div className="h-screen w-full flex flex-col bg-bg-void text-text-primary overflow-hidden">
      {/* Draggable Header */}
      <header className="shrink-0 flex items-center justify-between gap-2 px-3.5 py-2 bg-bg-header border-b border-border-gold-dim select-none">
        <div
          data-drag-handle="cheatsheet"
          onPointerDown={sheetDrag.onPointerDown}
          className="flex-1 flex items-center gap-2 min-w-0 cursor-grab active:cursor-grabbing"
        >
          <BookOpen size={15} className="text-gold-bright shrink-0 pointer-events-none" />
          <h1 className="text-xs font-bold tracking-wide text-gold-bright truncate pointer-events-none">
            {t('cs.title')}
          </h1>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            aria-pressed={pinned}
            onClick={handleTogglePin}
            title={t('live.btn.pin')}
            className={`h-6 w-6 rounded border inline-flex items-center justify-center cursor-pointer transition-colors ${
              pinned
                ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary'
            }`}
          >
            <Pin size={12} />
          </button>

          <button
            type="button"
            aria-label={t('overlay.close_tip')}
            title={t('overlay.close_tip')}
            onClick={() => void hideWindow('cheatsheet')}
            className="h-6 w-6 rounded border border-border-default bg-bg-chip text-text-muted hover:text-status-error-text hover:bg-status-error-bg hover:border-status-error-border inline-flex items-center justify-center cursor-pointer"
          >
            <X size={13} />
          </button>
        </div>
      </header>

      {/* Search + Tabs */}
      <div className="shrink-0 px-3.5 py-2.5 bg-bg-overlay border-b border-border-subtle space-y-2">
        <div className="relative">
          <Search
            size={13}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted"
          />
          <input
            type="text"
            value={query}
            placeholder={t('cs.search_ph')}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full h-7 pl-8 pr-7 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
          {query ? (
            <button
              type="button"
              aria-label={t('live.flt.clear_flt')}
              onClick={() => setQuery('')}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 text-text-muted hover:text-text-primary cursor-pointer"
            >
              <X size={12} />
            </button>
          ) : null}
        </div>

        <nav className="flex flex-wrap items-center gap-1">
          {tabs.map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`h-6 px-2.5 rounded-md border text-[11px] font-semibold cursor-pointer transition-colors inline-flex items-center gap-1.5 ${
                  active
                    ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                    : 'bg-bg-chip border-border-default text-text-chip hover:text-text-primary hover:bg-bg-elevated'
                }`}
              >
                {tab.key === 'hotkeys' ? <Keyboard size={11} /> : null}
                <span>{tab.label}</span>
                <span className="text-[9px] text-text-muted tabular-nums">{tab.count}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Scrollable Sheet Cards */}
      <div className="flex-1 min-h-0 overflow-y-auto p-3.5">
        {filteredCards.length === 0 ? (
          <div className="py-12 text-center text-xs text-text-muted">
            {t('trade.no_listings')}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {filteredCards.map((card) => (
              <article
                key={card.id}
                className="rounded-lg border border-border-default bg-bg-card p-3 space-y-2 flex flex-col"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-xs font-bold text-text-primary leading-snug">
                      {card.title}
                    </h2>
                    {card.subtitle ? (
                      <p className="text-[10px] text-text-muted mt-0.5 leading-snug">
                        {card.subtitle}
                      </p>
                    ) : null}
                  </div>
                  {card.tag ? (
                    <span
                      style={{
                        borderColor: card.accent,
                        color: card.accent,
                      }}
                      className="shrink-0 px-1.5 py-0.5 rounded border bg-bg-void/60 text-[9px] font-extrabold uppercase tracking-wide whitespace-nowrap"
                    >
                      {card.tag}
                    </span>
                  ) : null}
                </div>

                {card.bullets.length > 0 ? (
                  <ul className="space-y-1 text-[11px] text-text-secondary leading-relaxed list-disc pl-4">
                    {card.bullets.map((bullet, idx) => (
                      <li key={idx}>
                        <RichText text={bullet} />
                      </li>
                    ))}
                  </ul>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default CheatsheetWindow;
