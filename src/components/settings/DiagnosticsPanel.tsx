import { useCallback, useEffect, useState } from 'react';
import { Activity, Download, RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { fmtDateTime } from '../../lib/format';
import type { DiagnosticsBundle, DiagnosticsExportResponse } from '../../types';

function levelClass(level: string): string {
  if (level === 'error') return 'diag-level-error';
  if (level === 'warning') return 'diag-level-warn';
  return 'diag-level-info';
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

export function DiagnosticsPanel() {
  const [bundle, setBundle] = useState<DiagnosticsBundle | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const loadBundle = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<DiagnosticsBundle>('/api/system/diagnostics?limit=20');
      setBundle(response);
    } catch (err) {
      setError(`读取诊断信息失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBundle();
  }, [loadBundle]);

  async function handleExport() {
    if (exporting) return;
    setExporting(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.get<DiagnosticsExportResponse>('/api/system/diagnostics/export');
      const blob = new Blob([response.content], { type: response.content_type || 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = response.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setInfo(
        `已导出 ${response.filename}（${formatBytes(response.size_bytes)}，数据源 ${response.summary.providers} 个 / 最近事件 ${response.summary.events} 条 / 实验档案 ${response.summary.experiments} 份）。`,
      );
      await loadBundle();
    } catch (err) {
      setError(`导出诊断包失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setExporting(false);
    }
  }

  const events = bundle?.recent_events ?? [];
  const providers = bundle?.system.providers ?? [];
  const errorProviders = providers.filter((provider) => provider.state === 'error');

  return (
    <section className="panel diagnostics-panel" aria-label="日志与诊断包">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Activity size={15} className="accent-icon" />
            日志与诊断包（本机排障）
          </div>
          <div className="panel-subtitle">
            汇总应用版本、运行环境、数据源健康状态、缓存与本机数据计数、最近脱敏运行事件；导出一个 JSON 诊断包便于人工或 AI 排障。诊断包不包含自选备注、复盘正文、日志正文、API Key 或账户信息（本软件没有券商账户），仅保存在本机、不上传。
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
      {info && (
        <div className="banner banner-info compact-banner">
          <span>{info}</span>
          <button type="button" className="link-btn" onClick={() => setInfo(null)}>
            关闭
          </button>
        </div>
      )}

      <div className="diagnostics-summary">
        <div className="diagnostics-stat">
          <span className="muted small-text">数据源</span>
          <strong className="num">
            {providers.length} 个{errorProviders.length > 0 ? ` · ${errorProviders.length} 异常` : ' · 无异常'}
          </strong>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">本机数据文件</span>
          <strong className="num">
            {bundle ? formatBytes(bundle.data.tracked_dirs_total_bytes) : '—'}
          </strong>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">最近事件</span>
          <strong className="num">{bundle ? bundle.data.logs_events : '—'} 条</strong>
        </div>
        <div className="diagnostics-stat">
          <span className="muted small-text">生成时间</span>
          <strong className="num">{bundle ? fmtDateTime(bundle.generated_at) : '—'}</strong>
        </div>
      </div>

      <div className="backup-actions">
        <button type="button" className="btn btn-primary" disabled={exporting} onClick={() => void handleExport()}>
          <Download size={14} />
          {exporting ? '正在生成…' : '导出诊断包 JSON'}
        </button>
        <button type="button" className="btn" disabled={loading} onClick={() => void loadBundle()}>
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          刷新最近事件
        </button>
        <span className="muted small-text">{bundle?.privacy_note}</span>
      </div>

      {bundle && (
        <details className="diagnostics-events" open>
          <summary>最近运行事件（{events.length} 条，最多保留 300 条；仅脱敏摘要）</summary>
          {events.length === 0 ? (
            <p className="muted small-text">暂无记录的事件。API 校验错误、数据源失败与诊断包导出会记录在这里。</p>
          ) : (
            <ul className="diag-event-list">
              {events.slice().reverse().map((event, index) => (
                <li key={`${event.time}-${index}`} className="diag-event-item">
                  <span className={`diag-level ${levelClass(event.level)}`}>{event.level}</span>
                  <span className="muted small-text num">{fmtDateTime(event.time)}</span>
                  <span className="badge badge-muted">{event.category}</span>
                  <span className="diag-event-message">{event.message}</span>
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
    </section>
  );
}
