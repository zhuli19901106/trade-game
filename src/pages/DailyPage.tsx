import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { AnchorHTMLAttributes } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowRight,
  Bell,
  Copy,
  Download,
  ListChecks,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';
import { ApiError, api } from '../api/client';
import { PageHeader } from '../components/PageHeader';
import { EmptyState, LoadingState } from '../components/StateViews';
import { SourceBadge } from '../components/SourceBadge';
import { GlossaryLink } from '../components/GlossaryLink';
import { AlertsCenter } from '../components/daily/AlertsCenter';
import { JournalCenter } from '../components/daily/JournalCenter';
import { ScreenerCenter } from '../components/daily/ScreenerCenter';
import { navigate } from '../hooks/useHashRoute';
import { fmtDateTime } from '../lib/format';
import type {
  DailyReviewDraft,
  DailyReviewListResponse,
  DailyReviewMeta,
  DailyReviewRecord,
  DailyReviewSaveResponse,
  DailyReviewSection,
  DailyReviewSummary,
} from '../types';

type MarkdownLinkProps = AnchorHTMLAttributes<HTMLAnchorElement> & { node?: unknown };

function MarkdownLink(props: MarkdownLinkProps) {
  const { node, href, children, ...rest } = props;
  void node;
  const external = typeof href === 'string' && /^https?:\/\//.test(href);
  return (
    <a
      href={href}
      {...rest}
      target={external ? '_blank' : undefined}
      rel={external ? 'noreferrer' : undefined}
    >
      {children}
    </a>
  );
}

const MARKDOWN_COMPONENTS = { a: MarkdownLink };
const SECTION_ORDER = [
  'indices',
  'breadth',
  'sectors',
  'moneyflow',
  'watchlist',
  'alerts',
  'news',
  'experiments',
];

function localDateStr(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function buildFinalMarkdown(autoMarkdown: string, notes: string): string {
  const trimmed = notes.trim();
  return `${autoMarkdown.trimEnd()}\n\n## 我的记录 / 明日关注\n\n${trimmed || '（未填写）'}\n`;
}

interface DailyReviewView {
  date: string;
  generated_at: string;
  saved_at: string | null;
  market_label: string;
  is_trading: boolean;
  snapshot_trade_date: string;
  sections: Record<string, DailyReviewSection>;
  auto_markdown: string;
  markdown: string;
  data_meta: DailyReviewMeta;
  caveats: string[];
  is_demo: boolean;
  stale: boolean;
  source: string;
  source_label: string;
}

function fromDraft(draft: DailyReviewDraft): DailyReviewView {
  return {
    date: draft.date,
    generated_at: draft.generated_at,
    saved_at: null,
    market_label: draft.market_status?.label || draft.data_meta?.market_status || '—',
    is_trading: Boolean(draft.market_status?.is_trading ?? draft.data_meta?.is_trading),
    snapshot_trade_date: draft.snapshot_trade_date || draft.trade_date,
    sections: draft.sections || {},
    auto_markdown: draft.auto_markdown || draft.markdown || '',
    markdown: draft.markdown || '',
    data_meta: draft.data_meta,
    caveats: draft.caveats || [],
    is_demo: Boolean(draft.is_demo),
    stale: Boolean(draft.stale),
    source: draft.source || '',
    source_label: draft.source_label || '',
  };
}

function fromSaved(record: DailyReviewRecord): DailyReviewView {
  const meta = (record.data_meta || {}) as DailyReviewMeta;
  return {
    date: record.date,
    generated_at: record.saved_at || '',
    saved_at: record.saved_at || null,
    market_label: meta.market_status || '—',
    is_trading: Boolean(meta.is_trading),
    snapshot_trade_date: meta.snapshot_trade_date || record.trade_date || record.date,
    sections: record.sections || {},
    auto_markdown: record.auto_markdown || record.markdown || '',
    markdown: record.markdown || '',
    data_meta: meta,
    caveats: record.caveats || [],
    is_demo: Boolean(record.is_demo),
    stale: Boolean(record.stale),
    source: record.source || '',
    source_label: record.source_label || '',
  };
}

function sectionSourceBadge(section: DailyReviewSection) {
  if (!section.source_label) return null;
  if (section.is_demo) {
    const mixed = section.source_label && !section.source_label.includes('演示');
    if (mixed) {
      return (
        <span className="badge badge-demo" title={`来源：${section.source_label}`}>
          含演示数据
        </span>
      );
    }
    return <SourceBadge isDemo sourceLabel="演示数据" />;
  }
  return <SourceBadge sourceLabel={section.source_label} />;
}

function SectionCard({ section }: { section: DailyReviewSection }) {
  const status = section.status || 'ok';
  return (
    <section className={`panel daily-section status-${status}`}>
      <header className="daily-section-head">
        <h3>{section.title || section.key}</h3>
        <div className="daily-section-badges">
          {status === 'placeholder' && <span className="badge badge-muted">后续里程碑</span>}
          {status === 'partial' && <span className="badge badge-warn">部分降级</span>}
          {status === 'unavailable' && <span className="badge badge-error">本节不可用</span>}
          {sectionSourceBadge(section)}
          {section.stale && <span className="badge badge-warn">缓存/过期</span>}
          {section.as_of && (
            <span className="muted small-text num">数据时间 {fmtDateTime(section.as_of)}</span>
          )}
        </div>
      </header>
      <div className="markdown daily-section-body">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
          {section.markdown || ''}
        </ReactMarkdown>
      </div>
      {section.note && <p className="daily-section-note muted small-text">说明：{section.note}</p>}
    </section>
  );
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* fall through to legacy copy */
  }
  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    textarea.remove();
    return ok;
  } catch {
    return false;
  }
}

interface DailyPageProps {
  tab?: 'review' | 'alerts' | 'screener' | 'journal';
  symbol?: string;
}

export function DailyPage({ tab = 'review', symbol }: DailyPageProps) {
  const [view, setView] = useState<DailyReviewView | null>(null);
  const [myNotes, setMyNotes] = useState('');
  const [dateInput, setDateInput] = useState('');
  const [history, setHistory] = useState<DailyReviewSummary[]>([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deletingDate, setDeletingDate] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [copied, setCopied] = useState(false);
  const requestSeq = useRef(0);
  const aliveRef = useRef(true);
  const reviewInitialized = useRef(false);

  useEffect(
    () => () => {
      aliveRef.current = false;
    },
    [],
  );

  const loadHistory = useCallback(async () => {
    try {
      const response = await api.get<DailyReviewListResponse>('/api/daily/review/list?limit=30');
      if (!aliveRef.current) return;
      setHistory(response.items || []);
      setHistoryTotal(response.total || 0);
    } catch {
      /* history list is secondary; keep the main draft usable */
    }
  }, []);

  useEffect(() => {
    if (tab !== 'review' || reviewInitialized.current) return;
    reviewInitialized.current = true;
    setLoading(true);
    const seq = ++requestSeq.current;
    (async () => {
      try {
        const [listResponse, draft] = await Promise.all([
          api.get<DailyReviewListResponse>('/api/daily/review/list?limit=30'),
          api.get<DailyReviewDraft>('/api/daily/review/draft'),
        ]);
        if (!aliveRef.current || seq !== requestSeq.current) return;
        setHistory(listResponse.items || []);
        setHistoryTotal(listResponse.total || 0);
        setDateInput(draft.date);
        let saved: DailyReviewRecord | null = null;
        if ((listResponse.items || []).some((item) => item.date === draft.date)) {
          try {
            saved = await api.get<DailyReviewRecord>(`/api/daily/review/${encodeURIComponent(draft.date)}`);
          } catch {
            saved = null;
          }
        }
        if (!aliveRef.current || seq !== requestSeq.current) return;
        if (saved) {
          setView(fromSaved(saved));
          setMyNotes(saved.my_notes || '');
          setDirty(false);
          setInfo(
            `已载入 ${saved.date} 的已保存复盘（保存于 ${fmtDateTime(saved.saved_at)}）。点击「生成/刷新草稿」可更新自动章节，手写记录会保留。`,
          );
        } else {
          setView(fromDraft(draft));
          setMyNotes('');
          setDirty(false);
        }
      } catch (err) {
        if (!aliveRef.current || seq !== requestSeq.current) return;
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (aliveRef.current && seq === requestSeq.current) setLoading(false);
      }
    })();
  }, [tab]);

  const finalMarkdown = useMemo(() => {
    if (!view) return '';
    const auto = view.auto_markdown || view.markdown || '';
    return buildFinalMarkdown(auto, myNotes);
  }, [view, myNotes]);

  const orderedSections = useMemo(() => {
    const sections = view?.sections || {};
    const keys = [
      ...SECTION_ORDER.filter((key) => sections[key]),
      ...Object.keys(sections).filter((key) => !SECTION_ORDER.includes(key)),
    ];
    return keys.map((key) => sections[key]);
  }, [view]);

  async function generateDraft(targetDate?: string, preserveNotes = true) {
    if (refreshing) return;
    const seq = ++requestSeq.current;
    setRefreshing(true);
    setError(null);
    setInfo(null);
    try {
      const date = targetDate && /^\d{4}-\d{2}-\d{2}$/.test(targetDate) ? targetDate : '';
      const response = await api.get<DailyReviewDraft>(
        `/api/daily/review/draft${date ? `?date=${encodeURIComponent(date)}` : ''}`,
      );
      if (!aliveRef.current || seq !== requestSeq.current) return;
      setView(fromDraft(response));
      setDateInput(response.date);
      if (!preserveNotes) setMyNotes('');
      setDirty(true);
      setInfo('已生成最新草稿：自动章节已更新；「我的记录 / 明日关注」保持不变。核对后记得点击「保存复盘」。');
    } catch (err) {
      if (!aliveRef.current || seq !== requestSeq.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (aliveRef.current && seq === requestSeq.current) setRefreshing(false);
    }
  }

  async function handleDateChange(newDate: string) {
    setDateInput(newDate);
    if (!newDate) return;
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    setInfo(null);
    try {
      let record: DailyReviewRecord | null = null;
      if (history.some((item) => item.date === newDate)) {
        try {
          record = await api.get<DailyReviewRecord>(`/api/daily/review/${encodeURIComponent(newDate)}`);
        } catch (err) {
          if (!(err instanceof ApiError) || err.status !== 404) throw err;
        }
      }
      if (!aliveRef.current || seq !== requestSeq.current) return;
      if (record) {
        setView(fromSaved(record));
        setMyNotes(record.my_notes || '');
        setDirty(false);
        setInfo(`已载入 ${record.date} 的已保存复盘（保存于 ${fmtDateTime(record.saved_at)}）。`);
      } else {
        const draft = await api.get<DailyReviewDraft>(
          `/api/daily/review/draft?date=${encodeURIComponent(newDate)}`,
        );
        if (!aliveRef.current || seq !== requestSeq.current) return;
        setView(fromDraft(draft));
        setDateInput(draft.date);
        setMyNotes('');
        setDirty(false);
        setInfo(
          draft.date !== newDate
            ? `所选日期超过今天，已按今天 ${draft.date} 生成草稿。`
            : `已生成 ${draft.date} 的草稿（${newDate} 尚无已保存复盘）。`,
        );
      }
    } catch (err) {
      if (!aliveRef.current || seq !== requestSeq.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (aliveRef.current && seq === requestSeq.current) setLoading(false);
    }
  }

  async function handleSave() {
    if (!view || saving) return;
    setSaving(true);
    setError(null);
    setInfo(null);
    try {
      const auto = view.auto_markdown || view.markdown || '';
      const markdown = buildFinalMarkdown(auto, myNotes);
      const response = await api.post<DailyReviewSaveResponse>('/api/daily/review/save', {
        date: view.date,
        markdown,
        my_notes: myNotes,
        auto_markdown: auto,
        sections: view.sections,
        data_meta: view.data_meta,
        caveats: view.caveats,
        is_demo: view.is_demo,
        stale: view.stale,
        trade_date: view.snapshot_trade_date,
        source: view.source,
        source_label: view.source_label,
      });
      setView((prev) =>
        prev ? { ...prev, saved_at: response.saved_at, markdown, auto_markdown: auto } : prev,
      );
      setDirty(false);
      setInfo(`已保存到本机：data/daily/reviews/${response.date}.json 与 .md（${fmtDateTime(response.saved_at)}）。`);
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(date: string) {
    if (deletingDate) return;
    const confirmed = window.confirm(
      `确定删除 ${date} 的已保存复盘吗？将同时删除本机 data/daily/reviews/${date}.json 与 ${date}.md，且不可恢复。`,
    );
    if (!confirmed) return;
    setDeletingDate(date);
    setError(null);
    setInfo(null);
    try {
      await api.del(`/api/daily/review/${encodeURIComponent(date)}`);
      await loadHistory();
      if (view?.date === date) {
        setView((prev) => (prev ? { ...prev, saved_at: null } : prev));
        setDirty(true);
      }
      setInfo(`已删除 ${date} 的已保存复盘。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDeletingDate(null);
    }
  }

  async function handleCopy() {
    if (!finalMarkdown) return;
    const ok = await copyTextToClipboard(finalMarkdown);
    if (ok) {
      setCopied(true);
      setInfo('已复制完整 Markdown（自动章节 + 我的记录）。');
      window.setTimeout(() => setCopied(false), 2000);
    } else {
      setError('复制失败，请展开「查看完整 Markdown」手动复制。');
    }
  }

  function handleDownload() {
    if (!view || !finalMarkdown) return;
    const blob = new Blob([finalMarkdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `daily-review-${view.date}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setInfo(`已导出 daily-review-${view.date}.md`);
  }

  const todayStr = localDateStr();
  const busy = loading || refreshing || saving;

  return (
    <div className="page daily-page">
      <PageHeader
        title="日常"
        subtitle="每天 5 分钟：①每日复盘（生成草稿 → 补充「我的记录 / 明日关注」→ 保存本机）②预警中心（透明规则提醒）③条件选股（候选池内线索）④决策日志（本机研究记录 + 规则型复盘提示）。只读研究工具，不构成投资建议。"
        actions={
          <button
            type="button"
            className="btn"
            onClick={() =>
              navigate(
                tab === 'alerts'
                  ? '/learn/glossary/alert-rule'
                  : tab === 'screener'
                    ? '/learn/glossary/screener'
                    : tab === 'journal'
                      ? '/learn/glossary/decision-journal'
                      : '/learn/glossary/daily-review',
              )
            }
          >
            {tab === 'alerts' ? <Bell size={14} /> : <ListChecks size={14} />}
            {tab === 'alerts'
              ? '预警口径说明'
              : tab === 'screener'
                ? '选股口径说明'
                : tab === 'journal'
                  ? '日志口径说明'
                  : '复盘口径说明'}
          </button>
        }
      />

      <div className="daily-tabs">
        <div className="daily-tab-group" role="tablist" aria-label="日常分区">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'review'}
            className={`daily-tab ${tab === 'review' ? 'active' : ''}`}
            onClick={() => navigate('/daily')}
          >
            <ListChecks size={15} />
            每日复盘
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'alerts'}
            className={`daily-tab ${tab === 'alerts' ? 'active' : ''}`}
            onClick={() => navigate('/daily?tab=alerts')}
          >
            <Bell size={15} />
            预警中心
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'screener'}
            className={`daily-tab ${tab === 'screener' ? 'active' : ''}`}
            onClick={() => navigate('/daily?tab=screener')}
          >
            <ListChecks size={15} />
            条件选股
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'journal'}
            className={`daily-tab ${tab === 'journal' ? 'active' : ''}`}
            onClick={() => navigate('/daily?tab=journal')}
          >
            <ListChecks size={15} />
            决策日志
          </button>
        </div>
        <span className="daily-tab-hint muted small-text">
          学习进度与数据备份：请到「学习中心」与「设置」
        </span>
      </div>

      {tab === 'review' && error && (
        <div className="banner banner-warn compact-banner">
          <span>{error}</span>
          <button type="button" className="link-btn" onClick={() => setError(null)}>
            关闭
          </button>
        </div>
      )}
      {tab === 'review' && info && (
        <div className="banner banner-info compact-banner">
          <span>{info}</span>
          <button type="button" className="link-btn" onClick={() => setInfo(null)}>
            关闭
          </button>
        </div>
      )}

      {tab === 'alerts' ? (
        <AlertsCenter initialSymbol={symbol} />
      ) : tab === 'screener' ? (
        <ScreenerCenter />
      ) : tab === 'journal' ? (
        <JournalCenter />
      ) : (
      <div className="daily-grid">
        <div className="daily-main">
          <section className="panel daily-toolbar">
            <div className="daily-toolbar-row">
              <label className="daily-date-field">
                <span className="muted small-text">复盘日期</span>
                <input
                  type="date"
                  className="input"
                  value={dateInput}
                  max={todayStr}
                  disabled={busy}
                  aria-label="复盘日期"
                  onChange={(event) => void handleDateChange(event.target.value)}
                />
              </label>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => void generateDraft(view?.date, true)}
              >
                <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
                {refreshing ? '生成中…' : '生成 / 刷新草稿'}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!view || busy}
                onClick={() => void handleSave()}
              >
                <Save size={14} />
                {saving ? '保存中…' : '保存复盘'}
              </button>
              <button type="button" className="btn" disabled={!view || busy} onClick={() => void handleCopy()}>
                <Copy size={14} />
                {copied ? '已复制' : '复制 Markdown'}
              </button>
              <button type="button" className="btn" disabled={!view || busy} onClick={handleDownload}>
                <Download size={14} />
                导出 .md
              </button>
            </div>

            {view && (
              <div className="daily-meta-row">
                <span className={`badge ${view.is_demo ? 'badge-demo' : 'badge-live'}`}>
                  {view.is_demo ? '含演示数据' : '真实数据'}
                </span>
                <span className="muted small-text num">
                  数据交易日 {view.snapshot_trade_date}
                </span>
                <span className="muted small-text">
                  {view.market_label}
                  {view.is_trading ? '（盘中快照）' : ''}
                </span>
                <span className="muted small-text">
                  生成于 {fmtDateTime(view.saved_at ? view.saved_at : view.generated_at)}
                </span>
                {view.saved_at ? (
                  <span className="badge badge-live">已保存 {fmtDateTime(view.saved_at)}</span>
                ) : (
                  <span className="badge badge-warn">未保存</span>
                )}
                {dirty && <span className="badge badge-warn">有改动未保存</span>}
                <span className="muted small-text">来源：{view.source_label || '—'}</span>
              </div>
            )}

            {view?.is_demo && (
              <div className="banner banner-warn compact-banner daily-demo-banner">
                含演示数据：标记为「演示数据」的章节由程序模拟生成，仅用于界面演示与流程验证，不能用于任何真实投资判断；标记「含演示数据」的章节表示其中部分子项回退为演示数据。
              </div>
            )}

            {view && view.caveats.length > 0 && (
              <details className="daily-caveats">
                <summary>数据来源与局限（{view.caveats.length} 条）</summary>
                <ul>
                  {view.caveats.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </details>
            )}
          </section>

          {loading && !view && (
            <div className="panel">
              <LoadingState text="正在生成复盘草稿…" />
            </div>
          )}

          {view && (
            <>
              {loading && (
                <div className="banner banner-info compact-banner">正在载入所选日期的复盘…</div>
              )}
              <div className="daily-sections">
                {orderedSections.length === 0 && (
                  <div className="panel">
                    <EmptyState message="该复盘没有结构化章节（仅保存了 Markdown），请查看下方完整 Markdown 或重新生成草稿。" />
                  </div>
                )}
                {orderedSections.map((section) => (
                  <SectionCard key={section.key} section={section} />
                ))}
              </div>

              <section className="panel daily-notes-panel">
                <div className="daily-notes-head">
                  <div>
                    <h3>我的记录 / 明日关注</h3>
                    <p className="muted small-text">
                      手写内容独立保存；点击「生成/刷新草稿」只更新自动章节，不会覆盖这里。保存时与自动章节合并为一份完整 Markdown（不写买卖指令，不预测涨跌）。
                    </p>
                  </div>
                  <span className="muted small-text num">{myNotes.length} 字</span>
                </div>
                <textarea
                  className="input daily-notes-input"
                  rows={8}
                  value={myNotes}
                  aria-label="我的记录与明日关注"
                  placeholder="例如：今天观察到了什么？你的判断依据是什么？有没有冲动交易/追涨的念头？明天想继续研究什么？（仅用于个人学习复盘）"
                  onChange={(event) => {
                    setMyNotes(event.target.value);
                    setDirty(true);
                  }}
                />
                <details className="daily-final-preview">
                  <summary>查看完整 Markdown（自动章节 + 我的记录，保存 / 复制 / 导出的内容）</summary>
                  <pre>{finalMarkdown}</pre>
                </details>
                <div className="daily-notes-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={() => void handleSave()}
                  >
                    <Save size={14} />
                    {saving ? '保存中…' : '保存复盘'}
                  </button>
                  <button type="button" className="btn" disabled={busy} onClick={() => void handleCopy()}>
                    <Copy size={14} />
                    {copied ? '已复制' : '复制 Markdown'}
                  </button>
                  <button type="button" className="btn" disabled={busy} onClick={handleDownload}>
                    <Download size={14} />
                    导出 .md
                  </button>
                </div>
              </section>
            </>
          )}
        </div>

        <aside className="daily-side">
          <section className="panel daily-history">
            <div className="daily-history-head">
              <h3>已保存复盘</h3>
              <button type="button" className="link-btn small-text" onClick={() => void loadHistory()}>
                <RefreshCw size={12} />
                刷新列表
              </button>
            </div>
            {history.length === 0 ? (
              <EmptyState message="还没有保存过复盘。生成草稿后点击「保存复盘」。" />
            ) : (
              <div className="daily-history-list">
                {history.map((item) => (
                  <div
                    key={item.date}
                    className={`daily-history-item ${view?.date === item.date ? 'active' : ''}`}
                  >
                    <button
                      type="button"
                      className="daily-history-main"
                      onClick={() => void handleDateChange(item.date)}
                    >
                      <span className="daily-history-date num">{item.date}</span>
                      <span className="muted small-text">
                        {fmtDateTime(item.saved_at)} · {item.has_notes ? '含手写记录' : '无手写记录'}
                        {item.is_demo ? ' · 含演示' : ''}
                      </span>
                    </button>
                    <button
                      type="button"
                      className="icon-btn daily-history-del"
                      title="删除该日复盘"
                      aria-label={`删除 ${item.date} 的复盘`}
                      disabled={deletingDate === item.date}
                      onClick={() => void handleDelete(item.date)}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            )}
            {historyTotal > history.length && (
              <p className="muted small-text">
                共 {historyTotal} 条，此处显示最近 {history.length} 条。
              </p>
            )}
            <p className="muted small-text daily-history-path">
              保存位置：本机 <code>data/daily/reviews/</code>（YYYY-MM-DD.json 与 .md）；不上传、不接入券商。
            </p>
          </section>

          <section className="panel daily-tips">
            <h3>使用说明</h3>
            <ul>
              <li>默认日期为最近交易日；周末或节假日自动落到上一交易日。草稿始终基于当前最新快照，不回溯历史某日数据（若手动选择旧日期会标注）。</li>
              <li>每一节都有来源、时间与是否演示标记；某节不可用时显示原因，不补 0、不悄悄省略。</li>
              <li>预警触发章节来自「预警中心」触发日志；若尚无规则或未触发，会明确显示占位/暂无，不生成模拟预警、虚构公告或社区情绪。</li>
              <li>「实验档案与学习」展示最近 5 条实验档案；学习进度（第一周任务、自测自评、概念/章节已读）保存在学习中心与本机后端 <code>data/daily/learning_progress.json</code>。</li>
              <li>本页仅用于学习复盘，不构成投资建议，不预测涨跌；演示数据不得用于任何真实投资决策。</li>
            </ul>
            <div className="daily-tips-links">
              <GlossaryLink id="daily-review" label="每日复盘草稿" />
              <GlossaryLink id="provenance" label="数据溯源" />
              <GlossaryLink id="demo-data" label="演示数据" />
              <button
                type="button"
                className="link-btn glossary-link"
                onClick={() => navigate('/learn/09-experiment-template')}
              >
                <span>实验记录模板</span>
                <ArrowRight size={12} />
              </button>
            </div>
          </section>
        </aside>
      </div>
      )}
    </div>
  );
}
