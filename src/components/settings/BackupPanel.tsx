import { useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import { AlertTriangle, Download, FileUp, RotateCcw } from 'lucide-react';
import { api } from '../../api/client';
import { fmtDateTime } from '../../lib/format';
import type { BackupExportResponse, BackupImportResponse } from '../../types';
import { GlossaryLink } from '../GlossaryLink';

const SECTION_LABELS: Record<string, string> = {
  watchlist: '自选与分组元数据',
  alerts: '预警规则与设置',
  screener: '关注池与选股方案',
  reviews: '每日复盘记录',
  journal: '决策 / 研究日志',
  learning: '学习任务与进度',
  funds: '我的基金',
  experiments: '实验档案（可选）',
};

function sectionCount(key: string, value: unknown): string {
  if (!value || typeof value !== 'object') return '结构无效';
  const data = value as Record<string, unknown>;
  if (key === 'watchlist') {
    return Array.isArray(data.symbols) ? `${data.symbols.length} 只自选` : '结构无效';
  }
  if (key === 'alerts') {
    return Array.isArray(data.rules) ? `${data.rules.length} 条规则` : '结构无效';
  }
  if (key === 'screener') {
    const pool = (data.pool as Record<string, unknown> | undefined)?.symbols;
    const presets = data.presets;
    return `${Array.isArray(pool) ? pool.length : 0} 只关注池 · ${Array.isArray(presets) ? presets.length : 0} 个方案`;
  }
  if (key === 'reviews') {
    return Array.isArray(data.records) ? `${data.records.length} 篇复盘` : '结构无效';
  }
  if (key === 'journal') {
    return Array.isArray(data.entries) ? `${data.entries.length} 条日志` : '结构无效';
  }
  if (key === 'learning') {
    return `${Array.isArray(data.tasks) ? data.tasks.length : 0} 项任务 · ${Array.isArray(data.quizzes) ? data.quizzes.length : 0} 题自测 · ${Array.isArray(data.concepts_read) ? data.concepts_read.length : 0} 条概念`;
  }
  if (key === 'funds') {
    return Array.isArray(data.items) ? `${data.items.length} 只我的基金` : '结构无效';
  }
  if (key === 'experiments') {
    return Array.isArray(data.records) ? `${data.records.length} 份档案` : '结构无效';
  }
  return '未识别分区（导入时忽略）';
}

interface BackupPreview {
  filename: string;
  sizeBytes: number;
  exportedAt: string;
  sections: { key: string; label: string; count: string; known: boolean }[];
  raw: unknown;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function countSummary(counts: Record<string, number>): string {
  const parts = [
    `自选 ${counts.watchlist ?? 0}`,
    `我的基金 ${counts.my_funds ?? 0}`,
    `预警 ${counts.alerts_rules ?? 0}`,
    `关注池 ${counts.screener_pool ?? 0}`,
    `方案 ${counts.screener_presets ?? 0}`,
    `复盘 ${counts.reviews ?? 0}`,
    `日志 ${counts.journal ?? 0}`,
    `学习任务 ${counts.learning_tasks ?? 0}`,
    `自测 ${counts.learning_quizzes ?? 0}`,
    `概念已读 ${counts.learning_concepts ?? 0}`,
  ];
  if (typeof counts.experiments === 'number') parts.push(`实验档案 ${counts.experiments}`);
  return parts.join(' · ');
}

export function BackupPanel() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [includeExperiments, setIncludeExperiments] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [preview, setPreview] = useState<BackupPreview | null>(null);
  const [mode, setMode] = useState<'merge' | 'replace'>('merge');
  const [result, setResult] = useState<BackupImportResponse | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    if (exporting) return;
    setExporting(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.get<BackupExportResponse>(
        `/api/daily/backup/export${includeExperiments ? '?include_experiments=true' : ''}`,
      );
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
        `已导出 ${response.filename}（${formatBytes(response.size_bytes)}）：${response.includes
          .map((key) => SECTION_LABELS[key] ?? key)
          .join('、')}。`,
      );
    } catch (err) {
      setError(`导出失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setExporting(false);
    }
  }

  async function handleFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setError(null);
    setInfo(null);
    setResult(null);
    if (file.size > 20 * 1024 * 1024) {
      setError('备份文件过大（上限约 20 MB）；请确认选择的是 Trade Game 备份 JSON。');
      setPreview(null);
      return;
    }
    try {
      const text = await file.text();
      const parsed: unknown = JSON.parse(text);
      if (
        !parsed ||
        typeof parsed !== 'object' ||
        Array.isArray(parsed) ||
        (parsed as Record<string, unknown>).format !== 'tradegame-backup' ||
        ((parsed as Record<string, unknown>).version !== 1 &&
          (parsed as Record<string, unknown>).version !== 2) ||
        typeof (parsed as Record<string, unknown>).sections !== 'object' ||
        (parsed as Record<string, unknown>).sections === null ||
        Array.isArray((parsed as Record<string, unknown>).sections)
      ) {
        throw new Error('不是有效的 Trade Game 备份文件（需 format=tradegame-backup、version=1 或 2 且包含 sections 对象）');
      }
      const raw = parsed as Record<string, unknown>;
      const sectionsObj = raw.sections as Record<string, unknown>;
      const keys = Object.keys(sectionsObj);
      if (keys.length === 0) {
        throw new Error('备份文件中没有可导入的分区');
      }
      setPreview({
        filename: file.name,
        sizeBytes: file.size,
        exportedAt: typeof raw.exported_at === 'string' ? raw.exported_at : '',
        sections: keys.map((key) => ({
          key,
          label: SECTION_LABELS[key] ?? key,
          count: sectionCount(key, sectionsObj[key]),
          known: key in SECTION_LABELS,
        })),
        raw: parsed,
      });
      setMode('merge');
    } catch (err) {
      setPreview(null);
      setError(`无法读取备份文件：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function confirmImport() {
    if (!preview || importing) return;
    if (mode === 'replace') {
      const ok = window.confirm(
        '覆盖导入（replace）会替换备份中出现分区里的现有数据（自选、预警、关注池/方案、复盘、日志、学习进度、我的基金，若包含实验档案也会替换）。确定继续吗？',
      );
      if (!ok) return;
    }
    setImporting(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.post<BackupImportResponse>('/api/daily/backup/import', {
        mode,
        backup: preview.raw,
      });
      setResult(response);
      setInfo(
        `导入完成（${response.mode === 'replace' ? '覆盖' : '合并'}）：处理 ${response.applied_sections.length} 个分区，导入条目见下方；跳过 ${response.skipped.length} 条。`,
      );
      setPreview(null);
    } catch (err) {
      setError(`导入失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setImporting(false);
    }
  }

  function resetPreview() {
    setPreview(null);
    setError(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  }

  return (
    <section className="panel backup-panel" aria-label="数据备份与恢复">
      <div className="panel-header">
        <div>
          <div className="panel-title">数据备份与恢复（本机）</div>
          <div className="panel-subtitle">
            导出 / 导入仅在本机进行：自选与元数据、预警规则/设置、关注池与选股方案、每日复盘、决策日志、学习进度、我的基金（实验档案可选）。不包含真实资金、持仓或账户信息，也不上传任何服务器；建议定期下载备份。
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

      <div className="backup-grid">
        <div className="backup-card">
          <div className="backup-card-head">
            <div>
              <h3>
                <Download size={15} />
                导出备份
              </h3>
              <p className="muted small-text">
                生成一个版本化 JSON 备份（含导出时间与免责声明），下载到本机。默认不含实验档案，避免文件过大。
              </p>
            </div>
          </div>
          <label className="alerts-check backup-check">
            <input
              type="checkbox"
              checked={includeExperiments}
              onChange={(event) => setIncludeExperiments(event.target.checked)}
            />
            同时导出实验室档案（可选，可能增大文件体积）
          </label>
          <div className="backup-actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={exporting}
              onClick={() => void handleExport()}
            >
              <Download size={14} />
              {exporting ? '正在打包…' : '下载备份 JSON'}
            </button>
            <span className="muted small-text">只读取本机数据文件并生成下载，不修改现有数据。</span>
          </div>
        </div>

        <div className="backup-card">
          <div className="backup-card-head">
            <div>
              <h3>
                <FileUp size={15} />
                从备份导入
              </h3>
              <p className="muted small-text">
                先选择备份 JSON 文件，页面会显示核对信息，再选择「合并（merge）」或「覆盖（replace）」并确认导入；非法条目进入跳过明细，不会破坏旧数据。
              </p>
            </div>
          </div>
          <input
            ref={fileInputRef}
            id="backup-file-input"
            type="file"
            accept=".json,application/json"
            className="backup-file-input"
            onChange={(event) => void handleFile(event)}
          />
          <div className="backup-actions">
            <button
              type="button"
              className="btn"
              disabled={importing}
              onClick={() => fileInputRef.current?.click()}
            >
              <FileUp size={14} />
              选择备份文件…
            </button>
            <span className="muted small-text">支持本软件导出的 `tradegame-backup` v1/v2 JSON（旧版 v1 可导入）。</span>
          </div>
        </div>
      </div>

      {preview && (
        <div className="backup-preview" aria-label="导入核对信息">
          <div className="backup-preview-head">
            <div>
              <h3>导入前核对</h3>
              <p className="muted small-text">
                文件：<strong>{preview.filename}</strong>（{formatBytes(preview.sizeBytes)}） · 导出时间{' '}
                {preview.exportedAt ? fmtDateTime(preview.exportedAt) : '未标注'}
              </p>
            </div>
            <button type="button" className="link-btn small-text" onClick={resetPreview} disabled={importing}>
              取消
            </button>
          </div>
          <ul className="backup-section-list">
            {preview.sections.map((item) => (
              <li key={item.key} className={item.known ? '' : 'is-unknown'}>
                <strong>{item.label}</strong>
                <span className="muted small-text">（{item.key}）</span>
                <span className="num">{item.count}</span>
              </li>
            ))}
          </ul>
          <div className="backup-mode-row">
            <div className="seg" role="group" aria-label="导入模式">
              <button
                type="button"
                className={mode === 'merge' ? 'active' : ''}
                aria-pressed={mode === 'merge'}
                disabled={importing}
                onClick={() => setMode('merge')}
              >
                合并 merge（推荐）
              </button>
              <button
                type="button"
                className={mode === 'replace' ? 'active' : ''}
                aria-pressed={mode === 'replace'}
                disabled={importing}
                onClick={() => setMode('replace')}
              >
                覆盖 replace
              </button>
            </div>
            <p className="muted small-text backup-mode-hint">
              {mode === 'merge'
                ? '合并：保留现有数据，追加备份中的新条目；已存在的相同记录（同日期复盘、相同 ID 日志/方案等）会跳过并列在跳过明细。'
                : '覆盖：仅替换备份中出现的分区；会清除这些分区里备份未包含的现有条目（例如未出现在备份中的复盘日期）。'}
            </p>
          </div>
          {mode === 'replace' && (
            <div className="banner banner-warn compact-banner backup-replace-warn">
              <AlertTriangle size={14} />
              <span>覆盖导入不可撤销：建议先导出当前数据作为备份。点击确认时还会再次弹窗确认。</span>
            </div>
          )}
          <div className="backup-actions">
            <button
              type="button"
              className={`btn ${mode === 'replace' ? 'btn-danger' : 'btn-primary'}`}
              disabled={importing}
              onClick={() => void confirmImport()}
            >
              <FileUp size={14} />
              {importing ? '正在导入…' : mode === 'replace' ? '确认覆盖导入' : '确认合并导入'}
            </button>
            <button type="button" className="btn" disabled={importing} onClick={resetPreview}>
              <RotateCcw size={14} />
              重新选择
            </button>
          </div>
        </div>
      )}

      {result && (
        <div className="backup-result" aria-label="导入结果">
          <div className="backup-result-head">
            <h3>导入结果 · {result.mode === 'replace' ? '覆盖（replace）' : '合并（merge）'}</h3>
            <span className="muted small-text">导入时间 {fmtDateTime(result.imported_at)}</span>
          </div>
          <p className="small-text">
            <strong>已处理分区：</strong>
            {result.applied_sections.map((key) => SECTION_LABELS[key] ?? key).join('、') || '无'}
          </p>
          <p className="muted small-text">
            <strong>导入后本机数据：</strong>
            {countSummary(result.counts)}
          </p>
          {result.warnings.length > 0 && (
            <ul className="backup-warnings">
              {result.warnings.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          )}
          {result.skipped.length > 0 ? (
            <details className="backup-skipped" open>
              <summary>跳过明细（{result.skipped.length} 条；未写入，旧数据未被破坏）</summary>
              <ul>
                {result.skipped.slice(0, 50).map((item, index) => (
                  <li key={index}>
                    <span className="badge badge-muted">{SECTION_LABELS[item.section] ?? item.section}</span>{' '}
                    <code>{item.item || '—'}</code> — {item.reason}
                  </li>
                ))}
                {result.skipped.length > 50 && (
                  <li className="muted small-text">其余 {result.skipped.length - 50} 条已省略。</li>
                )}
              </ul>
            </details>
          ) : (
            <p className="muted small-text">没有跳过条目，全部有效条目已导入。</p>
          )}
          <p className="muted small-text">{result.note}</p>
        </div>
      )}

      <p className="footnote">
        备份文件只保存在你选择下载的位置；本页面不会上传或同步到云端。学习进度/日志/复盘等均为本机学习数据，不构成投资建议。口径说明：
        <GlossaryLink id="data-backup" label="数据备份与恢复" />
      </p>
    </section>
  );
}
