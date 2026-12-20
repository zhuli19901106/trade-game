import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  BookOpen,
  Download,
  FileJson,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { fmtDateTime } from '../../lib/format';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, LoadingState } from '../StateViews';
import type {
  JournalEntry,
  JournalExportResponse,
  JournalListResponse,
  JournalSaveResponse,
  JournalTip,
} from '../../types';

const KIND_OPTIONS = [
  { value: 'note', label: '笔记 / 反思' },
  { value: 'trade_review', label: '交易复盘' },
  { value: 'decision', label: '决策记录' },
];
const KIND_LABELS: Record<string, string> = {
  note: '笔记 / 反思',
  trade_review: '交易复盘',
  decision: '决策记录',
};
const EMOTION_OPTIONS = [
  { value: '', label: '不记录' },
  { value: '1', label: '1 · 很平稳' },
  { value: '2', label: '2 · 平稳' },
  { value: '3', label: '3 · 中性' },
  { value: '4', label: '4 · 波动' },
  { value: '5', label: '5 · 很强烈' },
];
const FOLLOWED_OPTIONS = [
  { value: 'unset', label: '未记录' },
  { value: 'yes', label: '是（按计划）' },
  { value: 'no', label: '否（未按计划）' },
];

function todayLocalIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function parseTags(text: string): string[] {
  const tags: string[] = [];
  for (const part of text.split(/[,，;；\s]+/)) {
    const value = part.trim().replace(/^#/, '');
    if (value && !tags.includes(value)) tags.push(value);
  }
  return tags;
}

function followedLabel(value: boolean | null): string {
  if (value === true) return '按计划';
  if (value === false) return '未按计划';
  return '是否按计划：未记录';
}

function followedBadge(value: boolean | null): string {
  if (value === true) return 'badge badge-live';
  if (value === false) return 'badge badge-warn';
  return 'badge badge-muted';
}

export function JournalCenter() {
  const [data, setData] = useState<JournalListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [filterKind, setFilterKind] = useState<'all' | 'note' | 'trade_review' | 'decision'>('all');

  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [date, setDate] = useState(todayLocalIso());
  const [kind, setKind] = useState('note');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [emotion, setEmotion] = useState('');
  const [followed, setFollowed] = useState<'unset' | 'yes' | 'no'>('unset');
  const [tagsInput, setTagsInput] = useState('');

  const aliveRef = useRef(true);
  const today = todayLocalIso();

  const loadEntries = useCallback(async () => {
    try {
      const response = await api.get<JournalListResponse>('/api/daily/journal/entries?limit=200');
      if (aliveRef.current) setData(response);
    } catch (err) {
      if (aliveRef.current) setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    aliveRef.current = true;
    (async () => {
      setLoading(true);
      await loadEntries();
      if (aliveRef.current) setLoading(false);
    })();
    return () => {
      aliveRef.current = false;
    };
  }, [loadEntries]);

  function resetForm() {
    setEditingId(null);
    setDate(todayLocalIso());
    setKind('note');
    setTitle('');
    setBody('');
    setEmotion('');
    setFollowed('unset');
    setTagsInput('');
  }

  function openCreate() {
    resetForm();
    setFormOpen(true);
    setError(null);
    setInfo(null);
  }

  function openEdit(entry: JournalEntry) {
    setEditingId(entry.id);
    setDate(entry.date);
    setKind(entry.kind);
    setTitle(entry.title);
    setBody(entry.body || '');
    setEmotion(entry.emotion != null ? String(entry.emotion) : '');
    setFollowed(entry.followed_plan === true ? 'yes' : entry.followed_plan === false ? 'no' : 'unset');
    setTagsInput((entry.tags ?? []).join(', '));
    setFormOpen(true);
    setError(null);
    setInfo(null);
    window.setTimeout(() => {
      document.querySelector('.journal-form')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
  }

  async function submitEntry(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setInfo(null);
    if (!date) {
      setError('请选择日志日期。');
      return;
    }
    if (date > today) {
      setError('日志日期不能晚于今天。');
      return;
    }
    if (!title.trim()) {
      setError('请填写标题（1–80 个字符）。');
      return;
    }
    if (title.trim().length > 80) {
      setError('标题不能超过 80 个字符。');
      return;
    }
    if (body.length > 10000) {
      setError('正文不能超过 10000 个字符。');
      return;
    }
    const tags = parseTags(tagsInput);
    if (tags.length > 12) {
      setError('标签最多 12 个（可用逗号或空格分隔）。');
      return;
    }
    if (tags.some((tag) => tag.length > 20)) {
      setError('单个标签不能超过 20 个字符。');
      return;
    }
    const payload = {
      date,
      kind,
      title: title.trim(),
      body,
      emotion: emotion === '' ? null : Number(emotion),
      followed_plan: followed === 'unset' ? null : followed === 'yes',
      tags,
    };
    setBusy(true);
    try {
      if (editingId) {
        await api.put<JournalSaveResponse>(`/api/daily/journal/entries/${encodeURIComponent(editingId)}`, payload);
        setInfo('日志已更新（同一内容重复保存不会增加修改次数）。');
      } else {
        const response = await api.post<JournalSaveResponse>('/api/daily/journal/entries', payload);
        setInfo(`日志已保存：${response.entry.title}（${response.entry.date}）。`);
      }
      setFormOpen(false);
      resetForm();
      await loadEntries();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function deleteEntry(entry: JournalEntry) {
    if (busy) return;
    if (!window.confirm(`确定删除日志「${entry.title}」（${entry.date}）吗？删除后不可恢复。`)) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      await api.del(`/api/daily/journal/entries/${encodeURIComponent(entry.id)}`);
      if (editingId === entry.id) {
        setFormOpen(false);
        resetForm();
      }
      await loadEntries();
      setInfo(`已删除日志「${entry.title}」。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function exportJournal(format: 'markdown' | 'json') {
    if (busy) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.get<JournalExportResponse>(
        `/api/daily/journal/export?format=${encodeURIComponent(format)}`,
      );
      const blob = new Blob([response.content], { type: response.content_type || 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = response.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setInfo(`已导出 ${response.filename}（${response.count} 条日志，仅本机内容）。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const items = data?.items ?? [];
  const tips = data?.tips ?? [];
  const tipRules = data?.tip_rules ?? [];
  const filteredItems = useMemo(
    () => items.filter((item) => filterKind === 'all' || item.kind === filterKind),
    [items, filterKind],
  );
  const counts = data?.counts ?? { note: 0, trade_review: 0, decision: 0 };
  const totalAll = data?.all_total ?? 0;

  return (
    <div className="journal-center">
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

      <div className="banner banner-warn compact-banner journal-notice">
        <BookOpen size={14} />
        <span>
          <strong>只读研究日志：</strong>仅保存在本机 <code>data/daily/journal.jsonl</code>；不记录真实资金、持仓或交易账号，不连接券商，不构成投资建议。
          右侧「可复盘提示」是公开规则触发的提示（<strong>非评分、非排名、非评判</strong>），仅帮助你回顾决策过程。
        </span>
      </div>

      <div className="journal-toolbar panel">
        <button type="button" className="btn btn-primary" onClick={openCreate} disabled={busy}>
          <Plus size={14} />
          写一条记录
        </button>
        <button type="button" className="btn" onClick={() => void loadEntries()} disabled={loading || busy}>
          <RefreshCw size={14} className={loading ? 'spin' : ''} />
          刷新
        </button>
        <span className="muted small-text">
          共 {totalAll} 条 · 笔记 {counts.note} · 交易复盘 {counts.trade_review} · 决策记录 {counts.decision} · 规则提示 {tips.length} 条
        </span>
      </div>

      {formOpen && (
        <form className="panel journal-form" onSubmit={submitEntry} noValidate aria-label={editingId ? '编辑研究日志' : '新建研究日志'}>
          <div className="journal-form-head">
            <h3>{editingId ? '编辑研究日志' : '写一条决策 / 研究记录'}</h3>
            <button
              type="button"
              className="icon-btn"
              title="关闭表单"
              aria-label="关闭日志表单"
              onClick={() => {
                setFormOpen(false);
                resetForm();
              }}
            >
              <X size={14} />
            </button>
          </div>
          <div className="journal-form-grid">
            <label className="alerts-field">
              <span>日期</span>
              <input
                className="input"
                type="date"
                value={date}
                max={today}
                aria-label="日志日期"
                onChange={(event) => setDate(event.target.value)}
              />
            </label>
            <label className="alerts-field">
              <span>类型</span>
              <select className="input" value={kind} aria-label="日志类型" onChange={(event) => setKind(event.target.value)}>
                {KIND_OPTIONS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="alerts-field journal-field-wide">
              <span>标题（≤80 字）</span>
              <input
                className="input"
                value={title}
                maxLength={80}
                placeholder="一句话概括：当时的问题、判断或情绪"
                aria-label="日志标题"
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label className="alerts-field journal-field-wide">
              <span>正文（记录观察、理由、反方观点、当时情绪与计划；不要写真实账号或资金明细）</span>
              <textarea
                className="input journal-textarea"
                rows={6}
                value={body}
                maxLength={10000}
                placeholder="我看到了什么？我相信什么理由？有什么反方证据？我的退出条件/下一步研究是什么？（仅用于学习复盘）"
                aria-label="日志正文"
                onChange={(event) => setBody(event.target.value)}
              />
            </label>
            <label className="alerts-field">
              <span>情绪评分 1–5（自评强度，仅用于复盘提示）</span>
              <select className="input" value={emotion} aria-label="情绪评分" onChange={(event) => setEmotion(event.target.value)}>
                {EMOTION_OPTIONS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="alerts-field">
              <span>是否按计划</span>
              <select
                className="input"
                value={followed}
                aria-label="是否按计划"
                onChange={(event) => setFollowed(event.target.value as 'unset' | 'yes' | 'no')}
              >
                {FOLLOWED_OPTIONS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="alerts-field journal-field-wide">
              <span>标签（逗号或空格分隔，最多 12 个；如：追涨、复盘、白酒、等待确认）</span>
              <input
                className="input"
                value={tagsInput}
                placeholder="如：追涨, 复盘, 白酒"
                aria-label="日志标签"
                onChange={(event) => setTagsInput(event.target.value)}
              />
            </label>
          </div>
          <p className="muted small-text journal-form-note">
            保存即写入本机日志；修改同一记录会累计修改次数（规则提示会用），内容未变不累计。提示规则只帮助复盘，不评价你，也不构成投资建议。
          </p>
          <div className="journal-form-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              <Save size={14} />
              {busy ? '保存中…' : editingId ? '更新日志' : '保存日志'}
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => {
                setFormOpen(false);
                resetForm();
              }}
            >
              取消
            </button>
          </div>
        </form>
      )}

      <div className="journal-grid">
        <section className="panel journal-list-panel">
          <div className="journal-panel-head">
            <h3>日志时间线（{filteredItems.length}）</h3>
            <div className="chip-row journal-filter-row" role="group" aria-label="按类型筛选日志">
              {[
                { value: 'all', label: `全部（${totalAll}）` },
                { value: 'note', label: `笔记（${counts.note}）` },
                { value: 'trade_review', label: `交易复盘（${counts.trade_review}）` },
                { value: 'decision', label: `决策记录（${counts.decision}）` },
              ].map((item) => (
                <button
                  type="button"
                  key={item.value}
                  className={`chip chip-sm ${filterKind === item.value ? 'active' : ''}`}
                  onClick={() => setFilterKind(item.value as 'all' | 'note' | 'trade_review' | 'decision')}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          {loading && !data && <LoadingState text="正在读取本机日志…" />}
          {data && filteredItems.length === 0 && (
            <EmptyState
              message={
                totalAll === 0
                  ? '还没有日志。点击「写一条记录」开始：记下当时的观察、理由、情绪与是否按计划，过一段时间回看会更有价值。'
                  : '该类型下还没有记录，切换筛选或写一条新的。'
              }
            />
          )}
          {filteredItems.length > 0 && (
            <div className="journal-entry-list">
              {filteredItems.map((entry) => (
                <article className={`journal-entry kind-${entry.kind}`} key={entry.id}>
                  <div className="journal-entry-head">
                    <span className="journal-entry-date num">{entry.date}</span>
                    <span className="badge badge-type">{KIND_LABELS[entry.kind] ?? entry.kind}</span>
                    <strong>{entry.title}</strong>
                    {entry.emotion != null && <span className="badge badge-muted">情绪 {entry.emotion}/5</span>}
                    <span className={followedBadge(entry.followed_plan)}>{followedLabel(entry.followed_plan)}</span>
                    {(entry.edit_count ?? 0) > 0 && (
                      <span className="muted small-text">修改 {entry.edit_count} 次</span>
                    )}
                    <span className="journal-entry-actions">
                      <button
                        type="button"
                        className="icon-btn"
                        title="编辑日志"
                        aria-label={`编辑日志 ${entry.title}`}
                        disabled={busy}
                        onClick={() => openEdit(entry)}
                      >
                        <Pencil size={13} />
                      </button>
                      <button
                        type="button"
                        className="icon-btn"
                        title="删除日志"
                        aria-label={`删除日志 ${entry.title}`}
                        disabled={busy}
                        onClick={() => void deleteEntry(entry)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </span>
                  </div>
                  {(entry.tags ?? []).length > 0 && (
                    <div className="journal-tags">
                      {entry.tags.map((tag) => (
                        <span className="chip chip-sm" key={tag}>
                          #{tag}
                        </span>
                      ))}
                    </div>
                  )}
                  {entry.body ? (
                    <p className="journal-entry-body">{entry.body}</p>
                  ) : (
                    <p className="journal-entry-body muted">（正文为空——若情绪强烈或涉及决策，建议补记当时的理由、反方观点与退出条件。）</p>
                  )}
                  <div className="journal-entry-foot muted small-text">
                    记录 {fmtDateTime(entry.created_at)} · 最近更新 {fmtDateTime(entry.updated_at)}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <aside className="journal-side">
          <section className="panel journal-tips-panel">
            <div className="journal-panel-head">
              <h3>可复盘提示（{tips.length}）</h3>
              <span className="badge badge-muted">规则型 · 非评分</span>
            </div>
            <p className="muted small-text journal-tips-note">
              {data?.note ?? '规则型提示（非评分、非评判、不排名）仅用于帮助复盘；不构成投资建议。'}
            </p>
            {tips.length === 0 ? (
              <p className="muted small-text journal-tips-empty">暂未触发复盘提示。记录更多日志后，系统会按公开规则给出可回看的提醒。</p>
            ) : (
              <div className="journal-tip-list">
                {tips.map((tip: JournalTip) => (
                  <div className="journal-tip" key={tip.rule}>
                    <div className="journal-tip-head">
                      <strong>{tip.title}</strong>
                      <span className="badge badge-warn">命中 {tip.hit_count} 条</span>
                    </div>
                    <p className="journal-tip-message">{tip.message}</p>
                    <p className="muted small-text journal-tip-basis">规则依据：{tip.basis}</p>
                    {tip.entries.length > 0 && (
                      <div className="journal-tip-entries">
                        {tip.entries.slice(0, 5).map((entry) => (
                          <span className="journal-tip-entry" key={entry.id}>
                            {entry.date} · {entry.title}
                          </span>
                        ))}
                        {tip.entries.length > 5 && (
                          <span className="muted small-text">等 {tip.entries.length} 条</span>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
            <details className="journal-tip-rules">
              <summary>查看全部提示规则（{tipRules.length} 条）</summary>
              <ul>
                {tipRules.map((rule) => (
                  <li key={rule.rule}>
                    <strong>{rule.label}</strong>：{rule.basis}
                  </li>
                ))}
              </ul>
            </details>
          </section>

          <section className="panel journal-side-card">
            <h3>导出日志</h3>
            <p className="muted small-text">
              导出内容仅包含本机日志与规则型提示，不含真实资金、持仓或账号信息；文件下载到本机。
            </p>
            <div className="journal-export-actions">
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy || totalAll === 0}
                onClick={() => void exportJournal('markdown')}
              >
                <Download size={13} />
                导出 Markdown
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy || totalAll === 0}
                onClick={() => void exportJournal('json')}
              >
                <FileJson size={13} />
                导出 JSON
              </button>
            </div>
          </section>

          <section className="panel journal-side-card">
            <h3>口径与提示</h3>
            <p className="muted small-text">
              本页是只读研究/决策记录，不涉及真实资金、不对接券商、不撮合。偏差提示为规则型复盘提醒，不是心理测评、不评分、不排名，也不构成投资建议。
            </p>
            <p className="muted small-text">
              本地文件：<code>data/daily/journal.jsonl</code>（新增追加保存，修改/删除时原子重写）。
            </p>
            <div className="alerts-side-links">
              <GlossaryLink id="decision-journal" label="决策 / 研究日志" />
              <GlossaryLink id="provenance" label="数据溯源" />
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
