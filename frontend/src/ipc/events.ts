import { emit as tauriEmit, listen as tauriListen, type UnlistenFn } from '@tauri-apps/api/event';
import { isTauriRuntime } from './commands';
import { APP_EVENTS, type EventName, type EventPayloadMap } from './types';

export type { EventName, EventPayloadMap, UnlistenFn };
export { APP_EVENTS };

const BROWSER_EVENT_PREFIX = 'poe2-overlay:';

function browserEventName(event: EventName): string {
  return `${BROWSER_EVENT_PREFIX}${event}`;
}

/**
 * Subscribe to a typed Tauri 2 event channel. Falls back to browser `CustomEvent`
 * listeners on `window` when running outside the native Tauri runtime.
 */
export async function listenEvent<E extends EventName>(
  event: E,
  handler: (payload: EventPayloadMap[E]) => void,
): Promise<UnlistenFn> {
  if (isTauriRuntime()) {
    return tauriListen<EventPayloadMap[E]>(event, (ev) => {
      handler(ev.payload);
    });
  }

  if (typeof window === 'undefined') {
    return () => {};
  }

  const domName = browserEventName(event);
  const listener = (ev: Event) => {
    const custom = ev as CustomEvent<EventPayloadMap[E]>;
    handler(custom.detail);
  };
  window.addEventListener(domName, listener);
  return () => {
    window.removeEventListener(domName, listener);
  };
}

/**
 * Emit a typed Tauri 2 event channel. Falls back to dispatching a browser
 * `CustomEvent` on `window` when running outside the native Tauri runtime.
 */
export async function emitEvent<E extends EventName>(
  event: E,
  payload: EventPayloadMap[E],
): Promise<void> {
  if (isTauriRuntime()) {
    await tauriEmit<EventPayloadMap[E]>(event, payload);
    return;
  }

  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent<EventPayloadMap[E]>(browserEventName(event), { detail: payload }));
  }
}

/** Subscribe to multiple typed events and return a single cleanup function. */
export async function listenEvents(
  handlers: Partial<{ [E in EventName]: (payload: EventPayloadMap[E]) => void }>,
): Promise<UnlistenFn> {
  const unlisteners: UnlistenFn[] = [];
  for (const event of APP_EVENTS) {
    const handler = handlers[event];
    if (!handler) continue;
    const unlisten = await listenEvent(
      event,
      handler as (payload: EventPayloadMap[typeof event]) => void,
    );
    unlisteners.push(unlisten);
  }
  return () => {
    for (const fn of unlisteners) {
      fn();
    }
  };
}
