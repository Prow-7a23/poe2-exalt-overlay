import { create } from 'zustand';
import {
  DEFAULT_LANGUAGE,
  normalizeLanguage,
  setLanguage as setI18nLanguage,
  type LanguageCode,
} from '@/i18n';
import {
  buildGetProfile,
  equippedList,
  fetchCurrencyRates,
  fetchEconomyQuotes,
  fetchLeagues,
  getAppInfo,
  getConfig,
  liveListWatches,
  resetUiLayout,
  saveConfig,
  sessionGetSnapshot,
  setLanguage as setBackendLanguage,
} from '@/ipc/commands';
import { listenEvents, type UnlistenFn } from '@/ipc/events';
import type {
  AppInfo,
  AppModalKind,
  BuildProfile,
  ConfigResponse,
  CurrencyRates,
  EconomyQuote,
  ItemPreviewUpdateEvent,
  JsonValue,
  LeagueInfo,
  LiveHitRecord,
  LiveStatusEvent,
  LiveWatchState,
  ParsedItem,
  PriceCheckResponse,
  SessionSnapshot,
  StashOverlayUpdateEvent,
  ToastKind,
  UpdateCheckResult,
  UpdateInfo,
} from '@/ipc/types';

const MAX_LIVE_HITS = 500;
const MAX_TAB_INDEX = 10;
const LAYOUT_SAVE_DEBOUNCE_MS = 280;

export interface ToastState {
  id: number;
  message: string;
  kind: ToastKind;
}

export interface AppStoreState {
  appInfo: AppInfo | null;
  config: ConfigResponse | null;
  language: LanguageCode;
  rates: CurrencyRates | null;
  quotes: EconomyQuote[];
  leagues: LeagueInfo[];
  activeTab: number;
  activeModal: AppModalKind;
  priceCheck: PriceCheckResponse | null;
  liveWatches: LiveWatchState[];
  liveHits: LiveHitRecord[];
  liveStatuses: Record<string, LiveStatusEvent>;
  sessionSnapshot: SessionSnapshot | null;
  equippedGear: Array<[string, ParsedItem]>;
  buildProfile: BuildProfile | null;
  updateInfo: UpdateInfo | null;
  updateStatus: UpdateCheckResult | null;
  itemPreview: ItemPreviewUpdateEvent | null;
  stashOverlay: StashOverlayUpdateEvent | null;
  unreadLiveHits: number;
  toast: ToastState | null;
  uiLayout: Record<string, JsonValue>;
  isHydrated: boolean;
  isHydrating: boolean;
  isRefreshingMarket: boolean;

  setConfig: (config: ConfigResponse) => void;
  setActiveTab: (tab: number) => void;
  setActiveModal: (modal: AppModalKind) => void;
  setPriceCheck: (resp: PriceCheckResponse | null) => void;
  setLiveWatches: (watches: LiveWatchState[]) => void;
  pushLiveHits: (hits: LiveHitRecord[], incrementUnread?: boolean) => void;
  clearLiveHitsLocal: () => void;
  markLiveHitsRead: () => void;
  setLiveStatus: (status: LiveStatusEvent) => void;
  setSessionSnapshot: (snapshot: SessionSnapshot | null) => void;
  setEquippedGear: (items: Array<[string, ParsedItem]>) => void;
  setBuildProfile: (profile: BuildProfile | null) => void;
  setUpdateInfo: (info: UpdateInfo | null) => void;
  setUpdateStatus: (status: UpdateCheckResult | null) => void;
  setItemPreview: (preview: ItemPreviewUpdateEvent | null) => void;
  setStashOverlay: (overlay: StashOverlayUpdateEvent | null) => void;
  showToast: (message: string, kind?: ToastKind, durationMs?: number) => void;
  clearToast: () => void;
  getLayoutValue: <T extends JsonValue = JsonValue>(key: string, fallback: T) => T;
  setLayoutValue: (key: string, value: JsonValue) => void;
  resetLayout: () => Promise<void>;
  setLanguageLocal: (lang: LanguageCode | string) => LanguageCode;
  setLanguageAndPersist: (lang: LanguageCode | string) => Promise<LanguageCode>;
  refreshMarket: (forceRefresh?: boolean, includeAll?: boolean) => Promise<void>;
  hydrateApp: () => Promise<void>;
}

let toastTimer: ReturnType<typeof setTimeout> | null = null;
let toastSeq = 0;
let layoutSaveTimer: ReturnType<typeof setTimeout> | null = null;

function clampTab(tab: number): number {
  if (!Number.isFinite(tab)) return 0;
  return Math.max(0, Math.min(MAX_TAB_INDEX, Math.trunc(tab)));
}

function scheduleLayoutPersist(getLayout: () => Record<string, JsonValue>, onSaved: (cfg: ConfigResponse) => void): void {
  if (layoutSaveTimer !== null) {
    clearTimeout(layoutSaveTimer);
  }
  layoutSaveTimer = setTimeout(() => {
    layoutSaveTimer = null;
    const snapshot = { ...getLayout() };
    void saveConfig({ ui_layout: snapshot })
      .then((updated) => {
        onSaved(updated);
      })
      .catch(() => {
        // Persistence errors must not disrupt interactive resizing.
      });
  }, LAYOUT_SAVE_DEBOUNCE_MS);
}

export const useAppStore = create<AppStoreState>((set, get) => ({
  appInfo: null,
  config: null,
  language: DEFAULT_LANGUAGE,
  rates: null,
  quotes: [],
  leagues: [],
  activeTab: 0,
  activeModal: null,
  priceCheck: null,
  liveWatches: [],
  liveHits: [],
  liveStatuses: {},
  sessionSnapshot: null,
  equippedGear: [],
  buildProfile: null,
  updateInfo: null,
  updateStatus: null,
  itemPreview: null,
  stashOverlay: null,
  unreadLiveHits: 0,
  toast: null,
  uiLayout: {},
  isHydrated: false,
  isHydrating: false,
  isRefreshingMarket: false,

  setConfig: (config) => {
    const lang = setI18nLanguage(config.language);
    set({
      config,
      language: lang,
      uiLayout: config.ui_layout ?? {},
    });
  },

  setActiveTab: (tab) => set({ activeTab: clampTab(tab) }),

  setActiveModal: (modal) => set({ activeModal: modal }),

  setPriceCheck: (resp) => set({ priceCheck: resp }),

  setLiveWatches: (watches) => set({ liveWatches: watches }),

  pushLiveHits: (hits, incrementUnread = true) => {
    if (hits.length === 0) return;
    set((state) => {
      const seen = new Set(state.liveHits.map((h) => `${h.watch_id}:${h.listing.listing_id}`));
      const fresh: LiveHitRecord[] = [];
      for (const hit of hits) {
        const key = `${hit.watch_id}:${hit.listing.listing_id}`;
        if (!seen.has(key)) {
          seen.add(key);
          fresh.push(hit);
        }
      }
      if (fresh.length === 0) return state;
      const merged = [...fresh, ...state.liveHits].slice(0, MAX_LIVE_HITS);
      return {
        liveHits: merged,
        unreadLiveHits: incrementUnread ? state.unreadLiveHits + fresh.length : state.unreadLiveHits,
      };
    });
  },

  clearLiveHitsLocal: () => set({ liveHits: [], unreadLiveHits: 0 }),

  markLiveHitsRead: () => set({ unreadLiveHits: 0 }),

  setLiveStatus: (status) =>
    set((state) => ({
      liveStatuses: {
        ...state.liveStatuses,
        [status.watch_id]: status,
      },
    })),

  setSessionSnapshot: (snapshot) => set({ sessionSnapshot: snapshot }),

  setEquippedGear: (items) => set({ equippedGear: items }),

  setBuildProfile: (profile) => set({ buildProfile: profile }),

  setUpdateInfo: (info) => set({ updateInfo: info }),

  setUpdateStatus: (status) =>
    set({
      updateStatus: status,
      updateInfo:
        status?.status === 'update_available'
          ? status.info
          : status?.status === 'up_to_date'
            ? null
            : get().updateInfo,
    }),

  setItemPreview: (preview) => set({ itemPreview: preview }),

  setStashOverlay: (overlay) => set({ stashOverlay: overlay }),

  showToast: (message, kind = 'info', durationMs = 3600) => {
    if (toastTimer !== null) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    toastSeq += 1;
    const id = toastSeq;
    set({ toast: { id, message, kind } });
    if (durationMs > 0) {
      toastTimer = setTimeout(() => {
        if (get().toast?.id === id) {
          set({ toast: null });
        }
        toastTimer = null;
      }, durationMs);
    }
  },

  clearToast: () => {
    if (toastTimer !== null) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    set({ toast: null });
  },

  getLayoutValue: <T extends JsonValue = JsonValue>(key: string, fallback: T): T => {
    const val = get().uiLayout[key];
    return val === undefined ? fallback : (val as T);
  },

  setLayoutValue: (key, value) => {
    set((state) => ({
      uiLayout: {
        ...state.uiLayout,
        [key]: value,
      },
    }));
    scheduleLayoutPersist(
      () => get().uiLayout,
      (updated) => {
        set({ config: updated });
      },
    );
  },

  resetLayout: async () => {
    if (layoutSaveTimer !== null) {
      clearTimeout(layoutSaveTimer);
      layoutSaveTimer = null;
    }
    await resetUiLayout();
    set((state) => ({
      uiLayout: {},
      config: state.config ? { ...state.config, ui_layout: {} } : state.config,
    }));
  },

  setLanguageLocal: (lang) => {
    const norm = setI18nLanguage(normalizeLanguage(lang));
    if (typeof document !== 'undefined') {
      document.documentElement.lang = norm;
    }
    set((state) => ({
      language: norm,
      config: state.config ? { ...state.config, language: norm } : state.config,
    }));
    return norm;
  },

  setLanguageAndPersist: async (lang) => {
    const norm = get().setLanguageLocal(lang);
    try {
      const saved = await setBackendLanguage(norm);
      const confirmed = get().setLanguageLocal(saved);
      return confirmed;
    } catch {
      return norm;
    }
  },

  refreshMarket: async (forceRefresh = false, includeAll = false) => {
    if (get().isRefreshingMarket) return;
    set({ isRefreshingMarket: true });
    try {
      const league = get().config?.league;
      const [rates, quotes, leagues] = await Promise.all([
        fetchCurrencyRates(league, forceRefresh),
        fetchEconomyQuotes(league, includeAll, forceRefresh),
        fetchLeagues(forceRefresh),
      ]);
      set({ rates, quotes, leagues });
    } finally {
      set({ isRefreshingMarket: false });
    }
  },

  hydrateApp: async () => {
    if (get().isHydrating) return;
    set({ isHydrating: true });
    try {
      const [appInfo, config] = await Promise.all([getAppInfo(), getConfig()]);
      const lang = setI18nLanguage(config.language || appInfo.language || DEFAULT_LANGUAGE);
      if (typeof document !== 'undefined') {
        document.documentElement.lang = lang;
      }

      const shouldShowWhatsNew =
        config.show_whats_new &&
        Boolean(appInfo.updated_from || (config.last_seen_version && config.last_seen_version !== appInfo.version));

      set({
        appInfo,
        config,
        language: lang,
        uiLayout: config.ui_layout ?? {},
        activeModal: shouldShowWhatsNew ? 'whats-new' : get().activeModal,
      });

      const [ratesRes, quotesRes, leaguesRes, gearRes, buildRes, watchesRes, sessionRes] =
        await Promise.allSettled([
          fetchCurrencyRates(config.league, false),
          fetchEconomyQuotes(config.league, false, false),
          fetchLeagues(false),
          equippedList(),
          buildGetProfile(),
          liveListWatches(),
          sessionGetSnapshot(),
        ]);

      set({
        rates: ratesRes.status === 'fulfilled' ? ratesRes.value : get().rates,
        quotes: quotesRes.status === 'fulfilled' ? quotesRes.value : get().quotes,
        leagues: leaguesRes.status === 'fulfilled' ? leaguesRes.value : get().leagues,
        equippedGear: gearRes.status === 'fulfilled' ? gearRes.value : get().equippedGear,
        buildProfile: buildRes.status === 'fulfilled' ? buildRes.value : get().buildProfile,
        liveWatches: watchesRes.status === 'fulfilled' ? watchesRes.value : get().liveWatches,
        sessionSnapshot: sessionRes.status === 'fulfilled' ? sessionRes.value : get().sessionSnapshot,
        isHydrated: true,
      });
    } finally {
      set({ isHydrating: false });
    }
  },
}));

/** Convenience standalone toast trigger using the global store. */
export function showToast(message: string, kind: ToastKind = 'info', durationMs = 3600): void {
  useAppStore.getState().showToast(message, kind, durationMs);
}

/** Convenience standalone toast clearer using the global store. */
export function clearToast(): void {
  useAppStore.getState().clearToast();
}

/** Subscribe the Zustand store to all relevant Tauri / browser fallback events. */
export async function subscribeAppEvents(): Promise<UnlistenFn> {
  return listenEvents({
    'price-check-result': (resp) => {
      useAppStore.getState().setPriceCheck(resp);
    },
    'live-hit': (hits) => {
      useAppStore.getState().pushLiveHits(hits, true);
    },
    'live-status': (status) => {
      useAppStore.getState().setLiveStatus(status);
    },
    'session-tick': (snapshot) => {
      useAppStore.getState().setSessionSnapshot(snapshot);
    },
    'config-updated': (config) => {
      useAppStore.getState().setConfig(config);
    },
    'language-changed': ({ language }) => {
      useAppStore.getState().setLanguageLocal(language);
    },
    'market-refreshed': () => {
      void useAppStore.getState().refreshMarket(false, false);
    },
    'update-available': (info) => {
      useAppStore.getState().setUpdateInfo(info);
    },
    'update-status': (status) => {
      useAppStore.getState().setUpdateStatus(status);
    },
    'navigate-tab': (payload) => {
      const target =
        typeof payload.index === 'number'
          ? payload.index
          : typeof payload.tab === 'number'
            ? payload.tab
            : null;
      if (target !== null) {
        useAppStore.getState().setActiveTab(target);
      }
    },
    'open-modal': ({ modal }) => {
      useAppStore.getState().setActiveModal(modal);
    },
    'item-preview-update': (preview) => {
      useAppStore.getState().setItemPreview(preview);
    },
    'stash-overlay-update': (overlay) => {
      useAppStore.getState().setStashOverlay(overlay);
    },
  });
}
