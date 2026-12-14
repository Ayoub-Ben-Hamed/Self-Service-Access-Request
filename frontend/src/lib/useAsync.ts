import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";

export interface AsyncState<T> {
  data: T | undefined;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/** Run a loader on mount and whenever `deps` change. `reload()` runs it again (refresh). */
export function useAsync<T>(loader: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);

  // The caller lists what the loader depends on, like a useEffect dependency list.
  const load = useCallback(loader, deps);

  useEffect(() => {
    const call = ++latest.current;
    setLoading(true);
    load()
      .then((value) => {
        if (call === latest.current) {
          setData(value);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (call === latest.current) {
          setError(err instanceof ApiError ? err : new ApiError(0, "unexpected", String(err)));
        }
      })
      .finally(() => {
        if (call === latest.current) setLoading(false);
      });
  }, [load, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
