import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { Check, Grid2x2, Move, RotateCcw, SlidersHorizontal, X } from 'lucide-react';
import { t } from '@/i18n';
import {
  isTauriRuntime,
  setClickThrough,
  stashGetCellRects,
  stashSaveCalibration,
} from '@/ipc/commands';
import { listenEvent } from '@/ipc/events';
import type { Rect, StashOverlayCellHighlight } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { normalizeHexColor } from './windowHelpers';

export type StashOverlayMode = 'single' | 'heatmap' | 'triage' | 'calibration';

const DEFAULT_CAL_RECT: Rect = {
  x: 16,
  y: 120,
  width: 520,
  height: 520,
};

function rectFromConfig(raw: number[] | null | undefined): Rect {
  if (Array.isArray(raw) && raw.length === 4) {
    const [x, y, w, h] = raw;
    if (
      typeof x === 'number' &&
      typeof y === 'number' &&
      typeof w === 'number' &&
      typeof h === 'number' &&
      w > 40 &&
      h > 40
    ) {
      return { x, y, width: w, height: h };
    }
  }
  return DEFAULT_CAL_RECT;
}

function resolveCellStyle(
  cell: StashOverlayCellHighlight,
  mode: StashOverlayMode,
): { borderColor: string; bgColor: string; textColor: string; pulse: boolean; tag: string } {
  if (cell.color) {
    const safe = normalizeHexColor(cell.color, '#f3ca63');
    return {
      borderColor: safe,
      bgColor: `${safe}33`,
      textColor: '#ffffff',
      pulse: mode === 'single' || cell.tier === 'match',
      tag: cell.label ?? '',
    };
  }

  if (mode === 'triage') {
    if (cell.tier === 'gold') {
      return {
        borderColor: '#f3ca63',
        bgColor: 'rgba(243, 202, 99, 0.25)',
        textColor: '#ffe394',
        pulse: false,
        tag: cell.label ?? 'KEEP',
      };
    }
    if (cell.tier === 'blue') {
      return {
        borderColor: '#60a5fa',
        bgColor: 'rgba(96, 165, 250, 0.22)',
        textColor: '#bfdbfe',
        pulse: false,
        tag: cell.label ?? 'CHECK',
      };
    }
    return {
      borderColor: '#64748b',
      bgColor: 'rgba(100, 116, 139, 0.16)',
      textColor: '#cbd5e1',
      pulse: false,
      tag: cell.label ?? 'VENDOR',
    };
  }

  if (mode === 'heatmap') {
    const tier = cell.tier ?? 'gold';
    if (tier === 'match' || tier === 'gold') {
      return {
        borderColor: '#3ddc84',
        bgColor: 'rgba(61, 220, 132, 0.22)',
        textColor: '#7cf0b0',
        pulse: false,
        tag: cell.label ?? '',
      };
    }
    if (tier === 'blue') {
      return {
        borderColor: '#c084fc',
        bgColor: 'rgba(192, 132, 252, 0.22)',
        textColor: '#e9d5ff',
        pulse: false,
        tag: cell.label ?? '',
      };
    }
    return {
      borderColor: '#f46060',
      bgColor: 'rgba(244, 96, 96, 0.24)',
      textColor: '#fca5a5',
      pulse: false,
      tag: cell.label ?? '',
    };
  }

  return {
    borderColor: '#f3ca63',
    bgColor: 'rgba(243, 202, 99, 0.26)',
    textColor: '#fff0bf',
    pulse: true,
    tag: cell.label ?? '',
  };
}

export function StashHighlightWindow() {
  const config = useAppStore((s) => s.config);
  const setConfig = useAppStore((s) => s.setConfig);
  const stashOverlay = useAppStore((s) => s.stashOverlay);
  const setStashOverlay = useAppStore((s) => s.setStashOverlay);
  const showToast = useAppStore((s) => s.showToast);

  const [mode, setMode] = useState<StashOverlayMode>('single');
  const [gridSize, setGridSize] = useState<12 | 24>(
    config?.stash_highlight_grid === 24 ? 24 : 12,
  );
  const [calRect, setCalRect] = useState<Rect>(() => rectFromConfig(config?.stash_highlight_rect));
  const [resolvedRects, setResolvedRects] = useState<Array<Rect | null>>([]);
  const [saving, setSaving] = useState(false);

  const dragStateRef = useRef<{
    kind: 'move' | 'resize';
    startX: number;
    startY: number;
    orig: Rect;
  } | null>(null);

  useEffect(() => {
    document.documentElement.classList.add('overlay-transparent');
    document.body.classList.add('overlay-transparent');

    let unlisten: (() => void) | null = null;
    void listenEvent('stash-overlay-update', (payload) => {
      setStashOverlay(payload);
      if (payload.grid_size === 24 || payload.grid_size === 12) {
        setGridSize(payload.grid_size);
      }
      if (payload.mode) {
        setMode(payload.mode);
      } else if (payload.tab_name === 'calibration') {
        setMode('calibration');
      } else if (payload.heatmap) {
        setMode('heatmap');
      } else if (payload.cells.some((c) => c.tier === 'dim' || c.tier === 'blue')) {
        setMode('triage');
      } else if (payload.visible) {
        setMode('single');
      }
    }).then((fn) => {
      unlisten = fn;
    });

    return () => {
      document.documentElement.classList.remove('overlay-transparent');
      document.body.classList.remove('overlay-transparent');
      unlisten?.();
    };
  }, [setStashOverlay]);

  useEffect(() => {
    if (config?.stash_highlight_grid === 24 || config?.stash_highlight_grid === 12) {
      setGridSize(config.stash_highlight_grid);
    }
    if (config?.stash_highlight_rect) {
      setCalRect(rectFromConfig(config.stash_highlight_rect));
    }
  }, [config?.stash_highlight_grid, config?.stash_highlight_rect]);

  // Manage click-through automatically when entering/exiting calibration mode.
  useEffect(() => {
    if (!isTauriRuntime()) return;
    void setClickThrough('stash-highlight', mode !== 'calibration').catch(() => undefined);
  }, [mode]);

  const cells = useMemo<StashOverlayCellHighlight[]>(() => {
    if (stashOverlay?.cells && stashOverlay.cells.length > 0) {
      return stashOverlay.cells;
    }
    if (!isTauriRuntime()) {
      if (mode === 'single') {
        return [{ col: 2, row: 3, tier: 'match', label: 'Gale Song' }];
      }
      if (mode === 'heatmap') {
        return [
          { col: 0, row: 0, tier: 'gold', label: 'Fair' },
          { col: 2, row: 1, color: '#f46060', label: 'LOW!' },
          { col: 4, row: 0, color: '#c084fc', label: '48h+' },
        ];
      }
      if (mode === 'triage') {
        return [
          { col: 0, row: 0, tier: 'gold', label: 'KEEP' },
          { col: 1, row: 0, tier: 'blue', label: 'CHECK' },
          { col: 2, row: 0, tier: 'dim', label: 'VENDOR' },
        ];
      }
    }
    return [];
  }, [stashOverlay, mode]);

  useEffect(() => {
    if (cells.length === 0) {
      setResolvedRects([]);
      return;
    }
    let active = true;
    const coords: Array<[number, number]> = cells.map((c) => [c.col, c.row]);
    void stashGetCellRects(window.innerWidth || 1920, window.innerHeight || 1080, coords)
      .then((rects) => {
        if (active) setResolvedRects(rects);
      })
      .catch(() => {
        if (active) setResolvedRects([]);
      });
    return () => {
      active = false;
    };
  }, [cells, gridSize, calRect]);

  const handlePointerMove = useCallback((e: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragStateRef.current;
    if (!drag) return;
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;

    if (drag.kind === 'move') {
      const maxX = Math.max(0, window.innerWidth - drag.orig.width);
      const maxY = Math.max(0, window.innerHeight - drag.orig.height);
      setCalRect({
        ...drag.orig,
        x: Math.round(Math.max(0, Math.min(maxX, drag.orig.x + dx))),
        y: Math.round(Math.max(0, Math.min(maxY, drag.orig.y + dy))),
      });
    } else {
      const nextW = Math.round(Math.max(180, Math.min(window.innerWidth - drag.orig.x, drag.orig.width + dx)));
      const nextH = Math.round(Math.max(180, Math.min(window.innerHeight - drag.orig.y, drag.orig.height + dy)));
      setCalRect({
        ...drag.orig,
        width: nextW,
        height: nextH,
      });
    }
  }, []);

  const handlePointerUp = useCallback(() => {
    dragStateRef.current = null;
  }, []);

  const startDrag = (kind: 'move' | 'resize') => (e: ReactPointerEvent<HTMLElement>) => {
    e.stopPropagation();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    dragStateRef.current = {
      kind,
      startX: e.clientX,
      startY: e.clientY,
      orig: { ...calRect },
    };
  };

  const handleSaveCalibration = async () => {
    setSaving(true);
    try {
      const updated = await stashSaveCalibration(
        [calRect.x, calRect.y, calRect.width, calRect.height],
        gridSize,
      );
      setConfig(updated);
      await setClickThrough('stash-highlight', true).catch(() => undefined);
      setMode('single');
      showToast(
        t('dash.shop.hl.cal_saved', {
          w: calRect.width,
          h: calRect.height,
          g: gridSize,
        }),
        'success',
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : String(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleCancelCalibration = () => {
    setCalRect(rectFromConfig(config?.stash_highlight_rect));
    setGridSize(config?.stash_highlight_grid === 24 ? 24 : 12);
    void setClickThrough('stash-highlight', true).catch(() => undefined);
    setMode('single');
  };

  const fallbackCellRect = (cell: StashOverlayCellHighlight): Rect => {
    const cellW = calRect.width / gridSize;
    const cellH = calRect.height / gridSize;
    return {
      x: calRect.x + cell.col * cellW,
      y: calRect.y + cell.row * cellH,
      width: cellW,
      height: cellH,
    };
  };

  const isVisible = mode === 'calibration' || stashOverlay?.visible !== false || !isTauriRuntime();

  return (
    <div
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      className={`fixed inset-0 bg-transparent overflow-hidden select-none ${
        mode === 'calibration' ? 'pointer-events-auto' : 'pointer-events-none'
      }`}
    >
      {/* Browser preview / Calibration Mode switcher */}
      {!isTauriRuntime() || mode === 'calibration' ? (
        <div className="fixed top-3 right-3 z-40 pointer-events-auto flex items-center gap-1 p-1 rounded-lg border border-border-gold bg-bg-overlay/95 shadow-2xl">
          {(['single', 'heatmap', 'triage', 'calibration'] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`h-6 px-2 rounded text-[10px] font-bold uppercase cursor-pointer transition-colors ${
                mode === m
                  ? 'bg-gold-chip-bg border border-border-gold-focus text-gold-bright'
                  : 'border border-transparent text-text-muted hover:text-text-primary'
              }`}
            >
              {m}
            </button>
          ))}
        </div>
      ) : null}

      {/* Highlight Cells (Single / Heatmap / Triage) */}
      {isVisible && mode !== 'calibration'
        ? cells.map((cell, idx) => {
            const rect = cell.rect ?? resolvedRects[idx] ?? fallbackCellRect(cell);
            const style = resolveCellStyle(cell, mode);
            return (
              <div
                key={`${cell.col}-${cell.row}-${idx}`}
                style={{
                  position: 'fixed',
                  left: rect.x,
                  top: rect.y,
                  width: rect.width,
                  height: rect.height,
                  borderColor: style.borderColor,
                  backgroundColor: style.bgColor,
                }}
                className={`border-2 rounded-sm flex items-center justify-center ${
                  style.pulse ? 'animate-pulse shadow-[0_0_16px_rgba(243,202,99,0.7)]' : ''
                }`}
              >
                {style.tag ? (
                  <span
                    style={{ color: style.textColor }}
                    className="px-1 py-0.5 rounded bg-black/75 text-[9px] font-bold truncate max-w-full"
                  >
                    {style.tag}
                  </span>
                ) : null}
              </div>
            );
          })
        : null}

      {/* Interactive Calibration Bounding Box */}
      {mode === 'calibration' ? (
        <div
          style={{
            position: 'fixed',
            left: calRect.x,
            top: calRect.y,
            width: calRect.width,
            height: calRect.height,
          }}
          className="border-2 border-border-gold-bright bg-gold-bg/20 shadow-[0_0_24px_rgba(230,184,76,0.35)]"
        >
          {/* Grid lines */}
          <div
            aria-hidden="true"
            className="absolute inset-0 pointer-events-none"
            style={{
              backgroundImage: `linear-gradient(to right, rgba(243,202,99,0.32) 1px, transparent 1px), linear-gradient(to bottom, rgba(243,202,99,0.32) 1px, transparent 1px)`,
              backgroundSize: `${100 / gridSize}% ${100 / gridSize}%`,
            }}
          />

          {/* Calibration Header & Controls */}
          <div
            onPointerDown={startDrag('move')}
            className="absolute -top-11 left-0 right-0 flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-md border border-border-gold bg-bg-overlay/95 shadow-2xl cursor-move"
          >
            <div className="flex items-center gap-1.5 text-[11px] font-bold text-gold-bright">
              <Move size={12} />
              <span>{t('dash.shop.hl.cal_title')}</span>
              <span className="font-mono text-[10px] text-text-muted tabular-nums">
                {calRect.width}×{calRect.height}
              </span>
            </div>

            <div className="flex items-center gap-1" onPointerDown={(e) => e.stopPropagation()}>
              <button
                type="button"
                onClick={() => setGridSize(12)}
                className={`h-6 px-2 rounded border text-[10px] font-bold cursor-pointer ${
                  gridSize === 12
                    ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                    : 'bg-bg-chip border-border-default text-text-muted'
                }`}
              >
                12×12
              </button>
              <button
                type="button"
                onClick={() => setGridSize(24)}
                className={`h-6 px-2 rounded border text-[10px] font-bold cursor-pointer ${
                  gridSize === 24
                    ? 'bg-gold-chip-bg border-border-gold-focus text-gold-bright'
                    : 'bg-bg-chip border-border-default text-text-muted'
                }`}
              >
                24×24
              </button>
              <button
                type="button"
                title={t('dash.shop.hl.cal_reset')}
                onClick={() => setCalRect(DEFAULT_CAL_RECT)}
                className="h-6 px-1.5 rounded border border-border-default bg-bg-chip text-text-muted hover:text-text-primary cursor-pointer"
              >
                <RotateCcw size={11} />
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSaveCalibration()}
                className="h-6 px-2.5 rounded border border-border-gold-focus bg-gold-button text-text-inverse text-[10px] font-bold cursor-pointer inline-flex items-center gap-1"
              >
                <Check size={11} />
                <span>{t('dash.shop.hl.cal_save')}</span>
              </button>
              <button
                type="button"
                onClick={handleCancelCalibration}
                className="h-6 px-2 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-secondary hover:text-status-error-text cursor-pointer inline-flex items-center gap-1"
              >
                <X size={11} />
                <span>{t('dash.shop.hl.cal_cancel')}</span>
              </button>
            </div>
          </div>

          {/* Center Hint */}
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none p-4">
            <div className="px-3 py-1.5 rounded-md border border-border-gold-dim bg-bg-overlay/85 text-[11px] text-gold-pale flex items-center gap-2 text-center">
              <Grid2x2 size={13} className="shrink-0" />
              <span>{t('dash.shop.hl.cal_hint')}</span>
            </div>
          </div>

          {/* Resize Handle */}
          <div
            onPointerDown={startDrag('resize')}
            aria-label="Resize calibration grid"
            className="absolute -right-1.5 -bottom-1.5 w-5 h-5 rounded-sm border border-border-gold-bright bg-gold-button text-text-inverse flex items-center justify-center cursor-nwse-resize shadow-lg"
          >
            <SlidersHorizontal size={10} />
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default StashHighlightWindow;
