import { useCallback, useEffect, useState } from "react";

type Loader<T> = (signal: AbortSignal) => Promise<T>;

interface Settled<T> {
  load: Loader<T>;
  attempt: number;
  data: T | null;
  error: Error | null;
}

export interface AsyncResult<T> {
  /** Result of the current request, or null while it is in flight or after it failed. */
  data: T | null;
  /** Last settled result, possibly from an earlier request. Lets lists refresh in place. */
  previous: T | null;
  error: Error | null;
  loading: boolean;
  reload: () => void;
}

function toError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value));
}

/**
 * Runs `load` whenever its identity changes and aborts the previous request.
 * Callers control refetching by memoising `load` with `useCallback`.
 */
export function useAsync<T>(load: Loader<T>): AsyncResult<T> {
  const [attempt, setAttempt] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) {
          setSettled({ load, attempt, data, error: null });
        }
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          setSettled({ load, attempt, data: null, error: toError(error) });
        }
      },
    );
    return () => {
      controller.abort();
    };
  }, [load, attempt]);

  const reload = useCallback(() => {
    setAttempt((value) => value + 1);
  }, []);

  const current = settled?.load === load && settled.attempt === attempt ? settled : null;
  return {
    data: current?.data ?? null,
    previous: settled?.data ?? null,
    error: current?.error ?? null,
    loading: current === null,
    reload,
  };
}
