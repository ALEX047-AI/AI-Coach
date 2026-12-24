/** Наблюдаемое значение на несколько строк вместо библиотеки состояния. */
import { useEffect, useState } from "preact/hooks";

export interface Store<T> {
  readonly value: T;
  set(value: T): void;
  subscribe(fn: () => void): () => void;
}

export function signalStore<T>(initial: T): Store<T> {
  let value = initial;
  const listeners = new Set<() => void>();
  return {
    get value() {
      return value;
    },
    set(next) {
      value = next;
      for (const fn of [...listeners]) fn();
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
  };
}

export function useStore<T>(store: Store<T>): T {
  const [, redraw] = useState(0);
  const shown = store.value;
  useEffect(() => {
    const update = (): void => redraw((n) => n + 1);
    if (store.value !== shown) update(); // изменилось между отрисовкой и подпиской
    return store.subscribe(update);
  }, [store]);
  return shown;
}
