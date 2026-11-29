// One button-driven call: busy while it runs, then an outcome message or the station's error message.
import { useState } from "react";

export interface Action {
  busy: boolean;
  error: string | null;
  done: string | null;
  run: <T>(call: () => Promise<T>, message: (result: T) => string) => Promise<T | null>;
  reset: () => void;
}

export function useAction(): Action {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function run<T>(call: () => Promise<T>, message: (result: T) => string): Promise<T | null> {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const result = await call();
      setDone(message(result));
      return result;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, done, run, reset: () => { setError(null); setDone(null); } };
}
