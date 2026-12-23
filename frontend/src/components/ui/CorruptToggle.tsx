import { t } from '@/i18n';

export type CorruptFilterState = 'any' | 'false' | 'true';

export interface CorruptToggleProps {
  value: CorruptFilterState;
  onChange: (next: CorruptFilterState) => void;
  variant?: 'segmented' | 'cycle';
  disabled?: boolean;
  id?: string;
  className?: string;
}

const CYCLE_ORDER: ReadonlyArray<CorruptFilterState> = ['any', 'true', 'false'];

function labelForState(state: CorruptFilterState): string {
  switch (state) {
    case 'true':
      return t('studio.corrupt.yes');
    case 'false':
      return t('studio.corrupt.no');
    case 'any':
    default:
      return t('studio.corrupt.any');
  }
}

function tipForState(state: CorruptFilterState): string {
  switch (state) {
    case 'true':
      return t('studio.corrupt.yes_tip');
    case 'false':
      return t('studio.corrupt.no_tip');
    case 'any':
    default:
      return t('studio.corrupt.any_tip');
  }
}

function stateClasses(state: CorruptFilterState, active: boolean): string {
  if (!active) {
    return 'bg-bg-chip border-transparent text-text-muted hover:text-text-primary hover:bg-bg-elevated';
  }
  if (state === 'true') {
    return 'bg-status-error-bg border-status-error-border text-status-error-text';
  }
  if (state === 'false') {
    return 'bg-status-success-bg border-status-success-border text-status-success-text';
  }
  return 'bg-gold-chip-bg border-border-gold-focus text-gold-light';
}

/** 3-state corruption selector (`any` | `false` Uncorrupted | `true` Corrupted). */
export function CorruptToggle({
  value,
  onChange,
  variant = 'segmented',
  disabled = false,
  id,
  className = '',
}: CorruptToggleProps) {
  if (variant === 'cycle') {
    const handleCycle = () => {
      const idx = CYCLE_ORDER.indexOf(value);
      const next = CYCLE_ORDER[(idx + 1) % CYCLE_ORDER.length] ?? 'any';
      onChange(next);
    };
    return (
      <button
        id={id}
        type="button"
        disabled={disabled}
        title={tipForState(value)}
        onClick={handleCycle}
        className={`h-6 px-2.5 rounded border text-[11px] font-semibold cursor-pointer transition-colors disabled:opacity-50 ${stateClasses(
          value,
          true,
        )} ${className}`.trim()}
      >
        {labelForState(value)}
      </button>
    );
  }

  const options: ReadonlyArray<CorruptFilterState> = ['any', 'false', 'true'];
  return (
    <div
      id={id}
      role="group"
      aria-label={t('studio.corrupt.any')}
      className={`inline-flex items-center gap-0.5 p-0.5 rounded-md bg-bg-mode border border-border-default ${className}`.trim()}
    >
      {options.map((opt) => {
        const active = value === opt;
        return (
          <button
            key={opt}
            id={id ? `${id}-${opt}` : undefined}
            type="button"
            disabled={disabled}
            aria-pressed={active}
            title={tipForState(opt)}
            onClick={() => onChange(opt)}
            className={`px-2 py-0.5 rounded border text-[11px] font-semibold whitespace-nowrap cursor-pointer transition-colors disabled:opacity-50 ${stateClasses(
              opt,
              active,
            )}`}
          >
            {labelForState(opt)}
          </button>
        );
      })}
    </div>
  );
}
