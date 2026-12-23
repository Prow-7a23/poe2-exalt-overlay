import { useId, useMemo, useState, type MouseEvent } from 'react';
import { reconstructPriceHistory } from '@/lib/sparkline';

export interface SparklineSvgProps {
  data: ReadonlyArray<number | null | undefined> | null | undefined;
  currentExalted?: number;
  change7d?: number | null;
  width?: number;
  height?: number;
  showAxes?: boolean;
  showTooltip?: boolean;
  unit?: string;
  emptyLabel?: string;
  className?: string;
}

function formatPrice(val: number, unit: string): string {
  if (!Number.isFinite(val)) return '—';
  const formatted = val >= 100 ? val.toFixed(0) : val >= 10 ? val.toFixed(1) : val.toFixed(2);
  return unit ? `${formatted} ${unit}` : formatted;
}

/** Responsive SVG price sparkline powered by `@/lib/sparkline` with optional axes and hover tooltip. */
export function SparklineSvg({
  data,
  currentExalted,
  change7d = null,
  width = 160,
  height = 44,
  showAxes = false,
  showTooltip = true,
  unit = 'Ex',
  emptyLabel = '—',
  className = '',
}: SparklineSvgProps) {
  const uid = useId();
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const points = useMemo(() => {
    if (currentExalted !== undefined) {
      return reconstructPriceHistory(data, currentExalted, change7d);
    }
    const clean: number[] = [];
    for (const v of data ?? []) {
      if (v !== null && v !== undefined && Number.isFinite(Number(v))) {
        clean.push(Number(v));
      }
    }
    return clean.length >= 2 ? clean : [];
  }, [data, currentExalted, change7d]);

  if (points.length < 2) {
    return (
      <div
        className={`inline-flex items-center justify-center rounded border border-border-subtle bg-bg-table text-[10px] text-text-subtle select-none ${className}`.trim()}
        style={{ width: '100%', maxWidth: width, height }}
      >
        {emptyLabel}
      </div>
    );
  }

  const first = points[0]!;
  const last = points[points.length - 1]!;
  const minVal = Math.min(...points);
  const maxVal = Math.max(...points);
  const span = maxVal - minVal;

  const isPositive = change7d !== null ? change7d > 0.25 : last > first * 1.005;
  const isNegative = change7d !== null ? change7d < -0.25 : last < first * 0.995;
  const stroke = isPositive ? '#3ddc84' : isNegative ? '#f46060' : '#e6b84c';
  const fillId = `spark-fill-${uid}`;

  const padLeft = showAxes ? 28 : 4;
  const padRight = 4;
  const padTop = 5;
  const padBottom = showAxes ? 14 : 5;
  const plotW = Math.max(10, width - padLeft - padRight);
  const plotH = Math.max(10, height - padTop - padBottom);

  const coords = points.map((val, idx) => {
    const x = padLeft + (idx / Math.max(1, points.length - 1)) * plotW;
    const normY = span > 1e-9 ? (val - minVal) / span : 0.5;
    const y = padTop + (1 - normY) * plotH;
    return { x, y, val, idx };
  });

  const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const firstCoord = coords[0]!;
  const lastCoord = coords[coords.length - 1]!;
  const areaPath = `M ${firstCoord.x.toFixed(1)} ${(padTop + plotH).toFixed(1)} L ${coords
    .map((c) => `${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' L ')} L ${lastCoord.x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`;

  const handleMouseMove = (e: MouseEvent<SVGSVGElement>) => {
    if (!showTooltip) return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const relX = ((e.clientX - rect.left) / rect.width) * width;
    const clamped = Math.max(0, Math.min(1, (relX - padLeft) / plotW));
    const idx = Math.round(clamped * (points.length - 1));
    setHoverIdx(idx);
  };

  const hovered = hoverIdx !== null ? coords[hoverIdx] ?? null : null;

  return (
    <div
      className={`relative inline-block w-full ${className}`.trim()}
      style={{ maxWidth: width }}
    >
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="w-full h-auto block overflow-visible"
        role="img"
        aria-label={`Price trend ${formatPrice(first, unit)} to ${formatPrice(last, unit)}`}
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={stroke} stopOpacity="0.28" />
            <stop offset="100%" stopColor={stroke} stopOpacity="0.02" />
          </linearGradient>
        </defs>

        {showAxes ? (
          <g className="text-[8px] fill-text-subtle">
            <line
              x1={padLeft}
              y1={padTop}
              x2={padLeft}
              y2={padTop + plotH}
              stroke="#2a3142"
              strokeWidth="1"
            />
            <line
              x1={padLeft}
              y1={padTop + plotH}
              x2={padLeft + plotW}
              y2={padTop + plotH}
              stroke="#2a3142"
              strokeWidth="1"
            />
            <text x={padLeft - 3} y={padTop + 6} textAnchor="end" fontSize="8" fill="#8e97ad">
              {maxVal >= 100 ? maxVal.toFixed(0) : maxVal.toFixed(1)}
            </text>
            <text x={padLeft - 3} y={padTop + plotH} textAnchor="end" fontSize="8" fill="#8e97ad">
              {minVal >= 100 ? minVal.toFixed(0) : minVal.toFixed(1)}
            </text>
            <text x={padLeft} y={height - 2} textAnchor="start" fontSize="8" fill="#6e778e">
              -7d
            </text>
            <text x={padLeft + plotW} y={height - 2} textAnchor="end" fontSize="8" fill="#6e778e">
              now
            </text>
          </g>
        ) : null}

        <path d={areaPath} fill={`url(#${fillId})`} />
        <polyline
          fill="none"
          stroke={stroke}
          strokeWidth="1.6"
          strokeLinejoin="round"
          strokeLinecap="round"
          points={linePoints}
        />

        {hovered ? (
          <g>
            <line
              x1={hovered.x}
              y1={padTop}
              x2={hovered.x}
              y2={padTop + plotH}
              stroke="#556386"
              strokeWidth="1"
              strokeDasharray="2 2"
            />
            <circle cx={hovered.x} cy={hovered.y} r="3" fill={stroke} stroke="#0b0d12" strokeWidth="1.2" />
          </g>
        ) : (
          <circle cx={lastCoord.x} cy={lastCoord.y} r="2.2" fill={stroke} />
        )}
      </svg>

      {showTooltip && hovered ? (
        <div
          className="pointer-events-none absolute -top-6 z-20 px-1.5 py-0.5 rounded bg-bg-elevated border border-border-gold text-[10px] font-semibold text-text-primary whitespace-nowrap tabular-nums shadow-lg"
          style={{
            left: `${Math.max(10, Math.min(90, (hovered.x / width) * 100))}%`,
            transform: 'translateX(-50%)',
          }}
        >
          {formatPrice(hovered.val, unit)}
        </div>
      ) : null}
    </div>
  );
}
