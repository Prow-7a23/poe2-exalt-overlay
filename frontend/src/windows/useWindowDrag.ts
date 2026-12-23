import { useEffect, useRef, type PointerEvent as ReactPointerEvent } from 'react';
import { beginWindowDrag, endWindowDrag, isTauriRuntime } from '@/ipc/commands';

const INTERACTIVE_SELECTOR = 'button, input, select, textarea, a, [role="button"]';

export interface WindowDragHandlers {
  onPointerDown: (e: ReactPointerEvent<HTMLElement>) => void;
  draggingRef: React.MutableRefObject<boolean>;
}

/**
 * Native 120Hz cursor-polling drag hook for frameless overlay windows.
 *
 * Avoids `tao`'s `WM_NCLBUTTONDOWN(HTCAPTION)` modal drag loop on Windows, which
 * drops `WM_EXITSIZEMOVE` over borderless Path of Exile 2 and leaves dragging stuck.
 * Falls back to Tauri's `startDragging()` on non-Windows native runtimes.
 */
export function useWindowDrag(windowLabel: string): WindowDragHandlers {
  const draggingRef = useRef(false);
  const cleanupRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    return () => {
      cleanupRef.current?.();
      cleanupRef.current = null;
      if (draggingRef.current) {
        draggingRef.current = false;
        void endWindowDrag().catch(() => undefined);
      }
    };
  }, []);

  const onPointerDown = (e: ReactPointerEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest(INTERACTIVE_SELECTOR)) return;

    e.preventDefault();
    cleanupRef.current?.();
    draggingRef.current = true;

    const finishDrag = () => {
      cleanupRef.current?.();
      cleanupRef.current = null;
      if (!draggingRef.current) return;
      draggingRef.current = false;
      void endWindowDrag().catch(() => undefined);
    };

    const onPointerUp = () => finishDrag();
    const onBlur = () => finishDrag();
    window.addEventListener('pointerup', onPointerUp, { once: true });
    window.addEventListener('blur', onBlur, { once: true });
    cleanupRef.current = () => {
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('blur', onBlur);
    };

    void beginWindowDrag(windowLabel)
      .then((handledNatively) => {
        if (handledNatively || !isTauriRuntime()) {
          return;
        }
        // Non-Windows Tauri runtime fallback.
        cleanupRef.current?.();
        cleanupRef.current = null;
        draggingRef.current = false;
        void import('@tauri-apps/api/window')
          .then(({ getCurrentWindow }) => getCurrentWindow().startDragging())
          .catch(() => undefined);
      })
      .catch(() => {
        finishDrag();
      });
  };

  return { onPointerDown, draggingRef };
}
