import { useState, useEffect } from 'react';
import { apiFetchJson } from '../lib/api';

export function useSnapshotPolling(intervalMs = 2000) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const fetchSnapshot = async () => {
      try {
        const json = await apiFetchJson('/api/visualization/snapshot');
        if (cancelled) return null;
        setData(json);
        setError(null);
        setLoading(false);
        return json;
      } catch (err) {
        if (cancelled) return null;
        setError(err);
        setLoading(false);
        throw err;
      }
      return null;
    };

    fetchSnapshot().catch(() => {});
    const interval = setInterval(fetchSnapshot, intervalMs);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [intervalMs]);

  const refresh = async () => {
    const json = await apiFetchJson('/api/visualization/snapshot');
    setData(json);
    setError(null);
    setLoading(false);
    return json;
  };

  return { data, loading, error, refresh, setData };
}
