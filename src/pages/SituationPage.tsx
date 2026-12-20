import { useMemo, useState } from 'react';
import { Bell, ListChecks, RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';
import { useLiveApi } from '../hooks/useLiveApi';
import { navigate } from '../hooks/useHashRoute';
import type { AlertStatus, MarketStatus, WatchlistResponse } from '../types';
import { PageHeader } from '../components/PageHeader';
import { IndexStrip } from '../components/situation/IndexStrip';
import { IntradayPanel } from '../components/situation/IntradayPanel';
import { BreadthPanel } from '../components/situation/BreadthPanel';
import { SectorPanel } from '../components/situation/SectorPanel';
import { MoversFlowPanel } from '../components/situation/MoversFlowPanel';
import { WatchlistLivePanel } from '../components/situation/WatchlistLivePanel';
import { NewsPanel } from '../components/situation/NewsPanel';

export function SituationPage({ onOpenSearch }: { onOpenSearch?: () => void }) {
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const status = useLiveApi(
    () => api.get<MarketStatus>('/api/market/status'),
    [refreshNonce],
    30000,
  );
  const trading = status.data?.is_trading ?? false;

  const watchlist = useLiveApi(
    () => api.get<WatchlistResponse>('/api/watchlist'),
    [refreshNonce],
    trading ? 10000 : 300000,
  );
  const alertStatus = useLiveApi(
    () => api.get<AlertStatus>('/api/daily/alerts/status'),
    [refreshNonce],
    30000,
  );

  const watchNames = useMemo(
    () => (watchlist.data?.items ?? []).map((item) => item.name),
    [watchlist.data],
  );
  const watchCodes = useMemo(
    () =>
      (watchlist.data?.items ?? [])
        .filter((item) => item.type === 'stock')
        .map((item) => item.code),
    [watchlist.data],
  );
  const watchSymbols = useMemo(
    () => (watchlist.data?.items ?? []).map((item) => item.symbol).join(','),
    [watchlist.data],
  );

  async function refreshAll() {
    if (refreshing) return;
    setRefreshing(true);
    setRefreshError(null);
    try {
      await api.post('/api/market/refresh');
      setRefreshNonce((value) => value + 1);
    } catch (err) {
      setRefreshError(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="page situation-page">
      <PageHeader
        title="态势全景"
        subtitle="一屏看懂今天：指数分时、市场广度与温度、板块主线、异动与资金、自选与快讯。数据来源、更新时间和口径均标注；不含社区舆情。"
        actions={
          <>
            <span className={`market-state-pill ${trading ? 'live' : ''}`}>
              <span className="dot" />
              {status.data ? `${status.data.label} · ${status.data.trade_date}` : '读取市场状态…'}
            </span>
            {onOpenSearch && (
              <button type="button" className="btn" onClick={onOpenSearch}>
                <Search size={14} />
                搜索股票
                <kbd>Ctrl K</kbd>
              </button>
            )}
            <button type="button" className="btn" onClick={() => navigate('/daily')}>
              <ListChecks size={14} />
              今日复盘
            </button>
            <button
              type="button"
              className="btn"
              title="查看预警中心（规则触发只提示值得研究，不是买卖建议）"
              onClick={() => navigate('/daily?tab=alerts')}
            >
              <Bell size={14} />
              预警中心
              {alertStatus.data && alertStatus.data.today_trigger_count > 0 && (
                <span className="badge badge-warn">今日触发 {alertStatus.data.today_trigger_count}</span>
              )}
              {alertStatus.data && alertStatus.data.unread_count > 0 && (
                <span className="badge badge-warn">{alertStatus.data.unread_count} 未读</span>
              )}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void refreshAll()}
              disabled={refreshing}
            >
              <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
              {refreshing ? '刷新中…' : '刷新全部'}
            </button>
          </>
        }
      />

      {refreshError && <div className="banner banner-warn compact-banner">{refreshError}</div>}

      <IndexStrip trading={trading} refreshNonce={refreshNonce} />

      <div className="situation-row situation-row-top">
        <IntradayPanel trading={trading} refreshNonce={refreshNonce} />
        <BreadthPanel trading={trading} refreshNonce={refreshNonce} />
      </div>

      <div className="situation-row situation-row-mid">
        <SectorPanel trading={trading} refreshNonce={refreshNonce} />
        <MoversFlowPanel trading={trading} refreshNonce={refreshNonce} />
      </div>

      <div className="situation-row situation-row-bottom">
        <WatchlistLivePanel watchlist={watchlist} alertStatus={alertStatus.data} />
        <NewsPanel
          watchSymbols={watchSymbols}
          watchNames={watchNames}
          watchCodes={watchCodes}
          trading={trading}
          refreshNonce={refreshNonce}
        />
      </div>

      <footer className="situation-footer">
        <span className="muted small-text">
          数据来自腾讯行情 / 东方财富 / 新浪财经的免费公开接口；失败时回退缓存或明确标注的演示数据。所有内容仅用于学习研究，不构成投资建议。
        </span>
        <span className="situation-footer-links">
          <button type="button" className="link-btn" onClick={() => navigate('/daily')}>今日复盘</button>
          <button type="button" className="link-btn" onClick={() => navigate('/learn/00-start-here')}>全景使用指南</button>
          <button type="button" className="link-btn" onClick={() => navigate('/lab')}>研究实验室</button>
          <button type="button" className="link-btn" onClick={() => navigate('/backtest')}>策略回测</button>
          <button type="button" className="link-btn" onClick={() => navigate('/settings')}>数据源状态</button>
        </span>
      </footer>
    </div>
  );
}
