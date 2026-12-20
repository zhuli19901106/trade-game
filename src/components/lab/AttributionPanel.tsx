import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, FlaskConical, Play, Search, X } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { navigate } from '../../hooks/useHashRoute';
import type {
  ExperimentSaveResponse,
  Instrument,
  LabAttributionMetric,
  LabAttributionResponse,
} from '../../types';
import { EChart } from '../EChart';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';
import { CHART_COLORS, TYPE_LABELS, pctClass } from '../../lib/format';

const MAX_SELECTION = 6;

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

const WINDOW_OPTIONS = [
  { value: 60, label: '60 日' },
  { value: 120, label: '120 日' },
  { value: 250, label: '250 日' },
];

const BENCHMARK_OPTIONS = [
  { symbol: 'sh.000300', name: '沪深300（价格指数）' },
  { symbol: 'sh.000905', name: '中证500（价格指数）' },
  { symbol: 'sh.000852', name: '中证1000（价格指数）' },
  { symbol: 'sh.000016', name: '上证50（价格指数）' },
  { symbol: 'sh.510300', name: '沪深300ETF（前复权，含分红近似）' },
];

const PRESETS: {
  name: string;
  description: string;
  symbols: string[];
  benchmark: string;
  range: string;
}[] = [
  {
    name: '贵州茅台 vs 沪深300',
    description: '单只个股的 β / α、回撤与滚动稳定性',
    symbols: ['sh.600519'],
    benchmark: 'sh.000300',
    range: '3y',
  },
  {
    name: '沪深300ETF vs 沪深300',
    description: 'ETF 的跟踪误差、信息比率与 α',
    symbols: ['sh.510300'],
    benchmark: 'sh.000300',
    range: '3y',
  },
  {
    name: '中证500 / 中证1000 vs 沪深300',
    description: '大小盘风格暴露差异（高 β 对照）',
    symbols: ['sh.510500', 'sh.512100'],
    benchmark: 'sh.000300',
    range: '3y',
  },
  {
    name: '股债金组合 vs 沪深300',
    description: '低相关资产的 β、α 与下行捕获',
    symbols: ['sh.510300', 'sh.511010', 'sh.518880'],
    benchmark: 'sh.000300',
    range: '3y',
  },
];

function signedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const percent = value * 100;
  return `${percent > 0 ? '+' : ''}${percent.toFixed(digits)}%`;
}

function plainPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function ratio(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return value.toFixed(digits);
}

function heatColor(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return 'transparent';
  const alpha = Math.min(0.55, Math.max(0.08, Math.abs(value) * 5));
  return value >= 0 ? `rgba(245, 72, 74, ${alpha})` : `rgba(22, 199, 132, ${alpha})`;
}

function significanceBadge(metric: LabAttributionMetric) {
  if (metric.alpha_t == null) {
    return <span className="badge badge-muted">无法检验</span>;
  }
  return metric.alpha_significant ? (
    <span
      className="badge badge-warn"
      title="|t| ≥ 1.96：大样本正态近似下约 5% 水平；统计显著不等于经济显著或可持续"
    >
      t={metric.alpha_t.toFixed(2)} 近似显著
    </span>
  ) : (
    <span className="badge badge-muted" title="|t| < 1.96：样本中无法与噪声区分（大样本近似）">
      t={metric.alpha_t.toFixed(2)} 不显著
    </span>
  );
}

export function AttributionPanel({
  initialSymbols,
}: {
  initialSymbols?: string[];
} = {}) {
  const instruments = useApi(
    () => api.get<{ items: Instrument[] }>('/api/instruments?limit=200'),
    [],
  );
  const [selected, setSelected] = useState<string[]>(() =>
    initialSymbols && initialSymbols.length > 0
      ? initialSymbols.slice(0, MAX_SELECTION)
      : ['sh.600519'],
  );
  const [benchmark, setBenchmark] = useState('sh.000300');
  const [rangeKey, setRangeKey] = useState('3y');
  const [riskFree, setRiskFree] = useState(0.02);
  const [rollingWindow, setRollingWindow] = useState(60);
  const [pickerQuery, setPickerQuery] = useState('');
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [result, setResult] = useState<LabAttributionResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [detailSymbol, setDetailSymbol] = useState<string>(() =>
    initialSymbols && initialSymbols.length > 0 ? initialSymbols[0] : 'sh.600519',
  );
  const [saving, setSaving] = useState(false);
  const [saveTitle, setSaveTitle] = useState('');
  const [saveNote, setSaveNote] = useState('');
  const [saveInfo, setSaveInfo] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const requestSeq = useRef(0);

  const runAttribution = useCallback(
    async (
      symbols: string[],
      bench: string,
      range: string,
      rate: number,
      windowSize: number,
    ) => {
      if (symbols.length === 0) return;
      const seq = requestSeq.current + 1;
      requestSeq.current = seq;
      setLoading(true);
      setError(null);
      try {
        const response = await api.post<LabAttributionResponse>('/api/lab/attribution', {
          symbols,
          benchmark: bench,
          range,
          risk_free_rate: rate,
          rolling_window: windowSize,
        });
        if (seq === requestSeq.current) {
          setResult(response);
          setDetailSymbol((prev) =>
            symbols.includes(prev) ? prev : symbols[0],
          );
          setSaveInfo(null);
          setSaveError(null);
        }
      } catch (err) {
        if (seq === requestSeq.current) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (seq === requestSeq.current) setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void runAttribution(['sh.600519'], 'sh.000300', '3y', 0.02, 60);
  }, [runAttribution]);

  const instrumentList = useMemo(
    () =>
      (instruments.data?.items ?? []).filter(
        (item) => item.type !== 'fund' && !item.symbol.startsWith('hk.'),
      ),
    [instruments.data],
  );

  const pickerList = useMemo(() => {
    const needle = pickerQuery.trim().toLowerCase();
    return instrumentList.filter((item) => {
      if (!needle) return true;
      return `${item.name} ${item.code} ${item.symbol} ${item.asset_class}`
        .toLowerCase()
        .includes(needle);
    });
  }, [instrumentList, pickerQuery]);

  const instrumentMap = useMemo(() => {
    const map = new Map<string, Instrument>();
    for (const item of instrumentList) map.set(item.symbol, item);
    return map;
  }, [instrumentList]);

  function nameOf(symbol: string): string {
    if (symbol === result?.benchmark.symbol) return result.benchmark.name;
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
      setSelectionError(`最多同时分析 ${MAX_SELECTION} 个标的`);
      return;
    }
    setSelected([...selected, symbol]);
  }

  function applyPreset(preset: (typeof PRESETS)[number]) {
    setSelected(preset.symbols);
    setBenchmark(preset.benchmark);
    setRangeKey(preset.range);
    setSelectionError(null);
    void runAttribution(preset.symbols, preset.benchmark, preset.range, riskFree, rollingWindow);
  }

  function changeRange(next: string) {
    setRangeKey(next);
    void runAttribution(selected, benchmark, next, riskFree, rollingWindow);
  }

  function changeRiskFree(next: number) {
    setRiskFree(next);
    void runAttribution(selected, benchmark, rangeKey, next, rollingWindow);
  }

  function changeWindow(next: number) {
    setRollingWindow(next);
    void runAttribution(selected, benchmark, rangeKey, riskFree, next);
  }

  function changeBenchmark(next: string) {
    setBenchmark(next);
    void runAttribution(selected, next, rangeKey, riskFree, rollingWindow);
  }

  async function saveExperiment() {
    if (!result || saving) return;
    setSaving(true);
    setSaveError(null);
    setSaveInfo(null);
    try {
      const response = await api.post<ExperimentSaveResponse>('/api/lab/experiments/attribution', {
        symbols: result.metrics.map((item) => item.symbol),
        benchmark: result.benchmark.symbol,
        range:
          result.range === 'custom'
            ? '3y'
            : result.range,
        risk_free_rate: result.risk_free_rate,
        rolling_window: result.rolling.window,
        title: saveTitle.trim() || undefined,
        note: saveNote.trim() || undefined,
      });
      setSaveInfo(`已保存到实验档案：${response.id}（${response.title}），可在「实验档案」页签查看/导出 Markdown。`);
      setSaveNote('');
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  const uniqueSourceLabels = useMemo(() => {
    if (!result) return '';
    return Array.from(
      new Set([result.benchmark.source_label, ...Object.values(result.source_labels)]),
    ).join(' / ');
  }, [result]);

  const navOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    return {
      animation: false,
      backgroundColor: 'transparent',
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
      series: [
        {
          name: `基准：${result.benchmark.name}`,
          type: 'line' as const,
          data: result.benchmark_series,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.4, type: 'dashed' as const, color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
          emphasis: { focus: 'series' as const },
        },
        ...result.metrics.map((metric, index) => ({
          name: metric.name,
          type: 'line' as const,
          data: result.series[metric.symbol] ?? [],
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: CHART_COLORS[index % CHART_COLORS.length] },
          itemStyle: { color: CHART_COLORS[index % CHART_COLORS.length] },
          emphasis: { focus: 'series' as const },
        })),
      ],
    };
  }, [result]);

  const rollingOptions = useMemo<Record<'beta' | 'alpha' | 'vol' | 'sharpe', EChartsOption | null>>(
    () => {
      const empty = { beta: null, alpha: null, vol: null, sharpe: null };
      if (!result || !result.rolling.available) return empty;
      const rolling = result.rolling;
      const build = (
        kind: 'beta' | 'alpha' | 'vol' | 'sharpe',
        reference?: number,
      ): EChartsOption => {
        const isPercent = kind === 'alpha' || kind === 'vol';
        return {
          animation: false,
          backgroundColor: 'transparent',
          legend: {
            top: 0,
            left: 0,
            textStyle: { color: '#94a3b8', fontSize: 10 },
            itemWidth: 12,
            itemHeight: 7,
            icon: 'roundRect',
          },
          grid: { left: 48, right: 14, top: 30, bottom: 26 },
          tooltip: {
            trigger: 'axis',
            backgroundColor: '#0d1522',
            borderColor: '#263043',
            textStyle: { color: '#cbd5e1', fontSize: 12 },
            valueFormatter: (value) => {
              if (value == null || typeof value !== 'number') return '—';
              return isPercent ? `${value.toFixed(2)}%` : value.toFixed(3);
            },
          },
          xAxis: {
            type: 'category',
            data: rolling.dates,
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
              formatter: (value: string | number) =>
                isPercent ? `${Number(value).toFixed(0)}%` : Number(value).toFixed(2),
            },
            splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
          },
          series: result.metrics.map((metric, index) => {
            const rollingKey =
              kind === 'alpha' ? 'alpha_annual' : kind === 'vol' ? 'volatility' : kind;
            const raw: Array<number | null> = rolling[rollingKey][metric.symbol] ?? [];
            const data = raw.map((value) =>
              value == null ? null : isPercent ? Number((value * 100).toFixed(2)) : value,
            );
            const base = {
              name: metric.name,
              type: 'line' as const,
              data,
              showSymbol: false,
              smooth: false,
              lineStyle: { width: 1.4, color: CHART_COLORS[index % CHART_COLORS.length] },
              itemStyle: { color: CHART_COLORS[index % CHART_COLORS.length] },
              emphasis: { focus: 'series' as const },
            };
            if (index !== 0 || reference == null) return base;
            return {
              ...base,
              markLine: {
                silent: true,
                symbol: 'none' as const,
                lineStyle: { color: '#64748b', type: 'dashed' as const, width: 1 },
                label: { show: false },
                data: [{ yAxis: reference }],
              },
            };
          }),
        };
      };
      return {
        beta: build('beta', 1),
        alpha: build('alpha', 0),
        vol: build('vol'),
        sharpe: build('sharpe', 0),
      };
    },
    [result],
  );

  const detailMetric = useMemo(() => {
    if (!result) return null;
    return result.metrics.find((item) => item.symbol === detailSymbol) ?? result.metrics[0] ?? null;
  }, [result, detailSymbol]);

  const monthlyYears = useMemo(() => {
    if (!result) return [] as string[];
    const years = new Set<string>();
    for (const month of result.monthly_returns.months) years.add(month.slice(0, 4));
    return Array.from(years).sort().reverse();
  }, [result]);

  const monthlyLookup = useMemo(() => {
    const map = new Map<string, number | null>();
    if (!result || !detailMetric) return map;
    const values = result.monthly_returns.by_symbol[detailMetric.symbol] ?? [];
    result.monthly_returns.months.forEach((month, index) => {
      map.set(month, values[index] ?? null);
    });
    return map;
  }, [result, detailMetric]);

  const annualRows = useMemo(() => {
    if (!result) return [];
    return [...result.annual_returns.years].reverse();
  }, [result]);

  return (
    <div className="lab-layout attribution-layout">
      <aside className="panel lab-config">
        <div className="panel-header">
          <div>
            <div className="panel-title">
              <FlaskConical size={15} className="accent-icon" />
              归因设置
            </div>
            <div className="panel-subtitle">选择标的、基准与滚动窗口，拆解收益来源。</div>
          </div>
        </div>

        <div>
          <div className="field-label">预设实验（点击即运行）</div>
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
          <div className="field-label">基准（CAPM 的市场组合代理）</div>
          <select
            className="input select-input attribution-benchmark"
            value={benchmark}
            aria-label="归因基准"
            onChange={(event) => changeBenchmark(event.target.value)}
          >
            {BENCHMARK_OPTIONS.map((option) => (
              <option key={option.symbol} value={option.symbol}>
                {option.name}
              </option>
            ))}
          </select>
          <p className="footnote attribution-config-note">
            价格指数不含股息：高股息标的的 α 会包含股息贡献；可换用“沪深300ETF（前复权）”作含分红近似对照。
          </p>
        </div>

        <div>
          <div className="field-label">
            分析标的（已选 {selected.length}/{MAX_SELECTION}）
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
              aria-label="筛选归因标的"
            />
          </div>
          {instruments.loading && !instruments.data && (
            <LoadingState text="加载标的列表…" compact />
          )}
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
          <div className="field-label">区间</div>
          <div className="seg seg-wrap" role="group" aria-label="归因区间">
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
          <div className="field-label">无风险利率（年化）</div>
          <div className="seg" role="group" aria-label="归因无风险利率">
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

        <div>
          <div className="field-label">滚动窗口（交易日）</div>
          <div className="seg" role="group" aria-label="滚动窗口">
            {WINDOW_OPTIONS.map((option) => (
              <button
                type="button"
                key={option.value}
                className={rollingWindow === option.value ? 'active' : ''}
                onClick={() => changeWindow(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <button
          type="button"
          className="btn btn-primary btn-block"
          disabled={loading || selected.length === 0}
          onClick={() =>
            void runAttribution(selected, benchmark, rangeKey, riskFree, rollingWindow)
          }
        >
          {loading ? <span className="spinner small light" /> : <Play size={14} />}
          {loading ? '计算中…' : '运行归因'}
        </button>
        <p className="footnote">
          Beta / Alpha 为选定基准与区间下的历史回归结果，会随基准、区间、频率变化；统计不显著时不应解读为能力。仅用于学习，不构成投资建议。
        </p>
      </aside>

      <div className="lab-results">
        {loading && !result && (
          <section className="panel">
            <LoadingState text="正在拉取日线并做 CAPM 回归（首次可能需要十余秒）…" />
          </section>
        )}
        {error && !result && (
          <section className="panel">
            <ErrorState
              message={error}
              onRetry={() =>
                void runAttribution(selected, benchmark, rangeKey, riskFree, rollingWindow)
              }
            />
          </section>
        )}
        {!result && !loading && !error && (
          <section className="panel">
            <EmptyState message="在左侧选择标的与基准，然后点击「运行归因」。" />
          </section>
        )}

        {result && (
          <>
            <div className="result-meta">
              <div className="result-meta-text">
                <strong>
                  {result.start} ~ {result.end}
                </strong>
                <span className="muted">
                  {' '}
                  · {result.trading_days} 个共同交易日 · 基准 {result.benchmark.name}（
                  {result.benchmark.symbol}） · 无风险利率{' '}
                  {(result.risk_free_rate * 100).toFixed(1)}% · 前复权日线
                </span>
                {loading && <span className="muted"> · 正在更新…</span>}
              </div>
              <SourceBadge isDemo={result.is_demo} sourceLabel={uniqueSourceLabels} />
            </div>
            {error && <div className="banner banner-warn compact-banner">更新失败：{error}</div>}

            <div className="attribution-benchmark-bar">
              <span>
                <strong>基准：</strong>
                {result.benchmark.name}（{result.benchmark.symbol}）
              </span>
              <span className="num">
                年化收益{' '}
                <b className={pctClass(result.benchmark.annualized_return)}>
                  {signedPct(result.benchmark.annualized_return)}
                </b>
              </span>
              <span className="num">年化波动 {plainPct(result.benchmark.annualized_vol)}</span>
              <span className="num down">最大回撤 {plainPct(result.benchmark.max_drawdown)}</span>
              <span className="num">夏普 {ratio(result.benchmark.sharpe)}</span>
              <SourceBadge
                isDemo={result.benchmark.is_demo}
                sourceLabel={result.benchmark.source_label}
              />
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">相对基准走势（起点归一为 1.0）</div>
                  <div className="panel-subtitle">
                    虚线为基准；灰色不代表优劣，只用于对照同一区间内的路径差异。
                  </div>
                </div>
              </div>
              {navOption && <EChart option={navOption} height={320} />}
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">CAPM 归因结果</div>
                  <div className="panel-subtitle">
                    r<sub>i</sub> − rf = α + β(r<sub>m</sub> − rf) + ε；α 年化为日 α × 252；t 值为大样本近似。
                  </div>
                </div>
              </div>
              <div className="table-scroll">
                <table className="data-table attribution-table">
                  <thead>
                    <tr>
                      <th>标的</th>
                      <th className="align-right">年化收益</th>
                      <th className="align-right">年化波动</th>
                      <th className="align-right">夏普</th>
                      <th className="align-right">索提诺</th>
                      <th className="align-right">最大回撤</th>
                      <th className="align-right" title="对基准的敏感度：β=1 与基准同幅波动；β<1 防守；β>1 进攻">Beta</th>
                      <th className="align-right" title="超出 CAPM 基准补偿的日均超额收益；年化 = 日 α × 252">Alpha（年化）</th>
                      <th>α 显著性</th>
                      <th className="align-right" title="基准解释标的波动的比例；越低说明基准越不能解释它">R²</th>
                      <th className="align-right" title="主动收益（标的 − 基准）的年化波动">跟踪误差</th>
                      <th className="align-right" title="年化主动收益 ÷ 跟踪误差">信息比率</th>
                      <th className="align-right" title="基准上涨日标的平均涨幅 ÷ 基准平均涨幅">上行捕获</th>
                      <th className="align-right" title="基准下跌日标的平均跌幅 ÷ 基准平均跌幅（越小越抗跌）">下行捕获</th>
                      <th>数据源</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.metrics.map((metric, index) => (
                      <tr key={metric.symbol}>
                        <td>
                          <div className="cell-title">
                            <span
                              className="metric-dot"
                              style={{ backgroundColor: CHART_COLORS[index % CHART_COLORS.length] }}
                            />
                            <button
                              type="button"
                              className="cell-name link-like"
                              onClick={() => navigate(`/market/${metric.symbol}`)}
                            >
                              {metric.name}
                            </button>
                            <span className="badge badge-type">
                              {TYPE_LABELS[metric.type] ?? metric.type}
                            </span>
                          </div>
                          <div className="cell-sub num">{metric.symbol}</div>
                        </td>
                        <td className={`align-right num ${pctClass(metric.annualized_return)}`}>
                          {signedPct(metric.annualized_return)}
                        </td>
                        <td className="align-right num">{plainPct(metric.annualized_vol)}</td>
                        <td className="align-right num">{ratio(metric.sharpe)}</td>
                        <td className="align-right num">{ratio(metric.sortino)}</td>
                        <td className="align-right num down">{plainPct(metric.max_drawdown)}</td>
                        <td className="align-right num">{ratio(metric.beta, 3)}</td>
                        <td className={`align-right num ${pctClass(metric.alpha_annual)}`}>
                          {signedPct(metric.alpha_annual)}
                        </td>
                        <td>{significanceBadge(metric)}</td>
                        <td className="align-right num">
                          {metric.r_squared != null ? metric.r_squared.toFixed(3) : '—'}
                        </td>
                        <td className="align-right num">{plainPct(metric.tracking_error)}</td>
                        <td className="align-right num">{ratio(metric.information_ratio)}</td>
                        <td className="align-right num">
                          {metric.up_capture != null ? metric.up_capture.toFixed(2) : '—'}
                        </td>
                        <td className="align-right num">
                          {metric.down_capture != null ? metric.down_capture.toFixed(2) : '—'}
                        </td>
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
                R² 越低，基准对标的的解释力越弱，Beta 与 Alpha 的解读越需谨慎；Alpha 的年化是算术近似（日 α ×
                252）。上/下行捕获按基准涨跌日的平均日收益之比计算（至少各 5 个样本日）。
              </p>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">滚动 Beta / Alpha / 波动 / 夏普（{result.rolling.window} 日窗口）</div>
                  <div className="panel-subtitle">
                    观察关系是否稳定：滚动 Beta 长期偏离 1、滚动 Alpha 在 0 上下大幅摆动，说明“单期结果”可能只是阶段性的。
                  </div>
                </div>
              </div>
              {!result.rolling.available ? (
                <EmptyState message="所选区间共同交易日少于滚动窗口，暂无滚动序列；请缩短滚动窗口或拉长区间。" />
              ) : (
                <div className="attribution-chart-grid">
                  <div className="attribution-chart-card">
                    <div className="chart-caption">滚动 Beta（虚线 = 1.0）</div>
                    {rollingOptions.beta && <EChart option={rollingOptions.beta} height={220} />}
                  </div>
                  <div className="attribution-chart-card">
                    <div className="chart-caption">滚动年化 Alpha（虚线 = 0%）</div>
                    {rollingOptions.alpha && <EChart option={rollingOptions.alpha} height={220} />}
                  </div>
                  <div className="attribution-chart-card">
                    <div className="chart-caption">滚动年化波动</div>
                    {rollingOptions.vol && <EChart option={rollingOptions.vol} height={220} />}
                  </div>
                  <div className="attribution-chart-card">
                    <div className="chart-caption">滚动夏普（虚线 = 0）</div>
                    {rollingOptions.sharpe && <EChart option={rollingOptions.sharpe} height={220} />}
                  </div>
                </div>
              )}
            </section>

            {result.metrics.length > 1 && (
              <div className="chip-row attribution-detail-chips" role="group" aria-label="选择明细标的">
                {result.metrics.map((metric) => (
                  <button
                    type="button"
                    key={metric.symbol}
                    className={`chip chip-sm ${detailMetric?.symbol === metric.symbol ? 'active' : ''}`}
                    onClick={() => setDetailSymbol(metric.symbol)}
                  >
                    {metric.name}
                  </button>
                ))}
              </div>
            )}

            <div className="lab-lower-grid attribution-detail-grid">
              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">
                      回撤区间 · {detailMetric?.name ?? '—'}
                    </div>
                    <div className="panel-subtitle">按收盘净值；最多列出最深 3 段，未修复回撤按至区间末计算。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table attribution-episode-table">
                    <thead>
                      <tr>
                        <th>峰值日</th>
                        <th>谷底日</th>
                        <th>修复日</th>
                        <th className="align-right">回撤幅度</th>
                        <th className="align-right">峰→谷</th>
                        <th className="align-right">谷→修复</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detailMetric
                        ? result.drawdown_episodes[detailMetric.symbol] ?? []
                        : []
                      ).map((episode, index) => (
                        <tr key={`${episode.peak_date}-${index}`}>
                          <td className="num">{episode.peak_date}</td>
                          <td className="num">{episode.trough_date}</td>
                          <td className="num">{episode.recovery_date ?? '—'}</td>
                          <td className="align-right num down">-{episode.decline_pct.toFixed(2)}%</td>
                          <td className="align-right num">{episode.peak_to_trough_days} 日</td>
                          <td className="align-right num">
                            {episode.trough_to_recovery_days != null
                              ? `${episode.trough_to_recovery_days} 日`
                              : '—'}
                          </td>
                          <td>
                            <span className={`badge ${episode.recovered ? 'badge-muted' : 'badge-warn'}`}>
                              {episode.recovered ? '已修复' : '未修复'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">回撤区间 · 基准 {result.benchmark.name}</div>
                    <div className="panel-subtitle">基准自身的回撤，用于对照标的的回撤深度与修复速度。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table attribution-episode-table">
                    <thead>
                      <tr>
                        <th>峰值日</th>
                        <th>谷底日</th>
                        <th>修复日</th>
                        <th className="align-right">回撤幅度</th>
                        <th className="align-right">峰→谷</th>
                        <th className="align-right">谷→修复</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(result.drawdown_episodes['__benchmark__'] ?? []).map((episode, index) => (
                        <tr key={`bench-${episode.peak_date}-${index}`}>
                          <td className="num">{episode.peak_date}</td>
                          <td className="num">{episode.trough_date}</td>
                          <td className="num">{episode.recovery_date ?? '—'}</td>
                          <td className="align-right num down">-{episode.decline_pct.toFixed(2)}%</td>
                          <td className="align-right num">{episode.peak_to_trough_days} 日</td>
                          <td className="align-right num">
                            {episode.trough_to_recovery_days != null
                              ? `${episode.trough_to_recovery_days} 日`
                              : '—'}
                          </td>
                          <td>
                            <span className={`badge ${episode.recovered ? 'badge-muted' : 'badge-warn'}`}>
                              {episode.recovered ? '已修复' : '未修复'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">分年度收益（自然年，日收益复利）</div>
                  <div className="panel-subtitle">
                    首年/末年按区间内实际交易日计算，不是完整年度；分年度看可避免被单一年份主导。
                  </div>
                </div>
              </div>
              <div className="table-scroll">
                <table className="data-table attribution-annual-table">
                  <thead>
                    <tr>
                      <th>年度</th>
                      {result.metrics.map((metric) => (
                        <th key={metric.symbol} className="align-right">
                          {metric.name}
                        </th>
                      ))}
                      <th className="align-right">基准 {result.benchmark.name}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {annualRows.map((year) => (
                      <tr key={year}>
                        <td className="num">{year}</td>
                        {result.metrics.map((metric) => {
                          const row = result.annual_returns.by_symbol[metric.symbol]?.find(
                            (item) => item.year === year,
                          );
                          const value = row?.return ?? null;
                          return (
                            <td key={metric.symbol} className={`align-right num ${pctClass(value)}`}>
                              {signedPct(value)}
                            </td>
                          );
                        })}
                        <td className="align-right num">
                          {signedPct(result.annual_returns.benchmark[result.annual_returns.years.indexOf(year)])}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="footnote">
                年度收益由该自然年内各交易日收益率复利得到；首年可能从区间起点开始（非完整年度），跨年比较请结合“区间”与“基准”。
              </p>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">
                    月度收益热力表 · {detailMetric?.name ?? '—'}
                  </div>
                  <div className="panel-subtitle">
                    每格为该自然月日收益的复利；红涨绿跌（A 股习惯），颜色深浅仅表示幅度，空白为该月不在区间内。
                  </div>
                </div>
              </div>
              <div className="table-scroll">
                <table className="data-table monthly-heatmap">
                  <thead>
                    <tr>
                      <th>年份</th>
                      {Array.from({ length: 12 }, (_, index) => (
                        <th key={index} className="align-right">
                          {index + 1}月
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {monthlyYears.map((year) => (
                      <tr key={year}>
                        <td className="num">{year}</td>
                        {Array.from({ length: 12 }, (_, index) => {
                          const monthKey = `${year}-${String(index + 1).padStart(2, '0')}`;
                          const value = monthlyLookup.get(monthKey) ?? null;
                          return (
                            <td
                              key={monthKey}
                              className="align-right num monthly-cell"
                              style={{ backgroundColor: heatColor(value) }}
                              title={
                                value != null
                                  ? `${monthKey}：${signedPct(value)}`
                                  : `${monthKey}：区间内无数据`
                              }
                            >
                              {value != null
                                ? `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}%`
                                : '·'}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel factor-save-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">保存到实验档案</div>
                  <div className="panel-subtitle">
                    保存当前归因结果（含基准、区间、无风险利率、滚动窗口与全部指标）为本地 JSON + Markdown 草稿，写入{' '}
                    <code>data/experiments/</code>。
                  </div>
                </div>
              </div>
              {saveError && <div className="banner banner-warn compact-banner">保存失败：{saveError}</div>}
              {saveInfo && <div className="watch-action-note">{saveInfo}</div>}
              <div className="factor-save-form">
                <label>
                  标题（可选）
                  <input
                    className="input factor-save-input"
                    value={saveTitle}
                    maxLength={80}
                    placeholder="留空则使用自动标题"
                    onChange={(event) => setSaveTitle(event.target.value)}
                  />
                </label>
                <label className="factor-save-note">
                  备注 / 假设（可选，≤500 字）
                  <input
                    className="input factor-save-input"
                    value={saveNote}
                    maxLength={500}
                    placeholder="例如：比较价格指数与 ETF 基准下 Alpha 的差异"
                    onChange={(event) => setSaveNote(event.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={saving}
                  onClick={() => void saveExperiment()}
                >
                  {saving ? <span className="spinner small light" /> : null}
                  {saving ? '保存中…' : '保存当前实验'}
                </button>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">口径与注意事项</div>
                  <div className="panel-subtitle">这些读数依赖模型与区间；请先理解局限，再看数字。</div>
                </div>
              </div>
              <ul className="plain-list notes-list">
                {result.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
              <div className="glossary-link-row attribution-glossary">
                <GlossaryLink id="beta" label="Beta（贝塔）" />
                <GlossaryLink id="alpha" label="Alpha（阿尔法）" />
                <GlossaryLink id="r-squared" label="R²（决定系数）" />
                <GlossaryLink id="tracking-error" label="跟踪误差" />
                <GlossaryLink id="information-ratio" label="信息比率" />
                <GlossaryLink id="sortino" label="索提诺比率" />
                <GlossaryLink id="sharpe-calmar" label="夏普/卡玛比率" />
                <GlossaryLink id="provenance" label="数据溯源" />
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => navigate('/learn/04-risk-and-return')}
                >
                  <BookOpen size={12} /> 继续学习：风险与收益的度量
                </button>
              </div>
              {result.is_demo && (
                <div className="banner banner-warn compact-banner attribution-demo-note">
                  当前归因使用演示数据：仅用于界面演示与流程教学，不代表真实标的的历史表现。
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
