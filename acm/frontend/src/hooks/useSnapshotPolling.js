import { useState, useEffect, useRef } from 'react';
import { apiFetchJson } from '../lib/api';

const INITIAL_FAILURES_BEFORE_OUTAGE = 3;

export function useSnapshotPolling(intervalMs = 2000) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [connectionState, setConnectionState] = useState('connecting');
  const hasLiveDataRef = useRef(false);
  const failureCountRef = useRef(0);

  useEffect(() => {
    let cancelled = false;

    const fetchSnapshot = async () => {
      try {
        const json = await apiFetchJson('/api/visualization/snapshot');
        if (cancelled) return null;
        setData(json);
        setError(null);
        setLoading(false);
        setConnectionState('live');
        hasLiveDataRef.current = true;
        failureCountRef.current = 0;
        return json;
      } catch (err) {
        if (cancelled) return null;
        failureCountRef.current += 1;
        if (!hasLiveDataRef.current && failureCountRef.current < INITIAL_FAILURES_BEFORE_OUTAGE) {
          setConnectionState('connecting');
          setError(null);
          setLoading(true);
          return null;
        }
        setError(err);
        setLoading(false);
        if (!hasLiveDataRef.current) {
          setConnectionState('backend unavailable');
        } else if (failureCountRef.current >= 3) {
          setConnectionState('reconnecting');
        }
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
    try {
      const json = await apiFetchJson('/api/visualization/snapshot');
      setData(json);
      setError(null);
      setLoading(false);
      setConnectionState('live');
      hasLiveDataRef.current = true;
      failureCountRef.current = 0;
      return json;
    } catch (err) {
      failureCountRef.current += 1;
      if (!hasLiveDataRef.current && failureCountRef.current < INITIAL_FAILURES_BEFORE_OUTAGE) {
        setConnectionState('connecting');
        setError(null);
        setLoading(true);
        throw err;
      }
      setError(err);
      setLoading(false);
      if (!hasLiveDataRef.current) {
        setConnectionState('backend unavailable');
      } else if (failureCountRef.current >= 3) {
        setConnectionState('reconnecting');
      }
      throw err;
    }
  };

  return { data, loading, error, refresh, setData, connectionState };
}
