import { useEffect, useMemo, useState } from 'react';
import {
  ChevronDown,
  ClipboardList,
  ExternalLink,
  FileText,
  Filter,
  Newspaper,
  RefreshCw,
} from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type {
  AnnouncementItem,
  DisclosureMoreResponse,
  DisclosureReport,
  DisclosureResponse,
  ImportanceFields,
} from '../../types';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';

function fmtNewsTime(value: string | null | undefined): string {
  if (!value) return '—';
  const text = String(value);
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  if (match) {
    // Date-only disclosures come with 00:00 — show just the date.
    return match[4] === '00:00' ? `${match[2]}-${match[3]}` : `${match[2]}-${match[3]} ${match[4]}`;
  }
  return text.slice(0, 16);
}

type MoreKey = 'announcements' | 'reports';

interface MoreState {
  has_more: boolean;
  next_offset: number | null;
  page_size: number;
  loading: boolean;
  error: string | null;
  loaded: boolean;
}

function emptyMoreState(): MoreState {
  return { has_more: false, next_offset: null, page_size: 15, loading: false, error: null, loaded: false };
}

function emptyExtra(): { announcements: AnnouncementItem[]; reports: DisclosureReport[] } {
  return { announcements: [], reports: [] };
}

function emptyMoreMeta(): { announcements: MoreState; reports: MoreState } {
  return { announcements: emptyMoreState(), reports: emptyMoreState() };
}

function ImportanceBadge({ item }: { item: ImportanceFields }) {
  if (item.importance !== 'high') return null;
  const ruleText = item.importance_rule === 'rating' ? '评级规则' : '关键词规则';
  return (
    <span
      className="badge badge-important"
      title={`${ruleText}自动标注（非编辑判断）：${item.importance_reason || '重要'}；可能漏标或误标`}
    >
      重要 · {item.importance_reason || '规则命中'}
    </span>
  );
}

export function DisclosurePanel({ symbol }: { symbol: string }) {
  const state = useApi(
    () =>
      api.get<DisclosureResponse>(
        `/api/instruments/${encodeURIComponent(symbol)}/disclosures?limit=15`,
      ),
    [symbol],
  );
  const d = state.data;
  const [importantOnly, setImportantOnly] = useState(false);
  const [extra, setExtra] = useState(emptyExtra);
  const [moreMeta, setMoreMeta] = useState(emptyMoreMeta);

  useEffect(() => {
    setExtra(emptyExtra());
    setMoreMeta(emptyMoreMeta());
  }, [symbol]);

  function handleRefresh() {
    setExtra(emptyExtra());
    setMoreMeta(emptyMoreMeta());
    state.reload();
  }

  function pagingFor(key: MoreKey): MoreState {
    const meta = moreMeta[key];
    if (meta.loaded) return meta;
    const section = d?.[key];
    return {
      ...meta,
      has_more: Boolean(section?.has_more),
      next_offset: section?.next_offset ?? null,
      page_size: section?.page_size ?? 15,
    };
  }

  async function loadMore(key: MoreKey) {
    const paging = pagingFor(key);
    if (paging.loading || !paging.has_more || paging.next_offset == null) return;
    setMoreMeta((prev) => ({
      ...prev,
      [key]: { ...prev[key], loading: true, error: null },
    }));
    try {
      const response = await api.get<DisclosureMoreResponse>(
        `/api/instruments/${encodeURIComponent(symbol)}/disclosures/more?section=${key}&offset=${paging.next_offset}&limit=${paging.page_size}`,
      );
      setExtra((prev) => ({
        announcements:
          key === 'announcements'
            ? [...prev.announcements, ...(response.items as AnnouncementItem[])]
            : prev.announcements,
        reports:
          key === 'reports'
            ? [...prev.reports, ...(response.items as DisclosureReport[])]
            : prev.reports,
      }));
      setMoreMeta((prev) => ({
        ...prev,
        [key]: {
          has_more: response.has_more,
          next_offset: response.next_offset,
          page_size: response.limit,
          loading: false,
          error: null,
          loaded: true,
        },
      }));
    } catch (err) {
      setMoreMeta((prev) => ({
        ...prev,
        [key]: {
          ...prev[key],
          loading: false,
          error: err instanceof Error ? err.message : String(err),
        },
      }));
    }
  }

  const announcementsAll = useMemo(
    () => (d ? [...d.announcements.items, ...extra.announcements] : []),
    [d, extra.announcements],
  );
  const reportsAll = useMemo(
    () => (d ? [...d.reports.items, ...extra.reports] : []),
    [d, extra.reports],
  );
  const newsAll = d?.news.items ?? [];

  const keepImportant = <T extends ImportanceFields>(items: T[]): T[] =>
    importantOnly ? items.filter((item) => item.importance === 'high') : items;

  const announcements = keepImportant(announcementsAll);
  const news = keepImportant(newsAll);
  const reports = keepImportant(reportsAll);

  const totalLoaded = announcementsAll.length + newsAll.length + reportsAll.length;
  const importantLoaded =
    announcementsAll.filter((item) => item.importance === 'high').length +
    newsAll.filter((item) => item.importance === 'high').length +
    reportsAll.filter((item) => item.importance === 'high').length;

  const annMore = pagingFor('announcements');
  const reportMore = pagingFor('reports');

  return (
    <div className="disclosure-layout">
      <div className="disclosure-filter-bar">
        <label className="disclosure-important-toggle">
          <input
            type="checkbox"
            checked={importantOnly}
            onChange={(event) => setImportantOnly(event.target.checked)}
          />
          <Filter size={12} />
          只看重要
        </label>
        <span className="muted small-text">
          规则自动标注：公告/快讯按<strong>标题关键词</strong>、研报按<strong>偏积极评级</strong>（买入/增持/推荐等）；
          非编辑判断，可能漏标或误标。当前已加载 {importantLoaded} / {totalLoaded} 条标注为重要。
        </span>
      </div>

      <section className="panel disclosure-main">
        <div className="tape-head">
          <div className="panel-title">
            <FileText size={15} className="accent-icon" />
            公告与披露
            <span className="muted small-text">事实类信息</span>
          </div>
          <div className="tape-head-right">
            {d && (
              <span className="muted small-text num" title="已加载公告中规则标注为重要的数量">
                重要 {announcementsAll.filter((item) => item.importance === 'high').length} / {announcementsAll.length}
              </span>
            )}
            {d && (
              <SourceBadge
                isDemo={Boolean(d.announcements.is_demo)}
                sourceLabel={d.announcements.source_label || '东方财富'}
              />
            )}
            {d?.announcements.stale && <span className="badge badge-warn">缓存</span>}
            <button type="button" className="btn btn-sm" onClick={handleRefresh}>
              <RefreshCw size={13} className={state.loading ? 'spin' : ''} />
              刷新
            </button>
          </div>
        </div>
        {state.error && !d && <ErrorState message={state.error} onRetry={state.reload} />}
        {state.loading && !d && <LoadingState text="加载公告与披露…" />}
        {d && announcements.length === 0 && (
          <EmptyState
            message={
              announcementsAll.length > 0 && importantOnly
                ? '当前公告按“只看重要”筛选后没有命中关键词规则的条目；该标注为自动规则，可能漏标，取消筛选可查看全部公告。'
                : d.announcements.note || '该标的暂无公告。'
            }
          />
        )}
        {d && announcements.length > 0 && (
          <div className="news-list">
            {announcements.map((item) => (
              <article key={item.id} className="news-item">
                <div className="news-time num">{fmtNewsTime(item.published_at)}</div>
                <div className="news-body">
                  <div className="news-title">
                    {item.url ? (
                      <a href={item.url} target="_blank" rel="noreferrer">
                        {item.title} <ExternalLink size={11} />
                      </a>
                    ) : (
                      item.title
                    )}
                  </div>
                  <div className="news-tags">
                    <ImportanceBadge item={item} />
                    {item.category && <span className="badge badge-muted">{item.category}</span>}
                    {(item.stocks ?? []).slice(0, 3).map((stock) => (
                      <span key={stock.code} className="badge badge-type">
                        {stock.name} {stock.code}
                      </span>
                    ))}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
        {d && (
          <div className="disclosure-more">
            {annMore.error && (
              <span className="error-text small-text">加载更多公告失败：{annMore.error}</span>
            )}
            {annMore.has_more && annMore.next_offset != null ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={annMore.loading}
                onClick={() => void loadMore('announcements')}
              >
                {annMore.loading ? (
                  <RefreshCw size={12} className="spin" />
                ) : (
                  <ChevronDown size={13} />
                )}
                加载更多公告（已加载 {announcementsAll.length} 条）
              </button>
            ) : annMore.loaded ? (
              <span className="muted small-text">已加载全部 {announcementsAll.length} 条公告。</span>
            ) : null}
          </div>
        )}
        {d?.announcements.is_demo && (
          <div className="muted small-text news-demo-note">
            当前公告为演示数据，不是真实披露文件。
          </div>
        )}
        {d?.announcements.note && announcementsAll.length > 0 && (
          <p className="footnote">{d.announcements.note}</p>
        )}
        {d?.announcements.importance_note && announcementsAll.length > 0 && (
          <p className="footnote">{d.announcements.importance_note}</p>
        )}
        {state.error && d && (
          <div className="error-text small-text">刷新失败，显示上次数据：{state.error}</div>
        )}
      </section>

      <section className="panel disclosure-main">
        <div className="tape-head">
          <div className="panel-title">
            <Newspaper size={15} className="accent-icon" />
            相关快讯
            <span className="muted small-text">关键词匹配 · 媒体信息</span>
          </div>
          <div className="tape-head-right">
            {d && (
              <span className="muted small-text num" title="已匹配快讯中规则标注为重要的数量">
                重要 {newsAll.filter((item) => item.importance === 'high').length} / {newsAll.length}
              </span>
            )}
            {d && (
              <SourceBadge
                isDemo={Boolean(d.news.is_demo)}
                sourceLabel={d.news.source_label || '新浪财经'}
              />
            )}
            {d?.news.stale && <span className="badge badge-warn">缓存</span>}
          </div>
        </div>
        {d && (
          <p className="muted small-text disclosure-summary">
            在最近 <strong className="num">{d.news.scanned}</strong> 条 7×24 快讯中，按「
            {d.news.keywords.join(' / ') || '—'}」匹配到{' '}
            <strong className="num">{d.news.matched_count}</strong> 条（仅关键词筛选，可能不完整；不支持翻页）。
          </p>
        )}
        {state.error && !d && <ErrorState message={state.error} onRetry={state.reload} />}
        {state.loading && !d && <LoadingState text="加载相关快讯…" />}
        {d && news.length === 0 && (
          <EmptyState
            message={
              newsAll.length > 0 && importantOnly
                ? '当前快讯按“只看重要”筛选后没有命中标题关键词规则的条目；该标注为自动规则，可能漏标，取消筛选可查看全部匹配快讯。'
                : `最近 ${d.news.scanned} 条快讯中未匹配到「${d.news.keywords.join(' / ') || '名称/代码'}」相关条目。快讯是实时信息流，未命中不代表没有相关事件，请以公告原文与正规媒体为准。`
            }
          />
        )}
        {d && news.length > 0 && (
          <div className="news-list">
            {news.map((item) => (
              <article key={item.id} className="news-item">
                <div className="news-time num">{fmtNewsTime(item.published_at)}</div>
                <div className="news-body">
                  <div className="news-title">
                    {item.url ? (
                      <a href={item.url} target="_blank" rel="noreferrer">
                        {item.title} <ExternalLink size={11} />
                      </a>
                    ) : (
                      item.title
                    )}
                  </div>
                  {item.summary && <div className="news-summary">{item.summary}</div>}
                  {(item.importance === 'high' || (item.tags && item.tags.length > 0)) && (
                    <div className="news-tags">
                      <ImportanceBadge item={item} />
                      {(item.tags ?? []).map((tag) => (
                        <span key={tag} className="badge badge-muted">
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
        {d?.news.is_demo && (
          <div className="muted small-text news-demo-note">
            当前快讯为演示数据，不是真实新闻。
          </div>
        )}
        {d?.news.note && <p className="footnote">{d.news.note}</p>}
        {d?.news.importance_note && newsAll.length > 0 && (
          <p className="footnote">{d.news.importance_note}</p>
        )}
      </section>

      <section className="panel disclosure-main disclosure-reports">
        <div className="tape-head">
          <div className="panel-title">
            <ClipboardList size={15} className="accent-icon" />
            研报观点
            <span className="muted small-text">机构观点 · 盈利预测 ≠ 事实</span>
          </div>
          <div className="tape-head-right">
            {d?.reports && (
              <span className="muted small-text num" title="已加载研报中评级偏积极的数量">
                重要 {reportsAll.filter((item) => item.importance === 'high').length} / {reportsAll.length}
              </span>
            )}
            {d?.reports && (
              <SourceBadge
                isDemo={Boolean(d.reports.is_demo)}
                sourceLabel={d.reports.source_label || '东方财富'}
              />
            )}
            {d?.reports?.stale && <span className="badge badge-warn">缓存</span>}
          </div>
        </div>
        {state.loading && !d && <LoadingState text="加载研报观点…" />}
        {d && reports.length === 0 && (
          <EmptyState
            message={
              reportsAll.length > 0 && importantOnly
                ? '当前研报按“只看重要”筛选后没有偏积极评级（买入/增持/推荐等）的条目；该标注为评级规则自动归类，不代表研究报告质量，取消筛选可查看全部研报。'
                : d.reports.note || '该标的暂无研报。'
            }
          />
        )}
        {d && reports.length > 0 && (
          <div className="report-list">
            {reports.map((report) => (
              <article key={report.id} className="report-item">
                <div className="report-head">
                  <div className="report-title">
                    {report.url ? (
                      <a href={report.url} target="_blank" rel="noreferrer">
                        {report.title} <ExternalLink size={11} />
                      </a>
                    ) : (
                      report.title
                    )}
                  </div>
                  <div className="report-meta num">{fmtNewsTime(report.published_at)}</div>
                </div>
                <div className="report-tags">
                  <ImportanceBadge item={report} />
                  <span className="badge badge-type">{report.org}</span>
                  {report.rating && <span className="badge report-rating">评级：{report.rating}</span>}
                  {report.s_rating && report.s_rating !== report.rating && (
                    <span className="badge badge-muted">机构评级：{report.s_rating}</span>
                  )}
                  {report.industry && <span className="badge badge-muted">{report.industry}</span>}
                  {report.researcher && (
                    <span className="muted small-text">研究员：{report.researcher}</span>
                  )}
                </div>
                {(report.eps_this != null ||
                  report.pe_this != null ||
                  report.eps_next != null ||
                  report.pe_next != null) && (
                  <div className="report-forecast num">
                    {report.eps_this != null && (
                      <span>
                        今年 EPS 预测 <b>{report.eps_this.toFixed(2)}</b>
                      </span>
                    )}
                    {report.pe_this != null && (
                      <span>
                        PE <b>{report.pe_this.toFixed(2)}</b>
                      </span>
                    )}
                    {report.eps_next != null && (
                      <span>
                        明年 EPS 预测 <b>{report.eps_next.toFixed(2)}</b>
                      </span>
                    )}
                    {report.pe_next != null && (
                      <span>
                        PE <b>{report.pe_next.toFixed(2)}</b>
                      </span>
                    )}
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
        {d && (
          <div className="disclosure-more">
            {reportMore.error && (
              <span className="error-text small-text">加载更多研报失败：{reportMore.error}</span>
            )}
            {reportMore.has_more && reportMore.next_offset != null ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={reportMore.loading}
                onClick={() => void loadMore('reports')}
              >
                {reportMore.loading ? (
                  <RefreshCw size={12} className="spin" />
                ) : (
                  <ChevronDown size={13} />
                )}
                加载更多研报（已加载 {reportsAll.length} 条）
              </button>
            ) : reportMore.loaded ? (
              <span className="muted small-text">已加载全部 {reportsAll.length} 条研报。</span>
            ) : null}
          </div>
        )}
        {d?.reports?.is_demo && reportsAll.length > 0 && (
          <div className="muted small-text news-demo-note">
            当前研报为演示数据，不是真实机构报告。
          </div>
        )}
        {d?.reports?.note && <p className="footnote">{d.reports.note}</p>}
        {d?.reports?.importance_note && reportsAll.length > 0 && (
          <p className="footnote">{d.reports.importance_note}</p>
        )}
      </section>

      <div className="disclosure-foot glossary-link-row">
        <span className="muted small-text">
          公告是公司法定披露（事实）；快讯是媒体信息流（线索）；研报是机构观点与盈利预测（观点）。
          “重要”仅为关键词/评级规则自动标注，不是编辑判断；三类信息都应回到原文核对，不构成投资建议。
        </span>
        <span className="disclosure-foot-links">
          <GlossaryLink id="news" label="快讯与公告" />
          <GlossaryLink id="provenance" label="数据溯源" />
        </span>
      </div>
    </div>
  );
}
