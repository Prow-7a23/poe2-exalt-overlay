import type {
  CurrencyRates,
  ParsedItem,
  TradeActionResult,
  TradeListing,
  WatchStatus,
} from '@/ipc/types';
import {
  copyText,
  openExternalUrl,
  tradeTravelHideout,
  tradeWhisper,
} from '@/ipc/commands';
import { t } from '@/i18n';

export interface WindowRarityStyle {
  border: string;
  headerBg: string;
  titleText: string;
  badgeBg: string;
}

export function getRarityStyle(rarity: string): WindowRarityStyle {
  switch (rarity.trim().toLowerCase()) {
    case 'magic':
      return {
        border: 'border-rarity-magic-border',
        headerBg: 'bg-rarity-magic-bg',
        titleText: 'text-rarity-magic',
        badgeBg: 'bg-rarity-magic-bg/70 border-rarity-magic-border text-rarity-magic',
      };
    case 'rare':
      return {
        border: 'border-rarity-rare-border',
        headerBg: 'bg-rarity-rare-bg',
        titleText: 'text-rarity-rare',
        badgeBg: 'bg-rarity-rare-bg/70 border-rarity-rare-border text-rarity-rare',
      };
    case 'unique':
      return {
        border: 'border-rarity-unique-border',
        headerBg: 'bg-rarity-unique-bg',
        titleText: 'text-rarity-unique',
        badgeBg: 'bg-rarity-unique-bg/70 border-rarity-unique-border text-rarity-unique',
      };
    case 'currency':
      return {
        border: 'border-rarity-currency-border',
        headerBg: 'bg-rarity-currency-bg',
        titleText: 'text-rarity-currency',
        badgeBg: 'bg-rarity-currency-bg/70 border-rarity-currency-border text-rarity-currency',
      };
    case 'gem':
      return {
        border: 'border-rarity-gem-border',
        headerBg: 'bg-rarity-gem-bg',
        titleText: 'text-rarity-gem',
        badgeBg: 'bg-rarity-gem-bg/70 border-rarity-gem-border text-rarity-gem',
      };
    default:
      return {
        border: 'border-rarity-normal-border',
        headerBg: 'bg-rarity-normal-bg',
        titleText: 'text-rarity-normal',
        badgeBg: 'bg-rarity-normal-bg/70 border-rarity-normal-border text-rarity-normal',
      };
  }
}

export function formatExValue(val: number | null | undefined, suffix = 'Ex'): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  const formatted = abs >= 100 ? val.toFixed(0) : abs >= 10 ? val.toFixed(1) : val.toFixed(2);
  return suffix ? `${formatted} ${suffix}` : formatted;
}

export function formatDivValue(val: number | null | undefined, suffix = 'Div'): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  const formatted = abs >= 10 ? val.toFixed(1) : abs >= 1 ? val.toFixed(2) : val.toFixed(3);
  return suffix ? `${formatted} ${suffix}` : formatted;
}

export function formatListingPrice(listing: TradeListing): string {
  const amt = listing.original_amount;
  const cur = listing.original_currency || 'exalted';
  const shortCur =
    cur.toLowerCase().startsWith('div')
      ? 'Div'
      : cur.toLowerCase().startsWith('chao')
        ? 'Chaos'
        : cur.toLowerCase().startsWith('ex')
          ? 'Ex'
          : cur;
  const amtStr = Number.isInteger(amt) ? String(amt) : amt.toFixed(1);
  return `${amtStr} ${shortCur}`;
}

export function formatDurationClock(totalSeconds: number): string {
  const secs = Math.max(0, Math.floor(Number.isFinite(totalSeconds) ? totalSeconds : 0));
  const h = Math.floor(secs / 3600);
  const m = Math.floor((secs % 3600) / 60);
  const s = secs % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function formatUnixClock(unixSeconds: number): string {
  if (!Number.isFinite(unixSeconds) || unixSeconds <= 0) return '—';
  const d = new Date(unixSeconds > 1e12 ? unixSeconds : unixSeconds * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '—';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${Math.round(bytes)} B`;
}

export function getItemDisplayName(item: ParsedItem | null | undefined): string {
  if (!item) return t('overlay.item_fallback');
  return item.name || item.base_type || item.item_class || t('overlay.item_fallback');
}

export function buildBuyoutNote(exaltedValue: number, rates: CurrencyRates | null): {
  note: string;
  short: string;
} {
  const divRate = rates?.exalted_per_divine ?? 0;
  if (divRate > 0 && exaltedValue >= divRate * 0.9) {
    const divVal = exaltedValue / divRate;
    const rounded = divVal >= 10 ? Math.round(divVal) : Math.round(divVal * 10) / 10;
    return {
      note: `~b/o ${rounded} divine`,
      short: `${rounded} Div`,
    };
  }
  const roundedEx = exaltedValue >= 10 ? Math.round(exaltedValue) : Math.max(0.5, Math.round(exaltedValue * 2) / 2);
  return {
    note: `~b/o ${roundedEx} exalted`,
    short: `${roundedEx} Ex`,
  };
}

export function normalizeHexColor(raw: string | undefined, fallback = '#e6b84c'): string {
  if (!raw) return fallback;
  return /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(raw.trim()) ? raw.trim() : fallback;
}

export interface WatchStatusPresentation {
  dotClass: string;
  textClass: string;
  badgeClass: string;
  label: string;
  stateKey: 'connected' | 'auth' | 'reconnecting' | 'error' | 'stopped';
}

export function resolveWatchStatus(
  status: WatchStatus,
  eventStatus?: string,
  connected = false,
  authOk = false,
): WatchStatusPresentation {
  if (eventStatus === 'error' || eventStatus === 'fetch_error') {
    return {
      dotClass: 'bg-status-error',
      textClass: 'text-status-error-text',
      badgeClass: 'bg-status-error-bg border-status-error-border text-status-error-text',
      label: t('live.status.error'),
      stateKey: 'error',
    };
  }
  if (eventStatus === 'disconnected') {
    return {
      dotClass: 'bg-status-warning animate-pulse',
      textClass: 'text-status-warning-text',
      badgeClass: 'bg-status-warning-bg border-status-warning-border text-status-warning-text',
      label: t('live.status.connecting'),
      stateKey: 'reconnecting',
    };
  }
  if (typeof status === 'object' && status !== null && 'Error' in status) {
    return {
      dotClass: 'bg-status-error',
      textClass: 'text-status-error-text',
      badgeClass: 'bg-status-error-bg border-status-error-border text-status-error-text',
      label: status.Error ? `${t('live.status.error')}: ${status.Error}` : t('live.status.error'),
      stateKey: 'error',
    };
  }
  if (status === 'Live' || (connected && authOk) || eventStatus === 'connected') {
    return {
      dotClass: 'bg-status-success shadow-[0_0_6px_rgba(61,220,132,0.8)]',
      textClass: 'text-status-success-text',
      badgeClass: 'bg-status-success-bg border-status-success-border text-status-success-text',
      label: t('live.status.live'),
      stateKey: 'connected',
    };
  }
  if (status === 'Authenticating' || eventStatus === 'auth') {
    return {
      dotClass: 'bg-status-info animate-pulse',
      textClass: 'text-status-info-text',
      badgeClass: 'bg-status-info-bg border-status-info text-status-info-text',
      label: t('live.status.authenticating'),
      stateKey: 'auth',
    };
  }
  if (status === 'Connecting') {
    return {
      dotClass: 'bg-status-warning animate-pulse',
      textClass: 'text-status-warning-text',
      badgeClass: 'bg-status-warning-bg border-status-warning-border text-status-warning-text',
      label: t('live.status.connecting'),
      stateKey: 'reconnecting',
    };
  }
  if (status === 'NoSess') {
    return {
      dotClass: 'bg-status-danger',
      textClass: 'text-status-danger-text',
      badgeClass: 'bg-status-danger-bg border-status-danger text-status-danger-text',
      label: t('live.status.no_sess'),
      stateKey: 'error',
    };
  }
  if (status === 'Http401' || status === 'Http403') {
    return {
      dotClass: 'bg-status-error',
      textClass: 'text-status-error-text',
      badgeClass: 'bg-status-error-bg border-status-error-border text-status-error-text',
      label: status === 'Http401' ? 'HTTP 401' : 'HTTP 403',
      stateKey: 'error',
    };
  }
  return {
    dotClass: 'bg-text-subtle',
    textClass: 'text-text-muted',
    badgeClass: 'bg-bg-chip border-border-default text-text-muted',
    label: t('live.status.stopped'),
    stateKey: 'stopped',
  };
}

export async function performHideoutAction(
  listing: TradeListing,
  notify: (msg: string, kind: 'info' | 'success' | 'warning' | 'error') => void,
): Promise<TradeActionResult | null> {
  const seller = listing.seller || t('trade.unknown_seller');
  notify(t('trade.action.sending', { seller }), 'info');
  try {
    const res = await tradeTravelHideout(listing);
    const status = res.status.toLowerCase();
    if (status === 'ok' || status === 'success') {
      notify(t('trade.action.hideout_ok', { seller }), 'success');
    } else if (status === 'in_demand' || status === 'confirm') {
      notify(t('trade.action.in_demand', { seller }), 'warning');
    } else if (status === 'auth_required') {
      notify(t('trade.action.auth_required'), 'warning');
      if (res.fallback_url || listing.seller_url) {
        void openExternalUrl(res.fallback_url || listing.seller_url);
      }
    } else if (status === 'token_missing') {
      notify(t('trade.action.token_missing'), 'warning');
    } else if (status === 'token_expired') {
      notify(t('trade.action.token_expired'), 'warning');
      if (res.fallback_url || listing.seller_url) {
        void openExternalUrl(res.fallback_url || listing.seller_url);
      }
    } else {
      notify(res.message || t('trade.action.failed', { err: res.status }), 'error');
    }
    return res;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    notify(t('trade.action.failed', { err: msg }), 'error');
    return null;
  }
}

export async function performWhisperAction(
  listing: TradeListing,
  notify: (msg: string, kind: 'info' | 'success' | 'warning' | 'error') => void,
): Promise<TradeActionResult | null> {
  const seller = listing.seller || t('trade.unknown_seller');
  try {
    const res = await tradeWhisper(listing);
    const whisperText = res.whisper_text || listing.whisper_text;
    if (whisperText) {
      await copyText(whisperText).catch(() => undefined);
    }
    const status = res.status.toLowerCase();
    if (status === 'ok' || status === 'success' || status === 'copied') {
      notify(t('trade.action.whisper_copied', { seller }), 'success');
    } else if (status === 'auth_required') {
      notify(t('trade.action.auth_required'), 'warning');
    } else {
      notify(res.message || t('trade.action.whisper_copied', { seller }), 'info');
    }
    return res;
  } catch (err) {
    if (listing.whisper_text) {
      await copyText(listing.whisper_text).catch(() => undefined);
      notify(t('trade.action.whisper_copied', { seller }), 'info');
      return null;
    }
    const msg = err instanceof Error ? err.message : String(err);
    notify(t('trade.action.failed', { err: msg }), 'error');
    return null;
  }
}

/** Fuzzy score matching query tokens against a target string (higher is better, -1 = no match). */
export function fuzzyScore(query: string, target: string): number {
  const q = query.trim().toLowerCase();
  if (!q) return 0;
  const hay = target.toLowerCase();
  if (hay === q) return 1000;
  if (hay.startsWith(q)) return 750 - Math.min(200, hay.length);
  const idx = hay.indexOf(q);
  if (idx >= 0) return 500 - idx;

  // Subsequence check
  let qi = 0;
  let score = 0;
  let streak = 0;
  for (let hi = 0; hi < hay.length && qi < q.length; hi += 1) {
    if (hay[hi] === q[qi]) {
      qi += 1;
      streak += 1;
      score += 5 + streak * 3;
    } else {
      streak = 0;
    }
  }
  return qi === q.length ? score : -1;
}

export function extractStatRowsAsJson(
  rows: ReadonlyArray<{
    stat_id: string;
    min_val: number | null;
    max_val: number | null;
    disabled?: boolean;
  }>,
): Array<{ id: string; value?: { min?: number; max?: number }; disabled?: boolean }> {
  return rows
    .filter((r) => Boolean(r.stat_id))
    .map((r) => {
      const value: { min?: number; max?: number } = {};
      if (r.min_val !== null && Number.isFinite(r.min_val)) value.min = r.min_val;
      if (r.max_val !== null && Number.isFinite(r.max_val)) value.max = r.max_val;
      return {
        id: r.stat_id,
        ...(Object.keys(value).length > 0 ? { value } : {}),
        ...(r.disabled ? { disabled: true } : {}),
      };
    });
}
