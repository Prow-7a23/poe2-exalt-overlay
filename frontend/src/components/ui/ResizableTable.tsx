import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type ColumnSizingState,
  type RowData,
  type SortingState,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import { ArrowDown, ArrowUp, ArrowUpDown, RotateCcw } from 'lucide-react';
import { t } from '@/i18n';
import { useAppStore } from '@/store/appStore';

declare module '@tanstack/react-table' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> {
    isAction?: boolean;
    align?: 'left' | 'center' | 'right';
    headerClassName?: string;
    cellClassName?: string;
  }
}

export interface ResizableTableProps<T extends RowData> {
  data: ReadonlyArray<T>;
  columns: ColumnDef<T, unknown>[];
  layoutKey?: string;
  getRowId?: (row: T, index: number) => string;
  selectedRowId?: string | null;
  onRowClick?: (row: T) => void;
  onRowHoverItem?: (item: T | null, rect: DOMRect | null) => void;
  estimateRowHeight?: number;
  maxHeight?: number | string;
  showResetButton?: boolean;
  emptyState?: ReactNode;
  initialSorting?: SortingState;
  className?: string;
}

function readStoredWidths(raw: unknown): ColumnSizingState {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return {};
  }
  const out: ColumnSizingState = {};
  for (const [key, val] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof val === 'number' && Number.isFinite(val) && val >= 24) {
      out[key] = val;
    }
  }
  return out;
}

/**
 * Virtualized, sortable, column-resizable table built on `@tanstack/react-table`
 * and `@tanstack/react-virtual`.
 *
 * Automatically suppresses `onRowHoverItem` when the pointer enters any cell with
 * `meta: { isAction: true }` so item previews never block action buttons.
 */
export function ResizableTable<T extends RowData>({
  data,
  columns,
  layoutKey,
  getRowId,
  selectedRowId = null,
  onRowClick,
  onRowHoverItem,
  estimateRowHeight = 34,
  maxHeight = 420,
  showResetButton = false,
  emptyState,
  initialSorting = [],
  className = '',
}: ResizableTableProps<T>) {
  const storageKey = layoutKey ? `table.${layoutKey}.widths` : null;
  const storedWidthsRaw = useAppStore((s) => (storageKey ? s.uiLayout[storageKey] : undefined));
  const setLayoutValue = useAppStore((s) => s.setLayoutValue);

  const [sorting, setSorting] = useState<SortingState>(initialSorting);
  const [columnSizing, setColumnSizing] = useState<ColumnSizingState>(() =>
    readStoredWidths(storedWidthsRaw),
  );

  useEffect(() => {
    if (!storageKey) return;
    setColumnSizing(readStoredWidths(storedWidthsRaw));
  }, [storageKey, storedWidthsRaw]);

  const tableData = useMemo(() => data as T[], [data]);

  const table = useReactTable({
    data: tableData,
    columns,
    state: { sorting, columnSizing },
    onSortingChange: setSorting,
    onColumnSizingChange: (updater) => {
      setColumnSizing((prev) => {
        const next = typeof updater === 'function' ? updater(prev) : updater;
        if (storageKey) {
          setLayoutValue(storageKey, next);
        }
        return next;
      });
    },
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getRowId,
    columnResizeMode: 'onChange',
    defaultColumn: {
      minSize: 48,
      size: 140,
    },
  });

  const rows = table.getRowModel().rows;
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const hoveredRowIdRef = useRef<string | null>(null);
  const onRowHoverItemRef = useRef(onRowHoverItem);
  onRowHoverItemRef.current = onRowHoverItem;

  const clearHover = () => {
    if (hoveredRowIdRef.current !== null) {
      hoveredRowIdRef.current = null;
      onRowHoverItemRef.current?.(null, null);
    }
  };

  useEffect(() => {
    clearHover();
  }, [data]);

  useEffect(() => {
    return () => {
      if (hoveredRowIdRef.current !== null) {
        hoveredRowIdRef.current = null;
        onRowHoverItemRef.current?.(null, null);
      }
    };
  }, []);

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => estimateRowHeight,
    overscan: 8,
  });

  const virtualItems = virtualizer.getVirtualItems();
  const useNonVirtualizedFallback = virtualItems.length === 0 && rows.length > 0;

  const handleResetWidths = () => {
    setColumnSizing({});
    table.resetColumnSizing();
    if (storageKey) {
      setLayoutValue(storageKey, {});
    }
  };

  const handleRowPointer = (e: MouseEvent<HTMLTableRowElement>, rowId: string, item: T) => {
    if (!onRowHoverItem) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest('[data-is-action="true"]')) {
      clearHover();
      return;
    }
    if (hoveredRowIdRef.current === rowId) {
      return;
    }
    hoveredRowIdRef.current = rowId;
    onRowHoverItem(item, e.currentTarget.getBoundingClientRect());
  };

  const alignClass = (align?: 'left' | 'center' | 'right') => {
    if (align === 'right') return 'text-right justify-end';
    if (align === 'center') return 'text-center justify-center';
    return 'text-left justify-start';
  };

  const renderRow = (rowIndex: number, style?: React.CSSProperties) => {
    const row = rows[rowIndex];
    if (!row) return null;
    const isSelected = selectedRowId !== null && row.id === selectedRowId;
    const isAlt = rowIndex % 2 === 1;

    return (
      <tr
        key={row.id}
        data-row-id={row.id}
        style={{
          ...style,
          display: 'flex',
          width: table.getTotalSize(),
          minWidth: '100%',
        }}
        onClick={() => onRowClick?.(row.original)}
        onMouseEnter={(e) => handleRowPointer(e, row.id, row.original)}
        onMouseMove={(e) => handleRowPointer(e, row.id, row.original)}
        onMouseLeave={clearHover}
        className={`border-b border-border-subtle transition-colors ${
          isSelected
            ? 'bg-gold-bg border-border-gold-dim'
            : isAlt
              ? 'bg-bg-row-alt hover:bg-bg-hover'
              : 'bg-bg-table hover:bg-bg-hover'
        } ${onRowClick ? 'cursor-pointer' : ''}`}
      >
        {row.getVisibleCells().map((cell) => {
          const meta = cell.column.columnDef.meta;
          const isAction = Boolean(meta?.isAction);
          return (
            <td
              key={cell.id}
              data-is-action={isAction ? 'true' : undefined}
              onMouseEnter={isAction && onRowHoverItem ? clearHover : undefined}
              style={{
                width: cell.column.getSize(),
                flexShrink: 0,
              }}
              className={`px-2.5 py-1.5 flex items-center min-w-0 text-[11px] text-text-primary overflow-hidden ${alignClass(
                meta?.align,
              )} ${meta?.cellClassName ?? ''}`.trim()}
            >
              {flexRender(cell.column.columnDef.cell, cell.getContext())}
            </td>
          );
        })}
      </tr>
    );
  };

  return (
    <div className={`flex flex-col min-w-0 rounded-md border border-border-default bg-bg-table overflow-hidden ${className}`.trim()}>
      {showResetButton ? (
        <div className="flex items-center justify-end px-2 py-1 bg-bg-header border-b border-border-subtle">
          <button
            type="button"
            onClick={handleResetWidths}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-default bg-bg-chip text-[10px] font-semibold text-text-chip hover:border-border-gold-focus hover:text-gold-bright cursor-pointer transition-colors"
          >
            <RotateCcw size={10} />
            <span>{t('dash.btn.reset_layout')}</span>
          </button>
        </div>
      ) : null}

      <div
        ref={scrollRef}
        style={{ maxHeight }}
        onMouseLeave={clearHover}
        onScroll={clearHover}
        className="overflow-auto min-w-0"
      >
        <table
          style={{ width: table.getTotalSize(), minWidth: '100%' }}
          className="border-collapse table-fixed"
        >
          <thead className="sticky top-0 z-10 bg-bg-header border-b border-border-default">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr
                key={headerGroup.id}
                style={{ display: 'flex', width: table.getTotalSize(), minWidth: '100%' }}
              >
                {headerGroup.headers.map((header) => {
                  const canSort = header.column.getCanSort();
                  const sortDir = header.column.getIsSorted();
                  const meta = header.column.columnDef.meta;
                  const SortIcon =
                    sortDir === 'asc' ? ArrowUp : sortDir === 'desc' ? ArrowDown : ArrowUpDown;
                  return (
                    <th
                      key={header.id}
                      style={{
                        width: header.getSize(),
                        flexShrink: 0,
                      }}
                      className={`relative px-2.5 py-2 flex items-center text-[10px] font-bold uppercase tracking-wider text-text-header select-none min-w-0 ${alignClass(
                        meta?.align,
                      )} ${meta?.headerClassName ?? ''}`.trim()}
                    >
                      {header.isPlaceholder ? null : (
                        <button
                          type="button"
                          disabled={!canSort}
                          onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                          className={`inline-flex items-center gap-1 min-w-0 max-w-full ${
                            canSort
                              ? 'cursor-pointer hover:text-gold-bright transition-colors'
                              : 'cursor-default'
                          }`}
                        >
                          <span className="truncate">
                            {flexRender(header.column.columnDef.header, header.getContext())}
                          </span>
                          {canSort ? (
                            <SortIcon
                              size={11}
                              className={`shrink-0 ${
                                sortDir ? 'text-gold-bright' : 'text-text-subtle opacity-70'
                              }`}
                            />
                          ) : null}
                        </button>
                      )}

                      {header.column.getCanResize() ? (
                        <div
                          onMouseDown={header.getResizeHandler()}
                          onTouchStart={header.getResizeHandler()}
                          onDoubleClick={() => header.column.resetSize()}
                          className={`absolute right-0 top-0 bottom-0 w-1.5 cursor-col-resize select-none touch-none transition-colors ${
                            header.column.getIsResizing()
                              ? 'bg-gold-bright'
                              : 'hover:bg-border-gold-focus/80'
                          }`}
                        />
                      ) : null}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>

          <tbody
            style={
              useNonVirtualizedFallback
                ? { display: 'block', width: '100%' }
                : {
                    display: 'block',
                    position: 'relative',
                    height: virtualizer.getTotalSize(),
                    width: '100%',
                  }
            }
          >
            {rows.length === 0 ? (
              <tr style={{ display: 'flex', width: '100%' }}>
                <td className="w-full py-8 px-4 text-center text-xs text-text-muted">
                  {emptyState ?? '—'}
                </td>
              </tr>
            ) : useNonVirtualizedFallback ? (
              rows.map((_, idx) => renderRow(idx))
            ) : (
              virtualItems.map((virtualRow) =>
                renderRow(virtualRow.index, {
                  position: 'absolute',
                  top: 0,
                  left: 0,
                  transform: `translateY(${virtualRow.start}px)`,
                  height: virtualRow.size,
                }),
              )
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
