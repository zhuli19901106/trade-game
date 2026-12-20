import { useMemo, useState } from 'react';
import { Newspaper, ExternalLink } from 'lucide-react';
import { api } from '../../api/client';
import { useLiveApi } from '../../hooks/useLiveApi';
import type { AnnouncementsResponse, NewsResponse } from '../../types';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { LoadingState, ErrorState, EmptyState } from '../StateViews';

function fmtNewsTime(value: string | null | undefined): string {
  if (!value) return '—';
  const text = String(value);
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  if (match) return `${match[2]}-${match[3]} ${match[4]}`;
  return text.slice(0, 16);
}

interface NewsPanelProps {
  watchSymbols: string;
  watchNames: string[];
  watchCodes: string[];
  trading: boolean;
  refreshNonce: number;
}

export function NewsPanel({ watchSymbols, watchNames, watchCodes, trading, refreshNonce }: NewsPanelProps) {
  const [tab, setTab] = useState<'news' | 'announcements'>('news');
  const [onlyWatch, setOnlyWatch] = useState(false);
  const newsInterval = trading ? 30000 : 300000;
  const annInterval = trading ? 180000 : 600000;

  const news = useLiveApi(
    () => api.get<NewsResponse>('/api/market/news?limit=30'),
    [refreshNonce],
    newsInterval,
  );
  const announcements = useLiveApi(
    () =>
      api.get<AnnouncementsResponse>(
        `/api/market/announcements?symbols=${encodeURIComponent(watchSymbols)}`,
      ),
    [watchSymbols, refreshNonce],
    annInterval,
  );

  const filteredNews = useMemo(() => {
    const items = news.data?.items ?? [];
    if (!onlyWatch || (watchNames.length === 0 && watchCodes.length === 0)) return items;
    return items.filter((item) => {
      const haystack = `${item.title} ${item.summary}`;
      return (
        watchNames.some((name) => haystack.includes(name)) ||
        watchCodes.some((code) => haystack.includes(code))
      );
    });
  }, [news.data, onlyWatch, watchNames, watchCodes]);

  const activeData = tab === 'news' ? news.data : announcements.data;
  const hasWatchFilter = watchNames.length > 0 || watchCodes.length > 0;

  return (
    <PanelShell
      title={tab === 'news' ? '7×24 快讯' : '自选相关公告'}
      icon={<Newspaper size={15} className="accent-icon" />}
      meta={<DataMeta data={activeData} />}
      actions={
        <div className="seg" role="group" aria-label="资讯类型">
          <button type="button" className={tab === 'news' ? 'active' : ''} onClick={() => setTab('news')}>
            快讯
          </button>
          <button
            type="button"
            className={tab === 'announcements' ? 'active' : ''}
            onClick={() => setTab('announcements')}
          >
            自选公告
          </button>
        </div>
      }
      explain={
        <>
          <p><strong>快讯：</strong>来自新浪财经 7×24 直播接口，时间倒序展示标题与摘要；它属于媒体信息流，需与公告原文区分，不构成投资建议。</p>
          <p><strong>自选公告：</strong>来自东方财富公告接口，按自选列表中的 A 股股票代码查询（指数、ETF、场外基金不查询）；公告是公司法定披露，属于事实类信息。</p>
          <p><strong>边界：</strong>本项目<strong>不接入社区/股吧，不做 AI 模拟舆情</strong>；资讯仅作为事实与线索，不把观点或情绪当证据。</p>
          <p className="glossary-link-row">
            <GlossaryLink id="news" label="快讯与公告" />
            <GlossaryLink id="provenance" label="数据溯源" />
          </p>
        </>
      }
    >
      {tab === 'news' && (
        <>
          <div className="news-toolbar">
            <label className="checkbox-row news-filter">
              <input
                type="checkbox"
                checked={onlyWatch && hasWatchFilter}
                disabled={!hasWatchFilter}
                onChange={(event) => setOnlyWatch(event.target.checked)}
              />
              <span>只看自选相关{hasWatchFilter ? `（${watchNames.length} 个标的）` : '（暂无法匹配）'}</span>
            </label>
            {news.refreshing && <span className="spinner small" aria-label="刷新中" />}
          </div>
          {!news.data && news.loading && <LoadingState text="加载快讯…" />}
          {!news.data && news.error && <ErrorState message={news.error} onRetry={news.reload} />}
          {news.data && filteredNews.length === 0 && (
            <EmptyState message={onlyWatch && hasWatchFilter ? '当前快讯中没有匹配自选的关键词，取消“只看自选相关”查看全部。' : '暂无快讯'} />
          )}
          {news.data && filteredNews.length > 0 && (
            <div className="news-list">
              {filteredNews.map((item) => (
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
                    {item.tags && item.tags.length > 0 && (
                      <div className="news-tags">
                        {item.tags.map((tag) => (
                          <span key={tag} className="badge badge-muted">{tag}</span>
                        ))}
                      </div>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
          {news.error && news.data && (
            <div className="error-text small-text">刷新失败，显示上次数据：{news.error}</div>
          )}
          {news.data?.is_demo && (
            <div className="muted small-text news-demo-note">当前为演示快讯，不是真实新闻。</div>
          )}
        </>
      )}

      {tab === 'announcements' && (
        <>
          <div className="news-toolbar">
            <span className="muted small-text">
              查询代码：{announcements.data?.codes?.length ? announcements.data.codes.join('、') : '—'}
            </span>
            {announcements.refreshing && <span className="spinner small" aria-label="刷新中" />}
          </div>
          {!announcements.data && announcements.loading && <LoadingState text="加载公告…" />}
          {!announcements.data && announcements.error && (
            <ErrorState message={announcements.error} onRetry={announcements.reload} />
          )}
          {announcements.data &&
            announcements.data.items.length === 0 &&
            (announcements.data.note ? (
              <EmptyState message={announcements.data.note} />
            ) : (
              <EmptyState message="当前自选股票暂无最新公告" />
            ))}
          {announcements.data && announcements.data.items.length > 0 && (
            <div className="news-list">
              {announcements.data.items.map((item) => (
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
                      {item.category && <span className="badge badge-muted">{item.category}</span>}
                      {item.stocks.map((stock) => (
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
          {announcements.error && announcements.data && (
            <div className="error-text small-text">刷新失败，显示上次数据：{announcements.error}</div>
          )}
        </>
      )}
    </PanelShell>
  );
}
