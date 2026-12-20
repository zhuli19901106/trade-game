import { useCallback, useEffect, useRef, useState } from 'react';
import type { Dispatch, SetStateAction } from 'react';

export interface UseLiveApiResult<T> {
  data: T | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  lastUpdatedAt: number | null;
  reload: () => void;
  setData: Dispatch<SetStateAction<T | null>>;
}

/**
 * Fetch-on-mount hook with optional polling.
 *
 * - Clears stale data when dependencies change (e.g. switching a tab) so the
 *   UI never shows data belonging to a different query.
 * - Polls only after the previous request settles (no overlapping requests).
 * - Pauses polling while the document is hidden and refreshes when visible.
 * - Keeps the previous data when a background refresh fails, exposing `error`
 *   so panels can show a non-blocking stale/error note.
 */
export function useLiveApi<T>(
  loader: () => Promise<T>,
  deps: unknown[],
  intervalMs = 0,
): UseLiveApiResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<number | null>(null);
  const [nonce, setNonce] = useState(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let inFlight = false;

    setData(null);
    setLoading(true);
    setRefreshing(false);
    setError(null);

    const schedule = () => {
      if (intervalMs > 0 && !cancelled && document.visibilityState !== 'hidden') {
        timer = window.setTimeout(() => {
          timer = undefined;
          void load(false);
        }, intervalMs);
      }
    };

    const load = async (initial: boolean) => {
      if (inFlight) return;
      inFlight = true;
      if (initial) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
      try {
        const result = await loaderRef.current();
        if (!cancelled) {
          setData(result);
          setError(null);
          setLastUpdatedAt(Date.now());
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        inFlight = false;
        if (!cancelled) {
          setLoading(false);
          setRefreshing(false);
          schedule();
        }
      }
    };

    const onVisibility = () => {
      if (cancelled) return;
      if (document.visibilityState === 'visible' && !inFlight) {
        if (timer) {
          window.clearTimeout(timer);
          timer = undefined;
        }
        void load(false);
      } else if (document.visibilityState === 'hidden' && timer) {
        window.clearTimeout(timer);
        timer = undefined;
      }
    };

    document.addEventListener('visibilitychange', onVisibility);
    void load(true);

    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, intervalMs, nonce]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  return { data, loading, refreshing, error, lastUpdatedAt, reload, setData };
}
