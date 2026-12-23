import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ColumnDef } from '@tanstack/react-table';
import { ExternalLink, History, Layers, RefreshCw, Search, Trash2 } from 'lucide-react';
import { ResizableTable, StatusBanner } from '@/components/ui';
import { t } from '@/i18n';
import {
  clearHistory,
  getHistory,
  openExternalUrl,
  openWindow,
  priceCheckText,
} from '@/ipc/commands';
import type { JsonValue } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';

interface NormalizedHistoryRow {
  id: string;
  time: string;
  item: string;
  rarity: string;
  priceText: string;
  exaltedSort: number;
  league: string;
  tradeUrl: string;
  rawText: string;
}

function readStr(rec: Record<string, JsonValue>, keys: string[]): string {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.trim()) return val.trim();
    if (typeof val === 'number' && Number.isFinite(val)) return String(val);
  }
  return '';
}

function normalizeEntry(rec: Record<string, JsonValue>, idx: number): NormalizedHistoryRow {
  const id = readStr(rec, ['id']) || `hist-${idx}`;
  const time = readStr(rec, ['time', 'timestamp', 'at']) || '—';
  const item = readStr(rec, ['title', 'item', 'name', 'base_type']) || '—';
  const rarity = readStr(rec, ['rarity', 'type']) || 'Normal';
  const rawPrice = rec['exalted'] ?? rec['price_ex'] ?? rec['price'];
  const exaltedSort =
    typeof rawPrice === 'number' && Number.isFinite(rawPrice)
      ? rawPrice
      : Number.parseFloat(String(rawPrice ?? '').replace(/[^0-9.-]/g, '')) || 0;
  const priceText =
    typeof rec['price'] === 'string' && rec['price'].trim()
      ? rec['price'].trim()
      : typeof rec['exalted'] === 'number'
        ? `${rec['exalted'].toFixed(1)} Ex`
        : '—';
  const league = readStr(rec, ['league']) || '—';
  const tradeUrl = readStr(rec, ['trade_url', 'url']);
  const rawText = readStr(rec, ['raw_text']);
  return { id, time, item, rarity, priceText, exaltedSort, league, tradeUrl, rawText };
}

function rarityClass(rarity: string): string {
  switch (rarity.trim().toLowerCase()) {
    case 'unique':
      return 'text-rarity-unique';
    case 'rare':
      return 'text-rarity-rare';
    case 'magic':
      return 'text-rarity-magic';
    case 'currency':
      return 'text-rarity-currency';
    case 'gem':
      return 'text-rarity-gem';
    default:
      return 'text-rarity-normal';
  }
}

/** Tab 9: Filterable recent price-check history with Re-open in Overlay, Open Trade URL & Clear History. */
export function HistoryTab() {
  const language = useAppStore((s) => s.language);
  const setPriceCheck = useAppStore((s) => s.setPriceCheck);
  const showToast = useAppStore((s) => s.showToast);

  const [entries, setEntries] = useState<NormalizedHistoryRow[]>([]);
  const [query, setQuery] = useState('');
  const [rarityFilter, setRarityFilter] = useState('all');
  const [loading, setLoading] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const raw = await getHistory();
      setEntries(raw.map(normalizeEntry));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleReopenOverlay = useCallback(async (row: NormalizedHistoryRow) => {
    try {
      if (row.rawText) {
        const resp = await priceCheckText(row.rawText, false);
        setPriceCheck(resp);
      }
      await openWindow('price-overlay');
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  }, [setPriceCheck, showToast]);

  const handleOpenTrade = useCallback(async (url: string) => {
    if (!url || !/^https?:\/\//i.test(url)) return;
    try {
      await openExternalUrl(url);
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    }
  }, [showToast]);

  const handleClear = async () => {
    setClearing(true);
    setError(null);
    try {
      await clearHistory();
      setEntries([]);
      showToast(`${t('live.btn.clear', undefined, language)} ✓`, 'success');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setClearing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((row) => {
      if (rarityFilter !== 'all' && row.rarity.toLowerCase() !== rarityFilter) {
        return false;
      }
      if (!q) return true;
      return (
        row.item.toLowerCase().includes(q) ||
        row.league.toLowerCase().includes(q) ||
        row.rarity.toLowerCase().includes(q) ||
        row.priceText.toLowerCase().includes(q)
      );
    });
  }, [entries, query, rarityFilter]);

  const columns = useMemo<ColumnDef<NormalizedHistoryRow, unknown>[]>(
    () => [
      {
        id: 'time',
        accessorKey: 'time',
        header: () => t('dash.hist.col.time', undefined, language),
        size: 84,
        cell: ({ getValue }) => (
          <span className="tabular-nums text-text-muted">{String(getValue() ?? '—')}</span>
        ),
      },
      {
        id: 'item',
        accessorKey: 'item',
        header: () => t('dash.hist.col.item', undefined, language),
        size: 280,
        cell: ({ row }) => (
          <span className={`font-semibold truncate ${rarityClass(row.original.rarity)}`}>
            {row.original.item}
          </span>
        ),
      },
      {
        id: 'rarity',
        accessorKey: 'rarity',
        header: () => t('dash.hist.col.type', undefined, language),
        size: 100,
        meta: { align: 'center' },
        cell: ({ getValue }) => {
          const val = String(getValue() ?? 'Normal');
          return (
            <span className={`px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-semibold ${rarityClass(val)}`}>
              {val}
            </span>
          );
        },
      },
      {
        id: 'price',
        accessorKey: 'exaltedSort',
        header: () => t('dash.hist.col.ex', undefined, language),
        size: 120,
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="font-bold text-gold-bright tabular-nums">{row.original.priceText}</span>
        ),
      },
      {
        id: 'league',
        accessorKey: 'league',
        header: () => t('dash.hist.col.league', undefined, language),
        size: 150,
        cell: ({ getValue }) => (
          <span className="truncate text-text-secondary">{String(getValue() ?? '—')}</span>
        ),
      },
      {
        id: 'actions',
        enableSorting: false,
        header: () => t('dash.asc.col.act', undefined, language),
        size: 200,
        meta: { isAction: true, align: 'right' },
        cell: ({ row }) => (
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                void handleReopenOverlay(row.original);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-gold bg-gold-bg hover:border-border-gold-bright text-[10px] font-bold text-gold-bright cursor-pointer"
            >
              <Layers size={10} />
              <span>{t('dash.shop.btn.ovl', undefined, language)}</span>
            </button>
            <button
              type="button"
              disabled={!row.original.tradeUrl}
              onClick={(e) => {
                e.stopPropagation();
                void handleOpenTrade(row.original.tradeUrl);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[10px] font-semibold text-text-secondary cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <ExternalLink size={10} />
              <span>{t('overlay.btn.open_trade', undefined, language)}</span>
            </button>
          </div>
        ),
      },
    ],
    [handleOpenTrade, handleReopenOverlay, language],
  );

  return (
    <div className="flex flex-col gap-3 p-3.5 min-w-0 text-text-primary">
      <section className="rounded-lg border border-border-gold bg-bg-gold-card p-3.5 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <History size={16} className="text-gold-bright shrink-0" />
          <h2 className="text-sm font-bold text-gold-bright">{t('dash.tab.history', undefined, language)}</h2>
          <span className="px-2 py-0.5 rounded bg-bg-chip border border-border-default text-[10px] font-semibold text-text-secondary tabular-nums">
            {filtered.length} / {entries.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex items-center">
            <Search size={12} className="absolute left-2.5 text-text-subtle pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`${t('dash.hist.col.item', undefined, language)} / ${t('dash.hist.col.league', undefined, language)}...`}
              className="h-8 pl-7 pr-2.5 w-52 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
            />
          </div>

          <select
            aria-label={t('dash.hist.col.type', undefined, language)}
            value={rarityFilter}
            onChange={(e) => setRarityFilter(e.target.value)}
            className="h-8 rounded border border-border-input bg-bg-input px-2 text-xs text-text-primary focus:border-border-gold-focus outline-none"
          >
            <option value="all">All Rarities</option>
            <option value="unique">Unique</option>
            <option value="rare">Rare</option>
            <option value="magic">Magic</option>
            <option value="normal">Normal</option>
            <option value="currency">Currency</option>
            <option value="gem">Gem</option>
          </select>

          <button
            type="button"
            disabled={loading}
            onClick={() => void loadHistory()}
            className="h-8 inline-flex items-center gap-1.5 px-2.5 rounded border border-border-default bg-bg-chip hover:border-border-gold-focus hover:text-gold-bright text-[11px] font-semibold text-text-secondary cursor-pointer disabled:opacity-50"
          >
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            <span>{t('dash.btn.refresh', undefined, language)}</span>
          </button>

          <button
            type="button"
            disabled={clearing || entries.length === 0}
            onClick={() => void handleClear()}
            className="h-8 inline-flex items-center gap-1.5 px-2.5 rounded border border-status-error-border bg-status-error-bg hover:opacity-90 text-[11px] font-bold text-status-error-text cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Trash2 size={12} />
            <span>{t('live.btn.clear', undefined, language)}</span>
          </button>
        </div>
      </section>

      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}

      <section className="rounded-lg border border-border-default bg-bg-card p-3.5 min-w-0">
        <ResizableTable
          data={filtered}
          columns={columns}
          layoutKey="history"
          getRowId={(row) => row.id}
          maxHeight={480}
          showResetButton
          emptyState="No price checks recorded yet."
        />
      </section>
    </div>
  );
}

export default HistoryTab;
