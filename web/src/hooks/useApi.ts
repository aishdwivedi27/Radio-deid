// Load data for a page: { data, error, loading, reload }. The loader is a typed client call; it runs again
// when `deps` change or `reload` is called. State is set only in the promise callbacks.
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/http";

export interface ApiState<T> {
  data: T | null;
  error: ApiError | Error | null;
  loading: boolean;
  reload: () => void;
}

interface Result<T> {
  key: string;
  data: T | null;
  error: ApiError | Error | null;
}

export function useApi<T>(loader: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [tick, setTick] = useState(0);
  const [result, setResult] = useState<Result<T>>({ key: "", data: null, error: null });
  const key = JSON.stringify([tick, ...deps]);

  useEffect(() => {
    let live = true;
    loader().then(
      (data) => {
        if (live) setResult({ key, data, error: null });
      },
      (err: unknown) => {
        const error = err instanceof Error ? err : new Error(String(err));
        if (live) setResult((prev) => ({ key, data: prev.data, error }));
      },
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data: result.data, error: result.error, loading: result.key !== key, reload };
}
