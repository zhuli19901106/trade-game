import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { useLiveApi } from '../../hooks/useLiveApi';
import type {
  IntradayResponse,
  MarketStatus,
  OrderBookLevel,
  TapeResponse,
  TradeTick,
} from '../../types';
import { EChart } from '../EChart';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';
import {
  digitsForPrice,
  fmtCompact,
  fmtPctPoint,
  fmtPrice,
  pctClass,
} from '../../lib/format';

const SIDE_LABELS: Record<TradeTick['side'], string> = {
  buy: '买',
  sell: '卖',
  neutral: '中',
};

function priceClass(price: number, prevClose: number | null | undefined): string {
  if (prevClose == null || !Number.isFinite(prevClose) || price === prevClose) return 'muted';
  return price > prevClose ? 'up' : 'down';
}

interface TooltipEntry {
  dataIndex?: number;
}

function buildIntradayTooltip(params: unknown, data: IntradayResponse): string {
  const list = (Array.isArray(params) ? params : [params]) as TooltipEntry[];
  const index = list[0]?.dataIndex ?? -1;
  const point = index >= 0 ? data.points[index] : undefined;
  if (!point) return '';
  const digits = digitsForPrice(data.prev_close);
  const pct = data.prev_close ? ((point.price - data.prev_close) / data.prev_close) * 100 : 0;
  const color = pct >= 0 ? '#f87171' : '#34d399';
  return `
    <div style="min-width:150px">
      <div style="font-weight:600;color:#e2e8f0;margin-bottom:4px">${point.time}</div>
      <div style="display:grid;grid-template-columns:auto auto;gap:2px 12px;font-size:11px">
        <span>价格 <b style="color:#e2e8f0">${fmtPrice(point.price, digits)}</b></span>
        <span>涨跌 <b style="color:${color}">${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%</b></span>
        <span>均价 <b style="color:#fbbf24">${fmtPrice(point.avg_price, digits)}</b></span>
        <span>成交量 <b style="color:#e2e8f0">${fmtCompact(point.volume)}</b></span>
      </div>
    </div>`;
}

function buildIntradayOption(data: IntradayResponse): EChartsOption | null {
  if (!data.points || data.points.length === 0) return null;
  const points = data.points;
  const times = points.map((point) => point.time);
  const prices = points.map((point) => point.price);
  const avgPrices = points.map((point) => point.avg_price);
  const volumes = points.map((point) => point.volume);
  const prev = data.prev_close || prices[0];
  const digits = digitsForPrice(prev);
  const rawDeviation = Math.max(...prices.map((price) => Math.abs(price - prev) / prev), 0.004);
  const deviation = rawDeviation * 1.12;
  const minY = prev * (1 - deviation);
  const maxY = prev * (1 + deviation);
  const isHkSession = points.some((point) => point.time >= '15:30');
  const labelTimes = new Set(
    isHkSession
      ? ['09:30', '10:30', '12:00', '14:00', '16:00']
      : ['09:30', '10:30', '11:30', '14:00', '15:00'],
  );

  return {
    animation: false,
    backgroundColor: 'transparent',
    grid: [
      { left: 56, right: 54, top: 12, height: '60%' },
      { left: 56, right: 54, top: '76%', height: '15%' },
    ],
    tooltip: {
      trigger: 'axis',
      axisPointer: {
        type: 'cross',
        lineStyle: { color: '#334155' },
        crossStyle: { color: '#334155' },
        label: { backgroundColor: '#1e293b', color: '#e2e8f0', fontSize: 10 },
      },
      backgroundColor: '#0d1522',
      borderColor: '#263043',
      textStyle: { color: '#cbd5e1', fontSize: 11 },
      formatter: (params: unknown) => buildIntradayTooltip(params, data),
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    xAxis: [
      {
        type: 'category',
        data: times,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { show: false },
        splitLine: { show: false },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: times,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          interval: (_index: number, value: string) => labelTimes.has(value),
        },
        splitLine: { show: false },
      },
    ],
    yAxis: [
      {
        type: 'value',
        min: Number(minY.toFixed(digits)),
        max: Number(maxY.toFixed(digits)),
        splitNumber: 4,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => fmtPrice(Number(value), digits),
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      {
        type: 'value',
        position: 'right',
        min: -deviation,
        max: deviation,
        splitNumber: 4,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => {
            const numeric = Number(value) * 100;
            return `${numeric > 0 ? '+' : ''}${numeric.toFixed(1)}%`;
          },
        },
        splitLine: { show: false },
      },
      {
        gridIndex: 1,
        type: 'value',
        splitNumber: 1,
        axisLabel: { show: false },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '价格',
        type: 'line',
        data: prices,
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.5, color: '#e2e8f0' },
        areaStyle: { color: 'rgba(56,189,248,0.08)' },
        emphasis: { disabled: true },
        z: 3,
      },
      {
        name: '均价',
        type: 'line',
        data: avgPrices,
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.2, color: '#f59e0b' },
        emphasis: { disabled: true },
        z: 2,
      },
      {
        name: '成交量',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 2,
        data: volumes.map((volume, index) => ({
          value: volume,
          itemStyle: {
            color: prices[index] >= prev ? 'rgba(245,72,74,0.5)' : 'rgba(22,199,132,0.5)',
          },
        })),
        barMaxWidth: 3,
      },
    ],
  };
}

function OrderBookRow({
  label,
  level,
  prevClose,
  maxVolume,
  digits,
}: {
  label: string;
  level: OrderBookLevel;
  prevClose: number | null;
  maxVolume: number;
  digits: number;
}) {
  const width = Math.max(4, Math.min(100, (level.volume / maxVolume) * 100));
  const cls = label.startsWith('卖') ? 'ask' : 'bid';
  return (
    <div className="ob-row">
      <span className="ob-label">{label}</span>
      <span className={`ob-price num ${priceClass(level.price, prevClose)}`}>
        {fmtPrice(level.price, digits)}
      </span>
      <span className="ob-vol num">{fmtCompact(level.volume)}</span>
      <span className="ob-bar-track" aria-hidden="true">
        <span className={`ob-bar ob-bar-${cls}`} style={{ width: `${width}%` }} />
      </span>
    </div>
  );
}

export function TapePanel({ symbol }: { symbol: string }) {
  const status = useApi(() => api.get<MarketStatus>('/api/market/status'), []);
  const trading = Boolean(status.data?.is_trading);
  const tape = useLiveApi(
    () => api.get<TapeResponse>(`/api/market/tape/${encodeURIComponent(symbol)}?limit=40`),
    [symbol, trading],
    trading ? 6000 : 0,
  );
  const intraday = useLiveApi(
    () => api.get<IntradayResponse>(`/api/market/intraday/${encodeURIComponent(symbol)}`),
    [symbol, trading],
    trading ? 15000 : 0,
  );

  const chartOption = useMemo(
    () => (intraday.data ? buildIntradayOption(intraday.data) : null),
    [intraday.data],
  );

  const t = tape.data;
  const i = intraday.data;
  const digits = digitsForPrice(t?.price ?? i?.prev_close ?? 0);
  const maxVolume = Math.max(
    1,
    ...(t ? [...t.bids, ...t.asks].map((level) => level.volume) : [1]),
  );
  const totalBid = t ? t.bids.reduce((sum, level) => sum + level.volume, 0) : 0;
  const totalAsk = t ? t.asks.reduce((sum, level) => sum + level.volume, 0) : 0;
  const bidShare = totalBid + totalAsk > 0 ? (totalBid / (totalBid + totalAsk)) * 100 : 50;
  const currency = t?.currency ?? 'CNY';
  const amountUnit = currency === 'HKD' ? ' 港元' : '';

  function refresh() {
    tape.reload();
    intraday.reload();
  }

  return (
    <div className="tape-layout">
      <section className="panel tape-intraday">
        <div className="tape-head">
          <div className="panel-title">
            分时走势
            {i && <span className="muted small-text">{i.name}</span>}
          </div>
          <div className="tape-head-right">
            {i && <SourceBadge isDemo={i.is_demo} sourceLabel={i.source_label} />}
            {i?.stale && <span className="badge badge-warn">缓存 · 可能延迟</span>}
            <button type="button" className="btn btn-sm" onClick={refresh}>
              <RefreshCw size={13} className={tape.refreshing || intraday.refreshing ? 'spin' : ''} />
              刷新
            </button>
          </div>
        </div>
        {i && (
          <div className="tape-quote-row">
            <span className={`tape-price num ${pctClass(i.pct_chg)}`}>{fmtPrice(i.price, digits)}</span>
            <span className={`num ${pctClass(i.pct_chg)}`}>
              {i.change > 0 ? '+' : ''}
              {fmtPrice(i.change, digits)} {fmtPctPoint(i.pct_chg)}
            </span>
            <span className="muted small-text num">昨收 {fmtPrice(i.prev_close, digits)}</span>
            <span className="muted small-text num">最高 {fmtPrice(i.high, digits)}</span>
            <span className="muted small-text num">最低 {fmtPrice(i.low, digits)}</span>
            <span className="muted small-text num">
              成交额 {fmtCompact(i.total_amount)}
              {amountUnit}
            </span>
            <span className="muted small-text num">数据日 {i.trade_date}</span>
          </div>
        )}
        {intraday.error && !i && <ErrorState message={intraday.error} onRetry={intraday.reload} />}
        {intraday.loading && !i && <LoadingState text="加载分时走势…" />}
        {i?.is_demo && (
          <div className="banner banner-warn compact-banner">
            当前分时走势为演示数据：真实数据源暂不可用或已开启强制演示模式，请勿据此做投资判断。
          </div>
        )}
        {i && i.points.length === 0 && <EmptyState message="该标的暂无分时数据。" />}
        {chartOption && (
          <div className={intraday.refreshing ? 'chart-dim' : ''}>
            <EChart option={chartOption} height={320} />
          </div>
        )}
        {intraday.error && i && (
          <div className="error-text small-text">刷新失败，显示上次数据：{intraday.error}</div>
        )}
        <div className="tape-note">
          <span>
            白线为分时价格，黄线为均价线（VWAP 近似），下方为分钟成交量；A 股时段 09:30–11:30 / 13:00–15:00，港股 09:30–12:00 / 13:00–16:00。
          </span>
          <GlossaryLink id="intraday" label="分时与均价线" />
        </div>
        <div className="panel-explain tape-glossary-row">
          <GlossaryLink id="order-book" label="五档盘口" />
          <GlossaryLink id="trades" label="分时成交" />
          <GlossaryLink id="quote-snapshot" label="实时快照" />
        </div>
      </section>

      <div className="tape-grid">
        <section className="panel tape-book">
          <div className="tape-head">
            <div className="panel-title">
              五档盘口
              {t && <span className="muted small-text num">{t.symbol}</span>}
            </div>
            <div className="tape-head-right">
              {t && <SourceBadge isDemo={t.is_demo} sourceLabel={t.source_label} />}
              {t?.stale && <span className="badge badge-warn">缓存</span>}
            </div>
          </div>
          {tape.error && !t && <ErrorState message={tape.error} onRetry={tape.reload} />}
          {tape.loading && !t && <LoadingState text="加载盘口…" compact />}
          {t && (
            <>
              {!t.book_supported || (t.bids.length === 0 && t.asks.length === 0) ? (
                <EmptyState message={t.note || '该标的暂不提供五档盘口。'} />
              ) : (
                <div className="orderbook">
                  {t.asks
                    .map((level, index) => ({ label: `卖${index + 1}`, level }))
                    .reverse()
                    .map((row) => (
                      <OrderBookRow
                        key={row.label}
                        label={row.label}
                        level={row.level}
                        prevClose={t.prev_close}
                        maxVolume={maxVolume}
                        digits={digits}
                      />
                    ))}
                  <div className="ob-mid">
                    <span className={`ob-mid-price num ${pctClass(t.pct_chg)}`}>
                      {fmtPrice(t.price, digits)}
                    </span>
                    <span className={`ob-mid-change num ${pctClass(t.pct_chg)}`}>
                      {t.change != null ? `${t.change > 0 ? '+' : ''}${fmtPrice(t.change, digits)}` : '—'}{' '}
                      {fmtPctPoint(t.pct_chg)}
                    </span>
                    <span className="muted small-text num">昨收 {fmtPrice(t.prev_close, digits)}</span>
                  </div>
                  {t.bids.map((level, index) => (
                    <OrderBookRow
                      key={`买${index + 1}`}
                      label={`买${index + 1}`}
                      level={level}
                      prevClose={t.prev_close}
                      maxVolume={maxVolume}
                      digits={digits}
                    />
                  ))}
                  <div className="ob-summary">
                    <div className="ob-summary-row">
                      <span className="muted">买盘合计</span>
                      <span className="num up">
                        {fmtCompact(totalBid)} {t.volume_unit}
                      </span>
                      <span className="muted">卖盘合计</span>
                      <span className="num down">
                        {fmtCompact(totalAsk)} {t.volume_unit}
                      </span>
                    </div>
                    <div className="ob-ratio" aria-hidden="true">
                      <span className="ob-ratio-bid" style={{ width: `${bidShare}%` }} />
                      <span className="ob-ratio-ask" style={{ width: `${100 - bidShare}%` }} />
                    </div>
                    <p className="footnote">
                      挂单量单位「{t.volume_unit}」，价格红涨绿跌（相对昨收）；盘口为未成交委托，可随时撤单，不构成买卖信号。
                      {t.is_demo && ' 当前为演示数据。'}
                    </p>
                  </div>
                </div>
              )}
              {t.note && t.book_supported && (t.bids.length > 0 || t.asks.length > 0) && (
                <p className="footnote">{t.note}</p>
              )}
            </>
          )}
        </section>

        <section className="panel tape-trades">
          <div className="tape-head">
            <div className="panel-title">
              分时成交
              {t && (
                <span className="muted small-text num">
                  最近 {t.trade_count} 笔{t.trades.length > 0 ? ` · 单位：${t.volume_unit}` : ''}
                </span>
              )}
            </div>
            <div className="tape-head-right">
              {t && t.trades.length > 0 && <SourceBadge isDemo={t.is_demo} sourceLabel={t.source_label} />}
              {t?.stale && <span className="badge badge-warn">缓存</span>}
            </div>
          </div>
          {tape.error && !t && <ErrorState message={tape.error} onRetry={tape.reload} />}
          {tape.loading && !t && <LoadingState text="加载分时成交…" compact />}
          {t && t.trades.length === 0 && (
            <EmptyState
              message={
                t.note ||
                '该标的暂无分时成交明细（指数与港股暂不提供；A 股仅提供连续竞价时段记录）。'
              }
            />
          )}
          {t && t.trades.length > 0 && (
            <>
              <div className="table-scroll tape-trades-scroll">
                <table className="data-table compact-table trade-table">
                  <thead>
                    <tr>
                      <th>时间</th>
                      <th className="align-right">价格</th>
                      <th className="align-right">成交量</th>
                      <th className="align-right">成交额</th>
                      <th>方向</th>
                    </tr>
                  </thead>
                  <tbody>
                    {t.trades.map((tick, index) => (
                      <tr key={`${tick.time}-${index}`}>
                        <td className="num">{tick.time}</td>
                        <td className={`align-right num ${priceClass(tick.price, t.prev_close)}`}>
                          {fmtPrice(tick.price, digits)}
                        </td>
                        <td className="align-right num">{fmtCompact(tick.volume)}</td>
                        <td className="align-right num">{fmtCompact(tick.amount ?? null)}</td>
                        <td>
                          <span className={`side-tag side-${tick.side}`}>{SIDE_LABELS[tick.side]}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="footnote">
                方向：买 = 源数据主动买入（外盘）/ 卖 = 主动卖出（内盘）/ 中 = 中性或集合竞价；分笔快照非 Level-2 逐笔委托，已过滤 15:00 之后的盘后成交。
                {t.is_demo && ' 当前为演示数据。'}
              </p>
            </>
          )}
          {tape.error && t && (
            <div className="error-text small-text">刷新失败，显示上次数据：{tape.error}</div>
          )}
        </section>
      </div>
    </div>
  );
}
