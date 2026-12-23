import { t } from '@/i18n';
import { computeComparisonBounds, type ComparisonBounds } from '@/lib/comparators';

export type ComparatorMode = 'none' | 'eq' | 'lt' | 'lte' | 'gt' | 'gte';

export interface ComparatorFlags {
  useLt: boolean;
  useEq: boolean;
  useGt: boolean;
}

export function comparatorModeToFlags(mode: ComparatorMode): ComparatorFlags {
  switch (mode) {
    case 'eq':
      return { useLt: false, useEq: true, useGt: false };
    case 'lt':
      return { useLt: true, useEq: false, useGt: false };
    case 'lte':
      return { useLt: true, useEq: true, useGt: false };
    case 'gt':
      return { useLt: false, useEq: false, useGt: true };
    case 'gte':
      return { useLt: false, useEq: true, useGt: true };
    case 'none':
    default:
      return { useLt: false, useEq: false, useGt: false };
  }
}

export function flagsToComparatorMode(useLt: boolean, useEq: boolean, useGt: boolean): ComparatorMode {
  if (useLt && useEq) return 'lte';
  if (useLt) return 'lt';
  if (useGt && useEq) return 'gte';
  if (useGt) return 'gt';
  if (useEq) return 'eq';
  return 'none';
}

export function getComparatorBounds(val: number, mode: ComparatorMode, isFloat = false): ComparisonBounds {
  const { useLt, useEq, useGt } = comparatorModeToFlags(mode);
  return computeComparisonBounds(val, useLt, useEq, useGt, isFloat);
}

export interface ComparatorToggleProps {
  value: ComparatorMode;
  onChange: (next: ComparatorMode) => void;
  disabled?: boolean;
  showPrefixBadge?: boolean;
  size?: 'sm' | 'md';
  idPrefix?: string;
  className?: string;
}

/**
 * 6-state PoE2 trade comparator bar (`none` / `eq` / `lt` / `lte` / `gt` / `gte`).
 * `=` toggles independently; `<` and `>` are mutually exclusive and deselectable.
 */
export function ComparatorToggle({
  value,
  onChange,
  disabled = false,
  showPrefixBadge = false,
  size = 'sm',
  idPrefix,
  className = '',
}: ComparatorToggleProps) {
  const { useLt, useEq, useGt } = comparatorModeToFlags(value);
  const { prefix } = computeComparisonBounds(0, useLt, useEq, useGt, false);

  const toggleLt = () => {
    const nextLt = !useLt;
    onChange(flagsToComparatorMode(nextLt, useEq, false));
  };

  const toggleEq = () => {
    const nextEq = !useEq;
    onChange(flagsToComparatorMode(useLt, nextEq, useGt));
  };

  const toggleGt = () => {
    const nextGt = !useGt;
    onChange(flagsToComparatorMode(false, useEq, nextGt));
  };

  const btnCls = (active: boolean) =>
    `${size === 'sm' ? 'h-6 w-6 text-[11px]' : 'h-7 w-7 text-xs'} inline-flex items-center justify-center font-bold border transition-colors cursor-pointer disabled:opacity-50 ${
      active
        ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright z-10'
        : 'bg-bg-chip border-border-default text-text-muted hover:text-text-primary hover:bg-bg-elevated hover:border-border-hover'
    }`;

  return (
    <div
      role="group"
      aria-label={t('overlay.cmp.tip_any')}
      className={`inline-flex items-center gap-1 ${className}`.trim()}
    >
      <div className="inline-flex items-center -space-x-px rounded overflow-hidden">
        <button
          id={idPrefix ? `${idPrefix}-lt` : undefined}
          type="button"
          disabled={disabled}
          aria-pressed={useLt}
          title={t('overlay.cmp.tip_lt')}
          onClick={toggleLt}
          className={`${btnCls(useLt)} rounded-l`}
        >
          &lt;
        </button>
        <button
          id={idPrefix ? `${idPrefix}-eq` : undefined}
          type="button"
          disabled={disabled}
          aria-pressed={useEq}
          title={t('overlay.cmp.tip_eq')}
          onClick={toggleEq}
          className={btnCls(useEq)}
        >
          =
        </button>
        <button
          id={idPrefix ? `${idPrefix}-gt` : undefined}
          type="button"
          disabled={disabled}
          aria-pressed={useGt}
          title={t('overlay.cmp.tip_gt')}
          onClick={toggleGt}
          className={`${btnCls(useGt)} rounded-r`}
        >
          &gt;
        </button>
      </div>
      {showPrefixBadge ? (
        <span
          className={`min-w-5 text-center font-mono text-[11px] font-bold ${
            prefix ? 'text-gold-bright' : 'text-text-subtle'
          }`}
          title={prefix || t('overlay.cmp.tip_any')}
        >
          {prefix || '∅'}
        </span>
      ) : null}
    </div>
  );
}
