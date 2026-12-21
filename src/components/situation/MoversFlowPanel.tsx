import { useState } from 'react';
import { Activity } from 'lucide-react';
import { api } from '../../api/client';
import { useLiveApi } from '../../hooks/useLiveApi';
import { navigate } from '../../hooks/useHashRoute';
import { activateOnKey } from '../../lib/a11y';
import type { MoneyFlowResponse, MoversResponse } from '../../types';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { LoadingState, ErrorState, EmptyState } from '../StateViews';
import { fmtCompact, fmtPrice, fmtPctPoint, pctClass } from '../../lib/format';

const METRICS = [
  { key: 'speed', label: '涨速' },
  { key: 'change_5m', label: '5分钟涨跌' },
  { key: 'amount', label: '成交额' },
];

const FLOW_PERIODS = [
  { key: 'today', label: '今日' },
  { key: '3d', label: '3日' },
  { key: '5d', label: '5日' },
];

function formatFlow(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  const abs = Math.abs(value);
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)} 万`;
  return `${sign}${abs.toFixed(0)}`;
}

interface MoversFlowPanelProps {
  trading: boolean;
  refreshNonce: number;
}

export function MoversFlowPanel({ trading, refreshNonce }: MoversFlowPanelProps) {
  const [tab, setTab] = useState<'movers' | 'flow'>('movers');
  const [metric, setMetric] = useState<'speed' | 'change_5m' | 'amount'>('speed');
  const [flowSide, setFlowSide] = useState<'inflow' | 'outflow'>('inflow');
  const [flowPeriod, setFlowPeriod] = useState<'today' | '3d' | '5d'>('today');

  const movers = useLiveApi(
    () => api.get<MoversResponse>(`/api/market/movers?metric=${metric}&limit=10`),
    [metric, refreshNonce],
    trading ? 15000 : 300000,
  );
  const moneyflow = useLiveApi(
    () => api.get<MoneyFlowResponse>(`/api/market/moneyflow?limit=8&period=${flowPeriod}`),
    [flowPeriod, refreshNonce],
    trading ? 20000 : 600000,
  );

  const activeData = tab === 'movers' ? movers.data : moneyflow.data;

  function metricValue(item: MoversResponse['items'][number]): { text: string; className: string } {
    if (metric === 'speed') {
      return { text: fmtPctPoint(item.speed), className: pctClass(item.speed) };
    }
    if (metric === 'change_5m') {
      return { text: fmtPctPoint(item.change_5m), className: pctClass(item.change_5m) };
    }
    return { text: fmtCompact(item.amount), className: '' };
  }

  const flowItems = moneyflow.data
    ? flowSide === 'inflow'
      ? moneyflow.data.inflow
      : moneyflow.data.outflow
    : [];

  return (
    <PanelShell
      title={tab === 'movers' ? '异动雷达' : '资金流向排行'}
      icon={<Activity size={15} className="accent-icon" />}
      meta={<DataMeta data={activeData} />}
      actions={
        <div className="seg" role="group" aria-label="异动或资金流">
          <button type="button" className={tab === 'movers' ? 'active' : ''} onClick={() => setTab('movers')}>
            异动雷达
          </button>
          <button type="button" className={tab === 'flow' ? 'active' : ''} onClick={() => setTab('flow')}>
            资金流
          </button>
        </div>
      }
      explain={
        <>
          <p><strong>异动雷达：</strong>按东方财富快照的涨速（f22）、5 分钟涨跌（f11）或成交额（f6）排序的 Top 10 股票；涨速/5 分钟涨跌是短周期价格变化，不代表趋势，也不构成推荐。</p>
          <p><strong>资金流向：</strong>主力净流入 = 超大单流入 − 超大单流出 + 大单流入 − 大单流出（东方财富估算口径，按委托/成交规模分档，不是机构真实账户）。支持<strong>今日 / 3日 / 5日</strong>窗口排行：多日窗口是东财按周期汇总的主力净流入与涨跌幅，不是把今日数值简单相加，也不是复合收益；不同窗口的口径与字段由数据源定义。</p>
          <p><strong>颜色与来源：</strong>红涨绿跌；金额后缀“亿/万”为人民币元。数据来自东方财富公开接口，失败或限流时回退缓存或明确标注的演示数据，演示数据不得用于判断真实资金动向。</p>
          <p className="glossary-link-row">
            <GlossaryLink id="movers" label="异动雷达" />
            <GlossaryLink id="main-inflow" label="主力净流入" />
            <GlossaryLink id="provenance" label="数据溯源" />
          </p>
        </>
      }
    >
      {tab === 'movers' && (
        <>
          <div className="chip-row panel-sub-tabs">
            {METRICS.map((item) => (
              <button
                type="button"
                key={item.key}
                className={`chip chip-sm ${metric === item.key ? 'active' : ''}`}
                onClick={() => setMetric(item.key as typeof metric)}
              >
                {item.label}
              </button>
            ))}
          </div>
          {!movers.data && movers.loading && <LoadingState text="加载异动榜…" />}
          {!movers.data && movers.error && <ErrorState message={movers.error} onRetry={movers.reload} />}
          {movers.data && movers.data.items.length === 0 && <EmptyState message="暂无数据" />}
          {movers.data && movers.data.items.length > 0 && (
            <div className="table-scroll">
              <table className="data-table compact-table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th className="align-right">最新</th>
                    <th className="align-right">涨跌幅</th>
                    <th className="align-right">{movers.data.label}</th>
                    <th className="align-right">主力净流入</th>
                  </tr>
                </thead>
                <tbody>
                  {movers.data.items.map((item) => {
                    const value = metricValue(item);
                    return (
                      <tr
                        key={`${item.symbol}-${item.code}`}
                        className="clickable-row"
                        tabIndex={0}
                        aria-label={`查看 ${item.name} 详情`}
                        onClick={() => navigate(`/market/${item.symbol}`)}
                        onKeyDown={(event) => activateOnKey(event, () => navigate(`/market/${item.symbol}`))}
                      >
                        <td>
                          <div className="cell-title">
                            <span className="cell-name">{item.name}</span>
                            <span className="cell-sub num">{item.code}</span>
                          </div>
                        </td>
                        <td className="align-right num">{fmtPrice(item.price, 2)}</td>
                        <td className={`align-right num ${pctClass(item.pct_chg)}`}>{fmtPctPoint(item.pct_chg)}</td>
                        <td className={`align-right num ${value.className}`}>{value.text}</td>
                        <td className={`align-right num ${pctClass(item.main_inflow)}`}>{formatFlow(item.main_inflow)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {movers.error && movers.data && <div className="error-text small-text">刷新失败，显示上次数据：{movers.error}</div>}
        </>
      )}

      {tab === 'flow' && (
        <>
          <div className="chip-row panel-sub-tabs">
            {FLOW_PERIODS.map((item) => (
              <button
                type="button"
                key={item.key}
                className={`chip chip-sm ${flowPeriod === item.key ? 'active' : ''}`}
                onClick={() => setFlowPeriod(item.key as typeof flowPeriod)}
                aria-pressed={flowPeriod === item.key}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="chip-row panel-sub-tabs">
            <button
              type="button"
              className={`chip chip-sm ${flowSide === 'inflow' ? 'active' : ''}`}
              onClick={() => setFlowSide('inflow')}
            >
              净流入 Top 8
            </button>
            <button
              type="button"
              className={`chip chip-sm ${flowSide === 'outflow' ? 'active' : ''}`}
              onClick={() => setFlowSide('outflow')}
            >
              净流出 Top 8
            </button>
          </div>
          {!moneyflow.data && moneyflow.loading && <LoadingState text="加载资金流排行…" />}
          {!moneyflow.data && moneyflow.error && <ErrorState message={moneyflow.error} onRetry={moneyflow.reload} />}
          {moneyflow.data && flowItems.length === 0 && <EmptyState message="暂无数据" />}
          {moneyflow.data && flowItems.length > 0 && (
            <div className="table-scroll">
              <table className="data-table compact-table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th className="align-right">最新</th>
                    <th className="align-right">{moneyflow.data.pct_label ?? '涨跌幅'}</th>
                    <th className="align-right">主力净流入</th>
                    <th className="align-right">净占比</th>
                  </tr>
                </thead>
                <tbody>
                  {flowItems.map((item) => (
                    <tr
                      key={`${item.symbol}-${item.code}`}
                      className="clickable-row"
                      tabIndex={0}
                      aria-label={`查看 ${item.name} 详情`}
                      onClick={() => navigate(`/market/${item.symbol}`)}
                      onKeyDown={(event) => activateOnKey(event, () => navigate(`/market/${item.symbol}`))}
                    >
                      <td>
                        <div className="cell-title">
                          <span className="cell-name">{item.name}</span>
                          <span className="cell-sub num">{item.code}</span>
                        </div>
                      </td>
                      <td className="align-right num">{fmtPrice(item.price, 2)}</td>
                      <td className={`align-right num ${pctClass(item.pct_chg)}`}>{fmtPctPoint(item.pct_chg)}</td>
                      <td className={`align-right num ${pctClass(item.main_inflow)}`}>{formatFlow(item.main_inflow)}</td>
                      <td className={`align-right num ${pctClass(item.main_inflow_ratio)}`}>{fmtPctPoint(item.main_inflow_ratio)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {moneyflow.error && moneyflow.data && <div className="error-text small-text">刷新失败，显示上次数据：{moneyflow.error}</div>}
          <p className="footnote">
            {(moneyflow.data?.period_label ?? '今日')}主力净流入排行（估算口径：超大单 + 大单）；多日窗口为数据源按周期汇总的排行，点击行查看个股详情与口径说明。
          </p>
        </>
      )}

    </PanelShell>
  );
}
