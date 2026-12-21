import { useCallback, useEffect, useState } from 'react';
import { Activity, RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { fmtDateTime } from '../../lib/format';
import { getFrontendPerfSnapshot } from '../../lib/perf';
import type { FrontendPerfSnapshot } from '../../lib/perf';
import type { PerformanceSnapshot } from '../../types';

function fmtMs(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (value >= 1000) return `${(value / 1000).toFixed(2)} s`;
  return `${value.toFixed(value < 100 ? 1 : 0)} ms`;
}

function fmtMb(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(1)} MB`;
}

export function PerformancePanel() {
  const [snapshot, setSnapshot] = useState<PerformanceSnapshot | null>(null);
  const [frontend, setFrontend] = useState<FrontendPerfSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setFrontend(getFrontendPerfSnapshot());
    try {
      const response = await api.get<PerformanceSnapshot>('/api/system/performance?routes=20');
      setSnapshot(response);
    } catch (err) {
      setError(`读取性能采样失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
      setFrontend(getFrontendPerfSnapshot());
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const overall = snapshot?.requests.overall;
  const routes = snapshot?.requests.routes ?? [];
  const marks = frontend?.marks;
  const paint = frontend?.paint;
  const navigation = frontend?.navigation;
  const longTasks = frontend?.long_tasks;
  const memory = frontend?.memory;
  const apiCalls = frontend?.api_calls;

  return (
    <section className="panel performance-panel" aria-label="性能基线">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Activity size={15} className="accent-icon" />
            性能基线（本机采样）
          </div>
          <div className="panel-subtitle">
            展示当前页面的首屏/FCP/长任务/JS 堆与后端 /api/* 请求耗时分布（p50/p95/p99）。仅本机运行期采样，不上传、不持久化，用于同一机器前后回归对比，不是外部 SLA 或绝对性能承诺。
          </div>
        </div>
      </div>

      {error && (
        <div className="banner banner-warn compact-banner">
          <span>{error}</span>
          <button type="button" className="link-btn" onClick={() => setError(null)}>
            关闭
          </button>
        </div>
      )}

      <div className="diagnostics-summary">
        <div className="diagnostics-stat">
          <span className="muted small-text">首屏 · 首个 API 响应</span>
          <strong className="num">{fmtMs(marks?.first_api_response_ms)}</strong>
          <span className="muted small-text">页面挂载 {fmtMs(marks?.app_mounted_ms)}</span>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">First Contentful Paint</span>
          <strong className="num">{fmtMs(paint?.first_contentful_paint_ms)}</strong>
          <span className="muted small-text">
            DOMContentLoaded {fmtMs(navigation?.dom_content_loaded_ms)} · load {fmtMs(navigation?.load_ms)}
          </span>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">后端 API p95</span>
          <strong className="num">{fmtMs(overall?.p95_ms)}</strong>
          <span className="muted small-text">
            {overall ? `共 ${overall.total_requests} 次 · 错误 ${overall.error_requests} · 样本 ${overall.samples_kept}/${overall.sample_capacity}` : '加载中…'}
          </span>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">JS 堆内存</span>
          <strong className="num">
            {memory?.supported ? `${fmtMb(memory.used_mb)} / ${fmtMb(memory.limit_mb)}` : '—'}
          </strong>
          <span className="muted small-text">
            {longTasks?.supported
              ? `长任务 ${longTasks.count} 个 · 合计 ${fmtMs(longTasks.total_ms)} · 最大 ${fmtMs(longTasks.max_ms)}`
              : '当前环境不支持长任务采样'}
          </span>
        </div>
      </div>

      <div className="backup-actions">
        <button type="button" className="btn" disabled={loading} onClick={() => void load()}>
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          刷新采样
        </button>
        <span className="muted small-text">
          {snapshot
            ? `后端采样时间 ${fmtDateTime(snapshot.generated_at)} · 进程运行 ${snapshot.runtime.process_uptime_seconds.toFixed(0)} s · 启动 ${snapshot.runtime.boot_seconds != null ? `${snapshot.runtime.boot_seconds.toFixed(2)} s` : '—'}${snapshot.runtime.boot_basis === 'electron_spawn' ? '（后端进程→服务就绪）' : snapshot.runtime.boot_basis === 'module_import' ? '（模块导入→服务就绪）' : ''}`
            : ''}
        </span>
      </div>

      <div className="settings-grid perf-grid">
        <div>
          <h4 className="perf-subtitle">后端 API 延迟（最近样本）</h4>
          {routes.length === 0 ? (
            <p className="muted small-text">尚无 /api 请求样本；使用页面或刷新采样后会出现。</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table compact-table perf-route-table">
                <thead>
                  <tr>
                    <th>方法</th>
                    <th>路由（模板）</th>
                    <th className="align-right">请求数</th>
                    <th className="align-right">错误</th>
                    <th className="align-right">p50</th>
                    <th className="align-right">p95</th>
                    <th className="align-right">p99</th>
                    <th className="align-right">最大</th>
                  </tr>
                </thead>
                <tbody>
                  {routes.map((route) => (
                    <tr key={`${route.method}-${route.route}`}>
                      <td className="num">{route.method}</td>
                      <td className="route-cell"><code>{route.route}</code></td>
                      <td className="align-right num">{route.count}</td>
                      <td className={`align-right num ${route.error_count > 0 ? 'up' : 'muted'}`}>{route.error_count}</td>
                      <td className="align-right num">{fmtMs(route.p50_ms)}</td>
                      <td className="align-right num">{fmtMs(route.p95_ms)}</td>
                      <td className="align-right num">{fmtMs(route.p99_ms)}</td>
                      <td className="align-right num">{fmtMs(route.max_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {snapshot && snapshot.requests.routes_total > routes.length && (
            <p className="footnote">仅展示请求数最多的前 {routes.length} 个路由（共 {snapshot.requests.routes_total} 个）。</p>
          )}
        </div>

        <div>
          <h4 className="perf-subtitle">前端会话细节</h4>
          <dl className="kv kv-wide perf-kv">
            <dt>页面挂载</dt>
            <dd className="num">{fmtMs(marks?.app_mounted_ms)}</dd>
            <dt>首个 API 响应</dt>
            <dd className="num">{fmtMs(marks?.first_api_response_ms)}</dd>
            <dt>FCP / FP</dt>
            <dd className="num">{fmtMs(paint?.first_contentful_paint_ms)} / {fmtMs(paint?.first_paint_ms)}</dd>
            <dt>TTFB / DOMContentLoaded</dt>
            <dd className="num">{fmtMs(navigation?.ttfb_ms)} / {fmtMs(navigation?.dom_content_loaded_ms)}</dd>
            <dt>DNS / TCP / 响应</dt>
            <dd className="num">{fmtMs(navigation?.dns_ms)} / {fmtMs(navigation?.tcp_ms)} / {fmtMs(navigation?.response_ms)}</dd>
            <dt>前端 API 调用</dt>
            <dd className="num">
              {apiCalls ? `${apiCalls.count} 次 · 错误 ${apiCalls.errors} · 平均 ${fmtMs(apiCalls.avg_ms)} · p95 ${fmtMs(apiCalls.p95_ms)} · 最近 ${fmtMs(apiCalls.last_ms)}` : '—'}
            </dd>
            <dt>长任务（longtask）</dt>
            <dd className="num">
              {longTasks?.supported
                ? `${longTasks.count} 个 · 合计 ${fmtMs(longTasks.total_ms)} · 最大 ${fmtMs(longTasks.max_ms)}`
                : '不支持（需 Chromium PerformanceObserver longtask）'}
            </dd>
            <dt>JS 堆内存</dt>
            <dd className="num">
              {memory?.supported
                ? `${fmtMb(memory.used_mb)} / 总量 ${fmtMb(memory.total_mb)} / 上限 ${fmtMb(memory.limit_mb)}`
                : '当前环境不提供 performance.memory'}
            </dd>
            <dt>资源加载</dt>
            <dd className="num">
              {frontend ? `${frontend.resources.count} 个资源${frontend.resources.transfer_kb != null ? ` · 传输 ${frontend.resources.transfer_kb.toFixed(1)} KB` : ''}` : '—'}
            </dd>
            <dt>视口 / 平台</dt>
            <dd>
              {frontend ? `${frontend.viewport} · ${snapshot?.runtime.platform ?? ''}` : '—'}
            </dd>
            <dt>后端进程</dt>
            <dd className="num">
              {snapshot ? `启动 ${snapshot.runtime.boot_seconds != null ? `${snapshot.runtime.boot_seconds.toFixed(2)} s` : '—'} · 已运行 ${snapshot.runtime.process_uptime_seconds.toFixed(0)} s · Python ${snapshot.runtime.python}` : '—'}
            </dd>
          </dl>
        </div>
      </div>

      {snapshot && (
        <ul className="perf-notes">
          {snapshot.notes.map((note, index) => (
            <li key={index} className="muted small-text">{note}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
