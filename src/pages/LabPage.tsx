import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { ArrowRight, BookOpen, FlaskConical, Play, Search, X } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type { Instrument, LabCompareResponse } from '../types';
import { PageHeader } from '../components/PageHeader';
import { EChart } from '../components/EChart';
import { AttributionPanel } from '../components/lab/AttributionPanel';
import { EventStudyPanel } from '../components/lab/EventStudyPanel';
import { ExperimentArchivePanel } from '../components/lab/ExperimentArchivePanel';
import { FactorLabPanel } from '../components/lab/FactorLabPanel';
import { StrategyLabPanel } from '../components/lab/StrategyLabPanel';
import { SourceBadge } from '../components/SourceBadge';
import { EmptyState, ErrorState, LoadingState } from '../components/StateViews';
import {
  CHART_COLORS,
  TYPE_LABELS,
  fmtNumber,
  fmtPct,
  pctClass,
} from '../lib/format';

const MAX_SELECTION = 5;

const PRESETS: { name: string; description: string; symbols: string[]; range: string }[] = [
  {
    name: '股债金组合',
    description: '沪深300ETF + 国债ETF + 黄金ETF',
    symbols: ['sh.510300', 'sh.511010', 'sh.518880'],
    range: '3y',
  },
  {
    name: '宽基风格对比',
    description: '沪深300 / 中证500 / 创业板 / 科创50',
    symbols: ['sh.510300', 'sh.510500', 'sz.159915', 'sh.588000'],
    range: '3y',
  },
  {
    name: '大小盘 + 红利',
    description: '沪深300 / 中证500 / 中证1000 / 红利',
    symbols: ['sh.510300', 'sh.510500', 'sh.512100', 'sh.510880'],
    range: '3y',
  },
  {
    name: '个股 vs 指数',
    description: '贵州茅台 vs 沪深300',
    symbols: ['sh.600519', 'sh.000300'],
    range: '3y',
  },
  {
    name: '中美科技对照',
    description: '纳指ETF vs 创业板ETF',
    symbols: ['sh.513100', 'sz.159915'],
    range: '3y',
  },
];

const RANGE_OPTIONS = [
  { key: '6m', label: '6个月' },
  { key: '1y', label: '1年' },
  { key: '3y', label: '3年' },
  { key: '5y', label: '5年' },
  { key: 'all', label: '全部' },
];

const RF_OPTIONS = [
  { value: 0, label: '0%' },
  { value: 0.02, label: '2%' },
  { value: 0.03, label: '3%' },
];

function percentPlain(value: number, digits = 2): string {
  return `${(value * 100).toFixed(digits)}%`;
}

const CORR_NEG: [number, number, number] = [16, 185, 129];
const CORR_MID: [number, number, number] = [30, 41, 59];
const CORR_POS: [number, number, number] = [245, 72, 74];

function correlationColor(value: number): string {
  const clamped = Math.max(-1, Math.min(1, value));
  const start = clamped >= 0 ? CORR_MID : CORR_NEG;
  const end = clamped >= 0 ? CORR_POS : CORR_MID;
  const k = Math.abs(clamped);
  const channel = (index: number) => Math.round(start[index] + (end[index] - start[index]) * k);
  return `rgb(${channel(0)}, ${channel(1)}, ${channel(2)})`;
}

interface PairCorrelation {
  a: string;
  b: string;
  value: number;
}

export type LabTab =
  | 'compare'
  | 'attribution'
  | 'factors'
  | 'strategies'
  | 'events'
  | 'archive';

export function LabPage({
  initialTab,
  initialSymbols,
}: {
  initialTab?: LabTab;
  initialSymbols?: string[];
} = {}) {
  const [labTab, setLabTab] = useState<LabTab>(initialTab ?? 'compare');
  const instruments = useApi(
    () => api.get<{ items: Instrument[] }>('/api/instruments?limit=200'),
    [],
  );
  const [selected, setSelected] = useState<string[]>(PRESETS[0].symbols);
  const [rangeKey, setRangeKey] = useState('3y');
  const [riskFree, setRiskFree] = useState(0.02);
  const [pickerQuery, setPickerQuery] = useState('');
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [result, setResult] = useState<LabCompareResponse | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const requestSeq = useRef(0);

  const runCompare = useCallback(async (symbols: string[], range: string, rate: number) => {
    if (symbols.length === 0) return;
    const seq = requestSeq.current + 1;
    requestSeq.current = seq;
    setCompareLoading(true);
    setCompareError(null);
    try {
      const response = await api.post<LabCompareResponse>('/api/lab/compare', {
        symbols,
        range,
        risk_free_rate: rate,
      });
      if (seq === requestSeq.current) setResult(response);
    } catch (err) {
      if (seq === requestSeq.current) {
        setCompareError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (seq === requestSeq.current) setCompareLoading(false);
    }
  }, []);

  useEffect(() => {
    void runCompare(PRESETS[0].symbols, '3y', 0.02);
  }, [runCompare]);

  const instrumentList = useMemo(
    () => (instruments.data?.items ?? []).filter((item) => item.type !== 'fund'),
    [instruments.data],
  );

  const pickerList = useMemo(() => {
    const needle = pickerQuery.trim().toLowerCase();
    return instrumentList.filter((item) => {
      if (!needle) return true;
      return `${item.name} ${item.code} ${item.symbol} ${item.asset_class}`.toLowerCase().includes(needle);
    });
  }, [instrumentList, pickerQuery]);

  const instrumentMap = useMemo(() => {
    const map = new Map<string, Instrument>();
    for (const item of instrumentList) map.set(item.symbol, item);
    return map;
  }, [instrumentList]);

  function nameOf(symbol: string): string {
    if (instrumentMap.has(symbol)) return instrumentMap.get(symbol)!.name;
    const metric = result?.metrics.find((item) => item.symbol === symbol);
    return metric?.name ?? symbol;
  }

  function toggleSymbol(symbol: string) {
    setSelectionError(null);
    if (selected.includes(symbol)) {
      setSelected(selected.filter((item) => item !== symbol));
      return;
    }
    if (selected.length >= MAX_SELECTION) {
      setSelectionError(`最多同时对比 ${MAX_SELECTION} 个标的`);
      return;
    }
    setSelected([...selected, symbol]);
  }

  function applyPreset(preset: (typeof PRESETS)[number]) {
    setSelected(preset.symbols);
    setSelectionError(null);
    setRangeKey(preset.range);
    void runCompare(preset.symbols, preset.range, riskFree);
  }

  function changeRange(next: string) {
    setRangeKey(next);
    void runCompare(selected, next, riskFree);
  }

  function changeRiskFree(next: number) {
    setRiskFree(next);
    void runCompare(selected, rangeKey, next);
  }

  const lineOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      color: CHART_COLORS,
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: '#94a3b8', fontSize: 11 },
        itemWidth: 14,
        itemHeight: 8,
        icon: 'roundRect',
      },
      grid: { left: 46, right: 16, top: 36, bottom: 30 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? ''),
      },
      xAxis: {
        type: 'category',
        data: result.dates,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => Number(value).toFixed(2),
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: result.metrics.map((metric, index) => ({
        name: metric.name,
        type: 'line' as const,
        data: result.series[metric.symbol] ?? [],
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.8, color: CHART_COLORS[index % CHART_COLORS.length] },
        emphasis: { focus: 'series' as const },
      })),
    };
    return option;
  }, [result]);

  const drawdownOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      color: CHART_COLORS,
      legend: {
        show: false,
        top: 0,
        left: 0,
      },
      grid: { left: 48, right: 16, top: 12, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? `${(value * 100).toFixed(2)}%` : String(value ?? ''),
      },
      xAxis: {
        type: 'category',
        data: result.dates,
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        max: 0,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => `${(Number(value) * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: result.metrics.map((metric, index) => ({
        name: metric.name,
        type: 'line' as const,
        data: result.drawdowns[metric.symbol] ?? [],
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.3, color: CHART_COLORS[index % CHART_COLORS.length] },
        areaStyle: { opacity: 0.06, color: CHART_COLORS[index % CHART_COLORS.length] },
      })),
    };
    return option;
  }, [result]);

  const correlationOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const symbols = result.correlation.symbols;
    const names = symbols.map((symbol) => nameOf(symbol));
    const data: { value: [number, number, number]; itemStyle: { color: string } }[] = [];
    result.correlation.matrix.forEach((row, y) => {
      row.forEach((value, x) => {
        data.push({ value: [x, y, value], itemStyle: { color: correlationColor(value) } });
      });
    });
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 98, right: 16, top: 8, bottom: 28 },
      tooltip: {
        position: 'top',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        formatter: (params: unknown) => {
          const value = (params as { value?: [number, number, number] }).value;
          if (!value) return '';
          return `${names[value[0]] ?? ''} × ${names[value[1]] ?? ''}：${value[2].toFixed(2)}`;
        },
      },
      xAxis: {
        type: 'category',
        data: names,
        axisLabel: { color: '#94a3b8', fontSize: 11, interval: 0, width: 64, overflow: 'truncate' },
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'category',
        data: names,
        axisLabel: { color: '#94a3b8', fontSize: 11, width: 72, overflow: 'truncate' },
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
      },
      series: [
        {
          type: 'heatmap',
          data,
          label: {
            show: true,
            color: '#f4f8ff',
            fontSize: 11,
            formatter: (params: unknown) => {
              const value = (params as { value?: [number, number, number] }).value;
              return value ? value[2].toFixed(2) : '';
            },
          },
          itemStyle: { borderColor: '#0f1622', borderWidth: 2 },
          emphasis: { itemStyle: { borderColor: '#38bdf8', borderWidth: 1 } },
        },
      ],
    };
    return option;
  }, [result]);

  const insights = useMemo(() => {
    if (!result || result.metrics.length === 0) return null;
    const metrics = result.metrics;
    const bestReturn = [...metrics].sort((a, b) => b.annualized_return - a.annualized_return)[0];
    const lowestVol = [...metrics].sort((a, b) => a.annualized_vol - b.annualized_vol)[0];
    const deepestDrawdown = [...metrics].sort((a, b) => a.max_drawdown - b.max_drawdown)[0];
    let highestPair: PairCorrelation | null = null;
    let lowestPair: PairCorrelation | null = null;
    const symbols = result.correlation.symbols;
    const matrix = result.correlation.matrix;
    for (let i = 0; i < symbols.length; i += 1) {
      for (let j = i + 1; j < symbols.length; j += 1) {
        const pair: PairCorrelation = { a: symbols[i], b: symbols[j], value: matrix[i][j] };
        if (!highestPair || pair.value > highestPair.value) highestPair = pair;
        if (!lowestPair || pair.value < lowestPair.value) lowestPair = pair;
      }
    }
    return { bestReturn, lowestVol, deepestDrawdown, highestPair, lowestPair };
  }, [result]);

  const uniqueSourceLabels = useMemo(() => {
    if (!result) return '';
    return Array.from(new Set(Object.values(result.source_labels))).join(' / ');
  }, [result]);

  const heatmapHeight = result
    ? Math.max(250, 86 + result.correlation.symbols.length * 40)
    : 260;

  return (
    <div className="page">
      <PageHeader
        title="研究实验室"
        subtitle="用可复现的实验理解风险与收益：先比较，再归因（Beta / Alpha），再检验因子假设。"
        actions={
          <button type="button" className="btn" onClick={() => navigate('/learn/04-risk-and-return')}>
            <BookOpen size={14} />
            指标口径与教程
          </button>
        }
      />

      <div className="lab-tabs seg" role="tablist" aria-label="实验室模块">
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'compare'}
          className={labTab === 'compare' ? 'active' : ''}
          onClick={() => setLabTab('compare')}
        >
          风险评估对比
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'attribution'}
          className={labTab === 'attribution' ? 'active' : ''}
          onClick={() => setLabTab('attribution')}
        >
          收益归因（Beta / Alpha）
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'factors'}
          className={labTab === 'factors' ? 'active' : ''}
          onClick={() => setLabTab('factors')}
        >
          因子检验
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'strategies'}
          className={labTab === 'strategies' ? 'active' : ''}
          onClick={() => setLabTab('strategies')}
        >
          策略回测
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'events'}
          className={labTab === 'events' ? 'active' : ''}
          onClick={() => setLabTab('events')}
        >
          事件研究
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={labTab === 'archive'}
          className={labTab === 'archive' ? 'active' : ''}
          onClick={() => setLabTab('archive')}
        >
          实验档案
        </button>
      </div>

      {labTab === 'compare' && (
      <div className="lab-layout">
        <aside className="panel lab-config">
          <div className="panel-header">
            <div>
              <div className="panel-title">
                <FlaskConical size={15} className="accent-icon" />
                实验设置
              </div>
              <div className="panel-subtitle">选择组合、区间与无风险利率。</div>
            </div>
          </div>

          <div>
            <div className="field-label">预设组合（点击即运行）</div>
            <div className="preset-list">
              {PRESETS.map((preset) => (
                <button
                  type="button"
                  key={preset.name}
                  className="preset-btn"
                  onClick={() => applyPreset(preset)}
                >
                  <span>
                    <strong>{preset.name}</strong>
                    <small>{preset.description}</small>
                  </span>
                  <Play size={13} />
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">
              自定义标的（已选 {selected.length}/{MAX_SELECTION}）
            </div>
            {selected.length > 0 && (
              <div className="selected-chips">
                {selected.map((symbol) => (
                  <span key={symbol} className="selected-chip">
                    {nameOf(symbol)}
                    <button
                      type="button"
                      aria-label={`移除 ${nameOf(symbol)}`}
                      onClick={() => toggleSymbol(symbol)}
                    >
                      <X size={11} />
                    </button>
                  </span>
                ))}
              </div>
            )}
            <div className="search-field filter-search picker-search">
              <Search size={14} className="search-icon" />
              <input
                className="input search-input"
                placeholder="筛选可添加的标的…"
                value={pickerQuery}
                onChange={(event) => setPickerQuery(event.target.value)}
                aria-label="筛选标的"
              />
            </div>
            {instruments.loading && !instruments.data && <LoadingState text="加载标的列表…" compact />}
            {instruments.error && !instruments.data && (
              <ErrorState message={instruments.error} onRetry={instruments.reload} />
            )}
            {instruments.data && (
              <div className="picker-list">
                {pickerList.length === 0 && <div className="search-hint">没有匹配的标的</div>}
                {pickerList.map((item) => {
                  const checked = selected.includes(item.symbol);
                  return (
                    <label key={item.symbol} className={`picker-item ${checked ? 'checked' : ''}`}>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSymbol(item.symbol)}
                      />
                      <span className="picker-name">{item.name}</span>
                      <span className="badge badge-type">{TYPE_LABELS[item.type] ?? item.type}</span>
                      <span className="picker-code num">{item.code}</span>
                    </label>
                  );
                })}
              </div>
            )}
            {selectionError && <div className="error-text small-text">{selectionError}</div>}
          </div>

          <div>
            <div className="field-label">对比区间</div>
            <div className="seg seg-wrap" role="group" aria-label="对比区间">
              {RANGE_OPTIONS.map((option) => (
                <button
                  type="button"
                  key={option.key}
                  className={rangeKey === option.key ? 'active' : ''}
                  onClick={() => changeRange(option.key)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">无风险利率（用于夏普比率）</div>
            <div className="seg" role="group" aria-label="无风险利率">
              {RF_OPTIONS.map((option) => (
                <button
                  type="button"
                  key={option.value}
                  className={riskFree === option.value ? 'active' : ''}
                  onClick={() => changeRiskFree(option.value)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            className="btn btn-primary btn-block"
            disabled={compareLoading || selected.length === 0}
            onClick={() => void runCompare(selected, rangeKey, riskFree)}
          >
            {compareLoading ? <span className="spinner small light" /> : <Play size={14} />}
            {compareLoading ? '计算中…' : '运行对比'}
          </button>
          <p className="footnote">
            年化收益按 252 个交易日折算；所有指标仅用于学习，不代表未来业绩，也不构成投资建议。
          </p>
        </aside>

        <div className="lab-results">
          {compareLoading && !result && (
            <section className="panel">
              <LoadingState text="正在计算风险收益指标…" />
            </section>
          )}
          {compareError && !result && (
            <section className="panel">
              <ErrorState
                message={compareError}
                onRetry={() => void runCompare(selected, rangeKey, riskFree)}
              />
            </section>
          )}
          {!result && !compareLoading && !compareError && (
            <section className="panel">
              <EmptyState message="在左侧选择一个预设组合或自定义标的，然后点击「运行对比」。" />
            </section>
          )}

          {result && (
            <>
              <div className="result-meta">
                <div className="result-meta-text">
                  <strong>{result.start} ~ {result.end}</strong>
                  <span className="muted"> · {result.trading_days} 个共同交易日 · 无风险利率 {(result.risk_free_rate * 100).toFixed(1)}%</span>
                  {compareLoading && <span className="muted"> · 正在更新…</span>}
                </div>
                <SourceBadge isDemo={result.is_demo} sourceLabel={uniqueSourceLabels} />
              </div>
              {compareError && <div className="banner banner-warn compact-banner">更新失败：{compareError}</div>}

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">净值走势（起点归一为 1.0）</div>
                    <div className="panel-subtitle">展示同样 1 元在不同标的上的累计变化，避免被绝对价格误导。</div>
                  </div>
                </div>
                {lineOption && <EChart option={lineOption} height={340} />}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div className="panel-title">回撤走势（距区间内高点）</div>
                </div>
                {drawdownOption && <EChart option={drawdownOption} height={210} />}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">风险收益指标</div>
                    <div className="panel-subtitle">同一区间内对比；夏普与卡玛依赖无风险利率与回撤口径。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>标的</th>
                        <th className="align-right">累计收益</th>
                        <th className="align-right">年化收益</th>
                        <th className="align-right">年化波动</th>
                        <th className="align-right">最大回撤</th>
                        <th className="align-right">夏普</th>
                        <th className="align-right">卡玛</th>
                        <th className="align-right">最好单日</th>
                        <th className="align-right">最差单日</th>
                        <th>数据源</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.metrics.map((metric, index) => (
                        <tr key={metric.symbol}>
                          <td>
                            <div className="cell-title">
                              <span className="metric-dot" style={{ backgroundColor: CHART_COLORS[index % CHART_COLORS.length] }} />
                              <button
                                type="button"
                                className="cell-name link-like"
                                onClick={() => navigate(`/market/${metric.symbol}`)}
                              >
                                {metric.name}
                              </button>
                              <span className="badge badge-type">{TYPE_LABELS[metric.type] ?? metric.type}</span>
                            </div>
                            <div className="cell-sub num">{metric.symbol}</div>
                          </td>
                          <td className={`align-right num ${pctClass(metric.total_return)}`}>{fmtPct(metric.total_return)}</td>
                          <td className={`align-right num ${pctClass(metric.annualized_return)}`}>{fmtPct(metric.annualized_return)}</td>
                          <td className="align-right num">{percentPlain(metric.annualized_vol)}</td>
                          <td className="align-right num down">{fmtPct(metric.max_drawdown)}</td>
                          <td className="align-right num">{fmtNumber(metric.sharpe, 2)}</td>
                          <td className="align-right num">{fmtNumber(metric.calmar, 2)}</td>
                          <td className="align-right num up">{metric.best_day > 0 ? '+' : ''}{metric.best_day.toFixed(2)}%</td>
                          <td className="align-right num down">{metric.worst_day.toFixed(2)}%</td>
                          <td>
                            <SourceBadge
                              isDemo={metric.is_demo}
                              sourceLabel={result.source_labels?.[metric.symbol] ?? metric.source}
                            />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="footnote">
                  年化收益 = (1 + 累计收益)<sup>252 / 区间交易日数</sup> − 1；夏普 = (年化收益 − 无风险利率) / 年化波动；
                  卡玛 = 年化收益 / |最大回撤|。以上为日频收盘口径的近似值，不是可实现的交易业绩。
                </p>
              </section>

              <div className="lab-lower-grid">
                <section className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">相关性矩阵（日收益）</div>
                      <div className="panel-subtitle">越接近 +1 越同涨同跌，越接近 −1 越有分散效果。</div>
                    </div>
                  </div>
                  {correlationOption && <EChart option={correlationOption} height={heatmapHeight} />}
                  <div className="corr-legend">
                    <span>负相关 −1</span>
                    <span className="corr-gradient" />
                    <span>正相关 +1</span>
                  </div>
                </section>

                <section className="panel">
                  <div className="panel-header">
                    <div className="panel-title">实验读数</div>
                  </div>
                  {insights && (
                    <ul className="insight-list">
                      <li>
                        <span className="insight-label">年化收益最高</span>
                        <span>{insights.bestReturn.name}</span>
                        <strong className={pctClass(insights.bestReturn.annualized_return)}>{fmtPct(insights.bestReturn.annualized_return)}</strong>
                      </li>
                      <li>
                        <span className="insight-label">波动最低</span>
                        <span>{insights.lowestVol.name}</span>
                        <strong>{percentPlain(insights.lowestVol.annualized_vol)}</strong>
                      </li>
                      <li>
                        <span className="insight-label">回撤最深</span>
                        <span>{insights.deepestDrawdown.name}</span>
                        <strong className="down">{fmtPct(insights.deepestDrawdown.max_drawdown)}</strong>
                      </li>
                      {insights.highestPair && (
                        <li>
                          <span className="insight-label">相关性最高</span>
                          <span>{nameOf(insights.highestPair.a)} × {nameOf(insights.highestPair.b)}</span>
                          <strong>{insights.highestPair.value.toFixed(2)}</strong>
                        </li>
                      )}
                      {insights.lowestPair && (
                        <li>
                          <span className="insight-label">相关性最低</span>
                          <span>{nameOf(insights.lowestPair.a)} × {nameOf(insights.lowestPair.b)}</span>
                          <strong>{insights.lowestPair.value.toFixed(2)}</strong>
                        </li>
                      )}
                    </ul>
                  )}
                  <ul className="plain-list notes-list">
                    {result.notes.map((note) => (
                      <li key={note}>{note}</li>
                    ))}
                  </ul>
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => navigate('/learn/05-asset-allocation')}
                  >
                    继续学习：资产配置与再平衡
                  </button>
                </section>
              </div>
            </>
          )}

          <section className="panel roadmap-panel">
            <div className="panel-header">
              <div>
                <div className="panel-title">实验室后续方向</div>
                <div className="panel-subtitle">每个实验都遵循同一条路径：问题 → 假设 → 最小实现 → 复盘。</div>
              </div>
            </div>
            <div className="roadmap-cards">
              <div className="roadmap-card">
                <span className="badge badge-live">已上线</span>
                <strong>双均线回测</strong>
                <p>次日开盘成交、佣金 / 印花税 / 滑点、涨跌停约束，并排对比「错误示范」。</p>
                <button type="button" className="link-btn" onClick={() => navigate('/backtest')}>
                  进入策略回测 <ArrowRight size={12} />
                </button>
              </div>
              <div className="roadmap-card">
                <span className="badge badge-live">已上线</span>
                <strong>因子分组检验</strong>
                <p>按动量 / 价值 / 质量等因子分组，计算 RankIC、换手率、多空组合与样本外验证。</p>
                <button type="button" className="link-btn" onClick={() => navigate('/lab?tab=factors')}>
                  进入因子检验 <ArrowRight size={12} />
                </button>
              </div>
              <div className="roadmap-card">
                <span className="badge badge-muted">暂缓</span>
                <strong>期权隐含波动率</strong>
                <p>衍生品（期权/期货等）按 2026-12-20 决定暂不作方向；学习中心已提供 07 入门与《期权、期货及其他衍生品》6 讲经典研读（仅理论推演，不接入交易/回测）。</p>
              </div>
            </div>
          </section>
        </div>
      </div>
      )}

      {labTab === 'attribution' && <AttributionPanel initialSymbols={initialSymbols} />}
      {labTab === 'factors' && <FactorLabPanel />}
      {labTab === 'strategies' && <StrategyLabPanel />}
      {labTab === 'events' && <EventStudyPanel />}
      {labTab === 'archive' && <ExperimentArchivePanel />}
    </div>
  );
}
