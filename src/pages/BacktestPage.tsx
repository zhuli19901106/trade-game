import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, FlaskConical, Play } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type {
  BacktestMetrics,
  BacktestResponse,
  Instrument,
} from '../types';
import { PageHeader } from '../components/PageHeader';
import { EChart } from '../components/EChart';
import { SourceBadge } from '../components/SourceBadge';
import { ErrorState, LoadingState } from '../components/StateViews';
import {
  CHART_COLORS,
  digitsForPrice,
  fmtNumber,
  fmtPct,
  fmtPrice,
  pctClass,
} from '../lib/format';

const RANGE_OPTIONS = [
  { key: '1y', label: '1年' },
  { key: '3y', label: '3年' },
  { key: '5y', label: '5年' },
  { key: 'all', label: '全部' },
];

interface BacktestForm {
  symbol: string;
  range: string;
  fast: string;
  slow: string;
  capital: string;
  commissionPct: string;
  stampPct: string;
  slippagePct: string;
  respectLimits: boolean;
  compareMistake: boolean;
}

const DEFAULT_FORM: BacktestForm = {
  symbol: 'sh.510300',
  range: '3y',
  fast: '20',
  slow: '60',
  capital: '100000',
  commissionPct: '0.03',
  stampPct: '0.05',
  slippagePct: '0.10',
  respectLimits: true,
  compareMistake: true,
};

const PRESETS: { label: string; patch: Partial<BacktestForm> }[] = [
  { label: '沪深300ETF · 20/60', patch: { symbol: 'sh.510300', fast: '20', slow: '60', range: '3y' } },
  { label: '创业板ETF · 10/30', patch: { symbol: 'sz.159915', fast: '10', slow: '30', range: '3y' } },
  { label: '红利ETF · 20/60', patch: { symbol: 'sh.510880', fast: '20', slow: '60', range: '3y' } },
];

const EQUITY_STRATEGY_COLOR = CHART_COLORS[0];
const EQUITY_BENCHMARK_COLOR = '#94a3b8';
const EQUITY_MISTAKE_COLOR = '#f59e0b';

interface BacktestPayload {
  symbol: string;
  range: string;
  fast_window: number;
  slow_window: number;
  initial_capital: number;
  commission_rate: number;
  stamp_duty_rate: number;
  slippage_rate: number;
  respect_price_limits: boolean;
  include_mistake_comparison: boolean;
}

function buildPayload(form: BacktestForm): { payload: BacktestPayload } | { error: string } {
  const fast = Math.round(Number(form.fast));
  const slow = Math.round(Number(form.slow));
  const capital = Number(form.capital);
  const commissionPct = Number(form.commissionPct);
  const stampPct = Number(form.stampPct);
  const slippagePct = Number(form.slippagePct);

  if (!Number.isFinite(fast) || !Number.isFinite(slow) || fast < 2 || slow < 3 || fast > 120 || slow > 250) {
    return { error: '均线参数不合法：快线需在 2–120 之间，慢线需在 3–250 之间。' };
  }
  if (slow < fast + 2) {
    return { error: '慢线窗口必须比快线窗口至少大 2 个交易日（例如快线 20、慢线 60）。' };
  }
  if (!Number.isFinite(capital) || capital < 10000 || capital > 100000000) {
    return { error: '初始资金需在 10,000 元到 100,000,000 元之间。' };
  }
  if (
    !Number.isFinite(commissionPct) || commissionPct < 0 || commissionPct > 1 ||
    !Number.isFinite(stampPct) || stampPct < 0 || stampPct > 1 ||
    !Number.isFinite(slippagePct) || slippagePct < 0 || slippagePct > 5
  ) {
    return { error: '费率设置不合法：佣金率与印花税在 0%–1% 之间，滑点在 0%–5% 之间。' };
  }

  return {
    payload: {
      symbol: form.symbol,
      range: form.range,
      fast_window: fast,
      slow_window: slow,
      initial_capital: capital,
      commission_rate: commissionPct / 100,
      stamp_duty_rate: stampPct / 100,
      slippage_rate: slippagePct / 100,
      respect_price_limits: form.respectLimits,
      include_mistake_comparison: form.compareMistake,
    },
  };
}

function percentPlain(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function money(value: number | null | undefined, digits = 0): string {
  if (value == null || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  return `${sign}¥${Math.abs(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function formatSignedPctPoints(value: number): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)} 个百分点`;
}

function MetricCell({ metrics, kind }: { metrics: BacktestMetrics; kind: 'correct' | 'mistake' | 'benchmark' }) {
  return (
    <>
      <td className={`align-right num ${pctClass(metrics.total_return)}`}>{fmtPct(metrics.total_return)}</td>
      <td className={`align-right num ${pctClass(metrics.annualized_return)}`}>{fmtPct(metrics.annualized_return)}</td>
      <td className="align-right num">{percentPlain(metrics.annualized_vol)}</td>
      <td className="align-right num down">{fmtPct(metrics.max_drawdown)}</td>
      <td className="align-right num">{fmtNumber(metrics.sharpe, 2)}</td>
      <td className="align-right num">{metrics.trade_count}</td>
      <td className="align-right num">{money(metrics.total_fees, 0).replace('+', '')}</td>
      <td className="align-right num">
        {kind === 'benchmark' ? '—' : metrics.win_rate == null ? '—' : percentPlain(metrics.win_rate, 1)}
      </td>
    </>
  );
}

export function BacktestPage() {
  const instruments = useApi(
    () => api.get<{ items: Instrument[] }>('/api/instruments?limit=200'),
    [],
  );
  const [form, setForm] = useState<BacktestForm>(DEFAULT_FORM);
  const [result, setResult] = useState<BacktestResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);
  const lastSubmitted = useRef<BacktestForm>(DEFAULT_FORM);

  const tradeables = useMemo(
    () =>
      (instruments.data?.items ?? []).filter(
        (item) => item.type === 'etf' || item.type === 'stock',
      ),
    [instruments.data],
  );
  const etfs = useMemo(() => tradeables.filter((item) => item.type === 'etf'), [tradeables]);
  const stocks = useMemo(() => tradeables.filter((item) => item.type === 'stock'), [tradeables]);

  const execute = useCallback(async (values: BacktestForm) => {
    const built = buildPayload(values);
    if ('error' in built) {
      setError(built.error);
      setResult(null);
      return;
    }
    lastSubmitted.current = values;
    const seq = requestSeq.current + 1;
    requestSeq.current = seq;
    setLoading(true);
    setError(null);
    try {
      const response = await api.post<BacktestResponse>('/api/lab/backtest', built.payload);
      if (seq === requestSeq.current) setResult(response);
    } catch (err) {
      if (seq === requestSeq.current) {
        setResult(null);
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void execute(DEFAULT_FORM);
  }, [execute]);

  function update<K extends keyof BacktestForm>(key: K, value: BacktestForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function applyPreset(patch: Partial<BacktestForm>) {
    const next = { ...form, ...patch };
    setForm(next);
    void execute(next);
  }

  function changeRange(range: string) {
    const next = { ...form, range };
    setForm(next);
    void execute(next);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void execute(form);
  }

  function resetForm() {
    setForm(DEFAULT_FORM);
    void execute(DEFAULT_FORM);
  }

  const equityOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const strategySeries = {
      name: '策略 · 正确口径',
      type: 'line' as const,
      data: result.correct.equity,
      showSymbol: false,
      smooth: false,
      lineStyle: { width: 2.2, color: EQUITY_STRATEGY_COLOR },
      itemStyle: { color: EQUITY_STRATEGY_COLOR },
      z: 3,
    };
    const benchmarkSeries = {
      name: '买入持有基准',
      type: 'line' as const,
      data: result.benchmark.equity,
      showSymbol: false,
      smooth: false,
      lineStyle: { width: 1.5, color: EQUITY_BENCHMARK_COLOR, type: 'dashed' as const },
      itemStyle: { color: EQUITY_BENCHMARK_COLOR },
    };
    const mistakeSeries = result.mistake
      ? [
          {
            name: '错误示范（不可信）',
            type: 'line' as const,
            data: result.mistake.equity,
            showSymbol: false,
            smooth: false,
            lineStyle: { width: 1.5, color: EQUITY_MISTAKE_COLOR, type: 'dashed' as const },
            itemStyle: { color: EQUITY_MISTAKE_COLOR },
          },
        ]
      : [];
    const series = [strategySeries, benchmarkSeries, ...mistakeSeries];
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      color: [EQUITY_STRATEGY_COLOR, EQUITY_BENCHMARK_COLOR, EQUITY_MISTAKE_COLOR],
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: '#94a3b8', fontSize: 11 },
        itemWidth: 16,
        itemHeight: 8,
        icon: 'roundRect',
      },
      grid: { left: 62, right: 18, top: 36, bottom: 30 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number'
            ? `¥${value.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}`
            : String(value ?? ''),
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
          formatter: (value: string | number) => `${(Number(value) / 10000).toFixed(1)}万`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series,
    };
    return option;
  }, [result]);

  const drawdownOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const series = [
      {
        name: '策略 · 正确口径',
        type: 'line' as const,
        data: result.correct.drawdown,
        showSymbol: false,
        lineStyle: { width: 1.5, color: EQUITY_STRATEGY_COLOR },
        areaStyle: { opacity: 0.1, color: EQUITY_STRATEGY_COLOR },
      },
      {
        name: '买入持有基准',
        type: 'line' as const,
        data: result.benchmark.drawdown,
        showSymbol: false,
        lineStyle: { width: 1.2, color: EQUITY_BENCHMARK_COLOR, type: 'dashed' as const },
      },
    ];
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      color: [EQUITY_STRATEGY_COLOR, EQUITY_BENCHMARK_COLOR],
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: '#94a3b8', fontSize: 11 },
        itemWidth: 14,
        itemHeight: 8,
        icon: 'roundRect',
      },
      grid: { left: 54, right: 18, top: 34, bottom: 26 },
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
      series,
    };
    return option;
  }, [result]);

  const correctMetrics = result?.correct.metrics;
  const mistakeMetrics = result?.mistake?.metrics;
  const benchmarkMetrics = result?.benchmark.metrics;

  return (
    <div className="page">
      <PageHeader
        title="策略回测"
        subtitle="亲手验证回测机制：信号在收盘生成、次日开盘成交，显式计入佣金、印花税、滑点与涨跌停约束。"
        actions={
          <button
            type="button"
            className="btn"
            onClick={() => navigate('/learn/06-backtest-pitfalls')}
          >
            <BookOpen size={14} />
            回测审查清单
          </button>
        }
      />

      <div className="lab-layout">
        <aside className="panel lab-config">
          <div className="panel-header">
            <div>
              <div className="panel-title">
                <FlaskConical size={15} className="accent-icon" />
                回测设置
              </div>
              <div className="panel-subtitle">策略：双均线趋势（金叉持有 / 死叉空仓）</div>
            </div>
          </div>

          <div>
            <div className="field-label">教学预设（点击即运行）</div>
            <div className="preset-chips">
              {PRESETS.map((preset) => (
                <button
                  type="button"
                  key={preset.label}
                  className="chip"
                  onClick={() => applyPreset(preset.patch)}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <form className="form-stack" onSubmit={handleSubmit}>
            <div className="form-field">
              <label htmlFor="bt-symbol">回测标的（仅支持股票与 ETF）</label>
              <select
                id="bt-symbol"
                className="input select-input"
                value={form.symbol}
                onChange={(event) => update('symbol', event.target.value)}
              >
                {tradeables.length === 0 && (
                  <option value="sh.510300">沪深300ETF（510300）</option>
                )}
                {etfs.length > 0 && (
                  <optgroup label="ETF">
                    {etfs.map((item) => (
                      <option key={item.symbol} value={item.symbol}>
                        {item.name}（{item.code}）
                      </option>
                    ))}
                  </optgroup>
                )}
                {stocks.length > 0 && (
                  <optgroup label="股票">
                    {stocks.map((item) => (
                      <option key={item.symbol} value={item.symbol}>
                        {item.name}（{item.code}）
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </div>

            <div>
              <div className="field-label">回测区间（切换即运行）</div>
              <div className="seg seg-wrap" role="group" aria-label="回测区间">
                {RANGE_OPTIONS.map((option) => (
                  <button
                    type="button"
                    key={option.key}
                    className={form.range === option.key ? 'active' : ''}
                    onClick={() => changeRange(option.key)}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-row">
              <div className="form-field">
                <label htmlFor="bt-fast">快线窗口（日）</label>
                <input
                  id="bt-fast"
                  className="input num-input"
                  type="number"
                  min={2}
                  max={120}
                  step={1}
                  value={form.fast}
                  onChange={(event) => update('fast', event.target.value)}
                />
              </div>
              <div className="form-field">
                <label htmlFor="bt-slow">慢线窗口（日）</label>
                <input
                  id="bt-slow"
                  className="input num-input"
                  type="number"
                  min={3}
                  max={250}
                  step={1}
                  value={form.slow}
                  onChange={(event) => update('slow', event.target.value)}
                />
              </div>
            </div>

            <div className="form-field">
              <label htmlFor="bt-capital">初始资金（元，整手 100 股/份）</label>
              <input
                id="bt-capital"
                className="input num-input"
                type="number"
                min={10000}
                max={100000000}
                step={10000}
                value={form.capital}
                onChange={(event) => update('capital', event.target.value)}
              />
            </div>

            <div>
              <div className="field-label">交易成本（%）：佣金 / 印花税 / 滑点</div>
              <div className="form-row three">
                <div className="form-field">
                  <label htmlFor="bt-commission">佣金率</label>
                  <input
                    id="bt-commission"
                    className="input num-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.01}
                    value={form.commissionPct}
                    onChange={(event) => update('commissionPct', event.target.value)}
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="bt-stamp">印花税（卖）</label>
                  <input
                    id="bt-stamp"
                    className="input num-input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.01}
                    value={form.stampPct}
                    onChange={(event) => update('stampPct', event.target.value)}
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="bt-slippage">滑点</label>
                  <input
                    id="bt-slippage"
                    className="input num-input"
                    type="number"
                    min={0}
                    max={5}
                    step={0.05}
                    value={form.slippagePct}
                    onChange={(event) => update('slippagePct', event.target.value)}
                  />
                </div>
              </div>
              <p className="footnote form-hint">
                佣金双边收取且单笔最低 5 元；印花税仅卖出股票收取（ETF 免征）；滑点作用于成交价。
              </p>
            </div>

            <div className="form-checks">
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.respectLimits}
                  onChange={(event) => update('respectLimits', event.target.checked)}
                />
                <span>涨跌停附近不可成交（按前收盘价近似判断）</span>
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={form.compareMistake}
                  onChange={(event) => update('compareMistake', event.target.checked)}
                />
                <span>对比「错误示范」：当日收盘成交 + 零成本 + 忽略涨跌停</span>
              </label>
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={loading}>
              {loading ? <span className="spinner small light" /> : <Play size={14} />}
              {loading ? '回测计算中…' : '运行回测'}
            </button>
            <button type="button" className="btn btn-block" onClick={resetForm} disabled={loading}>
              恢复默认参数
            </button>
          </form>

          <p className="footnote">
            本回测全部逻辑自写并公开假设：单标的、全仓、100 股/份整手、日线前复权。它用于理解回测机制，不是可实现的业绩承诺。
          </p>
        </aside>

        <div className="lab-results">
          {loading && !result && (
            <section className="panel">
              <LoadingState text="正在加载行情并回测…首次拉取可能需要几秒钟" />
            </section>
          )}
          {error && !result && (
            <section className="panel">
              <ErrorState
                message={error}
                onRetry={() => void execute(lastSubmitted.current)}
              />
            </section>
          )}
          {!result && !loading && !error && (
            <section className="panel">
              <LoadingState text="在左侧设置参数后点击「运行回测」。" compact />
            </section>
          )}

          {result && correctMetrics && benchmarkMetrics && (
            <>
              <div className="result-meta">
                <div className="result-meta-text">
                  <strong>{result.start} ~ {result.end}</strong>
                  <span className="muted">
                    {' '}· {result.bars_count} 根日K · {result.name} · MA{result.params.fast_window}/MA{result.params.slow_window}
                    {' '}· 初始资金 ¥{result.params.initial_capital.toLocaleString('zh-CN')}
                  </span>
                  {loading && <span className="muted"> · 正在更新…</span>}
                </div>
                <SourceBadge isDemo={result.is_demo} sourceLabel={result.source_label} />
              </div>

              {result.is_demo && (
                <div className="banner banner-warn">
                  当前回测使用的是<strong>演示数据</strong>：真实数据源暂不可用或已开启强制演示模式，结果仅用于验证流程。
                </div>
              )}

              <div className="stat-cards">
                <div className="stat-card">
                  <div className="stat-label">策略累计收益（正确口径）</div>
                  <div className={`stat-card-value num ${pctClass(correctMetrics.total_return)}`}>
                    {fmtPct(correctMetrics.total_return)}
                  </div>
                  <div className="stat-card-sub">
                    期末资产 ¥{fmtNumber(correctMetrics.final_equity, 0)} · 相对基准
                    {' '}{formatSignedPctPoints((correctMetrics.total_return - benchmarkMetrics.total_return) * 100)}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">最大回撤</div>
                  <div className="stat-card-value num down">{fmtPct(correctMetrics.max_drawdown)}</div>
                  <div className="stat-card-sub">
                    年化收益 {fmtPct(correctMetrics.annualized_return)} · 年化波动 {percentPlain(correctMetrics.annualized_vol)}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">夏普比率</div>
                  <div className="stat-card-value num">{fmtNumber(correctMetrics.sharpe, 2)}</div>
                  <div className="stat-card-sub">
                    卡玛 {fmtNumber(correctMetrics.calmar, 2)} · 无风险利率 {(result.params.risk_free_rate * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">交易次数 / 累计费用</div>
                  <div className="stat-card-value num">
                    {correctMetrics.trade_count} <span className="unit">次 · ¥{fmtNumber(correctMetrics.total_fees, 0)}</span>
                  </div>
                  <div className="stat-card-sub">
                    胜率 {correctMetrics.win_rate == null ? '—' : percentPlain(correctMetrics.win_rate, 1)}
                    {' '}· 持仓占比 {percentPlain(correctMetrics.exposure, 1)}
                  </div>
                </div>
              </div>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">资产曲线（初始资金 = ¥{result.params.initial_capital.toLocaleString('zh-CN')}）</div>
                    <div className="panel-subtitle">
                      蓝线为正确口径策略；灰虚线为买入持有基准（收盘价归一、不计成本）；橙虚线为错误示范，仅作反面对照。
                    </div>
                  </div>
                </div>
                {equityOption && <EChart option={equityOption} height={350} />}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div className="panel-title">回撤对比：策略 vs 买入持有</div>
                </div>
                {drawdownOption && <EChart option={drawdownOption} height={200} />}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">口径对比：为什么不能犯这些错？</div>
                    <div className="panel-subtitle">同一段行情、同一组均线参数，只改变成交时点与成本假设。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table bt-compare-table">
                    <thead>
                      <tr>
                        <th>口径</th>
                        <th className="align-right">累计收益</th>
                        <th className="align-right">年化收益</th>
                        <th className="align-right">年化波动</th>
                        <th className="align-right">最大回撤</th>
                        <th className="align-right">夏普</th>
                        <th className="align-right">交易次数</th>
                        <th className="align-right">累计费用</th>
                        <th className="align-right">胜率</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr className="bt-compare-row-correct">
                        <td>
                          <div className="cell-title">
                            <span className="metric-dot" style={{ backgroundColor: EQUITY_STRATEGY_COLOR }} />
                            <span className="cell-name">{result.correct.label}</span>
                          </div>
                        </td>
                        <MetricCell metrics={correctMetrics} kind="correct" />
                      </tr>
                      {result.mistake && mistakeMetrics && (
                        <tr>
                          <td>
                            <div className="cell-title">
                              <span className="metric-dot" style={{ backgroundColor: EQUITY_MISTAKE_COLOR }} />
                              <span className="cell-name">{result.mistake.label}</span>
                            </div>
                          </td>
                          <MetricCell metrics={mistakeMetrics} kind="mistake" />
                        </tr>
                      )}
                      <tr>
                        <td>
                          <div className="cell-title">
                            <span className="metric-dot" style={{ backgroundColor: EQUITY_BENCHMARK_COLOR }} />
                            <span className="cell-name">{result.benchmark.label}</span>
                          </div>
                        </td>
                        <MetricCell metrics={benchmarkMetrics} kind="benchmark" />
                      </tr>
                    </tbody>
                  </table>
                </div>

                {result.mistake && mistakeMetrics && (
                  <div className="callout">
                    <div className="callout-title">实验读数</div>
                    <p>
                      错误示范的累计收益为 <strong className={pctClass(mistakeMetrics.total_return)}>{fmtPct(mistakeMetrics.total_return)}</strong>，
                      与正确口径相差 <strong>{formatSignedPctPoints((mistakeMetrics.total_return - correctMetrics.total_return) * 100)}</strong>
                      （错误示范{mistakeMetrics.total_return >= correctMetrics.total_return ? '更高' : '更低'}），
                      且累计费用为 ¥0。
                    </p>
                    <p>
                      偏差方向会随策略与区间变化，有时错误示范反而更差；但「当日收盘信号当日成交 + 零成本 + 忽略涨跌停」本身永远不可信。
                      正确口径也仍是理想化近似：未模拟盘口冲击、停牌与分红税费。
                    </p>
                    <button type="button" className="link-btn" onClick={() => navigate('/learn/06-backtest-pitfalls')}>
                      打开《回测的七个坑》 <BookOpen size={12} />
                    </button>
                  </div>
                )}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">交易明细</div>
                    <div className="panel-subtitle">
                      共 {result.correct.trades.length} 笔成交 · 100 股/份整手 · 前复权价格 · 费用含佣金与印花税
                      {result.correct.metrics.position_at_end
                        ? ` · 期末仍持有 ${result.correct.metrics.shares_at_end} 股/份（按收盘价计入资产）`
                        : ''}
                    </div>
                  </div>
                </div>

                {result.correct.blocked_trades.length > 0 && (
                  <div className="banner banner-info compact-banner">
                    因涨跌停附近无法成交而跳过的信号：{result.correct.blocked_trades.length} 次
                    （{result.correct.blocked_trades.slice(0, 3).map((item) => `${item.date} ${item.side === 'buy' ? '买入' : '卖出'}`).join('、')}
                    {result.correct.blocked_trades.length > 3 ? ' 等' : ''}）。
                  </div>
                )}

                {result.correct.trades.length === 0 ? (
                  <div className="state-box compact">区间内没有产生交易信号，可尝试调整均线窗口、扩大区间或更换标的。</div>
                ) : (
                  <div className="table-scroll trades-scroll">
                    <table className="data-table trade-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>成交日期</th>
                          <th>方向</th>
                          <th className="align-right">成交价</th>
                          <th className="align-right">数量</th>
                          <th className="align-right">成交额</th>
                          <th className="align-right">费用</th>
                          <th className="align-right">实现盈亏</th>
                          <th className="align-right">收益率</th>
                          <th className="align-right">持有</th>
                          <th>触发原因</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.correct.trades.map((trade, index) => (
                          <tr key={`${trade.date}-${trade.side}-${index}`}>
                            <td className="num muted">{index + 1}</td>
                            <td className="num">{trade.date}</td>
                            <td>
                              <span className={`trade-side ${trade.side}`}>
                                {trade.side === 'buy' ? '买入' : '卖出'}
                              </span>
                            </td>
                            <td className="align-right num">{fmtPrice(trade.price, digitsForPrice(trade.price))}</td>
                            <td className="align-right num">{trade.shares.toLocaleString('zh-CN')}</td>
                            <td className="align-right num">{fmtNumber(trade.amount, 2)}</td>
                            <td className="align-right num">
                              {fmtNumber(trade.fee_total, 2)}
                              {trade.stamp_duty > 0 && (
                                <div className="cell-sub">含印花税 {fmtNumber(trade.stamp_duty, 2)}</div>
                              )}
                            </td>
                            <td className={`align-right num ${trade.pnl == null ? 'muted' : pctClass(trade.pnl)}`}>
                              {trade.pnl == null ? '—' : money(trade.pnl, 2)}
                            </td>
                            <td className={`align-right num ${trade.return_ratio == null ? 'muted' : pctClass(trade.return_ratio)}`}>
                              {trade.return_ratio == null ? '—' : fmtPct(trade.return_ratio)}
                            </td>
                            <td className="align-right num muted">
                              {trade.holding_days == null ? '—' : `${trade.holding_days} 天`}
                            </td>
                            <td className="trade-reason">{trade.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div className="panel-title">回测假设与局限</div>
                </div>
                <ul className="plain-list notes-list">
                  {result.notes.map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
                <div className="doc-mini-list">
                  <button
                    type="button"
                    className="doc-mini-item"
                    onClick={() => navigate('/learn/06-backtest-pitfalls')}
                  >
                    <span className="doc-mini-title">继续学习：回测的七个坑与审查清单</span>
                  </button>
                  <button
                    type="button"
                    className="doc-mini-item"
                    onClick={() => navigate('/learn/04-risk-and-return')}
                  >
                    <span className="doc-mini-title">继续学习：风险与收益的度量</span>
                  </button>
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
