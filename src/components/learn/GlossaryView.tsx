import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { ArrowLeft, BookMarked, Check, Search } from 'lucide-react';
import { EmptyState } from '../StateViews';
import { navigate } from '../../hooks/useHashRoute';
import {
  GLOSSARY_CATEGORIES,
  GLOSSARY_ENTRIES,
  getGlossaryEntry,
} from '../../lib/glossary';

function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('**')) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else {
      nodes.push(<code key={key}>{token.slice(1, -1)}</code>);
    }
    key += 1;
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

/**
 * 学习中心内的「概念词典」视图（原独立口径词典页整合进来）。
 * 路由：/learn/glossary、/learn/glossary/:id，并兼容旧 /glossary、/glossary/:id。
 */
export function GlossaryView({
  focusId,
  readIds = [],
  onToggleRead,
}: {
  focusId?: string;
  readIds?: string[];
  onToggleRead?: (id: string) => void;
}) {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('全部');
  const focused = focusId ? getGlossaryEntry(focusId) : undefined;
  const readSet = useMemo(() => new Set(readIds), [readIds]);

  useEffect(() => {
    if (!focusId) return;
    setCategory('全部');
    setQuery('');
    const timer = window.setTimeout(() => {
      document
        .getElementById(`glossary-${focusId}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 110);
    return () => window.clearTimeout(timer);
  }, [focusId]);

  const term = query.trim().toLowerCase();
  const visible = useMemo(
    () =>
      GLOSSARY_ENTRIES.filter((entry) => {
        if (category !== '全部' && entry.category !== category) return false;
        if (!term) return true;
        return [
          entry.term,
          entry.short,
          entry.category,
          entry.id,
          ...entry.detail,
          entry.formula ?? '',
          entry.source ?? '',
          ...(entry.caveats ?? []),
        ]
          .join(' ')
          .toLowerCase()
          .includes(term);
      }),
    [category, term],
  );

  return (
    <div className="glossary-view">
      <div className="learn-section-head">
        <div>
          <h2>
            概念词典
            <span className="muted small-text num"> {GLOSSARY_ENTRIES.length} 个词条</span>
          </h2>
          <p className="muted">
            每个指标的定义、公式、数据来源与局限；教学口径优先，不构成投资建议。证券规则与费率以官方最新公告为准。
          </p>
          <p className="muted small-text glossary-read-summary">
            <Check size={12} /> 已读 {readIds.length} / {GLOSSARY_ENTRIES.length} 个词条（仅本机自我跟踪，不代表掌握）
          </p>
        </div>
        <button type="button" className="btn" onClick={() => navigate('/learn')}>
          <ArrowLeft size={14} />
          返回课程总览
        </button>
      </div>

      {focusId && !focused && (
        <div className="banner banner-warn compact-banner">
          未找到词条“{focusId}”，已显示全部词条。
        </div>
      )}
      {focused && (
        <div className="glossary-focus-banner">
          <BookMarked size={14} />
          <span>
            正在查看：<strong>{focused.term}</strong>（{focused.category}）
          </span>
          <button type="button" className="link-btn" onClick={() => navigate('/learn/glossary')}>
            查看全部 {GLOSSARY_ENTRIES.length} 个词条
          </button>
        </div>
      )}

      <div className="glossary-toolbar">
        <div className="search-field glossary-search">
          <Search size={15} className="search-icon" />
          <input
            className="input search-input"
            value={query}
            placeholder="搜索概念、指标或关键词，如 温度、回撤、复权、主力、演示"
            aria-label="搜索概念词典"
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <div className="chip-row">
          {['全部', ...GLOSSARY_CATEGORIES].map((item) => (
            <button
              type="button"
              key={item}
              className={`chip ${category === item ? 'active' : ''}`}
              onClick={() => setCategory(item)}
            >
              {item}
            </button>
          ))}
          <span className="muted small-text">
            共 {visible.length} / {GLOSSARY_ENTRIES.length} 条
          </span>
        </div>
      </div>

      <div className="glossary-layout">
        <aside className="panel glossary-toc" aria-label="词条目录">
          {GLOSSARY_CATEGORIES.map((cat) => {
            const entries = GLOSSARY_ENTRIES.filter((entry) => entry.category === cat);
            if (entries.length === 0) return null;
            return (
              <div key={cat} className="glossary-toc-group">
                <div className="glossary-toc-title">{cat}</div>
                {entries.map((entry) => (
                  <button
                    type="button"
                    key={entry.id}
                    className={`glossary-toc-item ${focusId === entry.id ? 'active' : ''}`}
                    onClick={() => navigate(`/learn/glossary/${entry.id}`)}
                  >
                    {entry.term}
                  </button>
                ))}
              </div>
            );
          })}
        </aside>

        <div className="glossary-list">
          {visible.length === 0 && (
            <div className="panel">
              <EmptyState message="没有匹配的词条，试试其他关键词或分类。" />
            </div>
          )}
          {visible.map((entry) => (
            <article
              key={entry.id}
              id={`glossary-${entry.id}`}
              className={`panel glossary-card ${focusId === entry.id ? 'is-focus' : ''} ${readSet.has(entry.id) ? 'is-read' : ''}`}
            >
              <div className="glossary-card-head">
                <h2>{entry.term}</h2>
                <span className="badge badge-muted">{entry.category}</span>
                <span className="muted small-text num glossary-id">/{entry.id}</span>
                {onToggleRead && (
                  <button
                    type="button"
                    className={`btn btn-sm concept-read-btn ${readSet.has(entry.id) ? 'is-read' : ''}`}
                    aria-pressed={readSet.has(entry.id)}
                    aria-label={`${readSet.has(entry.id) ? '取消已读' : '标记已读'}：${entry.term}`}
                    onClick={() => onToggleRead(entry.id)}
                  >
                    {readSet.has(entry.id) ? <Check size={12} /> : <BookMarked size={12} />}
                    {readSet.has(entry.id) ? '已读' : '标记已读'}
                  </button>
                )}
              </div>
              <p className="glossary-short">{entry.short}</p>
              {entry.detail.map((paragraph, index) => (
                <p key={index} className="glossary-para">
                  {renderInline(paragraph)}
                </p>
              ))}
              {entry.formula && (
                <div className="glossary-formula">
                  <span className="glossary-formula-label">公式 / 口径</span>
                  <code>{entry.formula}</code>
                </div>
              )}
              {entry.source && (
                <p className="glossary-source">
                  <strong>数据来源 / 计算位置：</strong>
                  {renderInline(entry.source)}
                </p>
              )}
              {entry.caveats && entry.caveats.length > 0 && (
                <div className="glossary-caveats">
                  <div className="glossary-subtitle">注意与局限</div>
                  <ul>
                    {entry.caveats.map((item, index) => (
                      <li key={index}>{renderInline(item)}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(entry.related?.length || entry.docSlug) && (
                <div className="glossary-links">
                  {entry.related?.map((relatedId) => {
                    const related = getGlossaryEntry(relatedId);
                    return related ? (
                      <button
                        type="button"
                        key={relatedId}
                        className="chip chip-sm"
                        onClick={() => navigate(`/learn/glossary/${relatedId}`)}
                      >
                        相关：{related.term}
                      </button>
                    ) : null;
                  })}
                  {entry.docSlug && (
                    <button
                      type="button"
                      className="chip chip-sm"
                      onClick={() => navigate(`/learn/${entry.docSlug}`)}
                    >
                      延伸阅读：{entry.docTitle ?? '课程'}
                    </button>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      </div>

      <p className="footnote">
        说明：本词典为 Trade Game 教学口径，与具体数据源实现、软件版本相关；涉及交易规则、费率、涨跌停与税费的内容以交易所和监管机构官方最新公告为准。
        各数据面板标题旁的 <strong>?</strong> 按钮可展开该面板的口径摘要，并跳转到对应词条。
      </p>
    </div>
  );
}
