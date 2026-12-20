import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import type { AlertEvaluateResponse, AlertLogEntry, AlertStatus } from '../types';

export const ALERTS_CHANGED_EVENT = 'tg-alerts-changed';
const POLL_MS = 25000;
const STATUS_MS = 30000;

export interface AlertToastData {
  id: string;
  title: string;
  lines: string[];
}

export interface AlertMonitorState {
  unreadCount: number;
  todayCount: number;
  status: AlertStatus | null;
  toast: AlertToastData | null;
  dismissToast: () => void;
  refreshStatus: () => Promise<AlertStatus | null>;
}

/**
 * App-level best-effort alert monitor:
 * - always refreshes the light-weight unread/today counters;
 * - only during trading hours (and while the document is visible) calls the
 *   local evaluate endpoint every 25 seconds, pops an in-app toast on new
 *   triggers and, if enabled by the user and permitted, a desktop notification.
 * Nothing runs once the app is closed.
 */
export function useAlertMonitor(): AlertMonitorState {
  const [unreadCount, setUnreadCount] = useState(0);
  const [todayCount, setTodayCount] = useState(0);
  const [status, setStatus] = useState<AlertStatus | null>(null);
  const [toast, setToast] = useState<AlertToastData | null>(null);
  const busyRef = useRef(false);
  const toastTimerRef = useRef<number | undefined>(undefined);

  const dismissToast = useCallback(() => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = undefined;
    }
    setToast(null);
  }, []);

  const refreshStatus = useCallback(async (): Promise<AlertStatus | null> => {
    try {
      const data = await api.get<AlertStatus>('/api/daily/alerts/status');
      setStatus(data);
      setUnreadCount(data.unread_count);
      setTodayCount(data.today_trigger_count);
      return data;
    } catch {
      return null;
    }
  }, []);

  const showToast = useCallback((triggers: AlertLogEntry[]) => {
    if (!triggers.length) return;
    setToast({
      id: `${Date.now()}`,
      title: `规则触发 ${triggers.length} 条 · 值得看一眼`,
      lines: triggers.slice(0, 4).map((item) => `${item.name}：${item.reason}`),
    });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 10000);
  }, []);

  const pollEvaluate = useCallback(async () => {
    if (busyRef.current || document.visibilityState === 'hidden') return;
    busyRef.current = true;
    try {
      const current = await refreshStatus();
      if (!current || !current.market_status?.is_trading) return;
      const result = await api.post<AlertEvaluateResponse>('/api/daily/alerts/evaluate');
      setUnreadCount(result.unread_count);
      setTodayCount(result.today_trigger_count);
      if (result.triggers.length > 0) {
        showToast(result.triggers);
        window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
        if (
          current.desktop_notify &&
          typeof Notification !== 'undefined' &&
          Notification.permission === 'granted'
        ) {
          for (const trigger of result.triggers.slice(0, 3)) {
            try {
              new Notification('Trade Game · 规则触发', {
                body: `${trigger.name}：${trigger.reason}（仅提示研究，不构成买卖建议）`,
              });
            } catch {
              /* system notification is optional; ignore failures */
            }
          }
        }
      }
    } catch {
      /* polling is best-effort; manual evaluate surfaces errors */
    } finally {
      busyRef.current = false;
    }
  }, [refreshStatus, showToast]);

  useEffect(() => {
    void refreshStatus();
    const evalTimer = window.setInterval(() => {
      void pollEvaluate();
    }, POLL_MS);
    const statusTimer = window.setInterval(() => {
      void refreshStatus();
    }, STATUS_MS);
    const onVisibility = () => {
      if (document.visibilityState === 'visible') void refreshStatus();
    };
    const onChanged = () => {
      void refreshStatus();
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener(ALERTS_CHANGED_EVENT, onChanged);
    return () => {
      window.clearInterval(evalTimer);
      window.clearInterval(statusTimer);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener(ALERTS_CHANGED_EVENT, onChanged);
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    };
  }, [pollEvaluate, refreshStatus]);

  return { unreadCount, todayCount, status, toast, dismissToast, refreshStatus };
}
