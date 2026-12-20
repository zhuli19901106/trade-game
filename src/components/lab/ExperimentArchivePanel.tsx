import { useEffect, useMemo, useState } from 'react';
import { BookMarked, Download, Eye, FileText, RefreshCw, Trash2 } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type {
  EventStudyResponse,
  ExperimentListResponse,
  ExperimentRecord,
  ExperimentSummaryItem,
  StrategyRunResponse,
} from '../../types';
import { SourceBadge } from '../SourceBadge';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';

interface FactorExpSummary {
  factor_id?: string;
  factor_name?: string;
  factor_formula?: string;
  universe_label?: string;
  size_basis?: string;
  start?: string;
  end?: string;
  params?: Record<string, number>;
  n_periods?: number;
  ic_mean?: number | null;
  ic_t?: number | null;
  icir?: number | null;
  ls_gross_annualized?: number | null;
  ls_net_annualized?: number | null;
  ls_net_max_drawdown?: number | null;
  average_top_turnover?: number | null;
  holdout_best_rebalance_days?: number | null;
  holdout_oos_ic_mean?: number | null;
  holdout_oos_ic_t?: number | null;
  holdout_oos_ls_net_annualized?: number | null;
  walk_forward_available?: boolean;
  walk_forward_folds?: number;
  walk_forward_oos_ic_mean?: number | null;
  walk_forward_oos_ic_t?: number | null;
  walk_forward_oos_ls_net_annualized?: number | null;
  validation_summary?: {
    holdout_available?: boolean;
    holdout_split_date?: string;
    trial_count?: number;
    walk_forward_total_attempts?: number;
    warnings?: string[];
  };
}

interface AttributionExpSummary {
  benchmark?: { symbol: string; name: string; annualized_return: number };
  start?: string;
  end?: string;
  trading_days?: number;
  risk_free_rate?: number;
  metrics?: Array<{
    symbol: string;
    name: string;
    annualized_return: number;
    annualized_vol: number;
    sharpe: number | null;
    sortino: number | null;
    max_drawdown: number;
    beta: number | null;
    alpha_annual: number | null;
    alpha_t: number | null;
    alpha_significant: boolean;
    r_squared: number | null;
    tracking_error: number | null;
    information_ratio: number | null;
  }>;
}

interface StrategyExpSummary {
  strategy_id?: string;
  strategy_name?: string;
  params?: Record<string, unknown>;
  start?: string;
  end?: string;
  n_periods?: number;
  annualized_return?: number | null;
  annualized_vol?: number | null;
  sharpe?: number | null;
  max_drawdown?: number | null;
  total_return?: number | null;
  benchmark_label?: string;
  benchmark_annualized_return?: number | null;
  excess_annualized?: number | null;
  gross_annualized_return?: number | null;
  average_turnover?: number | null;
  cost_drag_total?: number | null;
  cost_sensitivity?: {
    grid: number[];
    base_cost_bps: number;
    rows: Array<{
      cost_bps: number;
      total_return: number | null;
      annualized_return: number | null;
      annualized_vol: number | null;
      sharpe: number | null;
      max_drawdown: number | null;
    }>;
  };
  warnings?: string[];
}

interface EventExpSummary {
  event_id?: string;
  event_name?: string;
  universe_label?: string;
  size_basis?: string;
  start?: string;
  end?: string;
  n_events?: number;
  n_candidates?: number;
  skipped_boundary?: number;
  windows?: Array<{
    label: string;
    n: number;
    mean: number | null;
    t_stat: number | null;
    win_rate: number | null;
  }>;
  financial_dataset_id?: string | null;
}

function kindLabel(kind: string): string {
  if (kind === 'factor') return '因子检验';
  if (kind === 'attribution') return '收益归因';
  if (kind === 'event') return '事件研究';
  return '策略回测';
}

function signedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const percent = value * 100;
  return `${percent > 0 ? '+' : ''}${percent.toFixed(digits)}%`;
}

function num(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return value.toFixed(digits);
}

function plainPct(value: number | null | undefined, digits = 0): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function sizeBasisLabel(basis: string | undefined): string {
  if (!basis) return '—';
  if (basis === 'full') return '历史成分并集';
  if (basis === 'demo') return '合成演示股票池';
  if (basis.startsWith('sample_')) return `抽样 ${basis.split('_')[1]} 只（不代表指数整体）`;
  return basis;
}

export function ExperimentArchivePanel() {
  const listState = useApi(() => api.get<ExperimentListResponse>('/api/lab/experiments?limit=50'), []);
  const [kindFilter, setKindFilter] = useState<'all' | 'factor' | 'attribution' | 'strategy' | 'event'>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [record, setRecord] = useState<ExperimentRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);

  const items = listState.data?.items ?? [];
  const filtered = useMemo(
    () => (kindFilter === 'all' ? items : items.filter((item) => item.kind === kindFilter)),
    [items, kindFilter],
  );

  useEffect(() => {
    if (selectedId && !items.some((item) => item.id === selectedId)) {
      setSelectedId(null);
      setRecord(null);
    }
  }, [items, selectedId]);

  async function openRecord(id: string) {
    setSelectedId(id);
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await api.get<ExperimentRecord>(`/api/lab/experiments/${encodeURIComponent(id)}`);
      setRecord(detail);
    } catch (err) {
      setRecord(null);
      setDetailError(err instanceof Error ? err.message : String(err));
    } finally {
      setDetailLoading(false);
    }
  }

  async function downloadMarkdown(id: string, title: string) {
    setActionError(null);
    try {
      const response = await api.get<{ id: string; filename: string; markdown: string }>(
        `/api/lab/experiments/${encodeURIComponent(id)}/markdown`,
      );
      const blob = new Blob([response.markdown], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = response.filename || `${id}.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setActionInfo(`已导出 Markdown 草稿：${response.filename || `${id}.md`}（${title}）`);
    } catch (err) {
      setActionError(err instanceof Error ? `导出失败：${err.message}` : String(err));
    }
  }

  async function deleteRecord(id: string) {
    setActionError(null);
    setActionInfo(null);
    try {
      await api.del(`/api/lab/experiments/${encodeURIComponent(id)}`);
      setConfirmDeleteId(null);
      if (selectedId === id) {
        setSelectedId(null);
        setRecord(null);
      }
      setActionInfo(`已删除实验档案：${id}`);
      listState.reload();
    } catch (err) {
      setActionError(err instanceof Error ? `删除失败：${err.message}` : String(err));
    }
  }

  return (
    <div className="experiment-page">
      <section className="panel experiment-toolbar">
        <div className="panel-header">
          <div>
            <div className="panel-title">
              <BookMarked size={15} className="accent-icon" /> 实验档案
            </div>
            <div className="panel-subtitle">
              保存每次因子检验 / 收益归因的参数、数据版本、结果与局限；本地 JSON + Markdown 草稿，可复现、可对比。
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => listState.reload()}>
            <RefreshCw size={12} className={listState.loading ? 'spin' : ''} />
            刷新
          </button>
        </div>
        <div className="experiment-filter-row">
          <div className="seg" role="group" aria-label="档案类型筛选">
            {(
              [
                ['all', `全部（${items.length}）`],
                ['factor', `因子检验（${items.filter((i) => i.kind === 'factor').length}）`],
                ['attribution', `收益归因（${items.filter((i) => i.kind === 'attribution').length}）`],
                ['strategy', `策略回测（${items.filter((i) => i.kind === 'strategy').length}）`],
                ['event', `事件研究（${items.filter((i) => i.kind === 'event').length}）`],
              ] as [typeof kindFilter, string][]
            ).map(([key, label]) => (
              <button
                type="button"
                key={key}
                className={kindFilter === key ? 'active' : ''}
                onClick={() => setKindFilter(key)}
              >
                {label}
              </button>
            ))}
          </div>
          <span className="muted small-text">
            存放目录：<code>{listState.data?.root || 'data/experiments'}</code>
          </span>
        </div>
        {actionError && <div className="banner banner-warn compact-banner">{actionError}</div>}
        {actionInfo && <div className="watch-action-note">{actionInfo}</div>}
      </section>

      {listState.loading && !listState.data && <LoadingState text="读取实验档案…" />}
      {listState.error && !listState.data && (
        <ErrorState message={listState.error} onRetry={listState.reload} />
      )}

      {listState.data && (
        <div className="experiment-layout">
          <div className="experiment-list">
            {filtered.length === 0 && (
              <section className="panel">
                <EmptyState
                  message={
                    items.length === 0
                      ? '还没有实验档案。在「因子检验」「收益归因」「策略回测」「事件研究」页签运行后点击「保存当前实验」，档案会出现在这里。'
                      : '当前筛选条件下没有实验档案。'
                  }
                />
              </section>
            )}
            {filtered.map((item) => (
              <ExperimentCard
                key={item.id}
                item={item}
                active={selectedId === item.id}
                confirmDelete={confirmDeleteId === item.id}
                onOpen={() => void openRecord(item.id)}
                onAskDelete={() => setConfirmDeleteId(item.id)}
                onCancelDelete={() => setConfirmDeleteId(null)}
                onDelete={() => void deleteRecord(item.id)}
                onDownload={() => void downloadMarkdown(item.id, item.title)}
              />
            ))}
          </div>

          <div className="experiment-detail">
            {!selectedId && (
              <section className="panel">
                <EmptyState message="从左侧选择一个实验档案查看摘要、样本外结果与 Markdown 草稿。" />
              </section>
            )}
            {selectedId && detailLoading && (
              <section className="panel">
                <LoadingState text="读取实验档案详情…" />
              </section>
            )}
            {selectedId && detailError && (
              <section className="panel">
                <ErrorState message={detailError} onRetry={() => void openRecord(selectedId)} />
              </section>
            )}
            {record && !detailLoading && (
              <ExperimentDetail
                record={record}
                onDownload={() => void downloadMarkdown(record.id, record.title)}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ExperimentCard({
  item,
  active,
  confirmDelete,
  onOpen,
  onAskDelete,
  onCancelDelete,
  onDelete,
  onDownload,
}: {
  item: ExperimentSummaryItem;
  active: boolean;
  confirmDelete: boolean;
  onOpen: () => void;
  onAskDelete: () => void;
  onCancelDelete: () => void;
  onDelete: () => void;
  onDownload: () => void;
}) {
  const factor = item.summary as unknown as FactorExpSummary;
  const attribution = item.summary as unknown as AttributionExpSummary;
  const strategy = item.summary as unknown as StrategyExpSummary;
  const eventSummary = item.summary as unknown as EventExpSummary;
  return (
    <article className={`experiment-card ${active ? 'active' : ''}`}>
      <div className="experiment-card-head">
        <div className="cell-title">
          <span
            className={`badge ${
              item.kind === 'factor' ? 'badge-live' : item.kind === 'strategy' ? 'badge-warn' : 'badge-type'
            }`}
          >
            {kindLabel(item.kind)}
          </span>
          <strong className="experiment-title">{item.title}</strong>
        </div>
        <SourceBadge isDemo={item.is_demo} sourceLabel={item.data_source || '本地数据'} />
      </div>
      <div className="experiment-meta muted small-text">
        {item.created_at.slice(0, 19).replace('T', ' ')} · <code>{item.id}</code>
      </div>
      {item.kind === 'factor' ? (
        <div className="experiment-summary">
          <span>
            RankIC <b>{num(factor.ic_mean, 3)}</b>（t {num(factor.ic_t)}）
          </span>
          <span>
            多空净年化 <b>{signedPct(factor.ls_net_annualized)}</b>
          </span>
          <span>
            样本外 IC <b>{num(factor.holdout_oos_ic_mean, 3)}</b>
          </span>
          {factor.size_basis && factor.size_basis.startsWith('sample_') && (
            <span className="badge badge-warn">抽样池，不代表指数整体</span>
          )}
        </div>
      ) : item.kind === 'attribution' ? (
        <div className="experiment-summary">
          <span>
            基准 <b>{attribution.benchmark?.name ?? '—'}</b>
          </span>
          <span>
            {(attribution.metrics ?? [])
              .slice(0, 2)
              .map((m) => `${m.name} β ${num(m.beta, 2)} / α ${signedPct(m.alpha_annual)}`)
              .join('；')}
          </span>
        </div>
      ) : item.kind === 'event' ? (
        <div className="experiment-summary">
          <span>
            事件 <b>{eventSummary.event_name ?? eventSummary.event_id ?? '—'}</b>
          </span>
          <span>
            有效事件 <b>{eventSummary.n_events ?? '—'}</b> 个（候选 {eventSummary.n_candidates ?? '—'}）
          </span>
          {eventSummary.windows && eventSummary.windows.length > 0 && (
            <span>
              CAR [0, +1] <b>{signedPct(eventSummary.windows.find((w) => w.label === '[0, +1]')?.mean)}</b>（t{' '}
              {num(eventSummary.windows.find((w) => w.label === '[0, +1]')?.t_stat)}）
            </span>
          )}
          {eventSummary.size_basis && eventSummary.size_basis.startsWith('sample_') && (
            <span className="badge badge-warn">抽样池，不代表指数整体</span>
          )}
        </div>
      ) : (
        <div className="experiment-summary">
          <span>
            年化 <b>{signedPct(strategy.annualized_return)}</b>（成本前 {signedPct(strategy.gross_annualized_return)}）
          </span>
          <span>
            最大回撤 <b>{signedPct(strategy.max_drawdown)}</b>
          </span>
          <span>
            相对基准 <b>{signedPct(strategy.excess_annualized)}</b>
          </span>
          <span>{strategy.n_periods ?? '—'} 期</span>
        </div>
      )}
      {item.note && <div className="experiment-note">备注：{item.note}</div>}
      <div className="experiment-card-actions">
        <button type="button" className="btn btn-sm" onClick={onOpen}>
          <Eye size={12} /> 查看
        </button>
        <button type="button" className="btn btn-sm" onClick={onDownload}>
          <Download size={12} /> 导出 Markdown
        </button>
        {confirmDelete ? (
          <>
            <button type="button" className="btn btn-sm btn-danger" onClick={onDelete}>
              <Trash2 size={12} /> 确认删除
            </button>
            <button type="button" className="btn btn-sm" onClick={onCancelDelete}>
              取消
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-sm" onClick={onAskDelete}>
            <Trash2 size={12} /> 删除
          </button>
        )}
      </div>
    </article>
  );
}

function ExperimentDetail({
  record,
  onDownload,
}: {
  record: ExperimentRecord;
  onDownload: () => void;
}) {
  const factor = record.summary as unknown as FactorExpSummary;
  const attribution = record.summary as unknown as AttributionExpSummary;
  const strategySummary = record.summary as unknown as StrategyExpSummary;
  const eventSummary = record.summary as unknown as EventExpSummary;
  const eventResult =
    record.kind === 'event' ? (record.result as unknown as EventStudyResponse) : null;
  const strategyResult =
    record.kind === 'strategy' ? (record.result as StrategyRunResponse) : null;
  return (
    <section className="panel experiment-detail-panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">{record.title}</div>
          <div className="panel-subtitle">
            {record.id} · {record.created_at.slice(0, 19).replace('T', ' ')} · 数据版本{' '}
            <code>{record.data_version}</code>
          </div>
        </div>
        <button type="button" className="btn btn-sm" onClick={onDownload}>
          <Download size={12} /> 导出 Markdown
        </button>
      </div>
      {record.note && <p className="experiment-detail-note">备注 / 假设：{record.note}</p>}

      {record.kind === 'factor' ? (
        <>
          <div className="experiment-detail-grid">
            <div className="peer-card">
              <span className="peer-label">RankIC（全区间）</span>
              <span className={`peer-value num ${(factor.ic_mean ?? 0) >= 0 ? 'up' : 'down'}`}>
                {num(factor.ic_mean, 3)}
              </span>
              <span className="peer-sub">
                t {num(factor.ic_t)} · ICIR {num(factor.icir)} · {factor.n_periods} 期
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">多空年化（成本前 → 后）</span>
              <span className={`peer-value num ${(factor.ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                {signedPct(factor.ls_net_annualized)}
              </span>
              <span className="peer-sub">
                成本前 {signedPct(factor.ls_gross_annualized)} · 最大回撤 {signedPct(factor.ls_net_max_drawdown)} ·
                换手 {signedPct(factor.average_top_turnover, 0)}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">样本内外切分（最佳 {factor.holdout_best_rebalance_days ?? '—'} 日）</span>
              <span className={`peer-value num ${(factor.holdout_oos_ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                {signedPct(factor.holdout_oos_ls_net_annualized)}
              </span>
              <span className="peer-sub">
                样本外 IC {num(factor.holdout_oos_ic_mean, 3)}（t {num(factor.holdout_oos_ic_t)}）· 切分日{' '}
                {factor.validation_summary?.holdout_split_date ?? '—'}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">滚动前推样本外</span>
              <span className={`peer-value num ${(factor.walk_forward_oos_ls_net_annualized ?? 0) >= 0 ? 'up' : 'down'}`}>
                {factor.walk_forward_available ? signedPct(factor.walk_forward_oos_ls_net_annualized) : '—'}
              </span>
              <span className="peer-sub">
                {factor.walk_forward_available
                  ? `IC ${num(factor.walk_forward_oos_ic_mean, 3)}（t ${num(
                      factor.walk_forward_oos_ic_t,
                    )}）· ${factor.walk_forward_folds} 折 · 尝试 ${
                      factor.validation_summary?.walk_forward_total_attempts ?? '—'
                    } 次`
                  : '不可用（样本期数不足）'}
              </span>
            </div>
          </div>
          <p className="footnote">
            因子：{factor.factor_name}（<code>{factor.factor_id}</code>，{factor.factor_formula}）；股票池：
            {factor.universe_label}（{sizeBasisLabel(factor.size_basis)}）；样本 {factor.start} ~ {factor.end}；参数：
            调仓 {factor.params?.rebalance_days} 日 / 分组 {factor.params?.groups} / 成本 {factor.params?.cost_bps} bps。
          </p>
          {(factor.validation_summary?.warnings?.length ?? 0) > 0 && (
            <ul className="plain-list notes-list factor-validation-warnings">
              {factor.validation_summary?.warnings?.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </>
      ) : record.kind === 'attribution' ? (
        <>
          <div className="experiment-detail-grid">
            <div className="peer-card">
              <span className="peer-label">基准</span>
              <span className="peer-value peer-value-small">{attribution.benchmark?.name ?? '—'}</span>
              <span className="peer-sub">
                区间基准年化 {signedPct(attribution.benchmark?.annualized_return)}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">样本区间</span>
              <span className="peer-value peer-value-small num">
                {attribution.start} ~ {attribution.end}
              </span>
              <span className="peer-sub">
                {attribution.trading_days} 个共同交易日 · 无风险利率{' '}
                {attribution.risk_free_rate != null
                  ? `${(attribution.risk_free_rate * 100).toFixed(1)}%`
                  : '—'}
              </span>
            </div>
          </div>
          <div className="table-scroll">
            <table className="data-table experiment-metrics-table">
              <thead>
                <tr>
                  <th>标的</th>
                  <th className="align-right">年化收益</th>
                  <th className="align-right">年化波动</th>
                  <th className="align-right">夏普</th>
                  <th className="align-right">最大回撤</th>
                  <th className="align-right">Beta</th>
                  <th className="align-right">年化 Alpha</th>
                  <th className="align-right">α t 值</th>
                  <th className="align-right">R²</th>
                  <th className="align-right">跟踪误差</th>
                  <th className="align-right">信息比率</th>
                </tr>
              </thead>
              <tbody>
                {(attribution.metrics ?? []).map((metric) => (
                  <tr key={metric.symbol}>
                    <td>
                      {metric.name} <span className="muted num small-text">{metric.symbol}</span>
                    </td>
                    <td className={`align-right num ${metric.annualized_return >= 0 ? 'up' : 'down'}`}>
                      {signedPct(metric.annualized_return)}
                    </td>
                    <td className="align-right num">{signedPct(metric.annualized_vol)}</td>
                    <td className="align-right num">{num(metric.sharpe)}</td>
                    <td className="align-right num down">{signedPct(metric.max_drawdown)}</td>
                    <td className="align-right num">{num(metric.beta, 3)}</td>
                    <td className={`align-right num ${(metric.alpha_annual ?? 0) >= 0 ? 'up' : 'down'}`}>
                      {signedPct(metric.alpha_annual)}
                    </td>
                    <td className="align-right num">
                      {num(metric.alpha_t)} {metric.alpha_significant ? '（近似显著）' : '（不显著）'}
                    </td>
                    <td className="align-right num">{num(metric.r_squared, 3)}</td>
                    <td className="align-right num">{signedPct(metric.tracking_error)}</td>
                    <td className="align-right num">{num(metric.information_ratio)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : record.kind === 'event' ? (
        <>
          <div className="experiment-detail-grid">
            <div className="peer-card">
              <span className="peer-label">事件类型</span>
              <span className="peer-value peer-value-small">
                {eventSummary.event_name ?? eventSummary.event_id ?? '—'}
              </span>
              <span className="peer-sub">
                事件窗 {eventSummary.windows?.map((w) => w.label).join(' / ') || '—'}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">有效事件 / 候选</span>
              <span className="peer-value num">{eventSummary.n_events ?? '—'}</span>
              <span className="peer-sub">
                候选 {eventSummary.n_candidates ?? '—'} · 边界外跳过 {eventSummary.skipped_boundary ?? '—'}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">CAR [0, +1]</span>
              <span
                className={`peer-value num ${
                  ((eventSummary.windows?.find((w) => w.label === '[0, +1]')?.mean ?? 0) >= 0 ? 'up' : 'down')
                }`}
              >
                {signedPct(eventSummary.windows?.find((w) => w.label === '[0, +1]')?.mean)}
              </span>
              <span className="peer-sub">
                t {num(eventSummary.windows?.find((w) => w.label === '[0, +1]')?.t_stat)} · 胜率{' '}
                {plainPct(eventSummary.windows?.find((w) => w.label === '[0, +1]')?.win_rate)}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">股票池 / 样本</span>
              <span className="peer-value peer-value-small">{eventSummary.universe_label ?? '—'}</span>
              <span className="peer-sub">
                {eventSummary.start ?? '—'} ~ {eventSummary.end ?? '—'} · {sizeBasisLabel(eventSummary.size_basis)}
                {eventSummary.financial_dataset_id ? ' · 含 PIT 财务' : ''}
              </span>
            </div>
          </div>
          <div className="table-scroll">
            <table className="data-table factor-year-table">
              <thead>
                <tr>
                  <th>事件窗</th>
                  <th className="align-right">事件数</th>
                  <th className="align-right">CAR 均值</th>
                  <th className="align-right">t 值（近似）</th>
                  <th className="align-right">胜率</th>
                </tr>
              </thead>
              <tbody>
                {(eventSummary.windows ?? []).map((window) => (
                  <tr key={window.label}>
                    <td className="num">{window.label}</td>
                    <td className="align-right num">{window.n}</td>
                    <td className={`align-right num ${(window.mean ?? 0) >= 0 ? 'up' : 'down'}`}>
                      {signedPct(window.mean)}
                    </td>
                    <td className="align-right num">{num(window.t_stat)}</td>
                    <td className="align-right num">{plainPct(window.win_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {eventResult && eventResult.caveats.length > 0 && (
            <ul className="plain-list notes-list factor-validation-warnings">
              {eventResult.caveats.slice(0, 4).map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </>
      ) : strategyResult ? (
        <>
          <div className="experiment-detail-grid">
            <div className="peer-card">
              <span className="peer-label">年化收益（成本后）</span>
              <span
                className={`peer-value num ${(strategySummary.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}
              >
                {signedPct(strategySummary.annualized_return)}
              </span>
              <span className="peer-sub">
                成本前 {signedPct(strategySummary.gross_annualized_return)} · 累计{' '}
                {signedPct(strategySummary.total_return)} · 波动 {signedPct(strategySummary.annualized_vol)} · 夏普{' '}
                {num(strategySummary.sharpe)}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">
                相对基准（{strategySummary.benchmark_label ?? '—'}）
              </span>
              <span
                className={`peer-value num ${(strategySummary.excess_annualized ?? 0) >= 0 ? 'up' : 'down'}`}
              >
                {signedPct(strategySummary.excess_annualized)}
              </span>
              <span className="peer-sub">
                基准年化 {signedPct(strategySummary.benchmark_annualized_return)} · 策略最大回撤{' '}
                {signedPct(strategySummary.max_drawdown)} · 胜率 {signedPct(strategyResult.metrics.win_rate, 0)}
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">平均换手 / 成本拖累</span>
              <span className="peer-value num">{signedPct(strategySummary.average_turnover, 0)}</span>
              <span className="peer-sub">
                累计成本拖累 {signedPct(strategySummary.cost_drag_total)} · {strategySummary.n_periods} 期（
                {strategySummary.start} ~ {strategySummary.end}）
              </span>
            </div>
            <div className="peer-card">
              <span className="peer-label">策略与参数</span>
              <span className="peer-value peer-value-small">{strategyResult.strategy.name}</span>
              <span className="peer-sub">
                调仓 {strategyResult.params.rebalance_days} 日 · 成本 {strategyResult.params.cost_bps} bps
                {strategyResult.params.lookback ? ` · 回看 ${strategyResult.params.lookback} 日` : ''}
                {strategyResult.params.hold_top ? ` · 持有 ${strategyResult.params.hold_top} 只` : ''}
                {strategyResult.params.preset_name ? ` · ${strategyResult.params.preset_name}` : ''}
                {strategyResult.params.factor ? ` · 因子 ${strategyResult.params.factor}` : ''}
              </span>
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
                {(strategySummary.cost_sensitivity?.rows ?? []).map((row) => (
                  <tr
                    key={row.cost_bps}
                    className={
                      row.cost_bps === strategySummary.cost_sensitivity?.base_cost_bps
                        ? 'factor-best-row'
                        : ''
                    }
                  >
                    <td className="num">
                      {row.cost_bps}
                      {row.cost_bps === strategySummary.cost_sensitivity?.base_cost_bps && (
                        <span className="badge badge-live">当前</span>
                      )}
                    </td>
                    <td className={`align-right num ${(row.total_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                      {signedPct(row.total_return)}
                    </td>
                    <td className={`align-right num ${(row.annualized_return ?? 0) >= 0 ? 'up' : 'down'}`}>
                      {signedPct(row.annualized_return)}
                    </td>
                    <td className="align-right num">{signedPct(row.annualized_vol)}</td>
                    <td className="align-right num">{num(row.sharpe)}</td>
                    <td className="align-right num down">{signedPct(row.max_drawdown)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {strategyResult.caveats?.length > 0 && (
            <ul className="plain-list notes-list factor-validation-warnings">
              {strategyResult.caveats.slice(0, 4).map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </>
      ) : null}

      {record.markdown && (
        <details className="footnote experiment-markdown-details">
          <summary>
            <FileText size={12} /> Markdown 草稿全文（{record.markdown.split('\n').length} 行）
          </summary>
          <pre className="experiment-markdown">{record.markdown}</pre>
        </details>
      )}
    </section>
  );
}
