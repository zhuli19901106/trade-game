import { useEffect, useMemo, useRef, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, FlaskConical, Play, RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { navigate } from '../../hooks/useHashRoute';
import type {
  ExperimentSaveResponse,
  FactorCorrelationResponse,
  FactorLabOverview,
  FactorSubsetSummary,
  FactorTestResponse,
  FinancialDatasetStatus,
  ResearchDatasetStatus,
} from '../../types';
import { EChart } from '../EChart';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';
import { CHART_COLORS } from '../../lib/format';

const COST_OPTIONS = [0, 5, 10, 20, 30];
const GROUP_OPTIONS = [3, 5, 10];
const YEAR_OPTIONS = [1, 2, 3];
const MODE_LABELS: Record<'single' | 'composite' | 'correlation', string> = {
  single: '单因子检验',
  composite: '多因子合成',
  correlation: '因子相关性',
};
const NEUTRALIZE_OPTIONS: Array<{ value: string[]; label: string }> = [
  { value: [], label: '不中性化' },
  { value: ['size'], label: '市值' },
  { value: ['industry'], label: '行业' },
  { value: ['size', 'industry'], label: '市值+行业' },
];

function neutralizeKey(value: string[]): string {
  return [...value].sort().join(',');
}

function corrClass(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '';
  if (value >= 0.7) return 'corr-strong-pos';
  if (value >= 0.4) return 'corr-mid-pos';
  if (value <= -0.7) return 'corr-strong-neg';
  if (value <= -0.4) return 'corr-mid-neg';
  return '';
}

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

function sizeBasisText(basis: string): string {
  if (basis === 'full') return '历史成分并集';
  if (basis === 'demo') return '合成演示股票池';
  if (basis.startsWith('sample_')) return `等距抽样 ${basis.split('_')[1]} 只，不代表指数整体`;
  return basis;
}

const axisStyle = {
  axisLine: { lineStyle: { color: '#263043' } },
  axisTick: { show: false },
  axisLabel: { color: '#7c8aa0', fontSize: 10 },
};

interface Reading {
  label: string;
  text: string;
  tone: 'good' | 'warn' | 'muted';
}

function SubsetCard({
  label,
  summary,
  cardClass = '',
}: {
  label: string;
  summary: FactorSubsetSummary | null;
  cardClass?: string;
}) {
  if (!summary) {
    return (
      <div className={`peer-card ${cardClass}`}>
        <span className="peer-label">{label}</span>
        <span className="peer-value num">—</span>
        <span className="peer-sub">无有效调仓期</span>
      </div>
    );
  }
  return (
    <div className={`peer-card ${cardClass}`}>
      <span className="peer-label">{label}</span>
      <span className={`peer-value num ${summary.ic_mean != null ? (summary.ic_mean >= 0 ? 'up' : 'down') : ''}`}>
        {summary.ic_mean != null ? summary.ic_mean.toFixed(3) : '—'}{' '}
        <span className="factor-t-small muted">IC 均值 · t {ratio(summary.ic_t)}</span>
      </span>
      <span className="peer-sub">
        多空成本后年化 {signedPct(summary.ls_net_annualized)} · 最高组 {signedPct(summary.top_net_annualized)} ·{' '}
        {summary.periods} 期（{summary.start} ~ {summary.end}）
      </span>
    </div>
  );
}

export function FactorLabPanel() {
  const overview = useApi(() => api.get<FactorLabOverview>('/api/lab/factors'), []);
  const [universe, setUniverse] = useState('');
  const [mode, setMode] = useState<'single' | 'composite' | 'correlation'>('single');
  const [factorId, setFactorId] = useState('mom_60_5');
  const [selectedFactors, setSelectedFactors] = useState<string[]>(['mom_60_5', 'rev_5']);
  const [weightMode, setWeightMode] = useState<'equal' | 'custom' | 'ic'>('equal');
  const [icLookback, setIcLookback] = useState(6);
  const [factorWeights, setFactorWeights] = useState<Record<string, number>>({});
  const [orthogonalize, setOrthogonalize] = useState(false);
  const [neutralize, setNeutralize] = useState<string[]>([]);
  const [rebalance, setRebalance] = useState(20);
  const [groups, setGroups] = useState(5);
  const [costBps, setCostBps] = useState(10);
  const [years, setYears] = useState(2);
  const [status, setStatus] = useState<ResearchDatasetStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [pollKey, setPollKey] = useState(0);
  const [building, setBuilding] = useState(false);
  const [result, setResult] = useState<FactorTestResponse | null>(null);
  const [corrResult, setCorrResult] = useState<FactorCorrelationResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveTitle, setSaveTitle] = useState('');
  const [saveNote, setSaveNote] = useState('');
  const [saveInfo, setSaveInfo] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [financialStatus, setFinancialStatus] = useState<FinancialDatasetStatus | null>(null);
  const [financialError, setFinancialError] = useState<string | null>(null);
  const [buildingFinancial, setBuildingFinancial] = useState(false);
  const [financialPollKey, setFinancialPollKey] = useState(0);
  const initializedRef = useRef(false);

  const data = overview.data;
  const universes = useMemo(
    () =>
      (data?.universes ?? []).filter((item) => data?.demo_mode || !item.demo_only),
    [data],
  );
  const selectedUniverse = universes.find((item) => item.id === universe) ?? null;
  const selectedFactor = data?.factors.find((item) => item.id === factorId) ?? null;
  const maxFactors = mode === 'composite' ? 6 : 10;
  const selectedFactorDefs = useMemo(
    () =>
      selectedFactors
        .map((id) => data?.factors.find((item) => item.id === id))
        .filter((item): item is NonNullable<typeof item> => Boolean(item)),
    [selectedFactors, data],
  );
  const needsFinancials =
    mode === 'single'
      ? Boolean(selectedFactor?.requires_financials)
      : selectedFactorDefs.some((item) => item.requires_financials);
  const panelReady = status?.state === 'ready' && Boolean(status.meta);
  const financialReady = financialStatus?.state === 'ready' && Boolean(financialStatus.meta);
  const factorSelectionReady = mode === 'single' || selectedFactors.length >= 2;
  const compositeWeightValues = selectedFactors.map((id) => factorWeights[id] ?? 1);
  const compositeWeightsEqual = compositeWeightValues.every((value) => Math.abs(value - 1) < 1e-9);
  const compositeWeightSum = compositeWeightValues.reduce((sum, value) => sum + value, 0);
  const weightsKey = selectedFactors.map((id) => `${id}:${factorWeights[id] ?? 1}`).join('|');

  function toggleFactor(id: string) {
    setSelectedFactors((prev) => {
      if (prev.includes(id)) return prev.filter((item) => item !== id);
      if (prev.length >= maxFactors) return prev;
      return [...prev, id];
    });
  }

  useEffect(() => {
    if (!data || initializedRef.current) return;
    initializedRef.current = true;
    if (data.demo_mode) {
      setUniverse('demo');
      return;
    }
    const ready = data.universes.find((item) => !item.demo_only && item.built);
    const pick = ready ?? data.universes.find((item) => item.id === 'hs300_sample');
    if (pick) setUniverse(pick.id);
  }, [data]);

  useEffect(() => {
    if (!universe) return;
    let cancelled = false;
    let timer: number | undefined;
    setStatus(null);
    setStatusError(null);
    setResult(null);
    setCorrResult(null);
    setRunError(null);
    const check = async () => {
      try {
        const response = await api.get<ResearchDatasetStatus>(
          `/api/lab/research/dataset/status?universe=${encodeURIComponent(universe)}`,
        );
        if (cancelled) return;
        setStatus(response);
        if (response.meta?.years) setYears(Math.min(5, Math.max(1, response.meta.years)));
        if (response.state === 'building') {
          timer = window.setTimeout(() => void check(), 1200);
        }
      } catch (err) {
        if (!cancelled) setStatusError(err instanceof Error ? err.message : String(err));
      }
    };
    void check();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [universe, pollKey]);

  useEffect(() => {
    if (!universe || !needsFinancials) {
      setFinancialStatus(null);
      setFinancialError(null);
      return;
    }
    let cancelled = false;
    let timer: number | undefined;
    setFinancialError(null);
    const check = async () => {
      try {
        const response = await api.get<FinancialDatasetStatus>(
          `/api/lab/research/financials/status?universe=${encodeURIComponent(universe)}`,
        );
        if (cancelled) return;
        setFinancialStatus(response);
        if (response.state === 'building') {
          timer = window.setTimeout(() => void check(), 1200);
        }
      } catch (err) {
        if (!cancelled) setFinancialError(err instanceof Error ? err.message : String(err));
      }
    };
    void check();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [universe, needsFinancials, financialPollKey]);

  useEffect(() => {
    setFinancialStatus(null);
    setFinancialError(null);
  }, [universe]);

  useEffect(() => {
    setResult(null);
    setCorrResult(null);
    setRunError(null);
    setSaveInfo(null);
    setSaveError(null);
  }, [mode, factorId, selectedFactors, weightsKey, weightMode, icLookback, orthogonalize, neutralize, rebalance, groups, costBps]);

  async function buildFinancials() {
    if (buildingFinancial || !universe) return;
    setBuildingFinancial(true);
    setFinancialError(null);
    setRunError(null);
    try {
      const response = await api.post<FinancialDatasetStatus>(
        '/api/lab/research/financials/build',
        { universe },
      );
      setFinancialStatus(response);
      if (response.state === 'building') setFinancialPollKey((key) => key + 1);
    } catch (err) {
      setFinancialError(err instanceof Error ? err.message : String(err));
    } finally {
      setBuildingFinancial(false);
    }
  }

  async function saveExperiment() {
    if (!result || saving) return;
    setSaving(true);
    setSaveError(null);
    setSaveInfo(null);
    try {
      const endpoint =
        result.factor.id === 'composite'
          ? '/api/lab/experiments/composite'
          : '/api/lab/experiments/factor';
      const savedNeutralize = result.params.neutralize ?? neutralize;
      const payload =
        result.factor.id === 'composite'
          ? {
              universe,
              factors: result.composite?.components.map((item) => item.id) ?? selectedFactors,
              rebalance_days: result.params.rebalance_days,
              groups: result.params.groups,
              cost_bps: result.params.cost_bps,
              risk_free_rate: result.params.risk_free_rate,
              neutralize: savedNeutralize,
              weights:
                result.composite && result.composite.weights_mode === 'custom'
                  ? (result.composite.raw_weights ??
                    result.composite.components.map((item) => item.weight))
                  : undefined,
              weight_mode: result.composite?.weights_mode,
              ic_lookback_periods: result.composite?.ic_lookback_periods ?? icLookback,
              orthogonalize: Boolean(result.composite?.orthogonalize),
              include_validation: true,
              title: saveTitle.trim() || undefined,
              note: saveNote.trim() || undefined,
            }
          : {
              universe,
              factor: factorId,
              rebalance_days: result.params.rebalance_days,
              groups: result.params.groups,
              cost_bps: result.params.cost_bps,
              risk_free_rate: result.params.risk_free_rate,
              neutralize: savedNeutralize,
              include_validation: true,
              title: saveTitle.trim() || undefined,
              note: saveNote.trim() || undefined,
            };
      const response = await api.post<ExperimentSaveResponse>(endpoint, payload);
      setSaveInfo(`已保存到实验档案：${response.id}（${response.title}），可在「实验档案」页签查看/导出 Markdown。`);
      setSaveNote('');
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  async function buildDataset() {
    if (building || !universe) return;
    setBuilding(true);
    setStatusError(null);
    setRunError(null);
    try {
      const response = await api.post<ResearchDatasetStatus>(
        '/api/lab/research/dataset/build',
        { universe, years },
      );
      setStatus(response);
      if (response.meta?.years) setYears(response.meta.years);
      if (response.state === 'building') setPollKey((key) => key + 1);
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : String(err));
    } finally {
      setBuilding(false);
    }
  }

  async function runFactor() {
    if (running || !universe || status?.state !== 'ready') return;
    if (needsFinancials && financialStatus?.state !== 'ready') return;
    if (mode !== 'single' && selectedFactors.length < 2) return;
    setRunning(true);
    setRunError(null);
    try {
      if (mode === 'correlation') {
        const response = await api.post<FactorCorrelationResponse>(
          '/api/lab/factors/correlation',
          { universe, factors: selectedFactors },
        );
        setCorrResult(response);
        setResult(null);
        return;
      }
      if (mode === 'composite') {
        const response = await api.post<FactorTestResponse>('/api/lab/factors/composite', {
          universe,
          factors: selectedFactors,
          weights: weightMode === 'custom' ? compositeWeightValues : undefined,
          weight_mode: weightMode,
          ic_lookback_periods: icLookback,
          orthogonalize,
          rebalance_days: rebalance,
          groups,
          cost_bps: costBps,
          risk_free_rate: 0.02,
          neutralize,
        });
        setResult(response);
        setCorrResult(null);
        return;
      }
      const response = await api.post<FactorTestResponse>('/api/lab/factors/test', {
        universe,
        factor: factorId,
        rebalance_days: rebalance,
        groups,
        cost_bps: costBps,
        risk_free_rate: 0.02,
        neutralize,
      });
      setResult(response);
      setCorrResult(null);
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }

  const groupOption = useMemo<EChartsOption | null>(() => {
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
      grid: { left: 46, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: result.groups.dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: result.groups.list.map((group, index) => ({
        name: group.label,
        type: 'line' as const,
        data: group.series,
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.7, color: CHART_COLORS[index % CHART_COLORS.length] },
        itemStyle: { color: CHART_COLORS[index % CHART_COLORS.length] },
        emphasis: { focus: 'series' as const },
      })),
    };
  }, [result]);

  const longShortOption = useMemo<EChartsOption | null>(() => {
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
      grid: { left: 46, right: 16, top: 34, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? value.toFixed(3) : String(value ?? '—'),
      },
      xAxis: { type: 'category', data: result.long_short.dates, boundaryGap: false, ...axisStyle },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '多空 · 成本前',
          type: 'line' as const,
          data: result.long_short.gross,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.4, type: 'dashed' as const, color: '#94a3b8' },
          itemStyle: { color: '#94a3b8' },
          emphasis: { focus: 'series' as const },
        },
        {
          name: `多空 · 成本后（单边 ${result.params.cost_bps} bps）`,
          type: 'line' as const,
          data: result.long_short.net,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
          emphasis: { focus: 'series' as const },
        },
      ],
    };
  }, [result]);

  const icOption = useMemo<EChartsOption | null>(() => {
    if (!result) return null;
    const values = result.periods.map((period) => {
      const value = period.rank_ic ?? 0;
      return {
        value,
        itemStyle: { color: value >= 0 ? '#f5484a' : '#16c784' },
      };
    });
    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 46, right: 16, top: 18, bottom: 42 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const index = list?.[0]?.dataIndex ?? 0;
          const period = result.periods[index];
          if (!period) return '';
          return `${period.signal_date} → ${period.exit_date}<br/>RankIC：${
            period.rank_ic != null ? period.rank_ic.toFixed(3) : '—'
          } · 股票数 ${period.n}<br/>多空（成本前）：${signedPct(period.long_short_gross)}`;
        },
      },
      xAxis: {
        type: 'category',
        data: result.periods.map((period) => period.signal_date),
        ...axisStyle,
        axisLabel: { ...axisStyle.axisLabel, rotate: 35 },
      },
      yAxis: {
        type: 'value',
        axisLabel: { ...axisStyle.axisLabel, formatter: (value: string | number) => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: 'RankIC',
          type: 'bar' as const,
          data: values,
          barMaxWidth: 14,
          markLine: {
            silent: true,
            symbol: 'none' as const,
            lineStyle: { color: '#64748b', type: 'dashed' as const },
            label: { show: false },
            data: [{ yAxis: 0 }],
          },
        },
      ],
    };
  }, [result]);

  const readings = useMemo<Reading[]>(() => {
    if (!result) return [];
    const out: Reading[] = [];
    const ic = result.ic;
    if (ic.mean == null) {
      out.push({ label: 'IC 读数', text: 'RankIC 样本不足，无法判断。', tone: 'warn' });
    } else {
      const t = ic.t_stat;
      const sigText =
        t == null
          ? 't 值无法计算（IC 无波动）'
          : Math.abs(t) >= 1.96
            ? `t = ${t.toFixed(2)}（|t| ≥ 1.96）：统计上偏离 0，但仍是样本内结果，需样本外与分年度验证`
            : `t = ${t.toFixed(2)}（|t| < 1.96）：在常规 5% 水平下与 0 无法区分，样本内看不到稳定预测力`;
      out.push({
        label: 'IC 读数',
        text: `RankIC 均值 ${ic.mean.toFixed(3)}（${ic.n_periods} 期，标准差 ${
          ic.std != null ? ic.std.toFixed(3) : '—'
        }，正值占比 ${
          ic.positive_ratio != null ? `${(ic.positive_ratio * 100).toFixed(0)}%` : '—'
        }）；${sigText}。`,
        tone: t != null && Math.abs(t) >= 1.96 ? 'good' : 'warn',
      });
    }
    const groupsList = result.groups.list;
    const anns = groupsList.map((g) => g.metrics.annualized_return ?? 0);
    const strictlyIncreasing = anns.every((value, index) => index === 0 || value > anns[index - 1]);
    out.push({
      label: '分组单调性',
      text: `成本前年化：${groupsList
        .map((g) => `${g.label.split('（')[0]} ${signedPct(g.metrics.annualized_return)}`)
        .join(' → ')}；${
        strictlyIncreasing
          ? '分组收益严格递增（高因子组最高）'
          : '并非逐组严格递增——因子与收益的关系可能存在噪声、非单调或集中在少数极端组'
      }。`,
      tone: strictlyIncreasing ? 'good' : 'muted',
    });
    const ls = result.long_short;
    out.push({
      label: '多空与成本',
      text: `多空年化：成本前 ${signedPct(ls.metrics_gross.annualized_return)} → 单边 ${
        result.params.cost_bps
      } bps 成本后 ${signedPct(ls.metrics_net.annualized_return)}（最大回撤 ${
        ls.metrics_net.max_drawdown != null ? plainPct(ls.metrics_net.max_drawdown) : '—'
      }）；平均最高组换手 ${
        result.turnover.average_top != null
          ? `${(result.turnover.average_top * 100).toFixed(0)}%`
          : '—'
      }。多空不是可直接买入的产品，且未计冲击成本与容量约束。`,
      tone: 'muted',
    });
    out.push({
      label: '样本与多重检验',
      text: `样本：${result.dataset.start} ~ ${result.dataset.end}，共 ${result.n_periods} 期（每 ${
        result.params.rebalance_days
      } 个交易日调仓）；股票池：${result.dataset.universe_label}（${
        result.dataset.actual_size
      } 只，${sizeBasisText(result.dataset.size_basis)}）。如尝试过多个因子、参数或区间，当前结果存在多重检验与过拟合偏差，不能当作未来收益预期。`,
      tone: 'muted',
    });
    const validation = result.validation;
    if (validation?.enabled) {
      const holdout = validation.holdout;
      const wf = validation.walk_forward;
      if (holdout.available && holdout.oos_summary) {
        const ins = holdout.is_summary;
        const oos = holdout.oos_summary;
        out.push({
          label: '样本外检验',
          text: `样本内外切分（${holdout.split_date} 之后为样本外）：尝试 ${holdout.trial_count} 组调仓周期，按样本内 ICIR 选出 ${holdout.best_rebalance_days} 日——样本内 IC ${ins?.ic_mean?.toFixed(3) ?? '—'}（t ${ins?.ic_t ?? '—'}）→ 样本外 IC ${oos.ic_mean?.toFixed(3) ?? '—'}（t ${oos.ic_t ?? '—'}，${oos.periods} 期）；多空成本后年化 ${signedPct(ins?.ls_net_annualized)} → ${signedPct(oos.ls_net_annualized)}。${
            oos.ls_net_annualized != null && oos.ls_net_annualized <= 0
              ? '样本外多空转负，参数选择没有带来稳定收益。'
              : ''
          }`,
          tone:
            oos.ls_net_annualized != null && oos.ls_net_annualized > 0 && (oos.ic_mean ?? 0) > 0
              ? 'good'
              : 'warn',
        });
      } else {
        out.push({
          label: '样本外检验',
          text: '样本内外切分不可用（样本期数过少或因子无横截面差异），不能判断该因子在样本外是否延续。',
          tone: 'warn',
        });
      }
      if (wf.available && wf.oos_aggregate) {
        const agg = wf.oos_aggregate;
        out.push({
          label: '滚动前推',
          text: `初始训练段 + ${wf.folds} 折滚动样本外（共评估 ${wf.total_attempts} 次参数）：汇总样本外 IC 均值 ${
            agg.ic_mean != null ? agg.ic_mean.toFixed(3) : '—'
          }（t ${agg.ic_t ?? '—'}，${agg.periods} 期，平均调仓周期 ${agg.average_rebalance_days ?? '—'} 日），多空成本后年化 ${signedPct(
            agg.ls_net_annualized,
          )}。`,
          tone: (agg.ls_net_annualized ?? -1) > 0 && (agg.ic_mean ?? -1) > 0 ? 'good' : 'warn',
        });
      } else {
        out.push({
          label: '滚动前推',
          text: wf.message || '滚动前推不可用（有效交易日或调仓期不足）。',
          tone: 'warn',
        });
      }
    }
    return out;
  }, [result]);

  const isBuilding = status?.state === 'building';
  const ready = status?.state === 'ready' && Boolean(status.meta);

  return (
    <div className="lab-layout factor-layout">
      <aside className="panel lab-config factor-config">
        <div className="panel-header">
          <div>
            <div className="panel-title">
              <FlaskConical size={15} className="accent-icon" />
              因子检验设置
            </div>
            <div className="panel-subtitle">股票池 → 因子 → IC / 分组 / 多空 / 成本</div>
          </div>
        </div>

        {overview.loading && !data && <LoadingState text="加载因子与方法说明…" compact />}
        {overview.error && !data && (
          <ErrorState message={overview.error} onRetry={overview.reload} />
        )}

        {data && (
          <>
            <div>
              <div className="field-label">研究模式</div>
              <div className="seg seg-wrap factor-mode-seg" role="group" aria-label="研究模式">
                {(['single', 'composite', 'correlation'] as const).map((item) => (
                  <button
                    type="button"
                    key={item}
                    className={mode === item ? 'active' : ''}
                    onClick={() => setMode(item)}
                  >
                    {MODE_LABELS[item]}
                  </button>
                ))}
              </div>
              <p className="footnote">
                {mode === 'single'
                  ? '单因子：看一个因子在横截面上的 IC、分组与多空。'
                  : mode === 'composite'
                    ? '多因子合成：2–6 个因子先做横截面 rank 标准化，再等权合成为一个得分，检验流程与单因子一致。'
                    : '因子相关性：看 2–10 个因子每日横截面秩相关的平均值，识别重复暴露；不涉及调仓与成本。'}
              </p>
            </div>
            <div>
              <div className="field-label">股票池（研究面板）</div>
              <select
                className="input select-input factor-universe-select"
                value={universe}
                aria-label="因子检验股票池"
                onChange={(event) => setUniverse(event.target.value)}
              >
                {universes.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                    {item.built ? ' · 已构建' : ''}
                  </option>
                ))}
              </select>
              {selectedUniverse && (
                <p className="footnote factor-universe-desc">{selectedUniverse.description}</p>
              )}
            </div>

            <div className="factor-dataset-box">
              {statusError && <div className="error-text small-text">{statusError}</div>}
              {!status && !statusError && <div className="muted small-text">读取数据集状态…</div>}
              {status && status.state === 'idle' && (
                <>
                  <div className="muted small-text">
                    尚未构建该股票池的研究面板。构建会读取历史指数成分快照并下载后复权日线；抽样 30 只约需 2–3 分钟，完整沪深300/中证500 首次约需 15–30 分钟（逐只约 3–4 秒），期间可离开页面稍后回来。
                  </div>
                  <div className="factor-build-row">
                    <label className="small-text muted">
                      年限
                      <select
                        className="input select-input factor-years-select"
                        value={years}
                        aria-label="数据集年限"
                        onChange={(event) => setYears(Number(event.target.value))}
                      >
                        {YEAR_OPTIONS.map((value) => (
                          <option key={value} value={value}>
                            {value} 年
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      disabled={building}
                      onClick={() => void buildDataset()}
                    >
                      {building ? <span className="spinner small light" /> : <RefreshCw size={12} />}
                      {building ? '提交中…' : '构建数据集'}
                    </button>
                  </div>
                </>
              )}
              {status && status.state === 'building' && (
                <>
                  <div className="factor-progress" aria-label="构建进度">
                    <div
                      className="factor-progress-bar"
                      style={{
                        width:
                          status.total > 0
                            ? `${Math.min(100, Math.round((status.progress / status.total) * 100))}%`
                            : '35%',
                      }}
                    />
                  </div>
                  <div className="muted small-text">
                    {status.message}
                    {status.total > 0 ? `（${status.progress}/${status.total}）` : ''}
                  </div>
                  <div className="footnote">
                    后台构建中，页面每 1.2 秒自动刷新进度；可先切到其他页签，稍后回来继续。
                  </div>
                </>
              )}
              {status && status.state === 'ready' && status.meta && (
                <>
                  <div className="factor-dataset-head">
                    <span className="badge badge-live">数据集已就绪</span>
                    <SourceBadge
                      isDemo={status.meta.is_demo}
                      sourceLabel={status.meta.source_label}
                    />
                  </div>
                  <div className="factor-meta-grid">
                    <span>区间</span>
                    <b className="num">
                      {status.meta.start} ~ {status.meta.end}
                    </b>
                    <span>交易日</span>
                    <b className="num">{status.meta.trade_days}</b>
                    <span>股票数</span>
                    <b className="num">
                      {status.meta.actual_size} 只（{sizeBasisText(status.meta.size_basis)}）
                    </b>
                    <span>成分快照</span>
                    <b className="num">
                      {status.meta.snapshots?.length ?? 0} 个（每约 {status.meta.snapshot_step_days} 交易日）
                    </b>
                    <span>价格口径</span>
                    <b>{status.meta.price_adjust === 'hfq' ? '后复权日线' : status.meta.price_adjust}</b>
                    <span>构建时间</span>
                    <b className="num">{status.meta.built_at.slice(0, 19).replace('T', ' ')}</b>
                  </div>
                  {status.meta.size_basis.startsWith('sample_') && (
                    <div className="banner banner-warn compact-banner">
                      当前为抽样股票池（{sizeBasisText(status.meta.size_basis)}）：IC、分组与多空结果仅用于快速体验，不代表沪深300整体。
                    </div>
                  )}
                  {status.meta.is_demo && (
                    <div className="banner banner-warn compact-banner">
                      当前为演示数据（合成行情）：因子结果仅用于走通流程，不代表任何真实市场规律。
                    </div>
                  )}
                  <div className="factor-build-row">
                    <label className="small-text muted">
                      年限
                      <select
                        className="input select-input factor-years-select"
                        value={years}
                        aria-label="重建数据集年限"
                        onChange={(event) => setYears(Number(event.target.value))}
                      >
                        {YEAR_OPTIONS.map((value) => (
                          <option key={value} value={value}>
                            {value} 年
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void buildDataset()}
                    >
                      <RefreshCw size={12} />
                      按所选年限重建
                    </button>
                  </div>
                </>
              )}
              {status && status.state === 'error' && (
                <>
                  <div className="error-text small-text">构建失败：{status.message}</div>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={building}
                    onClick={() => void buildDataset()}
                  >
                    <RefreshCw size={12} />
                    重试构建
                  </button>
                </>
              )}
            </div>

            {selectedFactor && mode === 'single' && (
              <div>
                <div className="field-label">选择因子（值越大 = 预期收益越高）</div>
                <div className="factor-card-list" role="radiogroup" aria-label="选择因子">
                  {data.factors.map((factor) => (
                    <button
                      type="button"
                      key={factor.id}
                      role="radio"
                      aria-checked={factor.id === factorId}
                      className={`factor-card ${factor.id === factorId ? 'selected' : ''}`}
                      onClick={() => setFactorId(factor.id)}
                    >
                      <span className="factor-card-head">
                        <strong>{factor.name}</strong>
                        <span className={`badge ${factor.requires_financials ? 'badge-warn' : 'badge-muted'}`}>
                          {factor.category}
                          {factor.requires_financials ? ' · 需财务' : ''}
                        </span>
                      </span>
                      <code className="factor-card-formula">{factor.formula}</code>
                      <span className="factor-card-summary">{factor.summary}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {mode !== 'single' && (
              <div>
                <div className="field-label">
                  {mode === 'composite'
                    ? `选择成分因子（2–${maxFactors} 个，值越大 = 预期收益越高）`
                    : `选择要比较的因子（2–${maxFactors} 个）`}
                  <span className="muted small-text"> · 已选 {selectedFactors.length}</span>
                </div>
                <div className="factor-select-actions">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      setSelectedFactors(data.factors.slice(0, maxFactors).map((item) => item.id))
                    }
                  >
                    全选
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setSelectedFactors([])}
                  >
                    清空
                  </button>
                  {mode === 'composite' && selectedFactors.length >= 2 && weightMode === 'equal' && (
                    <span className="muted small-text">
                      等权：每只 {((100 / selectedFactors.length)).toFixed(1)}%
                    </span>
                  )}
                </div>
                <div
                  className="factor-card-list factor-card-list-compact"
                  role="group"
                  aria-label="多选因子"
                >
                  {data.factors.map((factor) => {
                    const chosen = selectedFactors.includes(factor.id);
                    const maxed = !chosen && selectedFactors.length >= maxFactors;
                    return (
                      <button
                        type="button"
                        key={factor.id}
                        aria-pressed={chosen}
                        className={`factor-card factor-card-compact ${chosen ? 'selected' : ''}`}
                        disabled={maxed}
                        onClick={() => toggleFactor(factor.id)}
                      >
                        <span className="factor-card-head">
                          <strong>
                            <span className="factor-check">{chosen ? '✓' : '+'}</span>
                            {factor.name}
                          </strong>
                          <span
                            className={`badge ${factor.requires_financials ? 'badge-warn' : 'badge-muted'}`}
                          >
                            {factor.category}
                            {factor.requires_financials ? ' · 需财务' : ''}
                          </span>
                        </span>
                        <span className="factor-card-summary">{factor.summary}</span>
                      </button>
                    );
                  })}
                </div>
                {selectedFactors.length < 2 && (
                  <p className="footnote">至少选择 2 个因子；达到上限后需先取消已选因子才能继续添加。</p>
                )}
              </div>
            )}

            {mode === 'composite' && selectedFactors.length >= 2 && (
              <div>
                <div className="field-label">加权方式</div>
                <div className="seg seg-wrap" role="group" aria-label="加权方式">
                  {([
                    ['equal', '等权'],
                    ['custom', '自定义权重'],
                    ['ic', 'IC 加权'],
                  ] as const).map(([value, label]) => (
                    <button
                      type="button"
                      key={value}
                      className={weightMode === value ? 'active' : ''}
                      onClick={() => setWeightMode(value)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                {weightMode === 'equal' && (
                  <p className="footnote">
                    等权：每个成分权重相同（1/N），最透明，但高相关成分会变相叠加同一类暴露。
                  </p>
                )}
                {weightMode === 'custom' && (
                  <>
                    <div className="field-label composite-orth-label">
                      成分权重（自动归一化为 100%）
                      <span className="muted small-text"> · {compositeWeightsEqual ? '全 1 按等权' : '自定义'}</span>
                    </div>
                    <div className="composite-weight-list">
                      {selectedFactors.map((id, index) => {
                        const def = data.factors.find((item) => item.id === id);
                        const raw = factorWeights[id] ?? 1;
                        const share = compositeWeightSum > 0 ? (raw / compositeWeightSum) * 100 : 0;
                        return (
                          <label className="composite-weight-row" key={id}>
                            <span className="composite-weight-index num">{index + 1}</span>
                            <span className="composite-weight-name">{def?.name ?? id}</span>
                            <input
                              type="number"
                              className="input composite-weight-input num"
                              min={0.1}
                              step={0.1}
                              value={raw}
                              aria-label={`${def?.name ?? id} 权重`}
                              onChange={(event) => {
                                const next = Number(event.target.value);
                                setFactorWeights((prev) => ({
                                  ...prev,
                                  [id]: Number.isFinite(next) && next > 0 ? next : 1,
                                }));
                              }}
                            />
                            <span className="composite-weight-share num muted small-text">
                              {share.toFixed(1)}%
                            </span>
                          </label>
                        );
                      })}
                    </div>
                    <div className="composite-weight-actions">
                      <button type="button" className="btn btn-sm" onClick={() => setFactorWeights({})}>
                        恢复等权
                      </button>
                      <span className="muted small-text">权重只影响合成得分；全部为 1 时按等权处理。</span>
                    </div>
                  </>
                )}
                {weightMode === 'ic' && (
                  <>
                    <div className="field-label composite-orth-label">IC 回看期数（已实现调仓期）</div>
                    <div className="seg" role="group" aria-label="IC 回看期数">
                      {[3, 6, 12].map((value) => (
                        <button
                          type="button"
                          key={value}
                          className={icLookback === value ? 'active' : ''}
                          onClick={() => setIcLookback(value)}
                        >
                          近 {value} 期
                        </button>
                      ))}
                    </div>
                    <p className="footnote">
                      IC 加权：每个信号日只用 exit_date ≤ 信号日的已实现成分 RankIC，取最近 N 期均值、负值截断为 0 后归一；任一成分不足 3 期（预热期）或合计 ≤0 时退回等权。权重随期漂移，历史 IC 不预示未来，IC 加权同样可能过拟合或失效——务必结合样本外验证一起读。
                    </p>
                  </>
                )}
                <div className="field-label composite-orth-label">正交化（按成分选择顺序）</div>
                <div className="seg" role="group" aria-label="正交化">
                  <button
                    type="button"
                    className={!orthogonalize ? 'active' : ''}
                    onClick={() => setOrthogonalize(false)}
                  >
                    不正交化
                  </button>
                  <button
                    type="button"
                    className={orthogonalize ? 'active' : ''}
                    onClick={() => setOrthogonalize(true)}
                  >
                    顺序正交化
                  </button>
                </div>
                <p className="footnote">
                  顺序正交化：后面的因子对前面已正交化的成分做每日横截面 OLS 取残差，降低重复暴露；顺序不同结果可能略有差异，不保证提升样本外表现。
                </p>
              </div>
            )}

            {needsFinancials && (
              <div>
                <div className="field-label">PIT 财务数据（价值 / 质量因子需要）</div>
                <div className="factor-dataset-box">
                  {financialError && <div className="error-text small-text">{financialError}</div>}
                  {!financialStatus && !financialError && (
                    <div className="muted small-text">读取 PIT 财务数据状态…</div>
                  )}
                  {financialStatus && financialStatus.state === 'idle' && (
                    <>
                      <div className="muted small-text">
                        尚未构建 PIT 财务面板：按 BaoStock 季度/年度指标（profit/growth）逐只读取并按公告日 pub_date
                        对齐。抽样 30 只约需 3–5 分钟，完整沪深300 约 30–60 分钟；后台构建，可离开页面稍后回来。
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        disabled={buildingFinancial || !panelReady}
                        onClick={() => void buildFinancials()}
                      >
                        {buildingFinancial ? (
                          <span className="spinner small light" />
                        ) : (
                          <RefreshCw size={12} />
                        )}
                        {buildingFinancial
                          ? '提交中…'
                          : panelReady
                            ? '构建 PIT 财务数据'
                            : '请先构建研究数据集'}
                      </button>
                    </>
                  )}
                  {financialStatus && financialStatus.state === 'building' && (
                    <>
                      <div className="factor-progress" aria-label="财务数据构建进度">
                        <div
                          className="factor-progress-bar"
                          style={{
                            width:
                              financialStatus.total > 0
                                ? `${Math.min(100, Math.round((financialStatus.progress / financialStatus.total) * 100))}%`
                                : '35%',
                          }}
                        />
                      </div>
                      <div className="muted small-text">
                        {financialStatus.message}
                        {financialStatus.total > 0
                          ? `（${financialStatus.progress}/${financialStatus.total}）`
                          : ''}
                      </div>
                      <div className="footnote">后台构建中，页面每 1.2 秒刷新进度；已抓取的股票财务会缓存复用。</div>
                    </>
                  )}
                  {financialStatus && financialStatus.state === 'ready' && financialStatus.meta && (
                    <>
                      <div className="factor-dataset-head">
                        <span className="badge badge-live">财务数据已就绪</span>
                        <SourceBadge
                          isDemo={Boolean(financialStatus.meta.is_demo)}
                          sourceLabel={financialStatus.meta.source_label || 'PIT 财务'}
                        />
                      </div>
                      <div className="factor-meta-grid">
                        <span>覆盖股票</span>
                        <b className="num">
                          {financialStatus.meta.symbols_covered} / {financialStatus.meta.symbols_total} 只
                        </b>
                        <span>报告期</span>
                        <b className="num">
                          {(financialStatus.meta.quarters ?? []).length} 个季度（{(financialStatus.meta.quarters ?? []).slice(0, 4).join('、')}
                          {(financialStatus.meta.quarters ?? []).length > 4 ? '…' : ''}）
                        </b>
                        <span>财务记录</span>
                        <b className="num">{financialStatus.meta.rows} 行（按 pub_date 对齐）</b>
                        <span>构建时间</span>
                        <b className="num">
                          {(financialStatus.meta.built_at || '').slice(0, 19).replace('T', ' ')}
                        </b>
                      </div>
                      {financialStatus.meta.is_demo && (
                        <div className="banner banner-warn compact-banner">
                          当前 PIT 财务为演示数据（合成 EPS/ROE/净利润）：仅用于走通价值/质量因子流程，与股价无真实关系。
                        </div>
                      )}
                    </>
                  )}
                  {financialStatus && financialStatus.state === 'error' && (
                    <>
                      <div className="error-text small-text">财务数据构建失败：{financialStatus.message}</div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={buildingFinancial || !panelReady}
                        onClick={() => void buildFinancials()}
                      >
                        <RefreshCw size={12} />
                        重试
                      </button>
                    </>
                  )}
                </div>
              </div>
            )}

            {mode !== 'correlation' && (
              <div>
                <div className="field-label">中性化（可选）</div>
                <div className="seg seg-wrap" role="group" aria-label="中性化">
                  {NEUTRALIZE_OPTIONS.map((option) => {
                    const active = neutralizeKey(neutralize) === neutralizeKey(option.value);
                    return (
                      <button
                        type="button"
                        key={option.label}
                        className={active ? 'active' : ''}
                        onClick={() => setNeutralize(option.value)}
                      >
                        {option.label}
                      </button>
                    );
                  })}
                </div>
                <p className="footnote">
                  {neutralize.length === 0
                    ? '不做中性化：因子得分保留行业与市值暴露。'
                    : neutralize.includes('industry')
                      ? '每日横截面把因子转为秩标准分，再对行业（证监会行业大类，少于 2 只并入其他）和/或 log 20 日均流通市值做 OLS 取残差；行业分类为 BaoStock 查询日静态快照，首次使用约需数秒至 1 分钟下载并缓存。'
                      : '每日横截面把因子转为秩标准分，再对 log 20 日均流通市值（成交额 ÷ 换手率近似）做 OLS 取残差并重新标准化；至少 10 只可用股票才回归。'}
                </p>
              </div>
            )}

            {mode !== 'correlation' && (
              <>
                <div>
                  <div className="field-label">调仓周期</div>
                  <div className="seg seg-wrap" role="group" aria-label="调仓周期">
                    {data.rebalance_options.map((value) => (
                      <button
                        type="button"
                        key={value}
                        className={rebalance === value ? 'active' : ''}
                        onClick={() => setRebalance(value)}
                      >
                        {value} 日
                      </button>
                    ))}
                  </div>
                </div>

                <div className="factor-params-row">
                  <div>
                    <div className="field-label">分组数</div>
                    <div className="seg" role="group" aria-label="分组数">
                      {GROUP_OPTIONS.map((value) => (
                        <button
                          type="button"
                          key={value}
                          className={groups === value ? 'active' : ''}
                          onClick={() => setGroups(value)}
                        >
                          {value} 组
                        </button>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="field-label">单边成本（bps）</div>
                    <div className="seg" role="group" aria-label="单边成本">
                      {COST_OPTIONS.map((value) => (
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
                  </div>
                </div>
              </>
            )}

            <button
              type="button"
              className="btn btn-primary btn-block"
              disabled={
                running || !ready || !factorSelectionReady || (needsFinancials && !financialReady)
              }
              onClick={() => void runFactor()}
            >
              {running ? <span className="spinner small light" /> : <Play size={14} />}
              {running
                ? mode === 'correlation'
                  ? '计算中…'
                  : mode === 'composite'
                    ? '合成计算中…'
                    : '检验中…'
                : !ready
                  ? '请先构建数据集'
                  : !factorSelectionReady
                    ? '请至少选择 2 个因子'
                    : needsFinancials && !financialReady
                      ? '请先构建 PIT 财务数据'
                      : mode === 'correlation'
                        ? '计算相关性矩阵'
                        : mode === 'composite'
                          ? '运行多因子合成'
                          : '运行因子检验'}
            </button>
            <p className="footnote">
              {mode === 'correlation'
                ? '相关性为横截面秩相关的均值，仅描述因子排序的重叠程度；重复暴露不是分散化。'
                : '因子检验仅描述历史样本内的横截面关系，不预测股价，不构成投资建议。无风险利率固定 2% 用于夏普比率。'}
            </p>
          </>
        )}
      </aside>

      <div className="lab-results factor-results">
        {!data && overview.loading && (
          <section className="panel">
            <LoadingState text="正在加载因子检验说明…" />
          </section>
        )}
        {runError && (
          <div className="banner banner-warn compact-banner">因子检验失败：{runError}</div>
        )}
        {running && !result && !corrResult && (
          <section className="panel">
            <LoadingState
              text={
                mode === 'correlation'
                  ? '正在计算各因子值并求横截面秩相关…'
                  : mode === 'composite'
                    ? '正在合成因子并计算 IC、分组与成本…'
                    : '正在计算因子值、IC、分组与成本…'
              }
            />
          </section>
        )}
        {!result && !corrResult && !running && (
          <section className="panel">
            <div className="panel-header">
              <div>
                <div className="panel-title">
                  {mode === 'correlation'
                    ? '因子相关性：先确认因子之间是否在说同一件事'
                    : mode === 'composite'
                      ? '多因子合成：把多个因子标准化后合成一个得分，再走同一套检验'
                      : '因子检验：先问“这个规律在横截面上是否存在”，再看能否交易'}
                </div>
                <div className="panel-subtitle">
                  {mode === 'correlation'
                    ? '选择 2–10 个因子后点击「计算相关性矩阵」：平均横截面秩相关 |ρ| ≥ 0.7 说明暴露明显重叠，等权合成前应先处理。'
                    : mode === 'composite'
                      ? '选择 2–6 个成分因子后点击「运行多因子合成」：各因子每日横截面 rank 标准化后等权合成（至少半数有效），再计算 IC、分组、多空与样本外验证。'
                      : '选择左侧股票池与因子后点击「运行因子检验」；结果会同时展示 IC、分组、多空、换手、成本与局限。'}
                </div>
              </div>
            </div>
            {data ? (
              <>
                <ul className="plain-list notes-list">
                  {data.methodology.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                <ul className="plain-list notes-list">
                  {data.notes.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                {!ready && status && (
                  <div className="muted small-text factor-wait-hint">
                    当前股票池数据集{isBuilding ? '正在构建中…' : '尚未构建'}，构建完成后即可运行因子检验。
                  </div>
                )}
              </>
            ) : (
              <EmptyState message="正在读取因子定义…" />
            )}
          </section>
        )}

        {corrResult && mode === 'correlation' && (
          <>
            <div className="result-meta">
              <div className="result-meta-text">
                <strong>因子相关性矩阵 · {corrResult.factors.length} 个因子</strong>
                <span className="muted">
                  {' '}
                  · {corrResult.start} ~ {corrResult.end} · {corrResult.dates_count} 个交易日 · 横截面平均
                  Spearman 秩相关
                </span>
              </div>
              <SourceBadge
                isDemo={corrResult.is_demo}
                sourceLabel={String(corrResult.dataset.source_label || '历史数据')}
              />
            </div>
            {corrResult.is_demo && (
              <div className="banner banner-warn compact-banner">
                当前为演示数据（合成行情/合成财务）下的因子相关性：仅用于走通流程，不代表真实市场中的因子关系。
              </div>
            )}
            {String(corrResult.dataset.size_basis || '').startsWith('sample_') && (
              <div className="banner banner-warn compact-banner">
                当前股票池为抽样（{sizeBasisText(String(corrResult.dataset.size_basis))}
                ）：相关性可能与小样本噪声混杂，不代表指数整体。
              </div>
            )}
            {corrResult.financials && (
              <div className="footnote">
                财务数据版本：<code>{corrResult.financials.dataset_id}</code> ·{' '}
                {corrResult.financials.symbols_covered} 只 · {corrResult.financials.rows} 行 · 按公告日 pub_date 对齐
                {corrResult.financials.is_demo ? ' · 演示数据' : ''}
              </div>
            )}

            <div className="factor-stat-grid corr-stat-grid">
              <div className="peer-card">
                <span className="peer-label">因子数</span>
                <span className="peer-value num">{corrResult.factors.length}</span>
                <span className="peer-sub">
                  其中需 PIT 财务 {corrResult.factors.filter((item) => item.requires_financials).length} 个
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">交易日数</span>
                <span className="peer-value num">{corrResult.dates_count}</span>
                <span className="peer-sub">
                  {corrResult.start} ~ {corrResult.end}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">最大 |ρ|</span>
                <span className={`peer-value num ${corrResult.max_abs_corr != null && corrResult.max_abs_corr >= 0.7 ? 'text-warn' : ''}`}>
                  {corrResult.max_abs_corr != null ? corrResult.max_abs_corr.toFixed(3) : '—'}
                </span>
                <span className="peer-sub">
                  {corrResult.max_abs_corr != null && corrResult.max_abs_corr >= 0.7
                    ? '≥ 0.7：存在明显暴露重叠'
                    : '未发现 ≥ 0.7 的强重叠'}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">高相关因子对（|ρ| ≥ 0.7）</span>
                <span className={`peer-value num ${corrResult.high_corr_pairs.length > 0 ? 'text-warn' : ''}`}>
                  {corrResult.high_corr_pairs.length}
                </span>
                <span className="peer-sub">
                  {corrResult.high_corr_pairs.length > 0
                    ? corrResult.high_corr_pairs
                        .map((item) => `${item.a} × ${item.b}（${item.corr?.toFixed(2)}）`)
                        .join('、')
                    : '共比较 ' + corrResult.pairs.length + ' 对因子'}
                </span>
              </div>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">因子相关性矩阵（横截面平均 Spearman 秩相关）</div>
                  <div className="panel-subtitle">
                    每个单元格是各交易日横截面秩相关的均值（仅统计双方均有值且至少 5 只股票的交易日）；红 = 正相关、绿 = 负相关，颜色越深 |ρ| 越大。
                  </div>
                </div>
              </div>
              <div className="table-scroll">
                <table className="data-table corr-matrix">
                  <thead>
                    <tr>
                      <th>因子</th>
                      {corrResult.factors.map((item) => (
                        <th key={item.id} className="align-right" title={item.name}>
                          <code>{item.id}</code>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {corrResult.matrix.map((row, i) => {
                      const rowFactor = corrResult.factors[i];
                      return (
                        <tr key={rowFactor.id}>
                          <td>
                            <span className="corr-row-name">{rowFactor.name}</span>
                            <code className="corr-row-id">{rowFactor.id}</code>
                          </td>
                          {row.map((value, j) => {
                            const colFactor = corrResult.factors[j];
                            return (
                              <td
                                key={colFactor.id}
                                className={`align-right num corr-cell ${
                                  i === j ? 'corr-diag' : corrClass(value)
                                }`}
                                title={`${rowFactor.name} × ${colFactor.name}：ρ = ${
                                  value != null ? value.toFixed(3) : '—'
                                }`}
                              >
                                {i === j ? '1' : value != null ? value.toFixed(2) : '—'}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="footnote">
                同一因子对角线恒为 1；|ρ| ≥ 0.7 表示排序高度重叠，|ρ| 在 0.4–0.7 为中度相关，&lt; 0.4 为低相关。负相关可能来自因子定义方向相反，不等于天然对冲。
              </p>
            </section>

            <div className="factor-table-grid">
              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">因子对明细（按 |ρ| 降序）</div>
                    <div className="panel-subtitle">
                      相关性高不等于因子无效，但等权合成会变相加重同一类暴露；可结合各因子单独的 IC 与样本外结果决定是否保留。
                    </div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table corr-pair-table">
                    <thead>
                      <tr>
                        <th>因子 A</th>
                        <th>因子 B</th>
                        <th className="align-right">平均 ρ</th>
                        <th className="align-right">有效交易日</th>
                        <th>解读</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...corrResult.pairs]
                        .sort((a, b) => Math.abs(b.corr ?? 0) - Math.abs(a.corr ?? 0))
                        .map((pair) => {
                          const abs = pair.corr != null ? Math.abs(pair.corr) : null;
                          return (
                            <tr key={`${pair.a}-${pair.b}`}>
                              <td>
                                {pair.a_name} <code className="corr-row-id">{pair.a}</code>
                              </td>
                              <td>
                                {pair.b_name} <code className="corr-row-id">{pair.b}</code>
                              </td>
                              <td
                                className={`align-right num ${
                                  pair.corr != null ? (pair.corr >= 0 ? 'up' : 'down') : ''
                                }`}
                              >
                                {pair.corr != null ? pair.corr.toFixed(3) : '—'}
                              </td>
                              <td className="align-right num">
                                {pair.days} / {corrResult.dates_count}
                              </td>
                              <td>
                                {abs == null ? (
                                  <span className="muted">—</span>
                                ) : abs >= 0.7 ? (
                                  <span className="badge badge-warn">高度重叠</span>
                                ) : abs >= 0.4 ? (
                                  <span className="badge badge-muted">中度相关</span>
                                ) : (
                                  <span className="badge badge-live">低相关</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">口径、局限与注意事项</div>
                    <div className="panel-subtitle">
                      相关性只回答“因子排序是否重叠”，不回答“因子是否有效”；有效性仍要看 IC、样本外与成本。
                    </div>
                  </div>
                </div>
                <ul className="plain-list notes-list">
                  {corrResult.caveats.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                  {corrResult.notes.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                <div className="glossary-link-row attribution-glossary">
                  <GlossaryLink id="factor" label="因子" />
                  <GlossaryLink id="rank-ic" label="RankIC 与 ICIR" />
                  <GlossaryLink id="provenance" label="数据溯源" />
                </div>
                <p className="footnote">
                  数据集版本 <code>{String(corrResult.dataset.dataset_id || '')}</code>；生成于{' '}
                  {corrResult.generated_at.slice(0, 19).replace('T', ' ')}。仅做历史描述统计，不构成投资建议。
                </p>
              </section>
            </div>
          </>
        )}

        {result && (
          <>
            <div className="result-meta">
              <div className="result-meta-text">
                <strong>
                  {result.factor.name} · {result.dataset.universe_label}
                </strong>
                <span className="muted">
                  {' '}
                  · {result.dataset.start} ~ {result.dataset.end} · {result.n_periods} 期 · 每{' '}
                  {result.params.rebalance_days} 交易日调仓 · {result.dataset.actual_size} 只股票 ·
                  成本 {result.params.cost_bps} bps
                </span>
              </div>
              <SourceBadge isDemo={result.is_demo} sourceLabel={result.dataset.source_label} />
            </div>
            {result.is_demo && (
              <div className="banner banner-warn compact-banner">
                当前为演示数据（合成行情）下的因子检验：所有 IC / 分组 / 多空数值仅用于流程教学，不代表真实市场规律，也不得用于判断因子有效性。
              </div>
            )}
            {result.dataset.size_basis.startsWith('sample_') && (
              <div className="banner banner-warn compact-banner">
                当前股票池为抽样（{sizeBasisText(result.dataset.size_basis)}）：结果仅用于体验因子分析流程，不能代表沪深300整体。
              </div>
            )}

            {result.composite && (
              <section className="panel factor-composite-box">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">
                      合成方式：{result.composite.normalization}；
                      {result.composite.weights_mode === 'equal'
                        ? '等权'
                        : result.composite.weights_mode === 'ic'
                          ? 'IC 加权'
                          : '自定义权重'}
                      ；{result.composite.orthogonalize ? '顺序正交化' : '未正交化'}（至少{' '}
                      {result.composite.min_factors} 个因子有效）
                    </div>
                    <div className="panel-subtitle">
                      {result.composite.missing_policy}；
                      {result.composite.weights_mode === 'ic'
                        ? `各成分权重为各调仓信号日权重的平均值：IC 加权按截至信号日已实现的前 ${
                            result.composite.ic_lookback_periods ?? '—'
                          } 期成分 RankIC 均值（至少 ${
                            result.composite.min_ic_periods ?? 3
                          } 期，负值截断为 0 后归一；预热期或全 ≤0 退回等权），未做权重优化求解。`
                        : '权重之和为 1，未做 IC 加权或优化求解。'}
                      {result.composite.orthogonalize
                        ? ` 已按选择顺序做横截面 OLS 正交化：${(result.composite.orthogonalize_order ?? []).join(' → ')}。`
                        : ' 未做正交化。'}
                      合成因子继承成分因子的全部数据与样本局限。
                      {result.factor.neutralize_label ? ` 合成后已做${result.factor.neutralize_label}（残差作为合成得分）。` : ''}
                    </div>
                  </div>
                </div>
                <div className="factor-composite-chips">
                  {result.composite.components.map((item) => (
                    <span className="factor-composite-chip" key={item.id}>
                      <strong>{item.name}</strong>
                      <code>{item.id}</code>
                      <span className="num">{(item.weight * 100).toFixed(1)}%</span>
                    </span>
                  ))}
                </div>
                {result.composite.weights_mode === 'ic' &&
                  (result.composite.weights_history ?? []).length > 0 && (
                    <details className="factor-composite-history">
                      <summary>
                        IC 加权权重历史（{result.composite.weights_history?.length} 个信号日；前几期通常为等权预热）
                      </summary>
                      <div className="table-scroll">
                        <table className="data-table factor-period-table">
                          <thead>
                            <tr>
                              <th>信号日</th>
                              {result.composite.components.map((component) => (
                                <th key={component.id} className="align-right">
                                  {component.id} 权重
                                </th>
                              ))}
                              <th>状态</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(result.composite.weights_history ?? []).map((entry) => (
                              <tr key={entry.signal_date}>
                                <td className="num">{entry.signal_date}</td>
                                {result.composite?.components.map((component) => {
                                  const found = entry.weights.find((item) => item.id === component.id);
                                  return (
                                    <td key={component.id} className="align-right num">
                                      {found != null ? `${(found.weight * 100).toFixed(1)}%` : '—'}
                                    </td>
                                  );
                                })}
                                <td>
                                  {entry.fallback === 'warmup'
                                    ? '预热 · 等权'
                                    : entry.fallback === 'nonpositive'
                                      ? '全 ≤0 · 等权'
                                      : 'IC 加权'}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <p className="footnote">
                        信号日 T 的权重只使用 exit_date ≤ T 的已实现调仓期 RankIC（与主检验同调仓周期、共同起点）；权重随期漂移，历史 IC 不预示未来。
                      </p>
                    </details>
                  )}
              </section>
            )}

            <div className="factor-stat-grid">
              <div className="peer-card">
                <span className="peer-label">RankIC 均值（{result.ic.n_periods} 期）</span>
                <span className={`peer-value num ${result.ic.mean != null ? (result.ic.mean >= 0 ? 'up' : 'down') : ''}`}>
                  {result.ic.mean != null ? result.ic.mean.toFixed(3) : '—'}
                </span>
                <span className="peer-sub">
                  标准差 {result.ic.std != null ? result.ic.std.toFixed(3) : '—'} · 正值占比{' '}
                  {result.ic.positive_ratio != null
                    ? `${(result.ic.positive_ratio * 100).toFixed(0)}%`
                    : '—'}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">ICIR / t 值</span>
                <span className="peer-value num">
                  {ratio(result.ic.icir)} <span className="muted factor-t-small">t {ratio(result.ic.t_stat)}</span>
                </span>
                <span className="peer-sub">
                  {result.ic.t_stat == null
                    ? '无法检验'
                    : Math.abs(result.ic.t_stat) >= 1.96
                      ? '|t| ≥ 1.96：样本内统计显著（≈5%）'
                      : '|t| < 1.96：与 0 无法区分（不显著）'}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">多空年化（成本后 / 成本前）</span>
                <span className={`peer-value num ${result.long_short.metrics_net.annualized_return != null ? (result.long_short.metrics_net.annualized_return >= 0 ? 'up' : 'down') : ''}`}>
                  {signedPct(result.long_short.metrics_net.annualized_return)}
                </span>
                <span className="peer-sub">
                  成本前 {signedPct(result.long_short.metrics_gross.annualized_return)} · 最大回撤{' '}
                  {result.long_short.metrics_net.max_drawdown != null
                    ? plainPct(result.long_short.metrics_net.max_drawdown)
                    : '—'}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">最高组年化（成本后）</span>
                <span className={`peer-value num ${(result.groups.list[result.groups.list.length - 1]?.metrics.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                  {signedPct(result.groups.list[result.groups.list.length - 1]?.metrics.annualized_return)}
                </span>
                <span className="peer-sub">
                  夏普 {ratio(result.groups.list[result.groups.list.length - 1]?.metrics.sharpe)} · 最大回撤{' '}
                  {plainPct(result.groups.list[result.groups.list.length - 1]?.metrics.max_drawdown)}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">最低组年化（成本前）</span>
                <span className={`peer-value num ${(result.groups.list[0]?.metrics.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                  {signedPct(result.groups.list[0]?.metrics.annualized_return)}
                </span>
                <span className="peer-sub">
                  夏普 {ratio(result.groups.list[0]?.metrics.sharpe)} · 最大回撤{' '}
                  {plainPct(result.groups.list[0]?.metrics.max_drawdown)}
                </span>
              </div>
              <div className="peer-card">
                <span className="peer-label">平均最高组换手</span>
                <span className="peer-value num">
                  {result.turnover.average_top != null
                    ? `${(result.turnover.average_top * 100).toFixed(0)}%`
                    : '—'}
                </span>
                <span className="peer-sub">
                  多空平均换手{' '}
                  {result.turnover.average_long_short != null
                    ? `${(result.turnover.average_long_short * 100).toFixed(0)}%`
                    : '—'}{' '}
                  · 期末 {result.periods[result.periods.length - 1]?.exit_date}
                </span>
              </div>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">自动读数（基于规则，不含投资建议）</div>
                  <div className="panel-subtitle">先看显著性、分组单调性与成本，再看收益数字。</div>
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

            <div className="factor-chart-grid">
              <section className="panel factor-chart-card">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">分组累计净值（成本前，等权）</div>
                    <div className="panel-subtitle">
                      按因子值从低到高分为 {result.params.groups} 组；起点 1.0，每个调仓期一个点。
                    </div>
                  </div>
                </div>
                {groupOption && <EChart option={groupOption} height={300} />}
              </section>
              <section className="panel factor-chart-card">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">多空累计净值（最高组 − 最低组）</div>
                    <div className="panel-subtitle">
                      虚线为成本前；实线按单边 {result.params.cost_bps} bps × 换手计成本。多空是研究口径，不是可交易产品。
                    </div>
                  </div>
                </div>
                {longShortOption && <EChart option={longShortOption} height={300} />}
              </section>
            </div>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">每期 RankIC（因子值秩 vs 前向收益秩）</div>
                  <div className="panel-subtitle">
                    红柱为正、绿柱为负；IC 是每期横截面相关系数，单期噪声很大，要结合均值、t 值与分年度一起看。
                  </div>
                </div>
              </div>
              {icOption && <EChart option={icOption} height={220} />}
            </section>

            <div className="factor-table-grid">
              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">分组表现（成本前）</div>
                    <div className="panel-subtitle">按调仓期收益年化（每年 252 / {result.params.rebalance_days} 期）。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table factor-group-table">
                    <thead>
                      <tr>
                        <th>分组</th>
                        <th className="align-right">累计收益</th>
                        <th className="align-right">年化收益</th>
                        <th className="align-right">年化波动</th>
                        <th className="align-right">夏普</th>
                        <th className="align-right">最大回撤</th>
                        <th className="align-right">胜率（期）</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.groups.list.map((group, index) => (
                        <tr key={group.group}>
                          <td>
                            <span
                              className="metric-dot"
                              style={{ backgroundColor: CHART_COLORS[index % CHART_COLORS.length] }}
                            />
                            {group.label}
                          </td>
                          <td className={`align-right num ${group.metrics.total_return != null ? (group.metrics.total_return >= 0 ? 'up' : 'down') : ''}`}>
                            {signedPct(group.metrics.total_return)}
                          </td>
                          <td className={`align-right num ${group.metrics.annualized_return != null ? (group.metrics.annualized_return >= 0 ? 'up' : 'down') : ''}`}>
                            {signedPct(group.metrics.annualized_return)}
                          </td>
                          <td className="align-right num">{plainPct(group.metrics.annualized_vol)}</td>
                          <td className="align-right num">{ratio(group.metrics.sharpe)}</td>
                          <td className="align-right num down">{plainPct(group.metrics.max_drawdown)}</td>
                          <td className="align-right num">
                            {group.metrics.win_rate != null
                              ? `${(group.metrics.win_rate * 100).toFixed(0)}%`
                              : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="footnote">
                  多空（成本后）累计 {signedPct(result.long_short.metrics_net.total_return)}、年化{' '}
                  {signedPct(result.long_short.metrics_net.annualized_return)}、夏普{' '}
                  {ratio(result.long_short.metrics_net.sharpe)}；最高组成本后年化{' '}
                  {signedPct(result.long_short.metrics_top_net.annualized_return)}。所有组均未扣个股交易成本（仅多空示例扣成本）。
                </p>
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">分年度表现</div>
                    <div className="panel-subtitle">年度内各调仓期复利；样本短时单年结果波动很大。</div>
                  </div>
                </div>
                <div className="table-scroll">
                  <table className="data-table factor-year-table">
                    <thead>
                      <tr>
                        <th>年度</th>
                        <th className="align-right">期数</th>
                        <th className="align-right">IC 均值</th>
                        <th className="align-right">IC 正比例</th>
                        <th className="align-right">最高组（前/后）</th>
                        <th className="align-right">多空（前/后）</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.by_year.map((row) => (
                        <tr key={row.year}>
                          <td className="num">{row.year}</td>
                          <td className="align-right num">{row.periods}</td>
                          <td className={`align-right num ${row.ic_mean != null ? (row.ic_mean >= 0 ? 'up' : 'down') : ''}`}>
                            {row.ic_mean != null ? row.ic_mean.toFixed(3) : '—'}
                          </td>
                          <td className="align-right num">
                            {row.ic_positive_ratio != null
                              ? `${(row.ic_positive_ratio * 100).toFixed(0)}%`
                              : '—'}
                          </td>
                          <td className="align-right num">
                            <span className={row.top_return_gross >= 0 ? 'up' : 'down'}>
                              {signedPct(row.top_return_gross)}
                            </span>
                            {' / '}
                            <span className={row.top_return_net >= 0 ? 'up' : 'down'}>
                              {signedPct(row.top_return_net)}
                            </span>
                          </td>
                          <td className="align-right num">
                            <span className={row.long_short_gross >= 0 ? 'up' : 'down'}>
                              {signedPct(row.long_short_gross)}
                            </span>
                            {' / '}
                            <span className={row.long_short_net >= 0 ? 'up' : 'down'}>
                              {signedPct(row.long_short_net)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            <details className="panel factor-periods">
              <summary>调仓期明细（{result.n_periods} 期）</summary>
              <div className="table-scroll">
                <table className="data-table factor-period-table">
                  <thead>
                    <tr>
                      <th>信号日</th>
                      <th>买入日</th>
                      <th>卖出日</th>
                      <th className="align-right">股票数</th>
                      <th className="align-right">RankIC</th>
                      <th className="align-right">最高组（前/后）</th>
                      <th className="align-right">最低组（前/后）</th>
                      <th className="align-right">多空（前/后）</th>
                      <th className="align-right">最高组换手</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.periods.map((period) => (
                      <tr key={period.signal_date}>
                        <td className="num">{period.signal_date}</td>
                        <td className="num">{period.entry_date}</td>
                        <td className="num">{period.exit_date}</td>
                        <td className="align-right num">{period.n}</td>
                        <td className={`align-right num ${period.rank_ic != null ? (period.rank_ic >= 0 ? 'up' : 'down') : ''}`}>
                          {period.rank_ic != null ? period.rank_ic.toFixed(3) : '—'}
                        </td>
                        <td className="align-right num">
                          {signedPct(period.top_return_gross)} / {signedPct(period.top_return_net)}
                        </td>
                        <td className="align-right num">
                          {signedPct(period.bottom_return_gross)} / {signedPct(period.bottom_return_net)}
                        </td>
                        <td className="align-right num">
                          {signedPct(period.long_short_gross)} / {signedPct(period.long_short_net)}
                        </td>
                        <td className="align-right num">{(period.top_turnover * 100).toFixed(0)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>

            {result.validation && (
              <section className="panel factor-validation-panel">
                <div className="panel-header">
                  <div>
                    <div className="panel-title">样本外验证与参数台账</div>
                    <div className="panel-subtitle">
                      参数只用样本内数据挑选，再看同一参数在样本外/滚动前推中的表现；同时记录尝试次数，避免“只看最好看的一次”。
                    </div>
                  </div>
                </div>
                {result.validation.warnings.length > 0 && (
                  <ul className="plain-list notes-list factor-validation-warnings">
                    {result.validation.warnings.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                )}

                <div className="factor-subsection">
                  <div className="factor-subsection-title">
                    样本内外切分（{result.validation.holdout.split_date} 之后约{' '}
                    {(result.validation.holdout.oos_fraction * 100).toFixed(0)}% 为样本外）
                  </div>
                  {result.validation.holdout.available &&
                  result.validation.holdout.is_summary &&
                  result.validation.holdout.oos_summary ? (
                    <>
                      <div className="factor-oos-grid">
                        <SubsetCard
                          label={`样本内 · 选出最佳 ${result.validation.holdout.best_rebalance_days} 日`}
                          summary={result.validation.holdout.is_summary}
                        />
                        <SubsetCard
                          label="样本外 · 同一参数"
                          summary={result.validation.holdout.oos_summary}
                          cardClass="factor-oos-card"
                        />
                      </div>
                      <p className="footnote">
                        选择规则：{result.validation.holdout.selection_metric}；共尝试{' '}
                        {result.validation.holdout.trial_count} 组调仓周期。样本外表现才更接近“先定规则、再看未来”的检验。
                      </p>
                    </>
                  ) : (
                    <div className="muted small-text factor-subsection-note">
                      样本内外切分不可用：各参数的样本内有效调仓期不足，或最佳参数在样本外没有有效调仓期。
                    </div>
                  )}
                  <div className="table-scroll">
                    <table className="data-table factor-trial-table">
                      <thead>
                        <tr>
                          <th>调仓周期</th>
                          <th className="align-right">样本内 IC（t / 期数）</th>
                          <th className="align-right">样本外 IC（t / 期数）</th>
                          <th className="align-right">样本内多空净年化</th>
                          <th className="align-right">样本外多空净年化</th>
                          <th className="align-right">样本外最大回撤</th>
                          <th className="align-right">选择分（样本内 ICIR）</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.validation.holdout.trials.map((trial) => {
                          const isBest =
                            trial.rebalance_days === result.validation?.holdout.best_rebalance_days &&
                            trial.status === 'ok';
                          return (
                            <tr key={trial.rebalance_days} className={isBest ? 'factor-best-row' : ''}>
                              <td className="num">
                                {trial.rebalance_days} 日 {isBest && <span className="badge badge-live">样本内最佳</span>}
                              </td>
                              {trial.status !== 'ok' || !trial.is_summary || !trial.oos_summary ? (
                                <td colSpan={6} className="muted small-text">
                                  {trial.reason || '该参数样本内/样本外期数不足' +
                                    `（样本内 ${trial.is_summary?.periods ?? 0} 期，样本外 ${
                                      trial.oos_summary?.periods ?? 0
                                    } 期）`}
                                </td>
                              ) : (
                                <>
                                  <td className={`align-right num ${trial.is_summary.ic_mean != null ? (trial.is_summary.ic_mean >= 0 ? 'up' : 'down') : ''}`}>
                                    {trial.is_summary.ic_mean != null ? trial.is_summary.ic_mean.toFixed(3) : '—'} / t{' '}
                                    {ratio(trial.is_summary.ic_t)} / {trial.is_summary.periods} 期
                                  </td>
                                  <td className={`align-right num ${trial.oos_summary.ic_mean != null ? (trial.oos_summary.ic_mean >= 0 ? 'up' : 'down') : ''}`}>
                                    {trial.oos_summary.ic_mean != null ? trial.oos_summary.ic_mean.toFixed(3) : '—'} / t{' '}
                                    {ratio(trial.oos_summary.ic_t)} / {trial.oos_summary.periods} 期
                                  </td>
                                  <td className={`align-right num ${(trial.is_summary.ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                                    {signedPct(trial.is_summary.ls_net_annualized)}
                                  </td>
                                  <td className={`align-right num ${(trial.oos_summary.ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                                    {signedPct(trial.oos_summary.ls_net_annualized)}
                                  </td>
                                  <td className="align-right num down">{plainPct(trial.oos_summary.ls_net_max_drawdown)}</td>
                                  <td className="align-right num">{trial.score != null ? trial.score.toFixed(2) : '—'}</td>
                                </>
                              )}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="factor-subsection">
                  <div className="factor-subsection-title">
                    滚动前推（初始训练段为前 1/{result.validation.walk_forward.folds + 1} 个有效交易日，其后{' '}
                    {result.validation.walk_forward.folds} 折样本外）
                  </div>
                  {result.validation.walk_forward.available && result.validation.walk_forward.oos_aggregate ? (
                    <>
                      <div className="factor-oos-grid factor-oos-grid-2">
                        <SubsetCard
                          label={`滚动样本外汇总 · 共评估 ${result.validation.walk_forward.total_attempts} 次参数（${
                            result.validation.walk_forward.grid.length
                          } 组 × ${result.validation.walk_forward.folds} 折）`}
                          summary={result.validation.walk_forward.oos_aggregate}
                          cardClass="factor-oos-card"
                        />
                      </div>
                      <div className="table-scroll">
                        <table className="data-table factor-fold-table">
                          <thead>
                            <tr>
                              <th>折</th>
                              <th>测试区间</th>
                              <th>选中调仓周期</th>
                              <th className="align-right">训练选择分</th>
                              <th className="align-right">样本外 IC（t / 期数）</th>
                              <th className="align-right">样本外多空净年化</th>
                            </tr>
                          </thead>
                          <tbody>
                            {result.validation.walk_forward.fold_details.map((fold) => (
                              <tr key={fold.fold}>
                                <td className="num">第 {fold.fold} 折</td>
                                <td className="num">
                                  {fold.test_start} ~ {fold.test_end}
                                </td>
                                <td className="num">
                                  {fold.chosen_rebalance_days != null
                                    ? `${fold.chosen_rebalance_days} 日`
                                    : '无可用参数'}
                                </td>
                                <td className="align-right num">{ratio(fold.train_score)}</td>
                                <td className="align-right num">
                                  {fold.oos_summary
                                    ? `${fold.oos_summary.ic_mean != null ? fold.oos_summary.ic_mean.toFixed(3) : '—'} / t ${ratio(
                                        fold.oos_summary.ic_t,
                                      )} / ${fold.oos_summary.periods} 期`
                                    : fold.note || '—'}
                                </td>
                                <td className={`align-right num ${(fold.oos_summary?.ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                                  {fold.oos_summary ? signedPct(fold.oos_summary.ls_net_annualized) : '—'}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  ) : (
                    <div className="muted small-text factor-subsection-note">
                      {result.validation.walk_forward.message || '滚动前推不可用（有效交易日或调仓期不足）。'}
                    </div>
                  )}
                </div>

                <ul className="plain-list notes-list">
                  {result.validation.notes.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                <div className="glossary-link-row">
                  <GlossaryLink id="walk-forward" label="滚动前推（样本外）" />
                  <GlossaryLink id="turnover-cost" label="换手与交易成本" />
                  <GlossaryLink id="factor" label="因子" />
                </div>
              </section>
            )}

            <section className="panel factor-save-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">保存到实验档案</div>
                  <div className="panel-subtitle">
                    把当前因子检验（含样本外验证）连同数据版本与参数保存为本地 JSON + Markdown 草稿，写入{' '}
                    <code>data/experiments/</code>，可在「实验档案」页签查看与导出。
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
                    placeholder="例如：假设 5 日反转源于流动性冲击；若样本外 IC 转负则放弃"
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
                  <div className="panel-title">因子定义与局限</div>
                  <div className="panel-subtitle">{result.factor.name}</div>
                </div>
              </div>
              <div className="factor-def-box">
                <p>
                  <strong>公式：</strong>
                  <code>{result.factor.formula}</code>
                </p>
                <p>
                  <strong>说明：</strong>
                  {result.factor.summary}
                </p>
                <p>
                  <strong>数据依赖：</strong>
                  {result.factor.data_needed} · 回看窗口约 {result.factor.lookback} 个交易日
                </p>
                {result.factor.neutralize_label && (
                  <p>
                    <strong>中性化：</strong>
                    {result.factor.neutralize_label}（每日横截面 rank→z 后对暴露做 OLS 取残差并重新标准化；口径与局限见下方）
                  </p>
                )}
                {result.financials && (
                  <p>
                    <strong>财务数据版本：</strong>
                    <code>{result.financials.dataset_id}</code> · {result.financials.source_label} ·{' '}
                    {result.financials.symbols_covered} 只 · {result.financials.rows} 行
                    {result.financials.is_demo ? ' · 演示数据' : ''}
                  </p>
                )}
              </div>
              <ul className="plain-list notes-list">
                {result.caveats.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              <details className="footnote factor-caveat-details">
                <summary>数据集口径与偏差说明（{result.dataset_caveats.length} 条）</summary>
                <ul className="plain-list notes-list">
                  {result.dataset_caveats.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </details>
              <div className="glossary-link-row attribution-glossary">
                <GlossaryLink id="factor" label="因子" />
                <GlossaryLink id="neutralize" label="中性化（市值/行业）" />
                <GlossaryLink id="rank-ic" label="RankIC 与 ICIR" />
                <GlossaryLink id="lookahead-bias" label="前视偏差" />
                <GlossaryLink id="survivorship-bias" label="幸存者偏差" />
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
              <p className="footnote">
                样本区间 {result.dataset.start} ~ {result.dataset.end}，数据集版本{' '}
                <code>{result.dataset.dataset_id}</code>；生成于 {result.generated_at.slice(0, 19).replace('T', ' ')}。
                本页只做历史描述与假设检验，不预测股价，不构成投资建议。
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
