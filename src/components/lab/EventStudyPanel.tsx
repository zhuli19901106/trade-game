import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { Activity, Play } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { navigate } from '../../hooks/useHashRoute';
import type {
  EventStatsBlock,
  EventStudyCatalog,
  EventStudyResponse,
  ExperimentSaveResponse,
  FinancialDatasetStatus,
  ResearchDatasetStatus,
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

const KEY_WINDOWS = ['[-1, 0]', '[0, +1]', '[0, +5]', '[+1, +5]'];

export function EventStudyPanel() {
  const catalogState = useApi(() => api.get<EventStudyCatalog>('/api/lab/events'), []);
  const catalog = catalogState.data;
  const [universe, setUniverse] = useState('hs300_sample');
  const [eventType, setEventType] = useState('earnings');
  const [datasetStatus, setDatasetStatus] = useState<ResearchDatasetStatus | null>(null);
  const [datasetError, setDatasetError] = useState<string | null>(null);
  const [financialStatus, setFinancialStatus] = useState<FinancialDatasetStatus | null>(null);
  const [financialError, setFinancialError] = useState<string | null>(null);
  const [result, setResult] = useState<EventStudyResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveTitle, setSaveTitle] = useState('');
  const [saveNote, setSaveNote] = useState('');
  const [saveInfo, setSaveInfo] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const universes = useMemo(
    () => (catalog?.datasets ?? []).filter((item) => catalog?.demo_mode || !item.demo_only),
    [catalog],
  );
  const selectedEvent = catalog?.event_types.find((item) => item.id === eventType) ?? null;
  const datasetReady = datasetStatus?.state === 'ready' && Boolean(datasetStatus.meta);
  const needsFinancials = Boolean(selectedEvent?.requires_financials);
  const financialReady = financialStatus?.state === 'ready' && Boolean(financialStatus.meta);

  useEffect(() => {
    if (!catalog) return;
    if (catalog.demo_mode) {
      setUniverse('demo');
      return;
    }
    const ready = catalog.datasets.find((item) => !item.demo_only && item.built);
    const pick = ready ?? catalog.datasets.find((item) => item.id === 'hs300_sample');
    if (pick) setUniverse(pick.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog?.demo_mode]);

  useEffect(() => {
    if (!universe) return;
    let cancelled = false;
    setDatasetStatus(null);
    setDatasetError(null);
    setResult(null);
    setError(null);
    api
      .get<ResearchDatasetStatus>(
        `/api/lab/research/dataset/status?universe=${encodeURIComponent(universe)}`,
      )
      .then((response) => {
        if (!cancelled) setDatasetStatus(response);
      })
      .catch((err) => {
        if (!cancelled) setDatasetError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      cancelled = true;
    };
  }, [universe]);

  useEffect(() => {
    if (!universe || !needsFinancials) {
      setFinancialStatus(null);
      setFinancialError(null);
      return;
    }
    let cancelled = false;
    setFinancialStatus(null);
    setFinancialError(null);
    api
      .get<FinancialDatasetStatus>(
        `/api/lab/research/financials/status?universe=${encodeURIComponent(universe)}`,
      )
      .then((response) => {
        if (!cancelled) setFinancialStatus(response);
      })
      .catch((err) => {
        if (!cancelled) setFinancialError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      cancelled = true;
    };
  }, [universe, needsFinancials]);

  useEffect(() => {
    setResult(null);
    setError(null);
    setSaveInfo(null);
    setSaveError(null);
  }, [eventType]);

  async function runStudy() {
    if (loading || !datasetReady) return;
    if (needsFinancials && !financialReady) return;
    setLoading(true);
    setError(null);
    setSaveInfo(null);
    setSaveError(null);
    try {
      const response = await api.post<EventStudyResponse>('/api/lab/events/study', {
        universe,
        event_type: eventType,
      });
      setResult(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function saveEventExperiment() {
    if (!result || saving) return;
    setSaving(true);
    setSaveError(null);
    setSaveInfo(null);
    try {
      const response = await api.post<ExperimentSaveResponse>('/api/lab/experiments/event', {
        universe: result.params.universe,
        event_type: result.params.event_type,
        title: saveTitle.trim() || undefined,
        note: saveNote.trim() || undefined,
      });
      setSaveInfo(
        `已保存到实验档案：${response.id}（${response.title}），可在「实验档案」页签查看/导出 Markdown。`,
      );
      setSaveNote('');
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  const timelineOption = useMemo<EChartsOption | null>(() => {
    if (!result || result.timeline.mean_ar.length === 0) return null;
    const labels = result.timeline.relative_days.map((day) => (day > 0 ? `+${day}` : `${day}`));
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
      grid: { left: 50, right: 16, top: 34, bottom: 30 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) =>
          typeof value === 'number' ? `${value.toFixed(2)}%` : String(value ?? '—'),
      },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => `${Number(value).toFixed(1)}%`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '平均异常收益 AR（当日）',
          type: 'bar' as const,
          barMaxWidth: 16,
          data: result.timeline.mean_ar.map((value) => ({
            value: Number((value * 100).toFixed(3)),
            itemStyle: { color: value >= 0 ? 'rgba(245, 72, 74, 0.8)' : 'rgba(22, 199, 132, 0.8)' },
          })),
        },
        {
          name: '累计平均异常收益 CAR',
          type: 'line' as const,
          data: result.timeline.cumulative_mean_ar.map((value) => Number((value * 100).toFixed(3))),
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          itemStyle: { color: '#38bdf8' },
        },
      ],
    };
  }, [result]);

  function renderWindowStat(stats: EventStatsBlock | undefined) {
    if (!stats || stats.n === 0) return <span className="muted">—</span>;
    return (
      <>
        <div className={`num ${(stats.mean ?? 0) >= 0 ? 'up' : 'down'}`}>{signedPct(stats.mean)}</div>
        <div className="cell-sub num">
          t {ratio(stats.t_stat)} · 胜率 {stats.win_rate != null ? `${(stats.win_rate * 100).toFixed(0)}%` : '—'}
        </div>
      </>
    );
  }

  return (
    <div className="lab-layout factor-layout">
      <aside className="panel lab-config factor-config">
        <div className="panel-header">
          <div>
            <div className="panel-title">
              <Activity size={15} className="accent-icon" />
              事件研究设置
            </div>
            <div className="panel-subtitle">看某类事件前后，股票相对股票池等权基准的异常收益（AR / CAR）。</div>
          </div>
        </div>

        {catalogState.loading && !catalog && <LoadingState text="加载事件类型…" compact />}
        {catalogState.error && !catalog && (
          <ErrorState message={catalogState.error} onRetry={catalogState.reload} />
        )}

        {catalog && (
          <>
            <div>
              <div className="field-label">股票池（研究数据集）</div>
              <select
                className="input select-input factor-universe-select"
                value={universe}
                aria-label="事件研究股票池"
                onChange={(event) => setUniverse(event.target.value)}
              >
                {universes.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                    {item.built ? ' · 已构建' : ''}
                  </option>
                ))}
              </select>
              <div className="factor-dataset-box event-dataset-box">
                {datasetError && <div className="error-text small-text">{datasetError}</div>}
                {!datasetStatus && !datasetError && (
                  <div className="muted small-text">读取研究数据集状态…</div>
                )}
                {datasetStatus && datasetStatus.state === 'idle' && (
                  <div className="muted small-text">
                    该股票池尚未构建研究数据集。请先到「因子检验」页签构建（抽样 30 只约 2–3 分钟），再回来运行事件研究。
                  </div>
                )}
                {datasetStatus && datasetStatus.state === 'building' && (
                  <div className="muted small-text">{datasetStatus.message}（构建中，请稍后刷新）</div>
                )}
                {datasetStatus && datasetStatus.state === 'ready' && datasetStatus.meta && (
                  <>
                    <div className="muted small-text">
                      <span className="badge badge-live">数据已就绪</span>{' '}
                      {datasetStatus.meta.start} ~ {datasetStatus.meta.end} · {datasetStatus.meta.actual_size} 只（
                      {sizeBasisLabel(datasetStatus.meta.size_basis)}）
                    </div>
                    {datasetStatus.meta.is_demo && (
                      <div className="banner banner-warn compact-banner">当前为演示数据（合成行情）。</div>
                    )}
                  </>
                )}
                {datasetStatus && datasetStatus.state === 'error' && (
                  <div className="error-text small-text">数据集构建失败：{datasetStatus.message}</div>
                )}
              </div>
            </div>

            <div>
              <div className="field-label">事件类型</div>
              <div className="factor-card-list" role="radiogroup" aria-label="事件类型">
                {catalog.event_types.map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    role="radio"
                    aria-checked={item.id === eventType}
                    className={`factor-card ${item.id === eventType ? 'selected' : ''}`}
                    onClick={() => setEventType(item.id)}
                  >
                    <span className="factor-card-head">
                      <strong>{item.name}</strong>
                      {item.requires_financials && <span className="badge badge-warn">需 PIT 财务</span>}
                    </span>
                    <span className="factor-card-summary">{item.description}</span>
                  </button>
                ))}
              </div>
            </div>

            {needsFinancials && (
              <div className="factor-dataset-box event-dataset-box">
                {financialError && <div className="error-text small-text">{financialError}</div>}
                {!financialStatus && !financialError && (
                  <div className="muted small-text">读取 PIT 财务数据状态…</div>
                )}
                {financialStatus && financialStatus.state === 'idle' && (
                  <div className="muted small-text">
                    财报公告事件需要 PIT 财务数据（按公告日 pub_date）。请先到「因子检验」页签选择同一股票池并点击「构建 PIT 财务数据」。
                  </div>
                )}
                {financialStatus && financialStatus.state === 'building' && (
                  <div className="muted small-text">PIT 财务数据构建中：{financialStatus.message}</div>
                )}
                {financialStatus && financialStatus.state === 'ready' && financialStatus.meta && (
                  <div className="muted small-text">
                    <span className="badge badge-live">财务已就绪</span>{' '}
                    {financialStatus.meta.symbols_covered} 只 · {financialStatus.meta.rows} 行 · 按 pub_date 对齐
                    {financialStatus.meta.is_demo ? ' · 演示数据' : ''}
                  </div>
                )}
                {financialStatus && financialStatus.state === 'error' && (
                  <div className="error-text small-text">财务数据构建失败：{financialStatus.message}</div>
                )}
              </div>
            )}

            <div className="event-window-hint">
              <div className="field-label">事件窗与口径</div>
              <p className="footnote">
                事件日 0：财报公告取公告日之后第一个交易日（保守假设盘后披露）；涨停/跌停取近似标记日。统计窗口：
                {catalog.windows.join('、')}；事件窗需事件日前 {catalog.max_pre} 日至后 {catalog.max_post} 个交易日均在数据区间内。
              </p>
            </div>

            <button
              type="button"
              className="btn btn-primary btn-block"
              disabled={loading || !datasetReady || (needsFinancials && !financialReady)}
              onClick={() => void runStudy()}
            >
              {loading ? <span className="spinner small light" /> : <Play size={14} />}
              {loading
                ? '统计中…'
                : !datasetReady
                  ? '请先构建研究数据集'
                  : needsFinancials && !financialReady
                    ? '请先构建 PIT 财务数据'
                    : '运行事件研究'}
            </button>
            <p className="footnote">
              事件研究是历史描述性统计，不估计因果，也不构成投资建议；异常收益 AR = 个股日收益 − 股票池等权平均收益。
            </p>
          </>
        )}
      </aside>

      <div className="lab-results factor-results">
        {error && <div className="banner banner-warn compact-banner">事件研究失败：{error}</div>}
        {loading && !result && (
          <section className="panel">
            <LoadingState text="正在对齐事件日并统计异常收益…" />
          </section>
        )}
        {!result && !loading && (
          <section className="panel">
            <div className="panel-header">
              <div>
                <div className="panel-title">事件研究：财报公告 / 涨停 / 跌停前后的异常收益</div>
                <div className="panel-subtitle">
                  选择左侧股票池与事件类型后点击「运行事件研究」，查看事件窗 CAR、逐日异常收益时间线、分年度/分组稳健性与样本明细。
                </div>
              </div>
            </div>
            {catalog && (
              <ul className="plain-list notes-list">
                {catalog.notes.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}
            {!catalog && <EmptyState message="正在加载事件研究说明…" />}
          </section>
        )}

        {result && (
          <>
            <div className="result-meta">
              <div className="result-meta-text">
                <strong>
                  {result.event.name} · {result.dataset.universe_label || result.params.universe}
                </strong>
                <span className="muted">
                  {' '}
                  · 有效事件 {result.n_events} 个（候选 {result.n_candidates}；边界外跳过 {result.skipped_boundary}）
                  {result.dataset.start ? ` · 数据 ${result.dataset.start} ~ ${result.dataset.end}` : ''}
                </span>
              </div>
              <SourceBadge
                isDemo={result.is_demo}
                sourceLabel={`${result.dataset.source_label || '历史数据'}${
                  result.financials ? ` + ${result.financials.source_label || 'PIT 财务'}` : ''
                }`}
              />
            </div>
            {result.is_demo && (
              <div className="banner banner-warn compact-banner">
                当前为演示数据（合成行情/合成公告日）下的事件研究：仅用于走通流程，不代表任何真实市场规律或可交易收益。
              </div>
            )}
            {String(result.dataset.size_basis || '').startsWith('sample_') && (
              <div className="banner banner-warn compact-banner">
                当前为抽样股票池（{sizeBasisLabel(result.dataset.size_basis)}）：事件数有限，结果仅用于体验事件研究流程，不代表指数整体。
              </div>
            )}
            {result.financials && (
              <div className="footnote">
                财务数据版本：<code>{result.financials.dataset_id}</code> · {result.financials.symbols_covered} 只 ·{' '}
                {result.financials.rows} 行 · 按公告日 pub_date 对齐
              </div>
            )}

            {result.n_events === 0 ? (
              <section className="panel">
                <EmptyState
                  message={`没有满足条件的事件：候选 ${result.n_candidates} 个，其中 ${result.skipped_boundary} 个因超出数据区间边界被跳过。事件日前后需要至少 ${result.params.max_pre} / ${result.params.max_post} 个交易日；涨停/跌停在演示数据或短区间内可能为 0。可切换事件类型、股票池或构建更长区间的数据集。`}
                />
              </section>
            ) : (
              <>
                <div className="factor-stat-grid event-stat-grid">
                  {result.windows.map((window) => (
                    <div className="peer-card" key={window.label}>
                      <span className="peer-label">CAR {window.label}</span>
                      <span className={`peer-value num ${(window.mean ?? 0) >= 0 ? 'up' : 'down'}`}>
                        {signedPct(window.mean)}
                      </span>
                      <span className="peer-sub">
                        中位数 {signedPct(window.median)} · t {ratio(window.t_stat)} · 胜率{' '}
                        {window.win_rate != null ? `${(window.win_rate * 100).toFixed(0)}%` : '—'} · n={window.n}
                      </span>
                    </div>
                  ))}
                </div>

                <section className="panel">
                  <div className="panel-header">
                    <div>
                      <div className="panel-title">事件窗时间线：逐日平均异常收益（AR）与累计（CAR）</div>
                      <div className="panel-subtitle">
                        横轴为相对事件日的交易日（−{result.params.max_pre} 到 +{result.params.max_post}）；柱为当日平均 AR（红正绿负），线为累计平均 CAR。若事件日前已明显漂移，要警惕事件日错位或信息提前泄露。
                      </div>
                    </div>
                  </div>
                  {timelineOption && <EChart option={timelineOption} height={300} />}
                  <p className="footnote">
                    时间线均值等同各事件 AR 的简单平均；event day 0 为事件日；标准误未考虑同日多事件横截面相关，t 值偏乐观。
                  </p>
                </section>

                <div className="factor-table-grid">
                  <section className="panel">
                    <div className="panel-header">
                      <div>
                        <div className="panel-title">分年度稳健性（平均 CAR）</div>
                        <div className="panel-subtitle">年度样本数较少时单年结果波动很大，仅供对照。</div>
                      </div>
                    </div>
                    <div className="table-scroll">
                      <table className="data-table event-table">
                        <thead>
                          <tr>
                            <th>年度</th>
                            <th className="align-right">事件数</th>
                            {KEY_WINDOWS.map((label) => (
                              <th key={label} className="align-right">
                                CAR {label}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {result.by_year.map((row) => (
                            <tr key={row.year}>
                              <td className="num">{row.year}</td>
                              <td className="align-right num">{row.events}</td>
                              {KEY_WINDOWS.map((label) => (
                                <td key={label} className="align-right">
                                  {renderWindowStat(row.windows[label])}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  <section className="panel">
                    <div className="panel-header">
                      <div>
                        <div className="panel-title">
                          {result.by_group.length > 0 ? '分组对照（年报 vs 季报/中报）' : '事件样本说明'}
                        </div>
                        <div className="panel-subtitle">
                          {result.by_group.length > 0
                            ? '按报告类型拆分，比较年报（信息量更大）与季报/中报的事件窗反应。'
                            : '涨停/跌停事件按近似标记日统计；含事件日 0 的窗口机械包含涨跌停幅度，请看 [+1, +5] 窗口。'}
                        </div>
                      </div>
                    </div>
                    {result.by_group.length > 0 ? (
                      <div className="table-scroll">
                        <table className="data-table event-table">
                          <thead>
                            <tr>
                              <th>分组</th>
                              <th className="align-right">事件数</th>
                              {KEY_WINDOWS.map((label) => (
                                <th key={label} className="align-right">
                                  CAR {label}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {result.by_group.map((row) => (
                              <tr key={row.group}>
                                <td>{row.group}</td>
                                <td className="align-right num">{row.events}</td>
                                {KEY_WINDOWS.map((label) => (
                                  <td key={label} className="align-right">
                                    {renderWindowStat(row.windows[label])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="footnote">
                        {result.event.description} 事件窗包含事件日 0 的 CAR（[-1,0]、[0,+1]、[-2,+2]、[0,+5]）会机械地包含当日涨跌停幅度；
                        判断事件后是否延续或反转，应主要看 [+1, +5] 窗口与时间线上 +1 及以后的相对日。
                      </p>
                    )}
                  </section>
                </div>

                <details className="panel factor-periods">
                  <summary>事件样本明细（最近 {result.events_sample.length} / 共 {result.n_events} 个事件）</summary>
                  <div className="table-scroll">
                    <table className="data-table factor-period-table">
                      <thead>
                        <tr>
                          <th>事件日</th>
                          <th>公告日</th>
                          <th>标的</th>
                          <th>类型</th>
                          <th className="align-right">归母净利同比</th>
                          {KEY_WINDOWS.map((label) => (
                            <th key={label} className="align-right">
                              CAR {label}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {result.events_sample.map((event, index) => (
                          <tr key={`${event.symbol}-${event.event_date}-${index}`}>
                            <td className="num">{event.event_date}</td>
                            <td className="num">{event.pub_date ?? '—'}</td>
                            <td>
                              <button
                                type="button"
                                className="cell-name link-like"
                                onClick={() => navigate(`/market/${event.symbol}?tab=disclosures`)}
                              >
                                {event.name}
                              </button>
                              <span className="cell-sub num"> {event.symbol}</span>
                            </td>
                            <td>{event.report_type ?? '—'}</td>
                            <td className={`align-right num ${(event.yoy_ni ?? 0) >= 0 ? 'up' : 'down'}`}>
                              {event.yoy_ni != null ? signedPct(event.yoy_ni) : '—'}
                            </td>
                            {KEY_WINDOWS.map((label) => (
                              <td
                                key={label}
                                className={`align-right num ${(event.cars[label] ?? 0) >= 0 ? 'up' : 'down'}`}
                              >
                                {signedPct(event.cars[label])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </>
            )}

            <section className="panel factor-save-panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">保存到实验档案</div>
                  <div className="panel-subtitle">
                    把当前事件研究（事件窗统计、时间线、分年度/分组与事件样本明细）连同数据版本与参数保存为本地 JSON + Markdown
                    草稿，写入 <code>data/experiments/</code>，可在「实验档案」页签筛选「事件研究」查看与导出。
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
                    placeholder="例如：检验财报公告后是否存在可交易漂移；若样本外不显著则放弃"
                    onChange={(event) => setSaveNote(event.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={saving}
                  onClick={() => void saveEventExperiment()}
                >
                  {saving ? <span className="spinner small light" /> : null}
                  {saving ? '保存中…' : '保存当前事件研究'}
                </button>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">口径、局限与注意事项</div>
                  <div className="panel-subtitle">事件研究的结论很容易被事件日错位、同期信息与样本量误导，请先读局限。</div>
                </div>
              </div>
              <ul className="plain-list notes-list">
                {result.caveats.map((item) => (
                  <li key={item}>{item}</li>
                ))}
                {result.notes.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              <div className="glossary-link-row attribution-glossary">
                <GlossaryLink id="event-study" label="事件研究与 CAR" />
                <GlossaryLink id="lookahead-bias" label="前视偏差" />
                <GlossaryLink id="survivorship-bias" label="幸存者偏差" />
                <GlossaryLink id="provenance" label="数据溯源" />
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => navigate('/learn/04-risk-and-return')}
                >
                  继续学习：风险与收益的度量
                </button>
              </div>
              <p className="footnote">
                数据集版本 <code>{result.dataset.dataset_id}</code>；生成于{' '}
                {result.generated_at.slice(0, 19).replace('T', ' ')}。本页只做历史统计，不预测股价，不构成投资建议。
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
