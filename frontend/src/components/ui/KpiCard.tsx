import type { ReactNode } from 'react';
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';

export type KpiAccent = 'gold' | 'success' | 'danger' | 'info' | 'neutral';

export interface KpiTrend {
  value: string | number;
  direction?: 'up' | 'down' | 'flat';
}

export interface KpiCardProps {
  label: string;
  value: string | number;
  subtext?: string;
  trend?: KpiTrend;
  accent?: KpiAccent;
  icon?: ReactNode;
  id?: string;
  className?: string;
}

const ACCENT_BORDER: Record<KpiAccent, string> = {
  gold: 'border-border-gold',
  success: 'border-status-success-border',
  danger: 'border-status-error-border',
  info: 'border-status-info',
  neutral: 'border-border-default',
};

const ACCENT_VALUE: Record<KpiAccent, string> = {
  gold: 'text-gold-bright',
  success: 'text-status-success-text',
  danger: 'text-status-error-text',
  info: 'text-status-info-text',
  neutral: 'text-text-primary',
};

/** Obsidian gold-accented KPI metric card using tabular-nums alignment. */
export function KpiCard({
  label,
  value,
  subtext,
  trend,
  accent = 'gold',
  icon,
  id,
  className = '',
}: KpiCardProps) {
  const trendColor =
    trend?.direction === 'up'
      ? 'text-status-success-text'
      : trend?.direction === 'down'
        ? 'text-status-error-text'
        : 'text-text-muted';
  const TrendIcon =
    trend?.direction === 'up'
      ? ArrowUpRight
      : trend?.direction === 'down'
        ? ArrowDownRight
        : Minus;

  return (
    <div
      id={id}
      className={`rounded-lg border bg-bg-gold-card px-3.5 py-2.5 flex flex-col gap-1 min-w-0 ${ACCENT_BORDER[accent]} ${className}`.trim()}
    >
      <div className="flex items-center justify-between gap-2 min-w-0">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-text-header truncate">
          {label}
        </span>
        {icon ? <span className="text-gold-mid shrink-0">{icon}</span> : null}
      </div>

      <div className="flex items-baseline justify-between gap-2 min-w-0">
        <span className={`text-lg font-bold leading-tight tabular-nums truncate ${ACCENT_VALUE[accent]}`}>
          {value}
        </span>
        {trend ? (
          <span className={`inline-flex items-center gap-0.5 text-[11px] font-semibold tabular-nums shrink-0 ${trendColor}`}>
            <TrendIcon size={12} strokeWidth={2.4} />
            <span>{trend.value}</span>
          </span>
        ) : null}
      </div>

      {subtext ? <div className="text-[11px] text-text-muted truncate">{subtext}</div> : null}
    </div>
  );
}
