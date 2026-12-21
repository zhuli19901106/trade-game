import { markFirstApiResponse, recordApiTiming } from '../lib/perf';

declare global {
  interface Window {
    tradegame?: {
      apiBaseUrl: string;
      desktop: boolean;
      platform: string;
    };
  }
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const fromDesktop = window.tradegame?.apiBaseUrl;
  if (fromDesktop) return fromDesktop.replace(/\/$/, '');
  const fromEnv = import.meta.env.VITE_API_BASE as string | undefined;
  return (fromEnv || 'http://127.0.0.1:8765').replace(/\/$/, '');
}

function nowMs(): number {
  try {
    return typeof performance !== 'undefined' && typeof performance.now === 'function' ? performance.now() : 0;
  } catch {
    return 0;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const startedAt = nowMs();
  let ok = false;
  try {
    let response: Response;
    try {
      response = await fetch(`${getApiBaseUrl()}${path}`, {
        ...init,
        headers: {
          'Content-Type': 'application/json',
          ...(init?.headers || {}),
        },
      });
    } catch {
      throw new ApiError('无法连接本地数据服务，请确认后端已启动（npm run dev 会自动启动）。', 0);
    }

    if (!response.ok) {
      let detail = `请求失败（HTTP ${response.status}）`;
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload?.detail === 'string') {
          detail = payload.detail;
        } else if (Array.isArray(payload?.detail)) {
          detail = payload.detail
            .map((item) => {
              if (item && typeof item === 'object' && 'msg' in item) {
                const record = item as { msg?: unknown; loc?: unknown };
                const location = Array.isArray(record.loc)
                  ? record.loc.filter((part) => part !== 'body').join('.')
                  : '';
                return location ? `${location}: ${String(record.msg)}` : String(record.msg);
              }
              return String(item);
            })
            .join('；');
        } else if (payload?.detail) {
          detail = JSON.stringify(payload.detail);
        }
      } catch {
        // keep the default message
      }
      throw new ApiError(detail, response.status);
    }

    const payload = (await response.json()) as T;
    ok = true;
    return payload;
  } finally {
    const duration = Math.max(0, nowMs() - startedAt);
    recordApiTiming(duration, ok);
    if (ok) markFirstApiResponse();
  }
}

export const api = {
  get<T>(path: string): Promise<T> {
    return request<T>(path);
  },
  post<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: 'POST',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  patch<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: 'PATCH',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  put<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: 'PUT',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  del<T>(path: string): Promise<T> {
    return request<T>(path, { method: 'DELETE' });
  },
};
