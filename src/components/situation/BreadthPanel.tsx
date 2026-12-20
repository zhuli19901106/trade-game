import { Activity } from 'lucide-react';
import { api } from '../../api/client';
import { useLiveApi } from '../../hooks/useLiveApi';
import type { BreadthResponse } from '../../types';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { LoadingState, ErrorState } from '../StateViews';
import { fmtCompact, fmtNumber, pctClass } from '../../lib/format';

interface BreadthPanelProps {
  trading: boolean;
  refreshNonce: number;
}

export function BreadthPanel({ trading, refreshNonce }: BreadthPanelProps) {
  const interval = trading ? 15000 : 300000;
  const breadth = useLiveApi(
    () => api.get<BreadthResponse>('/api/market/breadth'),
    [refreshNonce],
    interval,
  );
  const data = breadth.data;
  const total = data ? Math.max(data.up + data.down + data.flat, 1) : 1;
  const temperature = data?.temperature;

  return (
    <PanelShell
      title="市场广度与温度"
      icon={<Activity size={15} className="accent-icon" />}
      meta={<DataMeta data={data} />}
      explain={
        <>
          <p><strong>涨跌家数：</strong>东方财富 ulist 指数附带字段 f104/f105/f106，汇总沪市、深市、北证（对应上证指数、深证成指、北证50）。</p>
          <p><strong>涨停 / 跌停 / 炸板 / 连板：</strong>东方财富涨停池、跌停池、炸板池总数；“连板”指连续涨停 ≥2 板的家数，“最高板”为当日最高连板数。</p>
          <p><strong>温度公式（0–100）：</strong>{temperature?.formula || '0.45×上涨占比 + 0.30×涨停/(涨停+跌停) + 0.25×指数平均涨跌幅映射'}；分数区间：&lt;25 冰点、25–45 偏冷、45–60 中性、60–80 偏暖、≥80 火热。</p>
          <p><strong>注意：</strong>仅由真实行情统计计算，<strong>不含社区/股吧舆情</strong>，也不做 AI 模拟情绪。温度为教学指标，不是买卖信号。</p>
          <p className="glossary-link-row">
            <GlossaryLink id="market-temperature" label="市场温度" />
            <GlossaryLink id="breadth" label="涨跌家数" />
            <GlossaryLink id="limit-pools" label="涨停/连板" />
            <GlossaryLink id="turnover-amount" label="两市成交额" />
          </p>
        </>
      }
    >
      {!data && breadth.loading && <LoadingState text="加载市场广度…" />}
      {!data && breadth.error && <ErrorState message={breadth.error} onRetry={breadth.reload} />}
      {data && temperature && (
        <div className="breadth-body">
          <div className="temp-row">
            <div className="temp-score-wrap">
              <div className="temp-score num">{temperature.score}</div>
              <div className={`temp-label ${temperature.score >= 60 ? 'up' : temperature.score < 45 ? 'down' : 'flat'}`}>
                {temperature.label}
              </div>
            </div>
            <div className="temp-detail">
              <div className="temp-bar" aria-hidden="true">
                <div className="temp-bar-fill" style={{ width: `${temperature.score}%` }} />
                <div className="temp-marker" style={{ left: `${temperature.score}%` }} />
              </div>
              <div className="temp-components">
                <span>上涨占比 <b className="num">{fmtNumber(temperature.components.advance_ratio * 100, 1)}%</b></span>
                <span>涨跌停比 <b className="num">{fmtNumber(temperature.components.limit_score * 100, 0)}</b></span>
                <span>指数均值 <b className={`num ${pctClass(temperature.components.index_pct_avg)}`}>{temperature.components.index_pct_avg > 0 ? '+' : ''}{temperature.components.index_pct_avg.toFixed(2)}%</b></span>
              </div>
              <div className="muted small-text temp-note">{temperature.note}</div>
            </div>
          </div>

          <div className="breadth-bar" aria-hidden="true">
            <span className="breadth-up" style={{ width: `${(data.up / total) * 100}%` }} />
            <span className="breadth-flat" style={{ width: `${(data.flat / total) * 100}%` }} />
            <span className="breadth-down" style={{ width: `${(data.down / total) * 100}%` }} />
          </div>
          <div className="breadth-legend">
            <div><span className="dot up-bg" /><span>上涨</span><strong className="num up">{data.up}</strong></div>
            <div><span className="dot flat-bg" /><span>平盘</span><strong className="num flat">{data.flat}</strong></div>
            <div><span className="dot down-bg" /><span>下跌</span><strong className="num down">{data.down}</strong></div>
          </div>

          <div className="breadth-by-market">
            {data.by_market.map((item) => (
              <span key={item.name} className="market-split num">
                {item.name} <b className="up">{item.up}</b> / <b className="down">{item.down}</b> / <b className="flat">{item.flat}</b>
              </span>
            ))}
          </div>

          <div className="breadth-stat-grid">
            <div className="stat-box">
              <div className="stat-label">涨停</div>
              <div className="stat-value up">{data.limit_up}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">跌停</div>
              <div className="stat-value down">{data.limit_down}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">炸板</div>
              <div className="stat-value">{data.broken_limit_up}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">连板 ≥2</div>
              <div className="stat-value">{data.multi_board}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">最高板</div>
              <div className="stat-value">{data.max_board}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">两市成交额</div>
              <div className="stat-value stat-value-small">{fmtCompact(data.amount_total)}</div>
            </div>
          </div>

          {breadth.error && (
            <div className="error-text small-text">刷新失败，显示上次数据：{breadth.error}</div>
          )}
          {data.is_demo && (
            <div className="muted small-text">当前为演示数据：非真实市场统计。</div>
          )}
        </div>
      )}
    </PanelShell>
  );
}
