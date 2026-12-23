import { useState, type ChangeEvent, type KeyboardEvent, type WheelEvent } from 'react';
import { Minus, Plus, X } from 'lucide-react';

export interface StepperNumberInputProps {
  value: number | null;
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  step?: number;
  precision?: number;
  placeholder?: string;
  suffix?: string;
  clearable?: boolean;
  onClear?: () => void;
  disabled?: boolean;
  size?: 'sm' | 'md';
  id?: string;
  'aria-label'?: string;
  className?: string;
  inputClassName?: string;
}

function inferPrecision(step: number): number {
  const s = String(step);
  const dot = s.indexOf('.');
  return dot >= 0 ? s.length - dot - 1 : 0;
}

function clampAndRound(raw: number, min: number | undefined, max: number | undefined, precision: number): number {
  let next = raw;
  if (min !== undefined && next < min) next = min;
  if (max !== undefined && next > max) next = max;
  const factor = 10 ** precision;
  const rounded = Math.round(next * factor) / factor;
  return Object.is(rounded, -0) ? 0 : rounded;
}

/** High-contrast numeric stepper with visible −/+ buttons, wheel stepping, clamping, and optional clear button. */
export function StepperNumberInput({
  value,
  onChange,
  min,
  max,
  step = 1,
  precision,
  placeholder = '—',
  suffix,
  clearable = false,
  onClear,
  disabled = false,
  size = 'sm',
  id,
  'aria-label': ariaLabel,
  className = '',
  inputClassName = '',
}: StepperNumberInputProps) {
  const [draft, setDraft] = useState<string | null>(null);
  const digits = precision ?? inferPrecision(step);

  const commit = (next: number) => {
    onChange(clampAndRound(next, min, max, digits));
  };

  const applyStep = (direction: 1 | -1) => {
    if (disabled) return;
    if (value === null) {
      const seed =
        direction === 1
          ? min !== undefined
            ? min
            : 0
          : max !== undefined
            ? max
            : 0;
      commit(seed);
      return;
    }
    commit(value + direction * step);
  };

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const text = e.target.value;
    setDraft(text);
    const trimmed = text.trim();
    if (trimmed === '') {
      onChange(null);
      return;
    }
    const parsed = Number(trimmed);
    if (Number.isFinite(parsed)) {
      onChange(clampAndRound(parsed, min, max, digits));
    }
  };

  const handleBlur = () => {
    setDraft(null);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      applyStep(1);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      applyStep(-1);
    }
  };

  const handleWheel = (e: WheelEvent<HTMLDivElement>) => {
    if (disabled) return;
    if (e.deltaY === 0) return;
    e.preventDefault();
    applyStep(e.deltaY < 0 ? 1 : -1);
  };

  const handleClear = () => {
    setDraft(null);
    onChange(null);
    onClear?.();
  };

  const heightCls = size === 'sm' ? 'h-6' : 'h-7';
  const btnWidthCls = size === 'sm' ? 'w-6' : 'w-7';
  const textCls = size === 'sm' ? 'text-[11px]' : 'text-xs';

  const displayValue = draft !== null ? draft : value === null ? '' : digits > 0 ? String(value) : String(Math.trunc(value));

  return (
    <div
      onWheel={handleWheel}
      className={`inline-flex items-stretch rounded border border-border-input bg-bg-input overflow-hidden focus-within:border-border-gold-focus transition-colors ${
        disabled ? 'opacity-50 pointer-events-none' : ''
      } ${className}`.trim()}
    >
      <button
        type="button"
        tabIndex={-1}
        disabled={disabled || (min !== undefined && value !== null && value <= min)}
        onClick={() => applyStep(-1)}
        aria-label={ariaLabel ? `${ariaLabel} decrease` : 'Decrease'}
        className={`${heightCls} ${btnWidthCls} shrink-0 inline-flex items-center justify-center bg-bg-elevated border-r border-border-strong text-text-primary hover:bg-gold-chip-bg hover:text-gold-bright hover:border-border-gold-focus disabled:text-text-subtle disabled:hover:bg-bg-elevated disabled:hover:text-text-subtle cursor-pointer transition-colors`}
      >
        <Minus size={size === 'sm' ? 11 : 12} strokeWidth={2.5} />
      </button>

      <div className="relative flex items-center flex-1 min-w-0">
        <input
          id={id}
          type="text"
          inputMode={digits > 0 ? 'decimal' : 'numeric'}
          aria-label={ariaLabel}
          disabled={disabled}
          value={displayValue}
          placeholder={placeholder}
          onChange={handleInputChange}
          onBlur={handleBlur}
          onKeyDown={handleKeyDown}
          className={`${heightCls} w-14 flex-1 min-w-0 px-1.5 bg-transparent text-center text-text-primary placeholder:text-text-subtle tabular-nums outline-none ${textCls} ${
            suffix ? 'pr-4' : ''
          } ${inputClassName}`.trim()}
        />
        {suffix ? (
          <span className="pr-1.5 text-[10px] font-semibold text-text-muted select-none shrink-0">
            {suffix}
          </span>
        ) : null}
      </div>

      {clearable && value !== null ? (
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          onClick={handleClear}
          aria-label={ariaLabel ? `${ariaLabel} clear` : 'Clear'}
          className={`${heightCls} w-5 shrink-0 inline-flex items-center justify-center bg-bg-card border-l border-border-subtle text-text-muted hover:text-status-error-text hover:bg-status-error-bg cursor-pointer transition-colors`}
        >
          <X size={10} strokeWidth={2.4} />
        </button>
      ) : null}

      <button
        type="button"
        tabIndex={-1}
        disabled={disabled || (max !== undefined && value !== null && value >= max)}
        onClick={() => applyStep(1)}
        aria-label={ariaLabel ? `${ariaLabel} increase` : 'Increase'}
        className={`${heightCls} ${btnWidthCls} shrink-0 inline-flex items-center justify-center bg-bg-elevated border-l border-border-strong text-text-primary hover:bg-gold-chip-bg hover:text-gold-bright hover:border-border-gold-focus disabled:text-text-subtle disabled:hover:bg-bg-elevated disabled:hover:text-text-subtle cursor-pointer transition-colors`}
      >
        <Plus size={size === 'sm' ? 11 : 12} strokeWidth={2.5} />
      </button>
    </div>
  );
}
