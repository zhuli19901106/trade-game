import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { Activity } from 'lucide-react';
import { api } from '../../api/client';
import { useLiveApi } from '../../hooks/useLiveApi';
import type { UseLiveApiResult } from '../../hooks/useLiveApi';
import { navigate } from '../../hooks/useHashRoute';
import type { IntradayResponse } from '../../types';
import { EChart } from '../EChart';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { LoadingState, ErrorState } from '../StateViews';
import {
  digitsForPrice,
  fmtCompact,
  fmtPctPoint,
  fmtPrice,
  pctClass,
} from '../../lib/format';

const CHARTS = [
  { symbol: 'sh.000001', label: '上证指数' },
  { symbol: 'sz.399001', label: '深证成指' },
  { symbol: 'sz.399006', label: '创业板指' },
];

interface TooltipEntry {
  dataIndex?: number;
  seriesName?: string;
}

function buildTooltip(params: unknown, data: IntradayResponse): string {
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

function IntradayMiniChart({ state, fallbackLabel }: { state: UseLiveApiResult<IntradayResponse>; fallbackLabel: string }) {
  const { data, loading, error, reload } = state;

  const option = useMemo<EChartsOption | null>(() => {
    if (!data || data.points.length === 0) return null;
    const points = data.points;
    const times = points.map((point) => point.time);
    const prices = points.map((point) => point.price);
    const avgPrices = points.map((point) => point.avg_price);
    const volumes = points.map((point) => point.volume);
    const prev = data.prev_close || prices[0];
    const digits = digitsForPrice(prev);
    const rawDeviation = Math.max(
      ...prices.map((price) => Math.abs(price - prev) / prev),
      0.004,
    );
    const deviation = rawDeviation * 1.12;
    const minY = prev * (1 - deviation);
    const maxY = prev * (1 + deviation);
    const labelTimes = new Set(['09:30', '10:30', '11:30', '14:00', '15:00']);

    const chartOption: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      grid: [
        { left: 50, right: 44, top: 8, height: '60%' },
        { left: 50, right: 44, top: '76%', height: '15%' },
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
        formatter: (params: unknown) => buildTooltip(params, data),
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
            fontSize: 9,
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
          splitNumber: 3,
          axisLabel: {
            color: '#7c8aa0',
            fontSize: 9,
            formatter: (value: string | number) => fmtPrice(Number(value), digits),
          },
          splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
        },
        {
          type: 'value',
          position: 'right',
          min: -deviation,
          max: deviation,
          splitNumber: 3,
          axisLabel: {
            color: '#7c8aa0',
            fontSize: 9,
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
          lineStyle: { width: 1.4, color: '#e2e8f0' },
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
          lineStyle: { width: 1.1, color: '#f59e0b' },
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
    return chartOption;
  }, [data]);

  if (loading && !data) return <LoadingState text="加载分时…" compact />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  const displayName = data?.name || fallbackLabel;
  const digits = digitsForPrice(data?.prev_close ?? data?.price);
  return (
    <div className="intraday-cell">
      <div className="intraday-head">
        <button
          type="button"
          className="intraday-name link-like"
          onClick={() => data && navigate(`/market/${data.symbol}`)}
          title="查看详情"
        >
          {displayName}
        </button>
        {data && (
          <div className="intraday-quote">
            <span className="intraday-price num">{fmtPrice(data.price, digits)}</span>
            <span className={`intraday-pct num ${pctClass(data.pct_chg)}`}>{fmtPctPoint(data.pct_chg)}</span>
          </div>
        )}
      </div>
      <div className="intraday-sub">
        {data ? (
          <>
            <span className="muted small-text num">昨收 {fmtPrice(data.prev_close, digits)}</span>
            <span className="muted small-text">·</span>
            <span className="muted small-text num">额 {fmtCompact(data.total_amount)}</span>
            {data.is_demo && <span className="badge badge-demo">演示</span>}
            {data.stale && <span className="badge badge-warn">缓存</span>}
          </>
        ) : (
          <span className="muted small-text">—</span>
        )}
      </div>
      {option ? (
        <EChart option={option} height={214} group="situation-intraday" />
      ) : (
        <div className="intraday-empty muted small-text">暂无分时数据</div>
      )}
      {error && data && <div className="error-text small-text">刷新失败，显示上次数据</div>}
    </div>
  );
}

interface IntradayPanelProps {
  trading: boolean;
  refreshNonce: number;
}

export function IntradayPanel({ trading, refreshNonce }: IntradayPanelProps) {
  const interval = trading ? 20000 : 300000;
  const sh = useLiveApi(
    () => api.get<IntradayResponse>(`/api/market/intraday/${CHARTS[0].symbol}`),
    [refreshNonce],
    interval,
  );
  const sz = useLiveApi(
    () => api.get<IntradayResponse>(`/api/market/intraday/${CHARTS[1].symbol}`),
    [refreshNonce],
    interval,
  );
  const cyb = useLiveApi(
    () => api.get<IntradayResponse>(`/api/market/intraday/${CHARTS[2].symbol}`),
    [refreshNonce],
    interval,
  );
  const states = [sh, sz, cyb];
  const metaSource = states.find((state) => state.data)?.data ?? null;

  return (
    <PanelShell
      title="指数分时（三市对照）"
      icon={<Activity size={15} className="accent-icon" />}
      meta={<DataMeta data={metaSource} />}
      explain={
        <>
          <p><strong>看什么：</strong>白线为分时价格，黄线为均价线（指数按分钟成交量加权近似；股票/ETF 按累计成交额÷成交量）；下方为分钟成交量。左轴为点位/价格，右轴为相对昨收的涨跌幅。</p>
          <p><strong>怎么用：</strong>先看白线在黄线上方还是下方、量能是否放大，再对比三个指数的强弱分化。三图共用同一交易时段（09:30–11:30 / 13:00–15:00），悬停时刻联动。</p>
          <p><strong>口径：</strong>数据来自腾讯行情分钟接口，休市时显示最近交易日；接口失败或离线时切换为明确标注的演示数据。分时不构成投资建议。</p>
          <p className="glossary-link-row">
            <GlossaryLink id="intraday" label="分时与均价线" />
            <GlossaryLink id="quote-snapshot" label="实时快照" />
          </p>
        </>
      }
    >
      <div className="intraday-grid">
        {states.map((state, index) => (
          <IntradayMiniChart key={CHARTS[index].symbol} state={state} fallbackLabel={CHARTS[index].label} />
        ))}
      </div>
    </PanelShell>
  );
}
