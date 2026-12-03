import { useCallback, useRef, useSyncExternalStore } from "react";

export function useWindowEvent(
  eventName: string,
  onEvent: (event: Event) => void,
  onSubscribe?: () => void,
): void {
  const onEventRef = useRef<(event: Event) => void>(onEvent);
  const onSubscribeRef = useRef(onSubscribe);
  const eventVersion = useRef(0);
  onEventRef.current = onEvent;
  onSubscribeRef.current = onSubscribe;

  const subscribe = useCallback((onStoreChange: () => void) => {
    if (typeof window === "undefined") return () => {};
    const handler = (event: Event) => {
      onEventRef.current(event);
      eventVersion.current += 1;
      onStoreChange();
    };
    window.addEventListener(eventName, handler);
    onSubscribeRef.current?.();
    return () => window.removeEventListener(eventName, handler);
  }, [eventName]);
  const getSnapshot = useCallback(() => eventVersion.current, []);

  useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
