import { useEffect, useMemo, useState, type KeyboardEvent } from 'react';
import { Plus, Search, Sparkles, Trash2, X } from 'lucide-react';
import { t } from '@/i18n';
import {
  getSearchPresets,
  getUniqueStatOptions,
  searchStatCatalog,
} from '@/ipc/commands';
import type {
  SmartPresetChip,
  StatCatalogEntry,
  TradeListing,
  UniqueStatOption,
} from '@/ipc/types';
import { ComparatorToggle, type ComparatorMode } from './ComparatorToggle';
import { CorruptToggle, type CorruptFilterState } from './CorruptToggle';
import { StepperNumberInput } from './StepperNumberInput';

/** Strip trailing `[Base · ...]` or `[...]` autocomplete display suffix cleanly. */
export function stripSuggestionSuffix(raw: string): string {
  return raw
    .trim()
    .replace(/\s*\[[^\]]*\]\s*$/, '')
    .trim();
}

export interface SearchStudioStatRow {
  id: string;
  stat_id: string;
  display: string;
  tag: string;
  comparator: ComparatorMode;
  min_val: number | null;
  max_val: number | null;
}

export interface UniqueRollFilterValue {
  stat_id: string;
  min_val: number | null;
  max_val: number | null;
}

export interface SearchStudioProps {
  itemClass: string;
  rarity: string;
  uniqueName?: string;
  nameQuery: string;
  onNameQueryChange: (next: string) => void;
  nameSuggestions?: ReadonlyArray<string>;
  corruptState?: CorruptFilterState;
  onCorruptStateChange?: (next: CorruptFilterState) => void;
  showCorruptToggle?: boolean;
  statRows: ReadonlyArray<SearchStudioStatRow>;
  onStatRowsChange: (rows: SearchStudioStatRow[]) => void;
  showUniqueRollBar?: boolean;
  uniqueListings?: ReadonlyArray<TradeListing>;
  uniqueRollValues?: Record<string, UniqueRollFilterValue>;
  onUniqueRollValuesChange?: (next: Record<string, UniqueRollFilterValue>) => void;
  onSearch?: () => void;
  searchLabel?: string;
  onPresetMetaAction?: (chip: SmartPresetChip) => void;
  compact?: boolean;
  idPrefix?: string;
  className?: string;
}

const EMPTY_STRINGS: ReadonlyArray<string> = [];
const EMPTY_LISTINGS: ReadonlyArray<TradeListing> = [];
const EMPTY_ROLL_VALUES: Record<string, UniqueRollFilterValue> = {};

/**
 * Unified PoE2 stat / affix / suffix filter studio shared by Price Overlay,
 * Live Search, Upgrade Finder Custom Mode, and Market Explorer.
 */
export function SearchStudio({
  itemClass,
  rarity,
  uniqueName = '',
  nameQuery,
  onNameQueryChange,
  nameSuggestions = EMPTY_STRINGS,
  corruptState = 'any',
  onCorruptStateChange,
  showCorruptToggle = true,
  statRows,
  onStatRowsChange,
  showUniqueRollBar = false,
  uniqueListings = EMPTY_LISTINGS,
  uniqueRollValues = EMPTY_ROLL_VALUES,
  onUniqueRollValuesChange,
  onSearch,
  searchLabel,
  onPresetMetaAction,
  compact = false,
  idPrefix = 'studio',
  className = '',
}: SearchStudioProps) {
  const [nameOpen, setNameOpen] = useState(false);
  const [statQuery, setStatQuery] = useState('');
  const [statResults, setStatResults] = useState<StatCatalogEntry[]>([]);
  const [statDropdownOpen, setStatDropdownOpen] = useState(false);
  const [activeStatIdx, setActiveStatIdx] = useState(0);
  const [presets, setPresets] = useState<SmartPresetChip[]>([]);
  const [uniqueOptions, setUniqueOptions] = useState<UniqueStatOption[]>([]);

  const filteredNames = useMemo(() => {
    const q = stripSuggestionSuffix(nameQuery).toLowerCase();
    return nameSuggestions
      .filter((entry) => !q || entry.toLowerCase().includes(q))
      .slice(0, 12);
  }, [nameSuggestions, nameQuery]);

  // Load smart preset chips whenever class/rarity/unique changes.
  useEffect(() => {
    let active = true;
    void getSearchPresets(itemClass, rarity, uniqueName || null)
      .then((list) => {
        if (active) setPresets(list);
      })
      .catch(() => {
        if (active) setPresets([]);
      });
    return () => {
      active = false;
    };
  }, [itemClass, rarity, uniqueName]);

  // Debounced stat catalog autocomplete.
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      void searchStatCatalog(itemClass, statQuery || null, 25)
        .then((list) => {
          if (active) {
            setStatResults(list);
            setActiveStatIdx(0);
          }
        })
        .catch(() => {
          if (active) setStatResults([]);
        });
    }, 120);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [itemClass, statQuery]);

  // Optional Unique Stat / Roll Filter Bar.
  useEffect(() => {
    if (!showUniqueRollBar) {
      setUniqueOptions((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const targetName = stripSuggestionSuffix(uniqueName || nameQuery);
    if (!targetName) {
      setUniqueOptions((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    let active = true;
    void getUniqueStatOptions(targetName, uniqueListings.length > 0 ? [...uniqueListings] : null)
      .then((opts) => {
        if (active) setUniqueOptions(opts);
      })
      .catch(() => {
        if (active) setUniqueOptions((prev) => (prev.length === 0 ? prev : []));
      });
    return () => {
      active = false;
    };
  }, [showUniqueRollBar, uniqueName, nameQuery, uniqueListings]);

  const addStatRow = (entry: StatCatalogEntry) => {
    if (statRows.some((r) => r.stat_id === entry.stat_id)) {
      setStatQuery('');
      setStatDropdownOpen(false);
      return;
    }
    const nextRow: SearchStudioStatRow = {
      id: `${entry.stat_id}-${Date.now()}`,
      stat_id: entry.stat_id,
      display: entry.display || entry.ref,
      tag: entry.tag || 'explicit',
      comparator: 'gte',
      min_val: entry.fixed_value ?? null,
      max_val: null,
    };
    onStatRowsChange([...statRows, nextRow]);
    setStatQuery('');
    setStatDropdownOpen(false);
  };

  const handleStatKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!statDropdownOpen || statResults.length === 0) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveStatIdx((prev) => (prev + 1) % statResults.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveStatIdx((prev) => (prev - 1 + statResults.length) % statResults.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const chosen = statResults[activeStatIdx];
      if (chosen) addStatRow(chosen);
    } else if (e.key === 'Escape') {
      setStatDropdownOpen(false);
    }
  };

  const applyPresetChip = (chip: SmartPresetChip) => {
    if (chip.kind === 'corrupt' && onCorruptStateChange) {
      const target: CorruptFilterState =
        chip.corrupt_opt === 'true' ? 'true' : chip.corrupt_opt === 'false' ? 'false' : 'any';
      onCorruptStateChange(corruptState === target ? 'any' : target);
      return;
    }
    if (chip.kind === 'stat' && chip.stat_id) {
      if (statRows.some((r) => r.stat_id === chip.stat_id)) return;
      const label = t(chip.label_key);
      onStatRowsChange([
        ...statRows,
        {
          id: `${chip.key}-${Date.now()}`,
          stat_id: chip.stat_id,
          display: label === chip.label_key ? chip.fallback_label : label,
          tag: chip.group_tag.toLowerCase() || 'stat',
          comparator: chip.min_val !== null ? 'gte' : 'none',
          min_val: chip.min_val,
          max_val: chip.max_val,
        },
      ]);
      return;
    }
    onPresetMetaAction?.(chip);
  };

  const updateRow = (id: string, patch: Partial<SearchStudioStatRow>) => {
    onStatRowsChange(statRows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  };

  const removeRow = (id: string) => {
    onStatRowsChange(statRows.filter((row) => row.id !== id));
  };

  const updateUniqueRoll = (statId: string, patch: Partial<UniqueRollFilterValue>) => {
    if (!onUniqueRollValuesChange) return;
    const prev = uniqueRollValues[statId] ?? { stat_id: statId, min_val: null, max_val: null };
    onUniqueRollValuesChange({
      ...uniqueRollValues,
      [statId]: { ...prev, ...patch },
    });
  };

  return (
    <div
      className={`rounded-lg border border-border-default bg-bg-studio ${
        compact ? 'p-2.5 space-y-2' : 'p-3 space-y-2.5'
      } ${className}`.trim()}
    >
      {/* Top Row: Name Autocomplete + Corrupt Toggle + Search CTA */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search
            size={13}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted"
          />
          <input
            id={`${idPrefix}-name-input`}
            type="text"
            value={nameQuery}
            placeholder={t('live.flt.name_ph')}
            onFocus={() => setNameOpen(true)}
            onBlur={() => setTimeout(() => setNameOpen(false), 120)}
            onChange={(e) => {
              onNameQueryChange(e.target.value);
              setNameOpen(true);
            }}
            className="w-full h-7 pl-8 pr-7 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
          />
          {nameQuery ? (
            <button
              type="button"
              aria-label={t('live.flt.clear_flt')}
              onClick={() => onNameQueryChange('')}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 rounded text-text-muted hover:text-text-primary cursor-pointer"
            >
              <X size={12} />
            </button>
          ) : null}

          {nameOpen && filteredNames.length > 0 ? (
            <ul
              role="listbox"
              className="absolute left-0 right-0 top-full mt-1 z-30 max-h-52 overflow-y-auto rounded-md border border-border-gold-dim bg-bg-elevated shadow-2xl py-1"
            >
              {filteredNames.map((entry) => (
                <li key={entry}>
                  <button
                    type="button"
                    onMouseDown={(e) => {
                      e.preventDefault();
                      onNameQueryChange(stripSuggestionSuffix(entry));
                      setNameOpen(false);
                    }}
                    className="w-full px-3 py-1.5 text-left text-[11px] text-text-primary hover:bg-gold-chip-bg hover:text-gold-bright cursor-pointer transition-colors"
                  >
                    {entry}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        {showCorruptToggle && onCorruptStateChange ? (
          <CorruptToggle
            id={`${idPrefix}-corrupt`}
            value={corruptState}
            onChange={onCorruptStateChange}
          />
        ) : null}

        {onSearch ? (
          <button
            id={`${idPrefix}-search-btn`}
            type="button"
            onClick={onSearch}
            className="h-7 px-3 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[11px] font-bold hover:bg-gold-mid cursor-pointer transition-colors inline-flex items-center gap-1.5 shrink-0"
          >
            <Search size={12} strokeWidth={2.4} />
            <span>{searchLabel ?? t('overlay.btn.search_live')}</span>
          </button>
        ) : null}
      </div>

      {/* Quick Preset Chips */}
      {presets.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-text-muted mr-0.5">
            {t('studio.chips.label')}
          </span>
          {presets.map((chip) => {
            const rawLbl = t(chip.label_key);
            const lbl = rawLbl === chip.label_key ? chip.fallback_label : rawLbl;
            const rawTip = t(chip.tip_key);
            const tip = rawTip === chip.tip_key ? chip.fallback_tip : rawTip;
            const isCorruptActive =
              chip.kind === 'corrupt' &&
              ((chip.corrupt_opt === 'true' && corruptState === 'true') ||
                (chip.corrupt_opt === 'false' && corruptState === 'false'));

            return (
              <button
                key={chip.key}
                type="button"
                title={tip}
                onClick={() => applyPresetChip(chip)}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold cursor-pointer transition-colors ${
                  isCorruptActive
                    ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                    : 'bg-bg-chip border-border-default text-text-chip hover:border-border-gold-dim hover:text-gold-light hover:bg-bg-elevated'
                }`}
              >
                <Sparkles size={9} />
                <span>{lbl}</span>
              </button>
            );
          })}
        </div>
      ) : null}

      {/* Stat Catalog Search Autocomplete */}
      <div className="relative">
        <Plus
          size={13}
          className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-gold-mid"
        />
        <input
          id={`${idPrefix}-stat-input`}
          type="text"
          value={statQuery}
          placeholder={t('live.flt.stat_ph')}
          onFocus={() => setStatDropdownOpen(true)}
          onBlur={() => setTimeout(() => setStatDropdownOpen(false), 120)}
          onKeyDown={handleStatKeyDown}
          onChange={(e) => {
            setStatQuery(e.target.value);
            setStatDropdownOpen(true);
          }}
          className="w-full h-7 pl-8 pr-3 rounded border border-border-input bg-bg-input text-xs text-text-primary placeholder:text-text-subtle focus:border-border-gold-focus outline-none"
        />

        {statDropdownOpen && statResults.length > 0 ? (
          <ul
            role="listbox"
            className="absolute left-0 right-0 top-full mt-1 z-30 max-h-56 overflow-y-auto rounded-md border border-border-gold-dim bg-bg-elevated shadow-2xl py-1"
          >
            {statResults.map((entry, idx) => (
              <li key={entry.stat_id}>
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    addStatRow(entry);
                  }}
                  className={`w-full px-3 py-1.5 flex items-center justify-between gap-2 text-left text-[11px] cursor-pointer transition-colors ${
                    idx === activeStatIdx
                      ? 'bg-gold-chip-bg text-gold-bright'
                      : 'text-text-primary hover:bg-bg-hover'
                  }`}
                >
                  <span className="truncate">{entry.display || entry.ref}</span>
                  <span className="shrink-0 px-1.5 py-0 rounded border border-border-default bg-bg-mode text-[9px] font-bold uppercase text-text-muted">
                    {entry.tag}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      {/* Added Stat Filter Rows */}
      {statRows.length > 0 ? (
        <div className="space-y-1.5">
          {statRows.map((row) => (
            <div
              key={row.id}
              className="flex flex-wrap items-center gap-2 px-2.5 py-1.5 rounded-md border border-border-default bg-bg-card"
            >
              <span className="shrink-0 px-1.5 py-0.5 rounded bg-bg-mode border border-border-default text-[9px] font-bold uppercase text-text-muted">
                {row.tag}
              </span>
              <span className="flex-1 min-w-[140px] text-[11px] font-medium text-text-primary truncate">
                {row.display}
              </span>

              <ComparatorToggle
                idPrefix={`${idPrefix}-cmp-${row.id}`}
                value={row.comparator}
                onChange={(comparator) => updateRow(row.id, { comparator })}
                showPrefixBadge
              />

              <StepperNumberInput
                value={row.min_val}
                onChange={(min_val) => updateRow(row.id, { min_val })}
                placeholder={t('live.flt.min_ph')}
                aria-label={`${row.display} min`}
                clearable
              />

              <StepperNumberInput
                value={row.max_val}
                onChange={(max_val) => updateRow(row.id, { max_val })}
                placeholder={t('live.flt.max_ph')}
                aria-label={`${row.display} max`}
                clearable
              />

              <button
                type="button"
                aria-label={t('studio.stat.remove_tip')}
                title={t('studio.stat.remove_tip')}
                onClick={() => removeRow(row.id)}
                className="p-1 rounded border border-transparent text-text-muted hover:text-status-error-text hover:bg-status-error-bg hover:border-status-error-border cursor-pointer transition-colors"
              >
                <Trash2 size={12} />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <div className="px-2.5 py-1.5 rounded border border-dashed border-border-default text-[11px] text-text-subtle">
          {t('studio.preview.empty')}
        </div>
      )}

      {/* Optional Unique Stat / Roll Filter Bar */}
      {showUniqueRollBar && uniqueOptions.length > 0 ? (
        <div className="pt-2 border-t border-border-subtle space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-gold-light">
              {t('dash.mkt.roll.toggle_count', { n: uniqueOptions.length })}
            </span>
            {onUniqueRollValuesChange && Object.keys(uniqueRollValues).length > 0 ? (
              <button
                type="button"
                onClick={() => onUniqueRollValuesChange({})}
                className="text-[10px] font-semibold text-text-muted hover:text-gold-bright cursor-pointer"
              >
                {t('dash.mkt.roll.clear')}
              </button>
            ) : null}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
            {uniqueOptions.map((opt) => {
              const cur = uniqueRollValues[opt.stat_id];
              const rangeLabel =
                opt.obs_min !== null && opt.obs_max !== null
                  ? t('dash.mkt.roll.range_tip', { lo: opt.obs_min, hi: opt.obs_max })
                  : '';
              return (
                <div
                  key={opt.stat_id}
                  title={rangeLabel}
                  className="flex flex-wrap items-center gap-1.5 px-2 py-1 rounded border border-rarity-unique-border/60 bg-rarity-unique-bg/35"
                >
                  <div className="flex-1 min-w-[120px]">
                    <div className="flex items-center gap-1">
                      <span className="text-[10px] font-medium text-text-primary truncate">
                        {opt.label}
                      </span>
                      {opt.variable ? (
                        <span className="shrink-0 px-1 rounded bg-gold-bg border border-border-gold text-[8px] font-bold text-gold-bright">
                          VAR
                        </span>
                      ) : null}
                    </div>
                    {opt.obs_min !== null && opt.obs_max !== null ? (
                      <div className="text-[9px] text-text-muted tabular-nums">
                        {opt.obs_min} – {opt.obs_max}
                      </div>
                    ) : null}
                  </div>
                  <StepperNumberInput
                    value={cur?.min_val ?? null}
                    onChange={(min_val) => updateUniqueRoll(opt.stat_id, { min_val })}
                    placeholder={t('dash.mkt.roll.min_ph')}
                    aria-label={`${opt.label} min`}
                    clearable
                  />
                  <StepperNumberInput
                    value={cur?.max_val ?? null}
                    onChange={(max_val) => updateUniqueRoll(opt.stat_id, { max_val })}
                    placeholder={t('dash.mkt.roll.max_ph')}
                    aria-label={`${opt.label} max`}
                    clearable
                  />
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
