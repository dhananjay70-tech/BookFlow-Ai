import { useCallback, useEffect, useRef, useState } from 'react';
import { extractErrorMessage, getJob, subscribeJobEvents } from '../services/api';
import { setLastJobId } from '../utils/formatters';

export function useJobStatus(jobId, { pollIntervalMs = 3500, enableSse = true } = {}) {
  const [job, setJob] = useState(null);
  const [loading, setLoading] = useState(Boolean(jobId));
  const [error, setError] = useState('');
  const [sseConnected, setSseConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState(null);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    if (!jobId) {
      setJob(null);
      setLoading(false);
      return null;
    }
    try {
      const data = await getJob(jobId);
      if (isMountedRef.current) {
        setJob(data);
        setError('');
        setLastJobId(jobId);
      }
      return data;
    } catch (err) {
      if (isMountedRef.current) {
        setError(extractErrorMessage(err, 'Failed to fetch job status.'));
      }
      return null;
    } finally {
      if (isMountedRef.current) {
        setLoading(false);
      }
    }
  }, [jobId]);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setLoading(false);
      return undefined;
    }
    setLoading(true);
    setLastJobId(jobId);
    refresh();

    let unsubscribe = () => {};
    if (enableSse && typeof window !== 'undefined' && 'EventSource' in window) {
      unsubscribe = subscribeJobEvents(jobId, {
        onEvent: (eventName, payload) => {
          if (!isMountedRef.current) return;
          setSseConnected(true);
          setLastEvent({ eventName, payload, receivedAt: Date.now() });

          if (eventName === 'snapshot' || eventName === 'heartbeat') {
            setJob(payload);
            setError('');
            setLoading(false);
          } else {
            // Merge live update fields immediately, then reconcile full DB payload
            setJob((prev) => (prev ? { ...prev, ...payload } : prev));
            if (
              ['stage_completed', 'job_completed', 'job_failed', 'job_cancelled'].includes(
                eventName,
              )
            ) {
              refresh();
            }
          }
        },
        onError: () => {
          if (isMountedRef.current) {
            setSseConnected(false);
          }
        },
      });
    }

    return () => {
      unsubscribe();
      setSseConnected(false);
    };
  }, [jobId, enableSse, refresh]);

  // Live fallback polling while a job is active or waiting on user action
  useEffect(() => {
    if (!jobId) return undefined;
    const isActive =
      !job ||
      ['running', 'paused_for_auth', 'awaiting_confirmation'].includes(job.status);

    if (!isActive && sseConnected) return undefined;

    const timer = window.setInterval(() => {
      if (
        !job ||
        ['running', 'paused_for_auth', 'awaiting_confirmation'].includes(job.status) ||
        !sseConnected
      ) {
        refresh();
      }
    }, pollIntervalMs);

    return () => window.clearInterval(timer);
  }, [jobId, job, pollIntervalMs, sseConnected, refresh]);

  // Real-time ticking counter for wall elapsed time when job has started & not completed
  const [liveElapsedSeconds, setLiveElapsedSeconds] = useState(0);
  useEffect(() => {
    if (!job) {
      setLiveElapsedSeconds(0);
      return undefined;
    }
    const baseElapsed = Number(job.time_report?.wall_elapsed_seconds ?? job.elapsed_seconds ?? 0);
    setLiveElapsedSeconds(baseElapsed);

    if (job.completed_at || ['completed', 'failed', 'cancelled'].includes(job.status)) {
      return undefined;
    }

    const refStart = job.started_at || job.created_at;
    if (!refStart) return undefined;
    const startMs = new Date(refStart).getTime();
    if (Number.isNaN(startMs)) return undefined;

    const tick = window.setInterval(() => {
      const nowSec = Math.max(0, (Date.now() - startMs) / 1000);
      setLiveElapsedSeconds(nowSec);
    }, 1000);

    return () => window.clearInterval(tick);
  }, [job]);

  return {
    job,
    loading,
    error,
    sseConnected,
    lastEvent,
    liveElapsedSeconds,
    refresh,
  };
}
