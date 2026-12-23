import { Fragment, useMemo, type ReactNode } from 'react';
import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels';
import { useAppStore } from '@/store/appStore';

export interface SplitPanelConfig {
  id: string;
  defaultSize: number;
  minSize?: number;
  maxSize?: number;
  collapsible?: boolean;
  className?: string;
  content: ReactNode;
}

export interface ResizableSplitProps {
  layoutKey?: string;
  direction?: 'horizontal' | 'vertical';
  panels: ReadonlyArray<SplitPanelConfig>;
  className?: string;
  handleClassName?: string;
}

function readPersistedSizes(raw: unknown, expectedCount: number): number[] | null {
  if (!Array.isArray(raw) || raw.length !== expectedCount) return null;
  const nums: number[] = [];
  let sum = 0;
  for (const entry of raw) {
    if (typeof entry !== 'number' || !Number.isFinite(entry) || entry <= 0) {
      return null;
    }
    nums.push(entry);
    sum += entry;
  }
  if (sum < 95 || sum > 105) return null;
  return nums;
}

/** `react-resizable-panels` wrapper persisting panel ratios into `ui_layout`. */
export function ResizableSplit({
  layoutKey,
  direction = 'horizontal',
  panels,
  className = '',
  handleClassName = '',
}: ResizableSplitProps) {
  const storageKey = layoutKey ? `split.${layoutKey}.sizes` : null;
  const storedRaw = useAppStore((s) => (storageKey ? s.uiLayout[storageKey] : undefined));
  const setLayoutValue = useAppStore((s) => s.setLayoutValue);

  const initialSizes = useMemo(
    () => readPersistedSizes(storedRaw, panels.length),
    [storedRaw, panels.length],
  );

  const handleLayout = (sizes: number[]) => {
    if (!storageKey || sizes.length !== panels.length) return;
    setLayoutValue(
      storageKey,
      sizes.map((n) => Math.round(n * 100) / 100),
    );
  };

  const isHorizontal = direction === 'horizontal';

  return (
    <PanelGroup
      direction={direction}
      onLayout={handleLayout}
      className={`min-h-0 min-w-0 ${className}`.trim()}
    >
      {panels.map((panel, idx) => (
        <Fragment key={panel.id}>
          <Panel
            id={panel.id}
            order={idx}
            defaultSize={initialSizes?.[idx] ?? panel.defaultSize}
            minSize={panel.minSize}
            maxSize={panel.maxSize}
            collapsible={panel.collapsible}
            className={`min-h-0 min-w-0 ${panel.className ?? ''}`.trim()}
          >
            {panel.content}
          </Panel>
          {idx < panels.length - 1 ? (
            <PanelResizeHandle
              className={`group relative shrink-0 transition-colors ${
                isHorizontal
                  ? 'w-1.5 cursor-col-resize bg-bg-base hover:bg-gold-deep/40'
                  : 'h-1.5 cursor-row-resize bg-bg-base hover:bg-gold-deep/40'
              } ${handleClassName}`.trim()}
            >
              <span
                aria-hidden="true"
                className={`block bg-border-strong group-hover:bg-gold-bright transition-colors ${
                  isHorizontal
                    ? 'mx-auto h-full w-px'
                    : 'my-auto w-full h-px mt-[2px]'
                }`}
              />
            </PanelResizeHandle>
          ) : null}
        </Fragment>
      ))}
    </PanelGroup>
  );
}
