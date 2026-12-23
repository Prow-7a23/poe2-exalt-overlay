import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowRight, Radio, Search } from 'lucide-react';
import { Modal, SparklineSvg } from '@/components/ui';
import { t } from '@/i18n';
import { openWindow, resolveIconUrl } from '@/ipc/commands';
import { emitEvent } from '@/ipc/events';
import type { EconomyQuote } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { formatDivValue, formatExValue, fuzzyScore } from '../windowHelpers';

export interface QuickSearchModalProps {
  open?: boolean;
  onClose?: () => void;
  onSelectQuote?: (quote: EconomyQuote) => void;
}

export function QuickSearchModal({ open, onClose, onSelectQuote }: QuickSearchModalProps) {
  const activeModal = useAppStore((s) => s.activeModal);
  const setActiveModal = useAppStore((s) => s.setActiveModal);
  const quotes = useAppStore((s) => s.quotes);
  const setActiveTab = useAppStore((s) => s.setActiveTab);

  const isOpen = open ?? activeModal === 'quick-search';
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setSelectedIndex(0);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
  }, [isOpen]);

  const results = useMemo(() => {
    const q = query.trim();
    if (!q) {
      return [...quotes]
        .sort((a, b) => (b.volume_exalted ?? 0) - (a.volume_exalted ?? 0))
        .slice(0, 20);
    }
    return quotes
      .map((quote) => {
        const nameScore = fuzzyScore(q, quote.name);
        const baseScore = quote.base_type ? fuzzyScore(q, quote.base_type) : -1;
        const catScore = quote.category ? fuzzyScore(q, quote.category) - 100 : -1;
        const score = Math.max(nameScore, baseScore, catScore);
        return { quote, score };
      })
      .filter((entry) => entry.score >= 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 20)
      .map((entry) => entry.quote);
  }, [quotes, query]);

  useEffect(() => {
    if (selectedIndex >= results.length) {
      setSelectedIndex(Math.max(0, results.length - 1));
    }
  }, [results.length, selectedIndex]);

  const handleClose = () => {
    if (onClose) {
      onClose();
    } else {
      setActiveModal(null);
    }
  };

  const jumpToMarket = (quote: EconomyQuote) => {
    onSelectQuote?.(quote);
    setActiveTab(0);
    void emitEvent('navigate-tab', { tab: 0 });
    void openWindow('dashboard');
    handleClose();
  };

  const jumpToLiveSearch = (quote?: EconomyQuote) => {
    if (quote) {
      onSelectQuote?.(quote);
    }
    void openWindow('live-search');
    handleClose();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (results.length > 0) {
        setSelectedIndex((prev) => (prev + 1) % results.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (results.length > 0) {
        setSelectedIndex((prev) => (prev - 1 + results.length) % results.length);
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const active = results[selectedIndex];
      if (active) {
        jumpToMarket(active);
      }
    }
  };

  const activeQuote = results[selectedIndex] ?? null;

  return (
    <Modal
      id="quick-search-modal"
      open={isOpen}
      onClose={handleClose}
      size="lg"
      icon={<Search size={16} />}
      title={t('app.tray.quick')}
      subtitle={t('overlay.quick.info')}
      footer={
        <div className="w-full flex flex-wrap items-center justify-between gap-2 text-[10px] text-text-muted">
          <span>↑ ↓ navigate · Enter Market Explorer · Esc close</span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => jumpToLiveSearch(activeQuote ?? undefined)}
              className="h-6 px-2.5 rounded border border-border-gold bg-gold-bg text-gold-bright font-bold cursor-pointer inline-flex items-center gap-1"
            >
              <Radio size={11} />
              <span>{t('overlay.btn.live_search')}</span>
            </button>
            <button
              type="button"
              disabled={!activeQuote}
              onClick={() => activeQuote && jumpToMarket(activeQuote)}
              className="h-6 px-2.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse font-bold cursor-pointer disabled:opacity-40 inline-flex items-center gap-1"
            >
              <span>{t('dock.btn.market')}</span>
              <ArrowRight size={11} />
            </button>
          </div>
        </div>
      }
    >
      <div className="space-y-2.5">
        <div className="relative">
          <Search
            size={14}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gold-mid"
          />
          <input
            ref={inputRef}
            type="text"
            value={query}
            placeholder={t('overlay.quick.ph')}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            onKeyDown={handleKeyDown}
            className="w-full h-9 pl-9 pr-3 rounded-md border border-border-gold-dim bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
        </div>

        <div className="max-h-[340px] overflow-y-auto rounded-md border border-border-default bg-bg-table divide-y divide-border-subtle">
          {results.length === 0 ? (
            <div className="py-10 text-center text-xs text-text-muted">
              {t('trade.no_listings')}
            </div>
          ) : (
            results.map((quote, idx) => {
              const selected = idx === selectedIndex;
              const iconSrc = resolveIconUrl(quote.icon_url);
              const chg = quote.change_7d;
              return (
                <div
                  key={`${quote.name}-${quote.variant}-${idx}`}
                  role="option"
                  aria-selected={selected}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  onClick={() => jumpToMarket(quote)}
                  className={`flex items-center gap-3 px-3 py-2 cursor-pointer transition-colors ${
                    selected ? 'bg-gold-bg border-l-2 border-l-border-gold-bright' : 'hover:bg-bg-hover'
                  }`}
                >
                  {iconSrc ? (
                    <img
                      src={iconSrc}
                      alt={quote.name}
                      className="w-7 h-7 object-contain shrink-0 rounded bg-bg-void/60 p-0.5"
                    />
                  ) : (
                    <div className="w-7 h-7 rounded bg-bg-chip border border-border-default shrink-0" />
                  )}

                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-bold text-text-primary truncate">{quote.name}</div>
                    <div className="text-[10px] text-text-muted truncate">
                      {quote.category}
                      {quote.base_type && quote.base_type !== quote.name ? ` · ${quote.base_type}` : ''}
                    </div>
                  </div>

                  <div className="hidden sm:block w-[74px] shrink-0">
                    <SparklineSvg
                      data={quote.sparkline}
                      currentExalted={quote.exalted_value}
                      change7d={quote.change_7d}
                      width={72}
                      height={22}
                      showTooltip={false}
                    />
                  </div>

                  <div className="text-right tabular-nums shrink-0 w-24">
                    <div className="text-xs font-bold text-gold-bright">
                      {formatExValue(quote.exalted_value, 'Ex')}
                    </div>
                    <div className="text-[10px] text-text-muted">
                      {formatDivValue(quote.divine_value, 'Div')}
                    </div>
                  </div>

                  <div
                    className={`w-14 text-right text-[10px] font-bold tabular-nums shrink-0 ${
                      chg === null || chg === undefined
                        ? 'text-text-subtle'
                        : chg >= 0
                          ? 'text-status-success-text'
                          : 'text-status-error-text'
                    }`}
                  >
                    {chg === null || chg === undefined ? '—' : `${chg >= 0 ? '+' : ''}${chg.toFixed(1)}%`}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </Modal>
  );
}

export default QuickSearchModal;
