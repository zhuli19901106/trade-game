/**
 * Lightweight local front-end performance sampling (PLT-004).
 *
 * Only public Performance API timings are collected (navigation, paint, long
 * tasks, JS heap when available, mark for app mount / first API response and
 * API call durations). Nothing is persisted or uploaded. Exposes
 * window.__tradegamePerf.snapshot for local baseline scripts / Settings.
 */

export interface FrontendPerfSnapshot {
  collected_at: string;
  user_agent: string;
  viewport: string;
  navigation: {
    dns_ms: number | null;
    tcp_ms: number | null;
    ttfb_ms: number | null;
    response_ms: number | null;
    dom_content_loaded_ms: number | null;
    load_ms: number | null;
  } | null;
  paint: {
    first_paint_ms: number | null;
    first_contentful_paint_ms: number | null;
  };
  marks: {
    app_mounted_ms: number | null;
    first_api_response_ms: number | null;
  };
  api_calls: {
    count: number;
    errors: number;
    avg_ms: number | null;
    p95_ms: number | null;
    last_ms: number | null;
  };
  long_tasks: {
    supported: boolean;
    count: number;
    total_ms: number;
    max_ms: number;
    recent_ms: number[];
  };
  memory: {
    supported: boolean;
    used_mb: number | null;
    total_mb: number | null;
    limit_mb: number | null;
  };
  resources: {
    count: number;
    transfer_kb: number | null;
  };
  notes: string[];
}

interface MemoryInfoLike {
  usedJSHeapSize?: number;
  totalJSHeapSize?: number;
  jsHeapSizeLimit?: number;
}

const state = {
  initialized: false,
  longTaskSupported: false,
  longTasks: [] as number[],
  appMountedAt: null as number | null,
  firstApiAt: null as number | null,
  apiTimings: [] as number[],
  apiErrors: 0,
};

const MAX_LONG_TASKS = 100;
const MAX_API_TIMINGS = 500;

function nowMs(): number {
  try {
    if (typeof performance !== 'undefined' && typeof performance.now === 'function') {
      return performance.now();
    }
  } catch {
    // ignore
  }
  return 0;
}

function round(value: number | null | undefined, digits = 2): number | null {
  if (value == null || !Number.isFinite(value)) return null;
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

function safeMark(name: string): number | null {
  try {
    if (typeof performance === 'undefined' || typeof performance.getEntriesByName !== 'function') return null;
    const entry = performance.getEntriesByName(name)[0];
    return entry ? round(entry.startTime, 2) : null;
  } catch {
    return null;
  }
}

function p95(values: number[]): number | null {
  if (values.length === 0) return null;
  const ordered = [...values].sort((a, b) => a - b);
  const rank = Math.max(1, Math.ceil(0.95 * ordered.length));
  return round(ordered[Math.min(ordered.length - 1, rank - 1)], 2);
}

export function initPerfMonitor(): void {
  if (state.initialized) return;
  if (typeof window === 'undefined' || typeof performance === 'undefined') return;
  state.initialized = true;
  try {
    if (typeof PerformanceObserver !== 'undefined') {
      const supported = (PerformanceObserver as unknown as { supportedEntryTypes?: string[] }).supportedEntryTypes || [];
      if (supported.includes('longtask')) {
        const observer = new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) {
            const duration = Number(entry.duration || 0);
            if (duration > 0) {
              state.longTasks.push(duration);
              if (state.longTasks.length > MAX_LONG_TASKS) state.longTasks.shift();
            }
          }
        });
        observer.observe({ entryTypes: ['longtask'] });
        state.longTaskSupported = true;
      }
    }
  } catch {
    state.longTaskSupported = false;
  }
}

export function markAppMounted(): void {
  if (state.appMountedAt != null) return;
  state.appMountedAt = round(nowMs(), 2);
  try {
    if (typeof performance !== 'undefined' && typeof performance.mark === 'function') {
      performance.mark('tg:app-mounted');
    }
  } catch {
    // ignore
  }
}

export function markFirstApiResponse(): void {
  if (state.firstApiAt != null) return;
  state.firstApiAt = round(nowMs(), 2);
  try {
    if (typeof performance !== 'undefined' && typeof performance.mark === 'function') {
      performance.mark('tg:first-api-response');
    }
  } catch {
    // ignore
  }
}

export function recordApiTiming(durationMs: number, ok: boolean): void {
  if (!Number.isFinite(durationMs) || durationMs < 0) return;
  state.apiTimings.push(round(durationMs, 2) ?? 0);
  if (state.apiTimings.length > MAX_API_TIMINGS) state.apiTimings.shift();
  if (!ok) state.apiErrors += 1;
}

export function getFrontendPerfSnapshot(): FrontendPerfSnapshot {
  const fallback: FrontendPerfSnapshot = {
    collected_at: new Date().toISOString(),
    user_agent: '',
    viewport: '',
    navigation: null,
    paint: { first_paint_ms: null, first_contentful_paint_ms: null },
    marks: { app_mounted_ms: state.appMountedAt, first_api_response_ms: state.firstApiAt },
    api_calls: { count: state.apiTimings.length, errors: state.apiErrors, avg_ms: null, p95_ms: null, last_ms: null },
    long_tasks: {
      supported: state.longTaskSupported,
      count: state.longTasks.length,
      total_ms: round(state.longTasks.reduce((sum, item) => sum + item, 0), 2) ?? 0,
      max_ms: round(state.longTasks.length ? Math.max(...state.longTasks) : null, 2) ?? 0,
      recent_ms: state.longTasks.slice(-5).map((item) => round(item, 2) ?? 0),
    },
    memory: { supported: false, used_mb: null, total_mb: null, limit_mb: null },
    resources: { count: 0, transfer_kb: null },
    notes: [
      '前端指标来自浏览器 Performance API，仅当前页面会话有效；刷新或重启后重新计时。',
      '首个 API 响应是页面加载后任意一次本地 API 请求成功返回的时刻（performance.now 相对导航起点），不是后端内部耗时。',
      '长任务仅在 Chromium 支持 PerformanceObserver("longtask") 时采样；JS 堆仅在 performance.memory 可用时显示。',
    ],
  };
  if (typeof window === 'undefined' || typeof performance === 'undefined') {
    return fallback;
  }

  let navigation: FrontendPerfSnapshot['navigation'] = null;
  try {
    const entries = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
    const nav = entries[0];
    if (nav) {
      navigation = {
        dns_ms: round(nav.domainLookupEnd - nav.domainLookupStart),
        tcp_ms: round(nav.connectEnd - nav.connectStart),
        ttfb_ms: round(nav.responseStart - nav.requestStart),
        response_ms: round(nav.responseEnd - nav.responseStart),
        dom_content_loaded_ms: round(nav.domContentLoadedEventEnd - nav.startTime),
        load_ms: round(nav.loadEventEnd - nav.startTime),
      };
    }
  } catch {
    navigation = null;
  }

  const paint: FrontendPerfSnapshot['paint'] = { first_paint_ms: null, first_contentful_paint_ms: null };
  try {
    for (const entry of performance.getEntriesByType('paint')) {
      if (entry.name === 'first-paint') paint.first_paint_ms = round(entry.startTime);
      if (entry.name === 'first-contentful-paint') paint.first_contentful_paint_ms = round(entry.startTime);
    }
  } catch {
    // keep nulls
  }

  let memory: FrontendPerfSnapshot['memory'] = { supported: false, used_mb: null, total_mb: null, limit_mb: null };
  try {
    const info = (performance as Performance & { memory?: MemoryInfoLike }).memory;
    if (info && typeof info.usedJSHeapSize === 'number') {
      memory = {
        supported: true,
        used_mb: round(info.usedJSHeapSize / 1048576, 2),
        total_mb: typeof info.totalJSHeapSize === 'number' ? round(info.totalJSHeapSize / 1048576, 2) : null,
        limit_mb: typeof info.jsHeapSizeLimit === 'number' ? round(info.jsHeapSizeLimit / 1048576, 2) : null,
      };
    }
  } catch {
    // keep unsupported
  }

  let resources: FrontendPerfSnapshot['resources'] = { count: 0, transfer_kb: null };
  try {
    const entries = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
    const totalTransfer = entries.reduce((sum, entry) => sum + (Number(entry.transferSize) || 0), 0);
    resources = {
      count: entries.length,
      transfer_kb: totalTransfer > 0 ? round(totalTransfer / 1024, 2) : null,
    };
  } catch {
    // keep defaults
  }

  const timings = state.apiTimings;
  const apiCalls: FrontendPerfSnapshot['api_calls'] = {
    count: timings.length,
    errors: state.apiErrors,
    avg_ms: timings.length ? round(timings.reduce((sum, item) => sum + item, 0) / timings.length) : null,
    p95_ms: p95(timings),
    last_ms: timings.length ? round(timings[timings.length - 1]) : null,
  };

  return {
    ...fallback,
    collected_at: new Date().toISOString(),
    user_agent: navigator.userAgent || '',
    viewport: `${window.innerWidth}×${window.innerHeight}`,
    navigation,
    paint,
    marks: {
      app_mounted_ms: state.appMountedAt ?? safeMark('tg:app-mounted'),
      first_api_response_ms: state.firstApiAt ?? safeMark('tg:first-api-response'),
    },
    api_calls: apiCalls,
    long_tasks: {
      supported: state.longTaskSupported,
      count: state.longTasks.length,
      total_ms: round(state.longTasks.reduce((sum, item) => sum + item, 0), 2) ?? 0,
      max_ms: round(state.longTasks.length ? Math.max(...state.longTasks) : null, 2) ?? 0,
      recent_ms: state.longTasks.slice(-5).map((item) => round(item, 2) ?? 0),
    },
    memory,
    resources,
  };
}

declare global {
  interface Window {
    __tradegamePerf?: {
      snapshot: () => FrontendPerfSnapshot;
    };
  }
}

if (typeof window !== 'undefined') {
  window.__tradegamePerf = { snapshot: getFrontendPerfSnapshot };
}
