"use client";

import { useCallback, useEffect, useState } from "react";

/** Load data on mount; `reload` refetches after a change. */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setError(null);
        }
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(reason instanceof Error ? reason.message : "Something went wrong");
      });
    return () => {
      cancelled = true;
    };
    // `load` is a stable module function in every caller.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}

/** Run an action, keep its error message, and report success. */
export async function attempt(action: () => Promise<unknown>, setError: (m: string | null) => void) {
  try {
    await action();
    setError(null);
    return true;
  } catch (reason) {
    setError(reason instanceof Error ? reason.message : "Something went wrong");
    return false;
  }
}
