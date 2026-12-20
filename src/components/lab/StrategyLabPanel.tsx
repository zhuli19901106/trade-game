import { useEffect, useMemo, useRef, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, FlaskConical, Play, RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { navigate } from '../../hooks/useHashRoute';
import type {
  ExperimentSaveResponse,
  FactorDefinition,
  ResearchDatasetStatus,
  StrategyLabCatalog,
  StrategyRunResponse,
} from '../../types';
import { EChart } from '../EChart';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';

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

function sizeBasisLabel(basis: unknown): string {
  const text = String(basis ?? '');
  if (text === 'full') return '历史成分并集';
  if (text === 'demo') return '合成演示股票池';
  if (text.startsWith('sample_')) return `等距抽样 ${text.split('_')[1]} 只，不代表指数整体`;
  return text || '—';
}

const axisStyle = {
  axisLine: { lineStyle: { color: '#263043' } },
  axisTick: { show: false },
  axisLabel: { color: '#7c8aa0', fontSize: 10 },
};

interface StrategyReading {
  label: string;
  text: string;
  tone: 'good' | 'warn' | 'muted';
}

export function StrategyLabPanel() {
  const catalogState = useApi(() => api.get<StrategyLabCatalog>('/api/lab/strategies'), []);
  const factorMeta = useApi(
    () => api.get<{ factors: FactorDefinition[] }>('/api/lab/factors'),
    [],
  );
  const catalog = catalogState.data;

  const [strategyId, setStrategyId] = useState('rebalance');
  const [rebalanceDays, setRebalanceDays] = useState(20);
  const [costBps, setCostBps] = useState(10);
  const [years, setYears] = useState(2);
  // factor_top
  const [universe, setUniverse] = useState('hs300_sample');
  const [factorId, setFactorId] = useState('mom_60_5');
  const [datasetStatus, setDatasetStatus] = useState<ResearchDatasetStatus | null>(null);
  const [datasetError, setDatasetError] = useState<string | null>(null);
  const [datasetYears, setDatasetYears] = useState(2);
  const [buildingDataset, setBuildingDataset] = useState(false);
  const [datasetPollKey, setDatasetPollKey] = useState(0);
  // etf_momentum
  const [selectedEtfs, setSelectedEtfs] = useState<string[]>([
    'sh.510300',
    'sz.159915',
    'sh.511010',
    'sh.518880',
  ]);
  const [lookback, setLookback] = useState(60);
  const [holdTop, setHoldTop] = useState(2);
  const [etfBenchmark, setEtfBenchmark] = useState('sh.510300');
  // rebalance
  const [preset, setPreset] = useState('60_20_20');
  // dca
  const [dcaSymbol, setDcaSymbol] = useState('sh.510300');
  // grid
  const [gridSymbol, setGridSymbol] = useState('sh.510300');
  const [gridStep, setGridStep] = useState(5);
  const [gridLevels, setGridLevels] = useState(8);
  const [baseFraction, setBaseFraction] = useState(0.5);
  const [heatmapMetric, setHeatmapMetric] = useState<'annualized' | 'sharpe' | 'max_drawdown'>(
    'annualized',
  );
  // run / save
  const [result, setResult] = useState<StrategyRunResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveTitle, setSaveTitle] = useState('');
  const [saveNote, setSaveNote] = useState('');
  const [saveInfo, setSaveInfo] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const initializedRef = useRef(false);

  const datasets = useMemo(
    () => (catalog?.datasets ?? []).filter((item) => catalog?.demo_mode || !item.demo_only),
    [catalog],
  );
  const selectedStrategy = catalog?.strategies.find((item) => item.id === strategyId) ?? null;
  const factors = factorMeta.data?.factors ?? [];
  const readyDataset = datasetStatus?.state === 'ready';

  useEffect(() => {
    if (!catalog || initializedRef.current) return;
    initializedRef.current = true;
    if (catalog.demo_mode) {
      setUniverse('demo');
      return;
    }
    const ready = catalog.datasets.find((item) => !item.demo_only && item.built);
    const pick = ready ?? catalog.datasets.find((item) => item.id === 'hs300_sample');
    if (pick) {
      setUniverse(pick.id);
      if (pick.meta?.years) setYears(Math.min(5, Math.max(1, pick.meta.years)));
    }
  }, [catalog]);

  useEffect(() => {
    if (!universe) return;
    let cancelled = false;
    let timer: number | undefined;
    setDatasetStatus(null);
    setDatasetError(null);
    const check = async () => {
      try {
        const response = await api.get<ResearchDatasetStatus>(
          `/api/lab/research/dataset/status?universe=${encodeURIComponent(universe)}`,
        );
        if (cancelled) return;
        setDatasetStatus(response);
        if (response.meta?.years) setDatasetYears(Math.min(5, Math.max(1, response.meta.years)));
        if (response.state === 'building') {
          timer = window.setTimeout(() => void check(), 1200);
        }
      } catch (err) {
        if (!cancelled) setDatasetError(err instanceof Error ? err.message : String(err));
      }
    };
    void check();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [universe, datasetPollKey]);

  useEffect(() => {
    setResult(null);
    setRunError(null);
    setSaveInfo(null);
    setSaveError(null);
  }, [strategyId, rebalanceDays, costBps, years, universe, factorId, lookback, holdTop, etfBenchmark, preset, dcaSymbol, gridSymbol, gridStep, gridLevels, baseFraction]);

  async function buildDataset() {
    if (buildingDataset || !universe) return;
    setBuildingDataset(true);
    setDatasetError(null);
    try {
      const response = await api.post<ResearchDatasetStatus>(
        '/api/lab/research/dataset/build',
        { universe, years: datasetYears },
      );
      setDatasetStatus(response);
      if (response.state === 'building') setDatasetPollKey((key) => key + 1);
    } catch (err) {
      setDatasetError(err instanceof Error ? err.message : String(err));
    } finally {
      setBuildingDataset(false);
    }
  }

  function buildPayload() {
    if (strategyId === 'factor_top') {
      return {
        strategy: 'factor_top',
        universe,
        factor: factorId,
        rebalance_days: rebalanceDays,
        cost_bps: costBps,
      };
    }
    if (strategyId === 'etf_momentum') {
      return {
        strategy: 'etf_momentum',
        etfs: selectedEtfs,
        lookback,
        hold_top: holdTop,
        rebalance_days: rebalanceDays,
        cost_bps: costBps,
        years,
        benchmark: etfBenchmark,
      };
    }
    if (strategyId === 'dca') {
      return {
        strategy: 'dca',
        dca_symbol: dcaSymbol,
        rebalance_days: rebalanceDays,
        cost_bps: costBps,
        years,
      };
    }
    if (strategyId === 'grid') {
      return {
        strategy: 'grid',
        grid_symbol: gridSymbol,
        grid_step_pct: gridStep,
        grid_levels: gridLevels,
        base_fraction: baseFraction,
        cost_bps: costBps,
        years,
      };
    }
    return {
      strategy: 'rebalance',
      preset,
      rebalance_days: rebalanceDays,
      cost_bps: costBps,
      years,
    };
  }

  async function runStrategy() {
    if (running) return;
    if (strategyId === 'factor_top' && !readyDataset) return;
    setRunning(true);
    setRunError(null);
    setSaveInfo(null);
    setSaveError(null);
    try {
      const response = await api.post<StrategyRunResponse>('/api/lab/strategies/run', buildPayload());
      setResult(response);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }

  async function saveExperiment() {
    if (!result || saving) return;
    setSaving(true);
    setSaveError(null);
    setSaveInfo(null);
    try {
      const response = await api.post<ExperimentSaveResponse>('/api/lab/experiments/strategy', {
        ...buildPayload(),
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

  function toggleEtf(symbol: string) {
    setSelectedEtfs((prev) => {
      if (prev.includes(symbol)) return prev.filter((item) => item !== symbol);
      return [...prev, symbol];
    });
  }

  const equityOption = useMemo<EChartsOption | null>(() => {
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
      grid: { left: 48, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: result.dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: `策略：${result.strategy.name}（成本后）`,
          type: 'line' as const,
          data: result.equity,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.9, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
          emphasis: { focus: 'series' as const },
        },
        {
          name: `基准：${result.benchmark_label}`,
          type: 'line' as const,
          data: result.benchmark_equity,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.5, type: 'dashed' as const, color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
          emphasis: { focus: 'series' as const },
        },
      ],
    };
  }, [result]);

  const drawdownOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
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
      grid: { left: 46, right: 14, top: 30, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? `${(value * 100).toFixed(2)}%` : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: result.dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        max: 0,
        axisLabel: {
          ...axisStyle.axisLabel,
          formatter: (value: string | number) => `${(Number(value) * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '策略回撤',
          type: 'line' as const,
          data: result.drawdown,
          showSymbol: false,
          lineStyle: { width: 1.5, color: '#38bdf8' },
          areaStyle: { opacity: 0.1, color: '#38bdf8' },
        },
        {
          name: '基准回撤',
          type: 'line' as const,
          data: result.benchmark_drawdown,
          showSymbol: false,
          lineStyle: { width: 1.2, type: 'dashed' as const, color: '#94a3b8' },
        },
      ],
    };
  }, [result]);

  const costOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const rows = result.cost_sensitivity.rows;
    const base = result.cost_sensitivity.base_cost_bps;
    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 50, right: 14, top: 18, bottom: 30 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const row = rows[list?.[0]?.dataIndex ?? 0];
          if (!row) return '';
          return `单边成本 ${row.cost_bps} bps<br/>年化收益 ${signedPct(row.annualized_return)} · 夏普 ${ratio(
            row.sharpe,
          )} · 最大回撤 ${plainPct(row.max_drawdown)}`;
        },
      },
      xAxis: {
        type: 'category',
        data: rows.map((row) => `${row.cost_bps}`),
        ...axisStyle,
        name: 'bps',
        nameTextStyle: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        axisLabel: {
          ...axisStyle.axisLabel,
          formatter: (value: string | number) => `${(Number(value) * 100).toFixed(0)}%`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '年化收益（成本后）',
          type: 'bar' as const,
          barMaxWidth: 26,
          data: rows.map((row) => ({
            value: row.annualized_return != null ? Number((row.annualized_return * 100).toFixed(2)) : 0,
            itemStyle: {
              color:
                row.cost_bps === base
                  ? '#38bdf8'
                  : (row.annualized_return ?? 0) >= 0
                    ? 'rgba(245, 72, 74, 0.55)'
                    : 'rgba(22, 199, 132, 0.55)',
            },
          })),
        },
      ],
    };
  }, [result]);

  const validationEquityOption = useMemo<EChartsOption | null>(() => {
    const validation = result?.validation;
    if (!validation?.available || !validation.equity_dates?.length || !validation.equity) return null;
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
      grid: { left: 48, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: validation.equity_dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '滚动前推样本外（成本后）',
          type: 'line' as const,
          data: validation.equity,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
        },
        {
          name: '基准买入持有（同调仓日）',
          type: 'line' as const,
          data: validation.benchmark_equity ?? [],
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.4, type: 'dashed' as const, color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
        },
      ],
    };
  }, [result]);

  const validationHeatmapOption = useMemo<EChartsOption | null>(() => {
    const validation = result?.validation;
    if (!validation?.available) return null;
    const rows = validation.grid_results ?? [];
    if (rows.length === 0) return null;
    const lookbacks = [...new Set(rows.map((row) => row.lookback))].sort((a, b) => a - b);
    const holds = [...new Set(rows.map((row) => row.hold_top))].sort((a, b) => a - b);
    const isPercent = heatmapMetric !== 'sharpe';
    const metricOf = (row: (typeof rows)[number]): number | null =>
      heatmapMetric === 'annualized'
        ? row.annualized_return
        : heatmapMetric === 'sharpe'
          ? row.sharpe
          : row.max_drawdown;
    const rawValues = rows
      .map(metricOf)
      .filter((value): value is number => value != null && Number.isFinite(value));
    if (rawValues.length === 0) return null;
    const minVal = Math.min(...rawValues);
    const maxVal = Math.max(...rawValues);
    const data = rows.map((row) => {
      const value = metricOf(row) ?? 0;
      return {
        value: [
          holds.indexOf(row.hold_top),
          lookbacks.indexOf(row.lookback),
          isPercent ? Number((value * 100).toFixed(2)) : Number(value.toFixed(3)),
        ],
        raw: value,
        row,
      };
    });
    const formatValue = (value: number) =>
      isPercent ? `${value > 0 ? '+' : ''}${value.toFixed(1)}%` : value.toFixed(2);
    const metricLabel =
      heatmapMetric === 'annualized' ? '年化收益' : heatmapMetric === 'sharpe' ? '夏普' : '最大回撤';
    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 72, right: 18, top: 12, bottom: 58 },
      tooltip: {
        trigger: 'item',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        formatter: (params: unknown) => {
          const cell = params as { data?: { row?: (typeof rows)[number] } };
          const row = cell.data?.row;
          if (!row) return '';
          return `回看 ${row.lookback} 日 / 持有 ${row.hold_top} 只<br/>年化收益（成本后）：${signedPct(
            row.annualized_return,
          )}<br/>夏普：${ratio(row.sharpe)}<br/>最大回撤：${plainPct(
            row.max_drawdown,
          )}<br/>平均换手：${plainPct(row.average_turnover, 0)} · ${row.periods} 期${
            row.is_full_sample_best ? '<br/><b>全样本最佳</b>' : ''
          }`;
        },
      },
      xAxis: {
        type: 'category',
        data: holds.map((value) => `持有 ${value} 只`),
        ...axisStyle,
        splitArea: { show: true },
      },
      yAxis: {
        type: 'category',
        data: lookbacks.map((value) => `回看 ${value} 日`),
        inverse: true,
        ...axisStyle,
        splitArea: { show: true },
      },
      visualMap: {
        min: isPercent ? Number((minVal * 100).toFixed(2)) : Number(minVal.toFixed(3)),
        max: isPercent ? Number((maxVal * 100).toFixed(2)) : Number(maxVal.toFixed(3)),
        calculable: false,
        orient: 'horizontal' as const,
        left: 'center' as const,
        bottom: 0,
        itemWidth: 12,
        itemHeight: 100,
        textStyle: { color: '#7c8aa0', fontSize: 10 },
        formatter: (value: unknown) => formatValue(Number(value ?? 0)),
        inRange: { color: ['#15803d', '#1f2937', '#b91c1c'] },
      },
      series: [
        {
          name: metricLabel,
          type: 'heatmap' as const,
          data: data as never,
          label: {
            show: true,
            color: '#e2e8f0',
            fontSize: 11,
            formatter: (params: unknown) => {
              const cell = params as { data?: { raw?: number } };
              return cell.data?.raw != null ? formatValue(cell.data.raw) : '';
            },
          },
          emphasis: { itemStyle: { borderColor: '#38bdf8', borderWidth: 1 } },
          itemStyle: { borderColor: '#0b1220', borderWidth: 1 },
        },
      ],
    };
  }, [result, heatmapMetric]);

  const readings = useMemo<StrategyReading[]>(() => {
    if (!result) return [];
    const m = result.metrics;
    const b = result.benchmark_metrics;
    const out: StrategyReading[] = [];
    out.push({
      label: '收益 vs 基准',
      text: `策略年化 ${signedPct(m.annualized_return)}（累计 ${signedPct(m.total_return)}；成本前年化 ${signedPct(
        result.gross_annualized_return,
      )}） vs 基准「${result.benchmark_label}」年化 ${signedPct(b.annualized_return)}；年化差 ${signedPct(
        result.excess_annualized,
      )}。历史单区间结果，不代表未来。`,
      tone: (result.excess_annualized ?? -1) > 0 ? 'good' : 'warn',
    });
    out.push({
      label: '风险与回撤',
      text: `策略年化波动 ${plainPct(m.annualized_vol)}、最大回撤 ${plainPct(m.max_drawdown)}、夏普 ${ratio(
        m.sharpe,
      )}；基准波动 ${plainPct(b.annualized_vol)}、最大回撤 ${plainPct(b.max_drawdown)}。收益更高不等于风险更低，需同时看回撤与波动。`,
      tone: 'muted',
    });
    const rows = result.cost_sensitivity.rows;
    const first = rows[0];
    const last = rows[rows.length - 1];
    out.push({
      label: '成本敏感性',
      text: `单边成本 ${first?.cost_bps ?? 0} bps → 年化 ${signedPct(first?.annualized_return)}；当前 ${
        result.params.cost_bps
      } bps → ${signedPct(m.annualized_return)}；${last?.cost_bps ?? 0} bps → ${signedPct(
        last?.annualized_return,
      )}。平均换手 ${plainPct(result.average_turnover, 0)}，累计成本拖累 ${signedPct(
        result.cost_drag_total,
      )}。换手越高、成本假设越重要。`,
      tone: 'warn',
    });
    const validation = result.validation;
    if (validation?.available && validation.oos_summary) {
      const oos = validation.oos_summary;
      out.push({
        label: '策略级滚动前推',
        text: `${validation.folds} 折滚动样本外（共评估 ${validation.total_attempts} 次参数）年化 ${signedPct(
          oos.annualized_return,
        )}（基准买入持有 ${signedPct(oos.benchmark_annualized_return)}）、夏普 ${ratio(oos.sharpe)}、最大回撤 ${plainPct(
          oos.max_drawdown,
        )}；${
          (oos.annualized_return ?? -1) > 0 ? '' : '样本外未取得正收益，'
        }全样本最佳参数对照见下方，历史模拟不构成投资建议。`,
        tone: (oos.annualized_return ?? -1) > 0 && (oos.excess_annualized ?? -1) > 0 ? 'good' : 'warn',
      });
    } else {
      out.push({
        label: '样本与局限',
        text: `样本 ${result.start} ~ ${result.end}，${result.n_periods} 个调仓期；按调仓期估值（非每日盯市）；${
          validation && !validation.available ? validation.message : '未做滚动样本外与参数网格'
        }${result.is_demo ? ' 当前为演示数据（合成行情），仅用于流程教学；' : ' '}不构成投资建议。`,
        tone: 'muted',
      });
    }
    return out;
  }, [result]);

  const totalCostRows = result?.cost_sensitivity.rows ?? [];
  const sampleWarn =
    strategyId === 'factor_top' &&
    typeof result?.data.dataset?.size_basis === 'string' &&
    String(result?.data.dataset?.size_basis).startsWith('sample_');

  return (
    <div className="lab-layout factor-layout">
      <aside className="panel lab-config factor-config">
        <div className="panel-header">
          <div>
            <div className="panel-title">
              <FlaskConical size={15} className="accent-icon" />
              策略回测设置
            </div>
            <div className="panel-subtitle">选策略 → 设参数 → 运行 → 看基准、回撤与成本敏感性。</div>
          </div>
        </div>

        {catalogState.loading && !catalog && <LoadingState text="加载策略与参数…" compact />}
        {catalogState.error && !catalog && (
          <ErrorState message={catalogState.error} onRetry={catalogState.reload} />
        )}

        {catalog && (
          <>
            <div>
              <div className="field-label">策略</div>
              <div className="factor-card-list" role="radiogroup" aria-label="选择策略">
                {catalog.strategies.map((strategy) => (
                  <button
                    type="button"
                    key={strategy.id}
                    role="radio"
                    aria-checked={strategy.id === strategyId}
                    className={`factor-card ${strategy.id === strategyId ? 'selected' : ''}`}
                    onClick={() => setStrategyId(strategy.id)}
                  >
                    <strong>{strategy.name}</strong>
                    <span className="factor-card-summary">{strategy.tagline}</span>
                  </button>
                ))}
              </div>
            </div>

            {strategyId === 'factor_top' && (
              <>
                <div>
                  <div className="field-label">股票池（研究面板）</div>
                  <select
                    className="input select-input factor-universe-select"
                    value={universe}
                    aria-label="策略因子股票池"
                    onChange={(event) => setUniverse(event.target.value)}
                  >
                    {datasets.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.label}
                        {item.built ? ' · 已构建' : ''}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="factor-dataset-box">
                  {datasetError && <div className="error-text small-text">{datasetError}</div>}
                  {!datasetStatus && !datasetError && (
                    <div className="muted small-text">读取数据集状态…</div>
                  )}
                  {datasetStatus && datasetStatus.state === 'idle' && (
                    <>
                      <div className="muted small-text">
                        该股票池尚未构建研究面板（抽样 30 只约 2–3 分钟，可后台构建后回来）。
                      </div>
                      <div className="factor-build-row">
                        <label className="small-text muted">
                          年限
                          <select
                            className="input select-input factor-years-select"
                            value={datasetYears}
                            aria-label="策略数据集年限"
                            onChange={(event) => setDatasetYears(Number(event.target.value))}
                          >
                            {catalog.year_options.map((value) => (
                              <option key={value} value={value}>
                                {value} 年
                              </option>
                            ))}
                          </select>
                        </label>
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          disabled={buildingDataset}
                          onClick={() => void buildDataset()}
                        >
                          {buildingDataset ? <span className="spinner small light" /> : <RefreshCw size={12} />}
                          {buildingDataset ? '提交中…' : '构建数据集'}
                        </button>
                      </div>
                    </>
                  )}
                  {datasetStatus && datasetStatus.state === 'building' && (
                    <>
                      <div className="factor-progress" aria-label="构建进度">
                        <div
                          className="factor-progress-bar"
                          style={{
                            width:
                              datasetStatus.total > 0
                                ? `${Math.min(100, Math.round((datasetStatus.progress / datasetStatus.total) * 100))}%`
                                : '35%',
                          }}
                        />
                      </div>
                      <div className="muted small-text">
                        {datasetStatus.message}
                        {datasetStatus.total > 0 ? `（${datasetStatus.progress}/${datasetStatus.total}）` : ''}
                      </div>
                    </>
                  )}
                  {datasetStatus && datasetStatus.state === 'ready' && datasetStatus.meta && (
                    <>
                      <div className="factor-dataset-head">
                        <span className="badge badge-live">数据集已就绪</span>
                        <SourceBadge
                          isDemo={datasetStatus.meta.is_demo}
                          sourceLabel={datasetStatus.meta.source_label}
                        />
                      </div>
                      <div className="muted small-text">
                        {datasetStatus.meta.start} ~ {datasetStatus.meta.end} · {datasetStatus.meta.trade_days} 个交易日 ·{' '}
                        {datasetStatus.meta.actual_size} 只（{sizeBasisLabel(datasetStatus.meta.size_basis)}）
                      </div>
                      {datasetStatus.meta.is_demo && (
                        <div className="banner banner-warn compact-banner">当前为演示数据（合成行情）。</div>
                      )}
                    </>
                  )}
                  {datasetStatus && datasetStatus.state === 'error' && (
                    <div className="error-text small-text">构建失败：{datasetStatus.message}</div>
                  )}
                </div>
                <div>
                  <div className="field-label">因子（做多因子值最高组，5 分组）</div>
                  <select
                    className="input select-input factor-universe-select"
                    value={factorId}
                    aria-label="策略因子"
                    onChange={(event) => setFactorId(event.target.value)}
                  >
                    {factors.map((factor) => (
                      <option key={factor.id} value={factor.id}>
                        {factor.name}
                      </option>
                    ))}
                  </select>
                  {factors.find((item) => item.id === factorId) && (
                    <p className="footnote factor-universe-desc">
                      公式：{factors.find((item) => item.id === factorId)?.formula}
                    </p>
                  )}
                  {factors.find((item) => item.id === factorId)?.requires_financials && (
                    <div className="banner banner-warn compact-banner">
                      该因子为价值/质量因子，需要该股票池的 PIT 财务数据；请先到「因子检验」页签选择同一股票池并点击「构建 PIT 财务数据」。
                    </div>
                  )}
                </div>
              </>
            )}

            {strategyId === 'etf_momentum' && (
              <>
                <div>
                  <div className="field-label">
                    ETF 池（已选 {selectedEtfs.length} 只，至少 2 只）
                  </div>
                  <div className="strategy-etf-list" role="group" aria-label="ETF 池">
                    {catalog.etf_pool.map((etf) => {
                      const checked = selectedEtfs.includes(etf.symbol);
                      return (
                        <label key={etf.symbol} className={`strategy-etf-item ${checked ? 'checked' : ''}`}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleEtf(etf.symbol)}
                          />
                          <span>{etf.name}</span>
                          <span className="badge badge-muted">{etf.group}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
                <div>
                  <div className="field-label">动量回看窗口</div>
                  <div className="seg" role="group" aria-label="动量回看窗口">
                    {catalog.lookback_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={lookback === value ? 'active' : ''}
                        onClick={() => setLookback(value)}
                      >
                        {value} 日
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">持有最强 ETF 只数</div>
                  <div className="seg" role="group" aria-label="持有只数">
                    {[1, 2, 3].map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={holdTop === value ? 'active' : ''}
                        onClick={() => setHoldTop(value)}
                      >
                        {value} 只
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">比较基准（买入持有）</div>
                  <select
                    className="input select-input factor-universe-select"
                    value={etfBenchmark}
                    aria-label="ETF 策略基准"
                    onChange={(event) => setEtfBenchmark(event.target.value)}
                  >
                    {catalog.etf_pool.map((etf) => (
                      <option key={etf.symbol} value={etf.symbol}>
                        {etf.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <div className="field-label">年限</div>
                  <div className="seg" role="group" aria-label="ETF 策略年限">
                    {catalog.year_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={years === value ? 'active' : ''}
                        onClick={() => setYears(value)}
                      >
                        {value} 年
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {strategyId === 'dca' && (
              <>
                <div>
                  <div className="field-label">定投标的（单只 ETF）</div>
                  <select
                    className="input select-input factor-universe-select"
                    value={dcaSymbol}
                    aria-label="定投标的"
                    onChange={(event) => setDcaSymbol(event.target.value)}
                  >
                    {catalog.etf_pool.map((etf) => (
                      <option key={etf.symbol} value={etf.symbol}>
                        {etf.name}（{etf.group}）
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <div className="field-label">定投频率（每个定投日以开盘价买入 1 单位）</div>
                  <div className="seg seg-wrap" role="group" aria-label="定投频率">
                    {[
                      { value: 5, label: '每周' },
                      { value: 10, label: '每两周' },
                      { value: 20, label: '每月' },
                      { value: 60, label: '每季' },
                    ].map((item) => (
                      <button
                        type="button"
                        key={item.value}
                        className={rebalanceDays === item.value ? 'active' : ''}
                        onClick={() => setRebalanceDays(item.value)}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">年限</div>
                  <div className="seg" role="group" aria-label="定投年限">
                    {catalog.year_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={years === value ? 'active' : ''}
                        onClick={() => setYears(value)}
                      >
                        {value} 年
                      </button>
                    ))}
                  </div>
                </div>
                <p className="footnote factor-universe-desc">
                  每期投入固定金额（结果按每期 1 单位等比缩放）；给出投入回报率、资金加权 IRR 年化、一次性买入（首次定投日投入同总金额）对照与 0–50 bps 成本敏感性。定投没有滚动选参验证。
                </p>
              </>
            )}

            {strategyId === 'grid' && (
              <>
                <div>
                  <div className="field-label">网格标的（单只 ETF）</div>
                  <select
                    className="input select-input factor-universe-select"
                    value={gridSymbol}
                    aria-label="网格标的"
                    onChange={(event) => setGridSymbol(event.target.value)}
                  >
                    {catalog.etf_pool.map((etf) => (
                      <option key={etf.symbol} value={etf.symbol}>
                        {etf.name}（{etf.group}）
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <div className="field-label">网格步长（相邻两格价差）</div>
                  <div className="seg seg-wrap" role="group" aria-label="网格步长">
                    {[3, 5, 8, 10].map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={gridStep === value ? 'active' : ''}
                        onClick={() => setGridStep(value)}
                      >
                        {value}%
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">上下各几格</div>
                  <div className="seg seg-wrap" role="group" aria-label="网格格数">
                    {[5, 8, 10, 12].map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={gridLevels === value ? 'active' : ''}
                        onClick={() => setGridLevels(value)}
                      >
                        {value} 格
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">底仓比例（其余留现金）</div>
                  <div className="seg seg-wrap" role="group" aria-label="底仓比例">
                    {[
                      { value: 0.3, label: '30% 底仓' },
                      { value: 0.5, label: '50% 底仓' },
                    ].map((item) => (
                      <button
                        type="button"
                        key={item.value}
                        className={baseFraction === item.value ? 'active' : ''}
                        onClick={() => setBaseFraction(item.value)}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">年限</div>
                  <div className="seg" role="group" aria-label="网格年限">
                    {catalog.year_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={years === value ? 'active' : ''}
                        onClick={() => setYears(value)}
                      >
                        {value} 年
                      </button>
                    ))}
                  </div>
                </div>
                <p className="footnote factor-universe-desc">
                  以第一个交易日开盘价为基准，价格每下穿一格用一份现金（初始现金 ÷ 格数）在开盘买入，每上穿一格卖出底仓的 1/格数；每天最多执行 1 格，跳空跨越多格时后续交易日逐格补执行；未用日内高低点，日线收盘盯市，对照同一 ETF 买入持有。网格不是稳赚策略。
                </p>
              </>
            )}

            {strategyId === 'rebalance' && (
              <>
                <div>
                  <div className="field-label">再平衡组合预设</div>
                  <div className="factor-card-list" role="radiogroup" aria-label="再平衡预设">
                    {catalog.rebalance_presets.map((item) => (
                      <button
                        type="button"
                        key={item.id}
                        role="radio"
                        aria-checked={item.id === preset}
                        className={`factor-card ${item.id === preset ? 'selected' : ''}`}
                        onClick={() => setPreset(item.id)}
                      >
                        <strong>{item.name}</strong>
                        <code className="factor-card-formula">
                          {Object.entries(item.weights)
                            .map(([symbol, weight]) => {
                              const etf = catalog.etf_pool.find((entry) => entry.symbol === symbol);
                              return `${etf?.name ?? symbol} ${(weight * 100).toFixed(0)}%`;
                            })
                            .join(' · ')}
                        </code>
                        <span className="factor-card-summary">{item.description}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="field-label">年限</div>
                  <div className="seg" role="group" aria-label="再平衡策略年限">
                    {catalog.year_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={years === value ? 'active' : ''}
                        onClick={() => setYears(value)}
                      >
                        {value} 年
                      </button>
                    ))}
                  </div>
                </div>
                <p className="footnote factor-universe-desc">
                  比较基准固定为沪深300ETF 买入持有（同调仓日开盘估值）。
                </p>
              </>
            )}

            {strategyId !== 'dca' && strategyId !== 'grid' && (
              <div>
                <div className="field-label">调仓周期</div>
                <div className="seg seg-wrap" role="group" aria-label="策略调仓周期">
                  {catalog.rebalance_options.map((value) => (
                    <button
                      type="button"
                      key={value}
                      className={rebalanceDays === value ? 'active' : ''}
                      onClick={() => setRebalanceDays(value)}
                    >
                      {value} 日
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="field-label">{strategyId === 'dca' ? '单边交易成本（bps，每次买入计费）' : '单边交易成本（bps）'}</div>
              <div className="seg seg-wrap" role="group" aria-label="策略成本">
                {catalog.cost_grid.map((value) => (
                  <button
                    type="button"
                    key={value}
                    className={costBps === value ? 'active' : ''}
                    onClick={() => setCostBps(value)}
                  >
                    {value}
                  </button>
                ))}
              </div>
              <p className="footnote factor-universe-desc">
                运行结果会同时给出 0–50 bps 的成本敏感性表，帮助判断结论是否依赖低费率假设。
              </p>
            </div>

            <button
              type="button"
              className="btn btn-primary btn-block"
              disabled={running || (strategyId === 'factor_top' && !readyDataset)}
              onClick={() => void runStrategy()}
            >
              {running ? <span className="spinner small light" /> : <Play size={14} />}
              {running
                ? '回测中…'
                : strategyId === 'factor_top' && !readyDataset
                  ? '请先构建数据集'
                  : '运行策略回测'}
            </button>
            <p className="footnote">
              所有策略均为多头/现金组合，历史模拟不预测未来，不构成投资建议；ETF 首次拉取历史数据可能需要几秒。
            </p>
          </>
        )}
      </aside>

      <div className="lab-results factor-results">
        {runError && <div className="banner banner-warn compact-banner">策略回测失败：{runError}</div>}
        {running && !result && (
          <section className="panel">
            <LoadingState text="正在读取行情并计算策略、基准与成本敏感性…" />
          </section>
        )}
        {!result && !running && (
          <section className="panel">
            <div className="panel-header">
              <div>
                <div className="panel-title">策略组合回测：从「因子/规则」到「组合净值」</div>
                <div className="panel-subtitle">
                  {selectedStrategy?.tagline || '左侧选择策略与参数后点击「运行策略回测」。'}
                </div>
              </div>
            </div>
            {catalog ? (
              <ul className="plain-list notes-list">
                {catalog.notes.map((item) => (
                  <li key={item}>{item}</li>
                ))}
                <li>
                  配色/读数：策略为蓝色实线、基准为灰色虚线；成本敏感性默认展示 0/5/10/20/30/50 bps，当前成本柱高亮。
                </li>
              </ul>
            ) : (
              <EmptyState message="正在加载策略目录…" />
            )}
          </section>
        )}

        {result && result.strategy.id === 'dca' && (
          <DcaResultView
            result={result}
            saveTitle={saveTitle}
            setSaveTitle={setSaveTitle}
            saveNote={saveNote}
            setSaveNote={setSaveNote}
            saving={saving}
            saveError={saveError}
            saveInfo={saveInfo}
            onSave={() => void saveExperiment()}
          />
        )}

        {result && result.strategy.id === 'grid' && (
          <GridResultView
            result={result}
            saveTitle={saveTitle}
            setSaveTitle={setSaveTitle}
            saveNote={saveNote}
            setSaveNote={setSaveNote}
            saving={saving}
            saveError={saveError}
            saveInfo={saveInfo}
            onSave={() => void saveExperiment()}
          />
        )}

        {result && result.strategy.id !== 'dca' && result.strategy.id !== 'grid' && (
          <>
            <div className="result-meta">
              <div className="result-meta-text">
                <strong>
                  {result.strategy.name} · {result.start} ~ {result.end}
                </strong>
                <span className="muted">
                  {' '}
                  · {result.n_periods} 个调仓期 · 每 {result.params.rebalance_days} 交易日 · 成本{' '}
                  {result.params.cost_bps} bps · 按调仓期估值
                </span>
              </div>
              <SourceBadge isDemo={result.is_demo} sourceLabel={result.data.source_label} />
            </div>
            {result.is_demo && (
              <div className="banner banner-warn compact-banner">
                当前为演示数据（合成行情）下的策略回测：仅用于流程教学，不代表任何真实市场表现或未来收益。
              </div>
            )}
            {sampleWarn && (
              <div className="banner banner-warn compact-banner">
                当前股票池为抽样（{sizeBasisLabel(result.data.dataset?.size_basis)}）：因子组合结果仅用于体验流程，不能代表指数整体。
              </div>
            )}

            <div className="factor-stat-grid">
              <div className="peer-card">
                <span className="peer-label">年化收益（成本后）</span>
                <span className={`peer-value num ${(result.metrics.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                  {signedPct(result.metrics.annualized_return)}
                </span>
                <span className="peer-sub">
                  成本前年化 {signedPct(result.gross_annualized_return)} · 累计 {signedPct(result.metrics.total_return)}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">相对基准年化差</span>
                <span className={`peer-value num ${(result.excess_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                  {signedPct(result.excess_annualized)}
                </span>
                <span className="peer-sub">
                  基准年化 {signedPct(result.benchmark_metrics.annualized_return)} · {result.benchmark_label}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">年化波动 / 夏普</span>
                <span className="peer-value num">{plainPct(result.metrics.annualized_vol)}</span>
                <span className="peer-sub">
                  夏普 {ratio(result.metrics.sharpe)} · 基准波动 {plainPct(result.benchmark_metrics.annualized_vol)} / 夏普{' '}
                  {ratio(result.benchmark_metrics.sharpe)}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">最大回撤</span>
                <span className="peer-value num down">{plainPct(result.metrics.max_drawdown)}</span>
                <span className="peer-sub">
                  基准最大回撤 {plainPct(result.benchmark_metrics.max_drawdown)} · 调仓期胜率{' '}
                  {plainPct(result.metrics.win_rate, 0)}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">平均换手</span>
                <span className="peer-value num">{plainPct(result.average_turnover, 0)}</span>
                <span className="peer-sub">
                  成本拖累累计 {signedPct(result.cost_drag_total)} · 当前成本 {result.params.cost_bps} bps
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">数据口径</span>
                <span className="peer-value peer-value-small">{result.data.price_adjust === 'qfq' ? '前复权开收盘价' : result.data.price_adjust}</span>
                <span className="peer-sub">
                  {result.params.years ? `${result.params.years} 年 · ` : ''}
                  {result.strategy.id === 'factor_top'
                    ? `因子 ${result.factor_info?.name ?? '—'}`
                    : result.strategy.id === 'etf_momentum'
                      ? `回看 ${result.params.lookback} 日 · 持有前 ${result.params.hold_top} 只`
                      : result.preset_info?.name || '定期再平衡'}
                </span>
              </div>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">自动读数（规则生成，不含投资建议）</div>
                  <div className="panel-subtitle">先看是否跑赢基准、承担了多少回撤，再看对成本的敏感度。</div>
                </div>
              </div>
              <ul className="insight-list factor-readings">
                {readings.map((item) => (
                  <li key={item.label} className={`factor-reading tone-${item.tone}`}>
                    <span className="insight-label">{item.label}</span>
                    <span>{item.text}</span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">净值曲线（策略 vs 基准，起点 = 1.0）</div>
                  <div className="panel-subtitle">
                    按调仓期估值；实线为策略（成本后），虚线为基准
                    {result.strategy.id === 'factor_top' ? '（股票池等权，成本前）' : '（买入持有，同调仓日估值）'}。
                  </div>
                </div>
              </div>
              {equityOption && <EChart option={equityOption} height={320} />}
            </section>

            <div className="factor-chart-grid">
              <section className="panel factor-chart-card">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">回撤曲线（距区间高点）</div>
                    <div className="panel-subtitle">策略与基准的回撤深度与持续时间。</div>
                  </div>
                </div>
                {drawdownOption && <EChart option={drawdownOption} height={250} />}
              </section>
              <section className="panel factor-chart-card">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">成本敏感性：年化收益 vs 单边成本</div>
                    <div className="panel-subtitle">蓝柱为当前成本假设；换手越高，柱高下降越快。</div>
                  </div>
                </div>
                {costOption && <EChart option={costOption} height={250} />}
              </section>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">成本与约束敏感性（S3-005）</div>
                  <div className="panel-subtitle">
                    同一套交易规则下，仅改变单边成本假设（0–50 bps）重算；高亮行为当前参数。
                  </div>
                </div>
              </div>
              <div className="table-scroll">
                <table className="data-table factor-year-table">
                  <thead>
                    <tr>
                      <th>单边成本（bps）</th>
                      <th className="align-right">累计收益</th>
                      <th className="align-right">年化收益</th>
                      <th className="align-right">年化波动</th>
                      <th className="align-right">夏普</th>
                      <th className="align-right">最大回撤</th>
                    </tr>
                  </thead>
                  <tbody>
                    {totalCostRows.map((row) => (
                      <tr
                        key={row.cost_bps}
                        className={row.cost_bps === result.cost_sensitivity.base_cost_bps ? 'factor-best-row' : ''}
                      >
                        <td className="num">
                          {row.cost_bps}
                          {row.cost_bps === result.cost_sensitivity.base_cost_bps && (
                            <span className="badge badge-live">当前</span>
                          )}
                        </td>
                        <td className={`align-right num ${(row.total_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                          {signedPct(row.total_return)}
                        </td>
                        <td className={`align-right num ${(row.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                          {signedPct(row.annualized_return)}
                        </td>
                        <td className="align-right num">{plainPct(row.annualized_vol)}</td>
                        <td className="align-right num">{ratio(row.sharpe)}</td>
                        <td className="align-right num down">{plainPct(row.max_drawdown)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="footnote">
                成本模型：
                {result.strategy.id === 'rebalance'
                  ? '首期按单边建仓成本（1 × 换手 × bps），此后按权重漂移回到目标权重的双边成本（2 × 单边换手 × bps）。'
                  : '每期成本 = 2 × 换手 × 单边 bps（首期建仓/满换手按双边保守计）。'}
                未计冲击成本、容量与最低佣金。涨跌停/停牌约束在因子高分组策略中通过因子引擎过滤实现；ETF 策略未单独建模 ETF 涨跌停与停牌。
              </p>
            </section>

            {result.validation && (
              <section className="panel factor-validation-panel strategy-validation-panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">策略级滚动前推（参数选择，S3-008）</div>
                    <div className="panel-subtitle">
                      同一 ETF 池上按回看窗口 × 持有只数做参数网格；每折只用该折开始前已实现的调仓期选参，再评估下一段时间的样本外表现，避免“先看全样本再挑最好的参数”。
                    </div>
                  </div>
                </div>
                {!result.validation.available ? (
                  <div className="muted small-text factor-subsection-note">
                    {result.validation.message || '当前策略暂不支持策略级滚动前推。'}
                  </div>
                ) : (
                  <>
                    {(result.validation.warnings ?? []).length > 0 && (
                      <ul className="plain-list notes-list factor-validation-warnings">
                        {(result.validation.warnings ?? []).map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    )}
                    {result.validation.oos_summary && (
                      <div className="factor-stat-grid strategy-oos-grid">
                        <div className="peer-card factor-oos-card">
                          <span className="peer-label">
                            滚动样本外 · 成本后（{result.validation.oos_summary.periods} 期）
                          </span>
                          <span className={`peer-value num ${(result.validation.oos_summary.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                            {signedPct(result.validation.oos_summary.annualized_return)}
                          </span>
                          <span className="peer-sub">
                            累计 {signedPct(result.validation.oos_summary.total_return)} · 夏普{' '}
                            {ratio(result.validation.oos_summary.sharpe)} · 最大回撤{' '}
                            {plainPct(result.validation.oos_summary.max_drawdown)}
                          </span>
                        </div>
                        <div className="peer-card">
                          <span className="peer-label">基准买入持有（同一批调仓日）</span>
                          <span className={`peer-value num ${(result.validation.oos_summary.benchmark_annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                            {signedPct(result.validation.oos_summary.benchmark_annualized_return)}
                          </span>
                          <span className="peer-sub">
                            累计 {signedPct(result.validation.oos_summary.benchmark_total_return)} · 超额年化{' '}
                            {signedPct(result.validation.oos_summary.excess_annualized)}
                          </span>
                        </div>
                        <div className="peer-card">
                          <span className="peer-label">全样本最佳参数（后视对照）</span>
                          <span className="peer-value num peer-value-small">
                            {result.validation.full_sample_best
                              ? `回看 ${result.validation.full_sample_best.lookback} 日 / 持有 ${result.validation.full_sample_best.hold_top} 只`
                              : '—'}
                          </span>
                          <span className="peer-sub">
                            {result.validation.full_sample_best
                              ? `全样本年化 ${signedPct(result.validation.full_sample_best.full_annualized_return)} · 同一批样本外 ${signedPct(result.validation.full_sample_best.oos_annualized_return)}`
                              : '无可用参数'}
                          </span>
                        </div>
                      </div>
                    )}
                    <p className="footnote">
                      参数台账：共尝试 {result.validation.grid?.tested_combos ?? '—'} 组参数（回看{' '}
                      {(result.validation.grid?.lookbacks ?? []).join('/')} 日 × 持有{' '}
                      {(result.validation.grid?.hold_top ?? []).join('/')} 只），{result.validation.folds} 折共评估{' '}
                      {result.validation.total_attempts} 次；初始训练段 {result.validation.initial_train_periods} 期；选择标准：
                      {result.validation.selection_metric}。
                    </p>
                    {validationEquityOption && (
                      <>
                        <div className="factor-subsection-title">滚动前推样本外净值（各折选中参数串联）</div>
                        <EChart option={validationEquityOption} height={260} />
                      </>
                    )}
                    <div className="factor-subsection">
                      <div className="factor-subsection-title">
                        参数热力图（回看窗口 × 持有只数，全样本成本后）
                      </div>
                      <div className="seg seg-wrap" role="group" aria-label="热力图指标">
                        {(
                          [
                            ['annualized', '年化收益'],
                            ['sharpe', '夏普'],
                            ['max_drawdown', '最大回撤'],
                          ] as const
                        ).map(([key, label]) => (
                          <button
                            type="button"
                            key={key}
                            className={heatmapMetric === key ? 'active' : ''}
                            onClick={() => setHeatmapMetric(key)}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                      {validationHeatmapOption && (
                        <EChart option={validationHeatmapOption} height={280} />
                      )}
                      <p className="footnote">
                        颜色红 = 数值高（收益高/夏普高），绿 = 数值低（收益低/回撤深）；悬停查看年化、夏普、最大回撤与换手。热力图是
                        <strong>全样本</strong>表现（含事后挑参偏差），并不代表样本外有效——样本外表现请看上方逐折表与滚动前推汇总。
                      </p>
                    </div>
                    <div className="factor-subsection">
                      <div className="factor-subsection-title">滚动折明细（每折只用之前的数据选参）</div>
                      <div className="table-scroll">
                        <table className="data-table factor-fold-table">
                          <thead>
                            <tr>
                              <th>折</th>
                              <th>测试区间</th>
                              <th className="align-right">训练期数</th>
                              <th>选中参数</th>
                              <th className="align-right">训练期年化</th>
                              <th className="align-right">样本外年化</th>
                              <th className="align-right">样本外夏普</th>
                              <th className="align-right">样本外最大回撤</th>
                              <th className="align-right">基准年化</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(result.validation.fold_details ?? []).map((fold) => (
                              <tr key={fold.fold}>
                                <td className="num">第 {fold.fold} 折</td>
                                <td className="num">
                                  {fold.test_start} ~ {fold.test_end}
                                </td>
                                <td className="align-right num">{fold.train_periods}</td>
                                <td>
                                  {fold.chosen_lookback != null ? (
                                    <span className="badge badge-live">
                                      回看 {fold.chosen_lookback} 日 / 持有 {fold.chosen_hold_top} 只
                                    </span>
                                  ) : (
                                    <span className="muted">无可用参数</span>
                                  )}
                                </td>
                                <td className="align-right num">{signedPct(fold.train_annualized_return)}</td>
                                <td className={`align-right num ${(fold.oos_metrics?.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                                  {signedPct(fold.oos_metrics?.annualized_return)}
                                </td>
                                <td className="align-right num">{ratio(fold.oos_metrics?.sharpe)}</td>
                                <td className="align-right num down">{plainPct(fold.oos_metrics?.max_drawdown)}</td>
                                <td className="align-right num">{signedPct(fold.oos_benchmark_metrics?.annualized_return)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                    <div className="factor-subsection">
                      <div className="factor-subsection-title">参数网格全样本表现（同一较晚起点，供对照与识别后视偏差）</div>
                      <div className="table-scroll">
                        <table className="data-table factor-trial-table">
                          <thead>
                            <tr>
                              <th>回看窗口</th>
                              <th className="align-right">持有只数</th>
                              <th className="align-right">期数</th>
                              <th className="align-right">全样本年化（成本后）</th>
                              <th className="align-right">夏普</th>
                              <th className="align-right">最大回撤</th>
                              <th className="align-right">平均换手</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(result.validation.grid_results ?? []).map((row) => (
                              <tr key={`${row.lookback}-${row.hold_top}`} className={row.is_full_sample_best ? 'factor-best-row' : ''}>
                                <td className="num">{row.lookback} 日</td>
                                <td className="align-right num">{row.hold_top}</td>
                                <td className="align-right num">{row.periods}</td>
                                <td className={`align-right num ${(row.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                                  {signedPct(row.annualized_return)}
                                  {row.is_full_sample_best && (
                                    <>
                                      {' '}
                                      <span className="badge badge-warn">全样本最佳</span>
                                    </>
                                  )}
                                </td>
                                <td className="align-right num">{ratio(row.sharpe)}</td>
                                <td className="align-right num down">{plainPct(row.max_drawdown)}</td>
                                <td className="align-right num">{plainPct(row.average_turnover, 0)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                    {(result.validation.notes ?? []).length > 0 && (
                      <ul className="plain-list notes-list">
                        {(result.validation.notes ?? []).map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    )}
                    <div className="glossary-link-row">
                      <GlossaryLink id="walk-forward" label="滚动前推（样本外）" />
                      <GlossaryLink id="turnover-cost" label="换手与交易成本" />
                    </div>
                  </>
                )}
              </section>
            )}

            <details className="panel factor-periods">
              <summary>调仓期明细（{result.n_periods} 期）</summary>
              <div className="table-scroll">
                <table className="data-table factor-period-table">
                  <thead>
                    <tr>
                      <th>信号/再平衡日</th>
                      <th>买入日</th>
                      <th>卖出/估值日</th>
                      {result.strategy.id === 'factor_top' && (
                        <>
                          <th className="align-right">股票数</th>
                          <th className="align-right">RankIC</th>
                          <th className="align-right">基准收益</th>
                        </>
                      )}
                      {result.strategy.id === 'etf_momentum' && <th>持仓（按动量降序）</th>}
                      {result.strategy.id === 'rebalance' && <th>资产收益</th>}
                      <th className="align-right">成本前</th>
                      <th className="align-right">成本后</th>
                      <th className="align-right">换手</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.periods.map((period, index) => (
                      <tr key={`${period.rebalance_date}-${index}`}>
                        <td className="num">{period.rebalance_date}</td>
                        <td className="num">{period.entry_date}</td>
                        <td className="num">{period.exit_date}</td>
                        {result.strategy.id === 'factor_top' && (
                          <>
                            <td className="align-right num">{period.n_holdings ?? '—'}</td>
                            <td className="align-right num">
                              {period.rank_ic != null ? period.rank_ic.toFixed(3) : '—'}
                            </td>
                            <td className="align-right num">
                              {period.benchmark_return != null ? signedPct(period.benchmark_return) : '—'}
                            </td>
                          </>
                        )}
                        {result.strategy.id === 'etf_momentum' && (
                          <td>
                            {period.cash || !period.holdings?.length ? (
                              <span className="badge badge-muted">现金</span>
                            ) : (
                              period.holdings.map((item) => (
                                <span key={item.symbol} className="badge badge-type watch-group-badge">
                                  {item.name} {signedPct(item.score)}
                                </span>
                              ))
                            )}
                          </td>
                        )}
                        {result.strategy.id === 'rebalance' && (
                          <td className="small-text">
                            {Object.entries(period.asset_returns ?? {})
                              .map(([symbol, value]) => `${symbol.split('.')[1]} ${signedPct(value)}`)
                              .join(' · ')}
                          </td>
                        )}
                        <td className={`align-right num ${period.gross_return >= 0 ? 'up' : 'down'}`}>
                          {signedPct(period.gross_return)}
                        </td>
                        <td className={`align-right num ${period.net_return >= 0 ? 'up' : 'down'}`}>
                          {signedPct(period.net_return)}
                        </td>
                        <td className="align-right num">{plainPct(period.turnover, 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>

            <section className="panel factor-save-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">保存到实验档案</div>
                  <div className="panel-subtitle">
                    保存策略参数、数据版本、净值/回撤/成本敏感性/调仓明细与局限为 JSON + Markdown 草稿到{' '}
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
                    placeholder="例如：检验再平衡是否能降低回撤；成本 30bps 以上是否仍成立"
                    onChange={(event) => setSaveNote(event.target.value)}
                  />
                </label>
                <button type="button" className="btn btn-primary" disabled={saving} onClick={() => void saveExperiment()}>
                  {saving ? <span className="spinner small light" /> : null}
                  {saving ? '保存中…' : '保存当前策略实验'}
                </button>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">口径、局限与注意事项</div>
                  <div className="panel-subtitle">
                    历史模拟可能受数据、成本、参数选择与样本区间影响；请把局限与结果一起保存。
                  </div>
                </div>
              </div>
              <ul className="plain-list notes-list">
                {[...result.caveats, ...result.notes].map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              {result.data.caveats.length > 0 && (
                <details className="footnote factor-caveat-details">
                  <summary>股票池数据集口径与偏差说明（{result.data.caveats.length} 条）</summary>
                  <ul className="plain-list notes-list">
                    {result.data.caveats.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </details>
              )}
              <div className="glossary-link-row attribution-glossary">
                <GlossaryLink id="factor" label="因子" />
                <GlossaryLink id="turnover-cost" label="换手与交易成本" />
                <GlossaryLink id="sharpe-calmar" label="夏普/卡玛比率" />
                <GlossaryLink id="walk-forward" label="滚动前推（样本外）" />
                <GlossaryLink id="provenance" label="数据溯源" />
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => navigate('/learn/04-risk-and-return')}
                >
                  <BookOpen size={12} /> 继续学习：风险与收益的度量
                </button>
              </div>
              <p className="footnote">
                数据版本 <code>{result.data.data_version}</code>；生成于{' '}
                {result.generated_at.slice(0, 19).replace('T', ' ')}。本页只做历史模拟，不预测股价，不构成投资建议。
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  );
}

function DcaResultView({
  result,
  saveTitle,
  setSaveTitle,
  saveNote,
  setSaveNote,
  saving,
  saveError,
  saveInfo,
  onSave,
}: {
  result: StrategyRunResponse;
  saveTitle: string;
  setSaveTitle: (value: string) => void;
  saveNote: string;
  setSaveNote: (value: string) => void;
  saving: boolean;
  saveError: string | null;
  saveInfo: string | null;
  onSave: () => void;
}) {
  const dca = result.dca;
  const points = result.dca_points ?? [];
  const interval = result.params.rebalance_days;
  const freqLabel =
    interval === 5
      ? '每周'
      : interval === 10
        ? '每两周'
        : interval === 20
          ? '每月'
          : interval === 60
            ? '每季'
            : `每 ${interval} 个交易日`;

  const chartOption = useMemo<EChartsOption | null>(() => {
    if (!dca || points.length === 0) return null;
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
      grid: { left: 48, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: points.map((p) => p.date), boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(1) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '累计投入本金',
          type: 'line' as const,
          step: 'end' as const,
          data: points.map((p) => p.invested),
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.5, type: 'dashed' as const, color: '#f59e0b' },
          itemStyle: { color: '#f59e0b' },
        },
        {
          name: '账户市值（按每日收盘估值）',
          type: 'line' as const,
          data: points.map((p) => p.market_value),
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
          areaStyle: { color: 'rgba(56,189,248,0.08)' },
        },
      ],
    };
  }, [dca, points]);

  if (!dca) {
    return (
      <section className="panel">
        <EmptyState message="定投结果缺少明细数据，请重新运行。" />
      </section>
    );
  }

  const costRows = result.cost_sensitivity.rows;
  return (
    <>
      <div className="result-meta">
        <div className="result-meta-text">
          <strong>
            {result.strategy.name} · {result.params.dca_symbol_name ?? result.params.dca_symbol}（
            {result.params.dca_symbol}）
          </strong>
          <span className="muted">
            {' '}
            · {result.start} ~ {result.end} · {freqLabel} · {dca.buy_count} 期 · 每期 1 单位 · 成本{' '}
            {result.params.cost_bps} bps · 按每日收盘估值（仅买入时按开盘价成交）
          </span>
        </div>
        <SourceBadge isDemo={result.is_demo} sourceLabel={result.data.source_label} />
      </div>
      {result.is_demo && (
        <div className="banner banner-warn compact-banner">
          当前为演示数据（合成行情）下的定投模拟：所有收益、IRR 与对比数值仅用于流程教学，不代表真实市场表现。
        </div>
      )}

      <div className="factor-stat-grid">
        <div className="peer-card">
          <span className="peer-label">累计投入（每期 1 单位）</span>
          <span className="peer-value num">{dca.invested.toFixed(2)}</span>
          <span className="peer-sub">
            共 {dca.buy_count} 期 · {freqLabel} · 单边成本 {result.params.cost_bps} bps
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">期末市值 / 浮动盈亏</span>
          <span className={`peer-value num ${dca.profit >= 0 ? 'up' : 'down'}`}>
            {dca.final_value.toFixed(3)}
          </span>
          <span className="peer-sub">
            浮动盈亏 <span className={dca.profit >= 0 ? 'up' : 'down'}>{dca.profit >= 0 ? '+' : ''}{dca.profit.toFixed(3)}</span> · 投入回报率{' '}
            {signedPct(dca.return_on_invested)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">投入回报率 vs 一次性买入</span>
          <span className={`peer-value num ${(dca.return_on_invested ?? 0) >= 0 ? 'up' : 'down'}`}>
            {signedPct(dca.return_on_invested)}
          </span>
          <span className="peer-sub">
            一次性买入（首次定投日同总金额）{signedPct(dca.lump_sum_return_on_invested)} · 期末{' '}
            {dca.lump_sum_final_value.toFixed(3)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">IRR 年化（资金加权）</span>
          <span className={`peer-value num ${(dca.irr_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
            {signedPct(dca.irr_annualized)}
          </span>
          <span className="peer-sub">
            一次性买入年化 {signedPct(dca.lump_sum_annualized)} · IRR 按期数折算，本区间 {dca.span_years} 年
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">成本影响（0 → 当前成本）</span>
          <span className="peer-value num">{signedPct(dca.zero_cost_irr_annualized)}</span>
          <span className="peer-sub">
            零成本 IRR · 当前成本累计费用 {dca.cost_total.toFixed(4)} · 成本拖累期末市值{' '}
            {result.cost_drag_total.toFixed(4)}（零成本期末 {dca.zero_cost_final_value.toFixed(3)}）
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">底层 ETF 区间表现</span>
          <span className={`peer-value num ${(dca.underlying_total_return ?? 0) >= 0 ? 'up' : 'down'}`}>
            {signedPct(dca.underlying_total_return)}
          </span>
          <span className="peer-sub">
            年化 {signedPct(dca.underlying_annualized_return)} · 区间最大回撤 {plainPct(dca.underlying_max_drawdown)}
          </span>
        </div>
      </div>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">定投账户：账户市值 vs 累计投入本金（每期 1 单位）</div>
            <div className="panel-subtitle">
              蓝色实线为按每日收盘价估值的账户市值，橙色虚线阶梯为累计投入本金；两线之差为浮动盈亏。持续追加本金会垫高两条线，不代表收益率。
            </div>
          </div>
        </div>
        {chartOption ? <EChart option={chartOption} height={320} /> : <EmptyState message="暂无定投曲线数据" />}
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">成本敏感性（每次买入按单边 bps 计费）</div>
            <div className="panel-subtitle">
              定投频率越高、买入次数越多，累计费用越高；高亮行为当前成本假设。未计最低佣金与税费。
            </div>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table factor-year-table">
            <thead>
              <tr>
                <th>单边成本（bps）</th>
                <th className="align-right">期末市值</th>
                <th className="align-right">浮动盈亏</th>
                <th className="align-right">投入回报率</th>
                <th className="align-right">IRR 年化</th>
                <th className="align-right">累计费用</th>
                <th className="align-right">一次性买入年化</th>
              </tr>
            </thead>
            <tbody>
              {costRows.map((row) => (
                <tr key={row.cost_bps} className={row.cost_bps === result.cost_sensitivity.base_cost_bps ? 'factor-best-row' : ''}>
                  <td className="num">
                    {row.cost_bps}
                    {row.cost_bps === result.cost_sensitivity.base_cost_bps && (
                      <>
                        {' '}
                        <span className="badge badge-live">当前</span>
                      </>
                    )}
                  </td>
                  <td className="align-right num">{(row.final_value ?? 0).toFixed(3)}</td>
                  <td className={`align-right num ${(row.profit ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {(row.profit ?? 0) >= 0 ? '+' : ''}
                    {(row.profit ?? 0).toFixed(3)}
                  </td>
                  <td className={`align-right num ${(row.return_on_invested ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {signedPct(row.return_on_invested)}
                  </td>
                  <td className={`align-right num ${(row.irr_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {signedPct(row.irr_annualized)}
                  </td>
                  <td className="align-right num">{(row.cost_total ?? 0).toFixed(4)}</td>
                  <td className="align-right num">{signedPct(row.lump_sum_annualized)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="footnote">
          成本模型：每次买入按 投入金额 × 单边 bps 收费后买入份额；未计最低佣金（小额定期定额的实际费率可能更高）、申赎费与冲击成本。
        </p>
      </section>

      <details className="panel factor-periods">
        <summary>定投买入明细（{result.periods.length} 期）</summary>
        <div className="table-scroll">
          <table className="data-table factor-period-table">
            <thead>
              <tr>
                <th>买入日</th>
                <th className="align-right">买入价（开盘）</th>
                <th className="align-right">投入</th>
                <th className="align-right">费用</th>
                <th className="align-right">份额</th>
                <th className="align-right">累计份额</th>
                <th className="align-right">累计投入</th>
                <th className="align-right">该批至今收益</th>
              </tr>
            </thead>
            <tbody>
              {result.periods.map((item, index) => (
                <tr key={`${item.rebalance_date}-${index}`}>
                  <td className="num">{item.rebalance_date}</td>
                  <td className="align-right num">{(item.price ?? 0).toFixed(4)}</td>
                  <td className="align-right num">{(item.amount ?? 0).toFixed(2)}</td>
                  <td className="align-right num">{(item.fee ?? 0).toFixed(4)}</td>
                  <td className="align-right num">{(item.units ?? 0).toFixed(4)}</td>
                  <td className="align-right num">{(item.cumulative_units ?? 0).toFixed(4)}</td>
                  <td className="align-right num">{(item.cumulative_invested ?? 0).toFixed(2)}</td>
                  <td className={`align-right num ${(item.asset_return_to_end ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {signedPct(item.asset_return_to_end)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      {result.validation && !result.validation.available && (
        <section className="panel factor-validation-panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">策略级滚动前推</div>
              <div className="panel-subtitle">{result.validation.message}</div>
            </div>
          </div>
        </section>
      )}

      <section className="panel factor-save-panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">保存到实验档案</div>
            <div className="panel-subtitle">
              保存定投标的、频率、成本、定投明细与局限为 JSON + Markdown 草稿到 <code>data/experiments/</code>。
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
              placeholder="例如：比较月度定投与一次性买入；成本假设 10 bps"
              onChange={(event) => setSaveNote(event.target.value)}
            />
          </label>
          <button type="button" className="btn btn-primary" disabled={saving} onClick={onSave}>
            {saving ? <span className="spinner small light" /> : null}
            {saving ? '保存中…' : '保存当前策略实验'}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">口径、局限与注意事项</div>
            <div className="panel-subtitle">
              定投是现金流纪律而非收益公式；请把 IRR 与一次性买入对照、底层回撤和成本一起读，再看是否适合自己。
            </div>
          </div>
        </div>
        <ul className="plain-list notes-list">
          {[...result.caveats, ...result.notes].map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        <div className="glossary-link-row attribution-glossary">
          <GlossaryLink id="turnover-cost" label="换手与交易成本" />
          <GlossaryLink id="range-stats" label="区间涨跌 / 最大回撤 / 年化收益" />
          <GlossaryLink id="provenance" label="数据溯源" />
          <GlossaryLink id="sharpe-calmar" label="夏普/卡玛比率" />
          <button
            type="button"
            className="link-btn"
            onClick={() => navigate('/learn/04-risk-and-return')}
          >
            <BookOpen size={12} /> 继续学习：风险与收益的度量
          </button>
        </div>
        <p className="footnote">
          数据版本 <code>{result.data.data_version}</code>；生成于{' '}
          {result.generated_at.slice(0, 19).replace('T', ' ')}。本页只做历史模拟，不预测股价，不构成投资建议。
        </p>
      </section>
    </>
  );
}

function GridResultView({
  result,
  saveTitle,
  setSaveTitle,
  saveNote,
  setSaveNote,
  saving,
  saveError,
  saveInfo,
  onSave,
}: {
  result: StrategyRunResponse;
  saveTitle: string;
  setSaveTitle: (value: string) => void;
  saveNote: string;
  setSaveNote: (value: string) => void;
  saving: boolean;
  saveError: string | null;
  saveInfo: string | null;
  onSave: () => void;
}) {
  const grid = result.grid;
  const trades = result.grid_trades ?? [];

  const equityOption = useMemo<EChartsOption | null>(() => {
    if (!grid) return null;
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
      grid: { left: 48, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: result.dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '网格策略（成本后，每日收盘盯市）',
          type: 'line' as const,
          data: result.equity,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
        },
        {
          name: '买入持有基准（同一 ETF，成本后）',
          type: 'line' as const,
          data: result.benchmark_equity,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.4, type: 'dashed' as const, color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
        },
      ],
    };
  }, [grid, result.dates, result.equity, result.benchmark_equity]);

  if (!grid) {
    return (
      <section className="panel">
        <EmptyState message="网格结果缺少明细数据，请重新运行。" />
      </section>
    );
  }

  const m = result.metrics;
  const b = result.benchmark_metrics;
  const costRows = result.cost_sensitivity.rows;
  return (
    <>
      <div className="result-meta">
        <div className="result-meta-text">
          <strong>
            {result.strategy.name} · {grid.name}（{grid.symbol}）
          </strong>
          <span className="muted">
            {' '}
            · {result.start} ~ {result.end} · 步长 {grid.step_pct}% × 上下 {grid.levels} 格 · 底仓{' '}
            {Math.round(grid.base_fraction * 100)}% · 参考价 {grid.reference_price} · 成本{' '}
            {result.params.cost_bps} bps · 每日收盘盯市
          </span>
        </div>
        <SourceBadge isDemo={result.is_demo} sourceLabel={result.data.source_label} />
      </div>
      {result.is_demo && (
        <div className="banner banner-warn compact-banner">
          当前为演示数据（合成行情）下的网格模拟：所有数值仅用于流程教学，不代表真实市场表现，也不代表网格能稳定盈利。
        </div>
      )}

      <div className="factor-stat-grid">
        <div className="peer-card">
          <span className="peer-label">年化收益（成本后）</span>
          <span className={`peer-value num ${(m.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
            {signedPct(m.annualized_return)}
          </span>
          <span className="peer-sub">
            累计 {signedPct(m.total_return)} · 零成本年化 {signedPct(result.gross_annualized_return)} · 成本拖累{' '}
            {signedPct(result.cost_drag_total)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">年化超额 vs 买入持有</span>
          <span className={`peer-value num ${(result.excess_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
            {signedPct(result.excess_annualized)}
          </span>
          <span className="peer-sub">
            基准累计 {signedPct(b.total_return)} · 基准年化 {signedPct(b.annualized_return)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">年化波动 / 夏普</span>
          <span className="peer-value num">{plainPct(m.annualized_vol)}</span>
          <span className="peer-sub">
            夏普 {ratio(m.sharpe)} · 基准波动 {plainPct(b.annualized_vol)} / 夏普 {ratio(b.sharpe)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">最大回撤</span>
          <span className="peer-value num down">{plainPct(m.max_drawdown)}</span>
          <span className="peer-sub">
            基准最大回撤 {plainPct(b.max_drawdown)} · 日胜率 {plainPct(m.win_rate, 0)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">网格成交与费用</span>
          <span className="peer-value num">{grid.trade_count} 笔</span>
          <span className="peer-sub">
            买 {grid.buy_count} / 卖 {grid.sell_count} · 年化双边成交额 {ratio(result.average_turnover)} 倍 · 累计费用{' '}
            {grid.total_fees.toFixed(4)}
          </span>
        </div>
        <div className="peer-card">
          <span className="peer-label">期末持仓</span>
          <span className="peer-value num">{plainPct(grid.final_position_pct, 0)}</span>
          <span className="peer-sub">
            份额 {grid.final_units.toFixed(4)} · 现金 {grid.final_cash.toFixed(3)} · 区间 {grid.lower_bound.toFixed(3)} ~{' '}
            {grid.upper_bound.toFixed(3)}（越上界 {grid.out_of_range_high_days} 天 / 越下界 {grid.out_of_range_low_days} 天）
          </span>
        </div>
      </div>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">网格策略 vs 买入持有（每日收盘盯市）</div>
            <div className="panel-subtitle">
              蓝线为网格（底仓 + 现金 + 网格成交，成本后），灰虚线为同一 ETF 在首次建仓日开盘买入持有（成本后）；起点为首次建仓日收盘市值（初始资金 1.0 在开盘建仓）。网格在震荡市可能降低波动，但在单边趋势市中可能跑输或过早卖光。
            </div>
          </div>
        </div>
        {equityOption ? <EChart option={equityOption} height={320} /> : <EmptyState message="暂无网格净值数据" />}
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">成本敏感性（每次买卖按单边 bps 计费）</div>
            <div className="panel-subtitle">
              网格成交笔数多、换手高，成本假设会明显影响年化；高亮行为当前成本。未计最低佣金、税费与冲击成本。
            </div>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table factor-year-table">
            <thead>
              <tr>
                <th>单边成本（bps）</th>
                <th className="align-right">累计收益</th>
                <th className="align-right">年化收益</th>
                <th className="align-right">年化波动</th>
                <th className="align-right">夏普</th>
                <th className="align-right">最大回撤</th>
                <th className="align-right">成交笔数</th>
                <th className="align-right">期末净值</th>
              </tr>
            </thead>
            <tbody>
              {costRows.map((row) => (
                <tr key={row.cost_bps} className={row.cost_bps === result.cost_sensitivity.base_cost_bps ? 'factor-best-row' : ''}>
                  <td className="num">
                    {row.cost_bps}
                    {row.cost_bps === result.cost_sensitivity.base_cost_bps && (
                      <>
                        {' '}
                        <span className="badge badge-live">当前</span>
                      </>
                    )}
                  </td>
                  <td className={`align-right num ${(row.total_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {signedPct(row.total_return)}
                  </td>
                  <td className={`align-right num ${(row.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                    {signedPct(row.annualized_return)}
                  </td>
                  <td className="align-right num">{plainPct(row.annualized_vol)}</td>
                  <td className="align-right num">{ratio(row.sharpe)}</td>
                  <td className="align-right num down">{plainPct(row.max_drawdown)}</td>
                  <td className="align-right num">{row.trade_count ?? '—'}</td>
                  <td className="align-right num">{(row.final_value ?? 0).toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="footnote">
          成本模型：每次买入/卖出（含初始底仓）按成交额 × 单边 bps 计费；交易日期与方向在 0–50 bps 间保持不变，仅费率变化。
        </p>
      </section>

      <details className="panel factor-periods">
        <summary>网格成交明细（{trades.length} 笔）</summary>
        <div className="table-scroll">
          <table className="data-table factor-period-table">
            <thead>
              <tr>
                <th>日期</th>
                <th>方向</th>
                <th className="align-right">成交价（开盘）</th>
                <th className="align-right">份额</th>
                <th className="align-right">金额</th>
                <th className="align-right">费用</th>
                <th className="align-right">成交后份额</th>
                <th className="align-right">成交后现金</th>
                <th className="align-right">网格带</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((trade, index) => (
                <tr key={`${trade.date}-${index}`}>
                  <td className="num">{trade.date}</td>
                  <td>
                    <span className={`badge ${trade.side === 'buy' ? 'badge-warn' : 'badge-live'}`}>
                      {trade.side === 'buy' ? '买入' : '卖出'}
                    </span>
                  </td>
                  <td className="align-right num">{trade.price.toFixed(4)}</td>
                  <td className="align-right num">{trade.units.toFixed(4)}</td>
                  <td className="align-right num">{trade.notional.toFixed(4)}</td>
                  <td className="align-right num">{trade.fee.toFixed(5)}</td>
                  <td className="align-right num">{trade.units_after.toFixed(4)}</td>
                  <td className="align-right num">{trade.cash_after.toFixed(4)}</td>
                  <td className="align-right num">
                    {trade.band_before} → {trade.band_after}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      {result.validation && !result.validation.available && (
        <section className="panel factor-validation-panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">策略级滚动前推</div>
              <div className="panel-subtitle">{result.validation.message}</div>
            </div>
          </div>
        </section>
      )}

      <section className="panel factor-save-panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">保存到实验档案</div>
            <div className="panel-subtitle">
              保存网格标的、步长/格数/底仓、成本、成交明细与局限为 JSON + Markdown 草稿到 <code>data/experiments/</code>。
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
              placeholder="例如：5% 步长 8 格 50% 底仓，对照买入持有与成本敏感性"
              onChange={(event) => setSaveNote(event.target.value)}
            />
          </label>
          <button type="button" className="btn btn-primary" disabled={saving} onClick={onSave}>
            {saving ? <span className="spinner small light" /> : null}
            {saving ? '保存中…' : '保存当前策略实验'}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">口径、局限与注意事项</div>
            <div className="panel-subtitle">
              网格不是稳赚策略：请重点看与买入持有的净值差、最大回撤、成交笔数与成本敏感性，并留意单边趋势与区间越界的影响。
            </div>
          </div>
        </div>
        <ul className="plain-list notes-list">
          {[...result.caveats, ...result.notes].map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        <div className="glossary-link-row attribution-glossary">
          <GlossaryLink id="grid-trading" label="网格交易" />
          <GlossaryLink id="turnover-cost" label="换手与交易成本" />
          <GlossaryLink id="range-stats" label="区间涨跌 / 最大回撤 / 年化收益" />
          <GlossaryLink id="provenance" label="数据溯源" />
          <GlossaryLink id="sharpe-calmar" label="夏普/卡玛比率" />
          <button
            type="button"
            className="link-btn"
            onClick={() => navigate('/learn/04-risk-and-return')}
          >
            <BookOpen size={12} /> 继续学习：风险与收益的度量
          </button>
        </div>
        <p className="footnote">
          数据版本 <code>{result.data.data_version}</code>；生成于{' '}
          {result.generated_at.slice(0, 19).replace('T', ' ')}。本页只做历史模拟，不预测股价，不构成投资建议。
        </p>
      </section>
    </>
  );
}
