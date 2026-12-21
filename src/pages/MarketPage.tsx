import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, FlaskConical, RefreshCw, Star } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type {
  InstrumentDetail,
  KlineBar,
  KlinePeriod,
  KlineResponse,
  WatchlistResponse,
} from '../types';
import { PageHeader } from '../components/PageHeader';
import { InstrumentSearch } from '../components/InstrumentSearch';
import { TapePanel } from '../components/detail/TapePanel';
import { DisclosurePanel } from '../components/detail/DisclosurePanel';
import { FundFlowPanel } from '../components/detail/FundFlowPanel';
import { FundamentalsPanel } from '../components/detail/FundamentalsPanel';
import { EtfPanel } from '../components/detail/EtfPanel';
import { EChart } from '../components/EChart';
import { SourceBadge } from '../components/SourceBadge';
import { GlossaryLink } from '../components/GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../components/StateViews';
import {
  DOWN_COLOR,
  TYPE_LABELS,
  UP_COLOR,
  digitsForPrice,
  fmtCompact,
  fmtPct,
  fmtPctPoint,
  fmtPrice,
  pctClass,
} from '../lib/format';
import { movingAverage, summarizeBars } from '../lib/metrics';
import {
  INDICATOR_OPTIONS,
  INDICATOR_PARAM_DEFS,
  boll,
  cci,
  defaultIndicatorParams,
  dmi,
  kdj,
  macd,
  rsiSet,
  wr,
  type IndicatorKey,
  type IndicatorParamMap,
  type IndicatorParamValues,
} from '../lib/indicators';

function indicatorNote(indicator: Exclude<IndicatorKey, 'none'>, p: IndicatorParamValues): string {
  switch (indicator) {
    case 'macd':
      return `MACD(${p.fast},${p.slow},${p.signal}) 副图：DIF = EMA${p.fast} − EMA${p.slow}，DEA 为 DIF 的 ${p.signal} 周期 EMA，柱体 = (DIF − DEA) × 2；金叉/死叉均为滞后信号。`;
    case 'kdj':
      return `KDJ(${p.period},${p.kSmooth},${p.dSmooth}) 副图：RSV 为收盘在近 ${p.period} 周期高低区间中的位置，K/D 按 ${p.kSmooth}/${p.dSmooth} 平滑，J = 3K − 2D；80/20 只是经验阈值。`;
    case 'rsi':
      return `RSI(${p.p1}/${p.p2}/${p.p3}) 副图：Wilder 平滑的涨跌幅相对强弱（0–100）；70/30 只是常用参考，强趋势中会钝化。`;
    case 'boll':
      return `BOLL(${p.period},${p.multiplier}) 叠加主图：中轨为 ${p.period} 周期均线，上下轨 = 中轨 ± ${p.multiplier} × ${p.period} 周期收盘标准差；通道不是买卖信号。`;
    case 'wr':
      return `WR(${p.period}) 副图：威廉指标 = (近 ${p.period} 周期最高 − 收盘) ÷ (最高 − 最低) × −100，范围 −100~0；−20/−80 只是经验阈值。`;
    case 'cci':
      return `CCI(${p.period}) 副图：典型价 TP=(高+低+收)/3 偏离 ${p.period} 周期均值的程度 ÷ (0.015 × 平均绝对偏差)；±100 只是经验阈值。`;
    case 'dmi':
      return `DMI(${p.period},${p.adxPeriod}) 副图：+DI / −DI 为 Wilder 平滑后的方向线，ADX 为其差值比例的 ${p.adxPeriod} 周期平滑；ADX 只衡量趋势强度，不指示方向。`;
    default:
      return '';
  }
}

const RANGE_OPTIONS = [
  { key: '1m', label: '1月' },
  { key: '3m', label: '3月' },
  { key: '6m', label: '6月' },
  { key: '1y', label: '1年' },
  { key: '3y', label: '3年' },
  { key: '5y', label: '5年' },
  { key: 'all', label: '全部' },
];

const ADJUST_OPTIONS = [
  { key: 'qfq', label: '前复权' },
  { key: 'hfq', label: '后复权' },
  { key: 'none', label: '不复权' },
] as const;

const PERIOD_OPTIONS: { key: KlinePeriod; label: string }[] = [
  { key: 'daily', label: '日K' },
  { key: 'weekly', label: '周K' },
  { key: 'monthly', label: '月K' },
  { key: 'm1', label: '1分' },
  { key: 'm5', label: '5分' },
  { key: 'm15', label: '15分' },
  { key: 'm30', label: '30分' },
  { key: 'm60', label: '60分' },
];

const MINUTE_PERIODS = new Set<KlinePeriod>(['m1', 'm5', 'm15', 'm30', 'm60']);

const PERIOD_UNIT_LABELS: Record<KlinePeriod, string> = {
  daily: '日线',
  weekly: '周线',
  monthly: '月线',
  m1: '1分钟',
  m5: '5分钟',
  m15: '15分钟',
  m30: '30分钟',
  m60: '60分钟',
};

const QUICK_SYMBOLS = [
  { symbol: 'sh.000300', label: '沪深300' },
  { symbol: 'sh.510300', label: '沪深300ETF' },
  { symbol: 'sh.600519', label: '贵州茅台' },
  { symbol: 'sh.518880', label: '黄金ETF' },
  { symbol: 'sh.511010', label: '国债ETF' },
  { symbol: 'hk.00700', label: '腾讯控股' },
];

const RELATED_DOCS = [
  { slug: '02-kline-and-adjust', title: '读懂 K 线与复权' },
  { slug: '04-risk-and-return', title: '风险与收益的度量' },
  { slug: '03-funds-and-etf', title: '基金与 ETF 入门' },
];

interface TooltipEntry {
  dataIndex?: number;
  seriesName?: string;
  marker?: string;
  value?: unknown;
}

function buildKlineTooltip(params: unknown, bars: KlineBar[], digits: number): string {
  const list = (Array.isArray(params) ? params : [params]) as TooltipEntry[];
  const candle = list.find((item) => item.seriesName === 'K线') ?? list[0];
  const index = candle?.dataIndex ?? -1;
  const bar = index >= 0 ? bars[index] : undefined;
  if (!bar) return '';
  const pct = bar.pct_chg ?? 0;
  const pctColor = pct >= 0 ? '#f87171' : '#34d399';
  const maHtml = list
    .filter(
      (item) =>
        typeof item.seriesName === 'string' &&
        item.seriesName.startsWith('MA') &&
        item.value != null &&
        item.value !== '-',
    )
    .map((item) => {
      const numeric = Number(item.value);
      if (!Number.isFinite(numeric)) return '';
      return `<span style="margin-right:10px">${item.marker ?? ''}${item.seriesName} <b style="color:#e2e8f0">${fmtPrice(numeric, digits)}</b></span>`;
    })
    .join('');
  const indicatorHtml = list
    .filter(
      (item) =>
        typeof item.seriesName === 'string' &&
        item.seriesName !== 'K线' &&
        item.seriesName !== '成交量' &&
        !item.seriesName.startsWith('MA') &&
        typeof item.value === 'number' &&
        Number.isFinite(item.value),
    )
    .map(
      (item) =>
        `<span style="margin-right:10px">${item.marker ?? ''}${item.seriesName} <b style="color:#e2e8f0">${fmtPrice(Number(item.value), 2)}</b></span>`,
    )
    .join('');

  return `
    <div style="min-width:196px">
      <div style="font-weight:600;color:#e2e8f0;margin-bottom:6px">${bar.date}</div>
      <div style="display:grid;grid-template-columns:auto auto;gap:3px 16px;font-size:12px">
        <span>开盘 <b style="color:#e2e8f0">${fmtPrice(bar.open, digits)}</b></span>
        <span>收盘 <b style="color:#e2e8f0">${fmtPrice(bar.close, digits)}</b></span>
        <span>最高 <b style="color:#e2e8f0">${fmtPrice(bar.high, digits)}</b></span>
        <span>最低 <b style="color:#e2e8f0">${fmtPrice(bar.low, digits)}</b></span>
        <span>涨跌 <b style="color:${pctColor}">${fmtPctPoint(bar.pct_chg)}</b></span>
        <span>成交量 <b style="color:#e2e8f0">${fmtCompact(bar.volume)}</b></span>
      </div>
      ${maHtml ? `<div style="border-top:1px solid #263043;margin-top:6px;padding-top:5px;font-size:11.5px">${maHtml}</div>` : ''}
      ${indicatorHtml ? `<div style="border-top:1px solid #263043;margin-top:6px;padding-top:5px;font-size:11.5px">${indicatorHtml}</div>` : ''}
    </div>
  `;
}

function chartLine(values: (number | null)[], digits: number): (number | string)[] {
  return values.map((value) => (value == null ? '-' : Number(value.toFixed(digits))));
}

type DetailTab = 'kline' | 'tape' | 'disclosures' | 'fundflow' | 'fundamentals' | 'etf';

function normalizeTab(value: string | null | undefined): DetailTab {
  return value === 'tape' ||
    value === 'disclosures' ||
    value === 'fundflow' ||
    value === 'fundamentals' ||
    value === 'etf'
    ? value
    : 'kline';
}

interface MarketPageProps {
  symbol: string;
  tab?: string | null;
}

export function MarketPage({ symbol, tab: tabFromUrl }: MarketPageProps) {
  const [rangeKey, setRangeKey] = useState('1y');
  const [adjust, setAdjust] = useState<'qfq' | 'hfq' | 'none'>('qfq');
  const [period, setPeriod] = useState<KlinePeriod>('daily');
  const [indicator, setIndicator] = useState<IndicatorKey>('macd');
  const [paramValues, setParamValues] = useState<IndicatorParamMap>(() => defaultIndicatorParams());
  const [watchBusy, setWatchBusy] = useState(false);
  const [watchError, setWatchError] = useState<string | null>(null);
  const [tab, setTab] = useState<DetailTab>(() => normalizeTab(tabFromUrl));

  useEffect(() => {
    setTab(normalizeTab(tabFromUrl));
  }, [tabFromUrl, symbol]);

  function selectTab(next: DetailTab) {
    setTab(next);
    // Keep the active tab in the hash so links like #/market/sh.600519?tab=tape
    // are shareable/bookmarkable and survive reloads.
    navigate(next === 'kline' ? `/market/${symbol}` : `/market/${symbol}?tab=${next}`);
  }

  const detail = useApi(
    () => api.get<InstrumentDetail>(`/api/instruments/${encodeURIComponent(symbol)}`),
    [symbol],
  );
  const hkInstrument = symbol.startsWith('hk.') || detail.data?.currency === 'HKD';
  // Hong Kong minute K is not provided by the source; use daily for the
  // request while the effect below resets the visible selection.
  const effectivePeriod: KlinePeriod = hkInstrument && MINUTE_PERIODS.has(period) ? 'daily' : period;
  const minuteMode = MINUTE_PERIODS.has(effectivePeriod);
  const kline = useApi(
    () =>
      api.get<KlineResponse>(
        `/api/instruments/${encodeURIComponent(symbol)}/kline?range=${minuteMode ? '1y' : rangeKey}&adjust=${minuteMode ? 'none' : adjust}&period=${effectivePeriod}`,
      ),
    [symbol, rangeKey, adjust, effectivePeriod, minuteMode],
  );
  const watchlist = useApi(() => api.get<WatchlistResponse>('/api/watchlist'), []);

  useEffect(() => {
    setWatchError(null);
  }, [symbol]);

  useEffect(() => {
    // Hong Kong minute K is not provided by the source; fall back to daily.
    if (hkInstrument && MINUTE_PERIODS.has(period)) setPeriod('daily');
  }, [hkInstrument, period]);

  const bars = kline.data?.bars ?? [];
  const summary = useMemo(() => summarizeBars(bars), [bars]);
  const inWatchlist = watchlist.data?.items.some((item) => item.symbol === symbol) ?? false;
  const activeIndicator = indicator === 'none' ? null : indicator;
  const currentParams = activeIndicator ? paramValues[activeIndicator] : null;
  const currentParamDefs = activeIndicator ? INDICATOR_PARAM_DEFS[activeIndicator] : [];

  function updateIndicatorParam(key: string, raw: string) {
    if (!activeIndicator) return;
    const def = INDICATOR_PARAM_DEFS[activeIndicator].find((item) => item.key === key);
    if (!def) return;
    const numeric = Number(raw);
    if (!Number.isFinite(numeric)) return;
    let value = Math.min(def.max, Math.max(def.min, numeric));
    value = def.step >= 1 ? Math.round(value) : Math.round(value * 10) / 10;
    setParamValues((prev) => {
      const next: IndicatorParamValues = { ...prev[activeIndicator], [key]: value };
      // Keep MACD slow > fast so DIF remains meaningful.
      if (activeIndicator === 'macd') {
        if (key === 'fast' && next.fast >= next.slow) next.slow = next.fast + 1;
        if (key === 'slow' && next.slow <= next.fast) next.fast = Math.max(2, next.slow - 1);
      }
      return { ...prev, [activeIndicator]: next };
    });
  }

  function resetIndicatorParams() {
    if (!activeIndicator) return;
    const defaults = defaultIndicatorParams();
    setParamValues((prev) => ({ ...prev, [activeIndicator]: defaults[activeIndicator] }));
  }

  const chartOption = useMemo<EChartsOption | null>(() => {
    if (!kline.data || kline.data.bars.length === 0) return null;
    const localBars = kline.data.bars;
    const dates = localBars.map((bar) => bar.date);
    const isMinuteSeries = dates.length > 0 && dates[0].length > 10;
    const closes = localBars.map((bar) => bar.close);
    const lastClose = closes[closes.length - 1];
    const digits = digitsForPrice(lastClose);
    const visibleBars = Math.min(120, localBars.length);
    const zoomStart = localBars.length > visibleBars ? Math.max(0, (1 - visibleBars / localBars.length) * 100) : 0;
    const maConfig = [
      { window: 5, color: '#fbbf24' },
      { window: 10, color: '#60a5fa' },
      { window: 20, color: '#c084fc' },
      { window: 60, color: '#34d399' },
    ];
    const p = activeIndicator ? paramValues[activeIndicator] : null;
    const showOsc =
      indicator === 'macd' ||
      indicator === 'kdj' ||
      indicator === 'rsi' ||
      indicator === 'wr' ||
      indicator === 'cci' ||
      indicator === 'dmi';
    const showBoll = indicator === 'boll';
    const bollData = showBoll && p ? boll(closes, p.period, p.multiplier) : null;
    const macdData = indicator === 'macd' && p ? macd(closes, p.fast, p.slow, p.signal) : null;
    const kdjData = indicator === 'kdj' && p ? kdj(localBars, p.period, p.kSmooth, p.dSmooth) : null;
    const rsiData = indicator === 'rsi' && p ? rsiSet(closes, [p.p1, p.p2, p.p3]) : null;
    const wrData = indicator === 'wr' && p ? wr(localBars, p.period) : null;
    const cciData = indicator === 'cci' && p ? cci(localBars, p.period) : null;
    const dmiData = indicator === 'dmi' && p ? dmi(localBars, p.period, p.adxPeriod) : null;

    const legendData: string[] = maConfig.map((item) => `MA${item.window}`);
    if (showBoll) legendData.push('BOLL上轨', 'BOLL中轨', 'BOLL下轨');
    if (macdData) legendData.push('DIF', 'DEA', 'MACD');
    if (kdjData) legendData.push('K', 'D', 'J');
    if (rsiData) rsiData.periods.forEach((rsiPeriod) => legendData.push(`RSI${rsiPeriod}`));
    if (wrData) legendData.push(`WR${p?.period ?? 10}`);
    if (cciData) legendData.push(`CCI${p?.period ?? 14}`);
    if (dmiData) legendData.push('+DI', '-DI', 'ADX');

    const grids: any[] = showOsc
      ? [
          { left: 58, right: 16, top: 28, height: '42%' },
          { left: 58, right: 16, top: '54%', height: '9%' },
          { left: 58, right: 16, top: '68%', height: '17%' },
        ]
      : [
          { left: 58, right: 16, top: 28, height: '54%' },
          { left: 58, right: 16, top: '72%', height: '12%' },
        ];
    const xAxes: any[] = [
      {
        type: 'category',
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { show: false },
        splitLine: { show: false },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string) => (isMinuteSeries ? value.slice(5) : value),
        },
        splitLine: { show: false },
      },
    ];
    if (showOsc) {
      xAxes.push({
        type: 'category',
        gridIndex: 2,
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { show: false },
        splitLine: { show: false },
      });
    }
    const yAxes: any[] = [
      {
        scale: true,
        splitNumber: 4,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => fmtPrice(Number(value), digits),
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      {
        gridIndex: 1,
        scale: true,
        splitNumber: 2,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 9,
          formatter: (value: string | number) => fmtCompact(Number(value)),
        },
        splitLine: { show: false },
      },
    ];
    if (showOsc) {
      const fixedMax = indicator === 'rsi' ? 100 : indicator === 'wr' ? 0 : undefined;
      const fixedMin = indicator === 'rsi' ? 0 : indicator === 'wr' ? -100 : undefined;
      yAxes.push({
        gridIndex: 2,
        scale: fixedMax === undefined,
        min: fixedMin,
        max: fixedMax,
        splitNumber: 2,
        axisLabel: { color: '#7c8aa0', fontSize: 9 },
        splitLine: { show: false },
      });
    }

    const series: any[] = [
      {
        name: 'K线',
        type: 'candlestick',
        data: localBars.map((bar) => [bar.open, bar.close, bar.low, bar.high]),
        itemStyle: {
          color: UP_COLOR,
          color0: DOWN_COLOR,
          borderColor: UP_COLOR,
          borderColor0: DOWN_COLOR,
        },
        barMaxWidth: 12,
      },
      ...maConfig.map((item) => ({
        name: `MA${item.window}`,
        type: 'line' as const,
        data: chartLine(movingAverage(localBars, item.window), digits),
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.2, color: item.color },
        emphasis: { disabled: true },
      })),
    ];
    if (bollData) {
      const bollLines = [
        { name: 'BOLL上轨', values: bollData.upper, color: '#f472b6', dashed: true },
        { name: 'BOLL中轨', values: bollData.mid, color: '#fbbf24', dashed: false },
        { name: 'BOLL下轨', values: bollData.lower, color: '#38bdf8', dashed: true },
      ];
      bollLines.forEach((item) => {
        series.push({
          name: item.name,
          type: 'line',
          data: chartLine(item.values, digits),
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1, color: item.color, type: item.dashed ? 'dashed' : 'solid' },
          emphasis: { disabled: true },
        });
      });
    }
    series.push({
      name: '成交量',
      type: 'bar',
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: localBars.map((bar) => ({
        value: bar.volume ?? 0,
        itemStyle: {
          color: bar.close >= bar.open ? 'rgba(245,72,74,0.55)' : 'rgba(22,199,132,0.55)',
        },
      })),
      barMaxWidth: 12,
    });
    if (macdData) {
      series.push(
        {
          name: 'DIF',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: chartLine(macdData.dif, 3),
          showSymbol: false,
          lineStyle: { width: 1.1, color: '#fbbf24' },
          emphasis: { disabled: true },
        },
        {
          name: 'DEA',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: chartLine(macdData.dea, 3),
          showSymbol: false,
          lineStyle: { width: 1.1, color: '#60a5fa' },
          emphasis: { disabled: true },
        },
        {
          name: 'MACD',
          type: 'bar',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: macdData.hist.map((value) => ({
            value: value == null ? '-' : Number(value.toFixed(3)),
            itemStyle: {
              color: (value ?? 0) >= 0 ? 'rgba(245,72,74,0.75)' : 'rgba(22,199,132,0.75)',
            },
          })),
          barMaxWidth: 6,
        },
      );
    }
    if (kdjData) {
      [
        { name: 'K', values: kdjData.k, color: '#fbbf24' },
        { name: 'D', values: kdjData.d, color: '#60a5fa' },
        { name: 'J', values: kdjData.j, color: '#c084fc' },
      ].forEach((item) => {
        series.push({
          name: item.name,
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: chartLine(item.values, 2),
          showSymbol: false,
          lineStyle: { width: 1.1, color: item.color },
          emphasis: { disabled: true },
        });
      });
    }
    if (rsiData) {
      const rsiColors = ['#fbbf24', '#60a5fa', '#c084fc'];
      rsiData.periods.forEach((rsiPeriod, index) => {
        series.push({
          name: `RSI${rsiPeriod}`,
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: chartLine(rsiData.lines[index], 2),
          showSymbol: false,
          lineStyle: { width: 1.1, color: rsiColors[index % rsiColors.length] },
          emphasis: { disabled: true },
        });
      });
    }
    if (wrData) {
      series.push({
        name: `WR${p?.period ?? 10}`,
        type: 'line',
        xAxisIndex: 2,
        yAxisIndex: 2,
        data: chartLine(wrData, 2),
        showSymbol: false,
        lineStyle: { width: 1.1, color: '#fbbf24' },
        emphasis: { disabled: true },
      });
    }
    if (cciData) {
      series.push({
        name: `CCI${p?.period ?? 14}`,
        type: 'line',
        xAxisIndex: 2,
        yAxisIndex: 2,
        data: chartLine(cciData, 2),
        showSymbol: false,
        lineStyle: { width: 1.1, color: '#fbbf24' },
        emphasis: { disabled: true },
      });
    }
    if (dmiData) {
      [
        { name: '+DI', values: dmiData.pdi, color: '#fbbf24' },
        { name: '-DI', values: dmiData.mdi, color: '#60a5fa' },
        { name: 'ADX', values: dmiData.adx, color: '#c084fc' },
      ].forEach((item) => {
        series.push({
          name: item.name,
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          data: chartLine(item.values, 2),
          showSymbol: false,
          lineStyle: { width: 1.1, color: item.color },
          emphasis: { disabled: true },
        });
      });
    }

    const xAxisIndexes = showOsc ? [0, 1, 2] : [0, 1];
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      legend: {
        data: legendData,
        top: 0,
        right: 4,
        itemGap: 8,
        textStyle: { color: '#8b9bb0', fontSize: 11 },
        itemWidth: 14,
        itemHeight: 8,
        icon: 'roundRect',
      },
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'cross',
          lineStyle: { color: '#334155' },
          crossStyle: { color: '#334155' },
          label: { backgroundColor: '#1e293b', color: '#e2e8f0' },
        },
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        formatter: (params: unknown) => buildKlineTooltip(params, localBars, digits),
      },
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: grids,
      xAxis: xAxes,
      yAxis: yAxes,
      dataZoom: [
        { type: 'inside', xAxisIndex: xAxisIndexes, start: zoomStart, end: 100 },
        {
          type: 'slider',
          xAxisIndex: xAxisIndexes,
          bottom: 2,
          height: 16,
          start: zoomStart,
          end: 100,
          borderColor: 'transparent',
          backgroundColor: 'rgba(148,163,184,0.06)',
          fillerColor: 'rgba(56,189,248,0.14)',
          handleStyle: { color: '#38bdf8' },
          textStyle: { color: '#7c8aa0', fontSize: 9 },
        },
      ],
      series,
    };
    return option;
  }, [kline.data, indicator, paramValues]);

  async function toggleWatchlist() {
    if (watchBusy) return;
    setWatchBusy(true);
    setWatchError(null);
    try {
      const response = inWatchlist
        ? await api.del<WatchlistResponse>(`/api/watchlist/${encodeURIComponent(symbol)}`)
        : await api.post<WatchlistResponse>('/api/watchlist', { symbol });
      watchlist.setData(response);
    } catch (err) {
      setWatchError(err instanceof Error ? err.message : String(err));
    } finally {
      setWatchBusy(false);
    }
  }

  if (detail.error && !detail.data) {
    return (
      <div className="page">
        <PageHeader title="行情详情" subtitle="搜索任意指数、ETF、股票或基金，查看 K 线与区间统计。" />
        <div className="panel">
          <ErrorState message={detail.error} onRetry={detail.reload} />
          <div className="center-actions">
            <button type="button" className="btn" onClick={() => navigate('/')}>
              返回总览
            </button>
          </div>
        </div>
      </div>
    );
  }

  const inst = detail.data;
  const stockExtrasSupported = Boolean(
    inst &&
      inst.symbol === symbol &&
      inst.type === 'stock' &&
      inst.currency !== 'HKD' &&
      !symbol.startsWith('hk.') &&
      !symbol.startsWith('bj.'),
  );
  const etfSupported = Boolean(
    inst &&
      inst.symbol === symbol &&
      inst.type === 'etf' &&
      inst.currency !== 'HKD' &&
      !symbol.startsWith('hk.') &&
      !symbol.startsWith('bj.'),
  );
  const digits = digitsForPrice(inst?.quote.price);
  const latestPct = inst?.quote.pct_chg ?? null;

  return (
    <div className="page">
      <nav className="breadcrumb" aria-label="面包屑">
        <button type="button" className="link-btn" onClick={() => navigate('/')}>
          态势全景
        </button>
        <span className="muted">/</span>
        <button type="button" className="link-btn" onClick={() => selectTab('kline')}>
          行情
        </button>
        <span className="muted">/</span>
        <span className="breadcrumb-current">{inst?.name || symbol}</span>
      </nav>
      <div className="market-topbar">
        <InstrumentSearch
          className="market-search"
          placeholder="搜索代码 / 名称 / 拼音首字母（如 510300、gzmt、00700、茅台）"
          onSelect={(instrument) => navigate(`/market/${instrument.symbol}`)}
        />
        <div className="quick-chip-row">
          {QUICK_SYMBOLS.map((item) => (
            <button
              type="button"
              key={item.symbol}
              className={`chip ${item.symbol === symbol ? 'active' : ''}`}
              onClick={() => navigate(`/market/${item.symbol}`)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {!inst && <LoadingState text="正在读取标的资料…" />}

      {inst && (
        <section className="instrument-hero">
          <div className="instrument-hero-main">
            <div className="instrument-title-row">
              <h1>{inst.name}</h1>
              <span className="badge badge-type">{TYPE_LABELS[inst.type] ?? inst.type}</span>
              <span className="badge badge-muted">{inst.asset_class}</span>
              <span className="muted num">{inst.symbol}</span>
            </div>
            <p className="instrument-desc">{inst.description}</p>
            <div className="hero-meta-row">
              <span className="muted">交易所 / 来源：{inst.exchange}</span>
              <span className="muted">行情日期：{inst.quote.date}</span>
              <SourceBadge isDemo={inst.quote.is_demo} sourceLabel={inst.quote.source_label} />
              <button
                type="button"
                className={`btn btn-sm ${inWatchlist ? '' : 'btn-primary'}`}
                disabled={watchBusy}
                onClick={() => void toggleWatchlist()}
              >
                <Star size={13} fill={inWatchlist ? 'currentColor' : 'none'} />
                {inWatchlist ? '已在自选（点击移除）' : '加入自选'}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                title="把当前标的带入研究实验室的收益归因（Beta / Alpha）页签"
                onClick={() =>
                  navigate(`/lab?tab=attribution&symbols=${encodeURIComponent(inst.symbol)}`)
                }
              >
                <FlaskConical size={13} />
                送入实验室
              </button>
              {watchError && <span className="error-text">{watchError}</span>}
            </div>
          </div>
          <div className="instrument-price-block">
            <div className="price-big num">{fmtPrice(inst.quote.price, digits)}</div>
            <div className={`price-change num ${pctClass(latestPct)}`}>
              <span>{inst.quote.change > 0 ? '+' : ''}{fmtPrice(inst.quote.change, digits)}</span>
              <span>{fmtPctPoint(latestPct)}</span>
            </div>
            <div className="muted price-date">
              日线收盘 · {inst.quote.date}
              {inst.currency === 'HKD' ? ' · 港元计价' : ''}
            </div>
          </div>
        </section>
      )}

      <div className="detail-tabs" role="tablist" aria-label="标的详情模块">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'kline'}
          className={`detail-tab ${tab === 'kline' ? 'active' : ''}`}
          onClick={() => selectTab('kline')}
        >
          K 线与指标
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'tape'}
          className={`detail-tab ${tab === 'tape' ? 'active' : ''}`}
          onClick={() => selectTab('tape')}
        >
          分时盘口
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'disclosures'}
          className={`detail-tab ${tab === 'disclosures' ? 'active' : ''}`}
          onClick={() => selectTab('disclosures')}
        >
          资讯公告
        </button>
        {etfSupported && (
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'etf'}
            className={`detail-tab ${tab === 'etf' ? 'active' : ''}`}
            onClick={() => selectTab('etf')}
          >
            ETF 资料
          </button>
        )}
        {stockExtrasSupported && (
          <>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'fundflow'}
              className={`detail-tab ${tab === 'fundflow' ? 'active' : ''}`}
              onClick={() => selectTab('fundflow')}
            >
              资金流向
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'fundamentals'}
              className={`detail-tab ${tab === 'fundamentals' ? 'active' : ''}`}
              onClick={() => selectTab('fundamentals')}
            >
              基本面
            </button>
          </>
        )}
        <span className="detail-tab-hint muted small-text">
          {inst?.currency === 'HKD'
            ? '港股：分时 + 日线 + 快讯关键词（五档/逐笔/公告/资金流/基本面暂不支持）'
            : inst?.type === 'index'
              ? '指数：分时 + K 线 + 快讯关键词（无盘口/逐笔/公告/资金流/基本面）'
              : inst?.type === 'stock'
                ? 'A 股：分时 + 五档盘口 + 分时成交 + K 线指标 + 资金流向 + 基本面 + 公告/快讯/研报'
                : 'ETF：分时 + 五档盘口 + 分时成交 + K 线指标 + ETF 资料（折溢价/跟踪误差/费率/持仓）+ 公告/快讯（无个股资金流/基本面）'}
        </span>
      </div>

      {tab === 'kline' ? (
      <div className="market-grid">
        <section className="panel chart-panel">
          <div className="chart-toolbar">
            <div className="toolbar-group">
              {!minuteMode && (
                <div className="seg" role="group" aria-label="时间区间">
                  {RANGE_OPTIONS.map((option) => (
                    <button
                      type="button"
                      key={option.key}
                      className={rangeKey === option.key ? 'active' : ''}
                      onClick={() => setRangeKey(option.key)}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              )}
              {!minuteMode && (
                <div className="seg" role="group" aria-label="复权方式">
                  {ADJUST_OPTIONS.map((option) => (
                    <button
                      type="button"
                      key={option.key}
                      className={adjust === option.key ? 'active' : ''}
                      onClick={() => setAdjust(option.key)}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              )}
              <div className="seg" role="group" aria-label="K 线周期">
                {PERIOD_OPTIONS.map((option) => {
                  const minuteDisabled = hkInstrument && MINUTE_PERIODS.has(option.key);
                  return (
                    <button
                      type="button"
                      key={option.key}
                      className={period === option.key ? 'active' : ''}
                      disabled={minuteDisabled}
                      title={minuteDisabled ? '港股暂不支持分钟 K 线（仅提供分时与日 K）' : undefined}
                      onClick={() => setPeriod(option.key)}
                    >
                      {option.label}
                    </button>
                  );
                })}
              </div>
              {minuteMode && (
                <span className="muted small-text minute-hint">分钟 K · 最近 320 根 · 不复权</span>
              )}
              <div className="seg" role="group" aria-label="技术指标">
                {INDICATOR_OPTIONS.map((option) => (
                  <button
                    type="button"
                    key={option.key}
                    className={indicator === option.key ? 'active' : ''}
                    onClick={() => setIndicator(option.key)}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="toolbar-group">
              {kline.loading && <span className="spinner small" aria-label="加载中" />}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  detail.reload();
                  kline.reload();
                }}
              >
                <RefreshCw size={13} className={kline.loading ? 'spin' : ''} />
                刷新
              </button>
            </div>
          </div>

          {kline.data && (
            <div className="chart-meta">
              <SourceBadge isDemo={kline.data.is_demo} sourceLabel={kline.data.source_label} />
              <span>
                {kline.data.adjust_label} · {kline.data.count} 根K线
                {kline.data.start && kline.data.end ? `（${kline.data.start} ~ ${kline.data.end}）` : ''}
              </span>
            </div>
          )}
          {activeIndicator && currentParams && (
            <div className="chart-indicator-note">
              <div className="indicator-note-main">
                <span>{indicatorNote(activeIndicator, currentParams)}</span>
                <GlossaryLink
                  id={activeIndicator}
                  label={INDICATOR_OPTIONS.find((option) => option.key === activeIndicator)?.label ?? '指标说明'}
                />
              </div>
              <div className="indicator-params" aria-label="指标参数">
                <span className="muted small-text">参数</span>
                {currentParamDefs.map((def) => (
                  <label key={def.key} className="indicator-param">
                    <span>{def.label}</span>
                    <input
                      type="number"
                      className="indicator-param-input num"
                      min={def.min}
                      max={def.max}
                      step={def.step}
                      value={currentParams[def.key] ?? def.default}
                      onChange={(event) => updateIndicatorParam(def.key, event.target.value)}
                    />
                  </label>
                ))}
                <button type="button" className="btn btn-sm indicator-reset" onClick={resetIndicatorParams}>
                  恢复默认
                </button>
              </div>
            </div>
          )}

          {kline.data?.is_demo && (
            <div className="banner banner-warn compact-banner">
              当前 K 线为演示数据：真实数据源暂不可用或已开启强制演示模式，请勿据此做投资判断。
            </div>
          )}

          {kline.loading && !kline.data && <LoadingState text="正在加载 K 线数据…" />}
          {kline.error && !kline.data && <ErrorState message={kline.error} onRetry={kline.reload} />}
          {kline.error && kline.data && (
            <div className="banner banner-warn compact-banner">刷新失败：{kline.error}</div>
          )}
          {kline.data && bars.length === 0 && (
            <EmptyState message="所选区间内没有 K 线数据，请切换区间或复权方式重试。" />
          )}
          {chartOption && (
            <div className={kline.loading ? 'chart-dim' : ''}>
              <EChart option={chartOption} height={560} />
            </div>
          )}
          <p className="footnote chart-footnote">
            提示：切换「前复权 / 后复权 / 不复权」观察分红除权对价格曲线的影响；A 股日线来自 BaoStock / AkShare，港股日线来自腾讯行情（不复权口径腾讯不提供成交额）；数据由本地后端缓存到 data 目录。
          </p>
          <div className="glossary-link-row glossary-link-row-pad">
            <GlossaryLink id="kline-adjust" label="K 线与复权" />
            <GlossaryLink id="ma" label="均线 MA" />
            <GlossaryLink id="range-stats" label="区间统计" />
            {inst?.currency === 'HKD' && <GlossaryLink id="hk-market" label="港股行情口径" />}
          </div>
        </section>

        <aside className="market-side">
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">区间速览</div>
              {kline.data && <span className="muted small-text">{PERIOD_UNIT_LABELS[kline.data.period] ?? kline.data.period}</span>}
            </div>
            {summary ? (
              <div className="stat-grid">
                <div className="stat-box">
                  <div className="stat-label">区间涨跌</div>
                  <div className={`stat-value ${pctClass(summary.totalReturn)}`}>{fmtPct(summary.totalReturn)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">区间最大回撤</div>
                  <div className="stat-value down">{fmtPct(summary.maxDrawdown)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">年化波动率</div>
                  <div className="stat-value">{fmtPct(summary.annualizedVol)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">区间最高 / 最低</div>
                  <div className="stat-value stat-value-small">
                    {fmtPrice(summary.periodHigh, digits)} / {fmtPrice(summary.periodLow, digits)}
                  </div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">区间日均成交额</div>
                  <div className="stat-value stat-value-small">{fmtCompact(summary.avgAmount)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">区间长度</div>
                  <div className="stat-value stat-value-small">{bars.length} 根K线</div>
                </div>
              </div>
            ) : (
              <p className="muted small-text">加载 K 线后显示区间统计。</p>
            )}
            <p className="footnote">
              区间涨跌 = 末日收盘 / 首日收盘 − 1；年化波动率按日收益标准差 × √252 估算，周/月线口径需谨慎解读。
            </p>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">关于这只标的</div>
            </div>
            {inst ? (
              <dl className="kv">
                <dt>名称 / 代码</dt>
                <dd>{inst.name}（{inst.code}）</dd>
                <dt>品种类型</dt>
                <dd>{TYPE_LABELS[inst.type] ?? inst.type}</dd>
                <dt>交易所 / 来源</dt>
                <dd>{inst.exchange}</dd>
                <dt>板块 / 类别</dt>
                <dd>{inst.asset_class}</dd>
                <dt>计价币种</dt>
                <dd>{inst.currency === 'HKD' ? '港元（HKD）' : '人民币（CNY）'}</dd>
                <dt>说明</dt>
                <dd>{inst.description}</dd>
              </dl>
            ) : (
              <LoadingState text="加载中…" compact />
            )}
          </section>

          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">
                <BookOpen size={15} className="accent-icon" />
                继续学习
              </div>
            </div>
            <div className="doc-mini-list">
              {RELATED_DOCS.map((doc) => (
                <button
                  type="button"
                  key={doc.slug}
                  className="doc-mini-item"
                  onClick={() => navigate(`/learn/${doc.slug}`)}
                >
                  <span className="doc-mini-title">{doc.title}</span>
                </button>
              ))}
            </div>
          </section>
        </aside>
      </div>
      ) : tab === 'tape' ? (
        <TapePanel symbol={symbol} />
      ) : tab === 'etf' ? (
        etfSupported ? (
          <EtfPanel symbol={symbol} />
        ) : (
          <div className="panel">
            <EmptyState message="ETF 资料目前仅支持沪深场内 ETF（指数 / 股票 / 场外基金 / 港股 / 北交所暂不支持）。" />
          </div>
        )
      ) : tab === 'fundflow' ? (
        stockExtrasSupported ? (
          <FundFlowPanel symbol={symbol} />
        ) : (
          <div className="panel">
            <EmptyState message="个股资金流目前仅支持沪深 A 股股票（指数 / ETF / 港股 / 北交所暂不支持）。" />
          </div>
        )
      ) : tab === 'fundamentals' ? (
        stockExtrasSupported ? (
          <FundamentalsPanel symbol={symbol} />
        ) : (
          <div className="panel">
            <EmptyState message="基本面摘要目前仅支持沪深 A 股股票（指数 / ETF / 港股 / 北交所暂不支持）。" />
          </div>
        )
      ) : (
        <DisclosurePanel symbol={symbol} />
      )}
    </div>
  );
}
