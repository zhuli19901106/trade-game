import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type { FundItem, FundMyResponse, FundsOverview } from '../types';
import { PageHeader } from '../components/PageHeader';
import { EChart } from '../components/EChart';
import { SourceBadge } from '../components/SourceBadge';
import { EmptyState, ErrorState, LoadingState } from '../components/StateViews';
import { GlossaryLink } from '../components/GlossaryLink';
import { FundResearchPanel } from '../components/fund/FundResearchPanel';
import { FundSearchBox } from '../components/fund/FundSearchBox';
import { FundComparePanel } from '../components/fund/FundComparePanel';
import { activateOnKey } from '../lib/a11y';
import {
  fmtNumber,
  fmtPct,
  fmtPrice,
  pctClass,
  stars,
} from '../lib/format';

function formatFee(feeRate: number | null | undefined): string {
  if (feeRate == null || Number.isNaN(feeRate)) return '—';
  return `${(feeRate * 100).toFixed(2)}%`;
}

function formatVol(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(2)}%`;
}

function formatAum(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${fmtNumber(value, 2)} 亿`;
}

export function FundsPage() {
  const overview = useApi(() => api.get<FundsOverview>('/api/funds/overview'), []);
  const [category, setCategory] = useState('全部');
  const [query, setQuery] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [pendingSymbol, setPendingSymbol] = useState<string | null>(null);
  const [compareCodes, setCompareCodes] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [removingCustom, setRemovingCustom] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);

  const funds = overview.data?.funds ?? [];
  const categories = ['全部', ...(overview.data?.categories ?? [])];

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return funds.filter((fund) => {
      if (category !== '全部' && fund.category !== category) return false;
      if (!needle) return true;
      return `${fund.name} ${fund.code} ${fund.company} ${fund.benchmark}`
        .toLowerCase()
        .includes(needle);
    });
  }, [funds, category, query]);

  useEffect(() => {
    setConfirmRemove(false);
    setRemoveError(null);
  }, [selectedSymbol]);

  useEffect(() => {
    if (pendingSymbol) return;
    if (filtered.length === 0) return;
    if (!selectedSymbol || !filtered.some((fund) => fund.symbol === selectedSymbol)) {
      setSelectedSymbol(filtered[0].symbol);
    }
  }, [filtered, selectedSymbol, pendingSymbol]);

  useEffect(() => {
    if (!pendingSymbol) return;
    if (overview.data?.funds.some((fund) => fund.symbol === pendingSymbol)) {
      setSelectedSymbol(pendingSymbol);
      setPendingSymbol(null);
    }
  }, [pendingSymbol, overview.data]);

  useEffect(() => {
    if (!overview.data) return;
    setCompareCodes((prev) => {
      const next = prev.filter((code) =>
        overview.data?.funds.some((fund) => fund.code === code),
      );
      return next.length === prev.length ? prev : next;
    });
  }, [overview.data]);

  const selected: FundItem | null =
    filtered.find((fund) => fund.symbol === selectedSymbol) ?? filtered[0] ?? null;

  const navOption = useMemo<EChartsOption | null>(() => {
    if (!selected) return null;
    const series = selected.nav_series;
    const isCumulative = selected.nav_basis === 'cumulative_nav';
    const option: EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 48, right: 16, top: 18, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 12 },
        valueFormatter: (value) => (typeof value === 'number' ? value.toFixed(4) : String(value ?? '')),
      },
      xAxis: {
        type: 'category',
        data: series.map((point) => point.date),
        boundaryGap: false,
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: isCumulative ? '累计净值' : '单位净值（演示）',
          type: 'line',
          data: series.map((point) => point.nav),
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          areaStyle: { color: 'rgba(56,189,248,0.12)' },
        },
      ],
    };
    return option;
  }, [selected]);

  const summary = overview.data?.summary;
  const data = overview.data;
  const allDemo = Boolean(data?.is_demo && !data?.mixed);
  const sampleCount = summary?.sample_count ?? summary?.count ?? 0;
  const myFundCount = data?.my_fund_codes?.length ?? 0;

  function handleSearchSelect(symbol: string) {
    setCategory('全部');
    setQuery('');
    if (overview.data?.funds.some((fund) => fund.symbol === symbol)) {
      setPendingSymbol(null);
      setSelectedSymbol(symbol);
    } else {
      setPendingSymbol(symbol);
    }
  }

  function toggleCompare(code: string) {
    setCompareCodes((prev) => {
      if (prev.includes(code)) return prev.filter((item) => item !== code);
      if (prev.length >= 4) return prev;
      return [...prev, code];
    });
  }

  function clearCompare() {
    setCompareCodes([]);
    setCompareOpen(false);
  }

  async function handleRemoveCustom(code: string) {
    setRemovingCustom(true);
    setRemoveError(null);
    try {
      await api.del<FundMyResponse>(`/api/funds/my/${encodeURIComponent(code)}`);
      setConfirmRemove(false);
      setPendingSymbol(null);
      setSelectedSymbol(null);
      setCompareCodes((prev) => {
        const next = prev.filter((item) => item !== code);
        if (next.length < 2) setCompareOpen(false);
        return next;
      });
      overview.reload();
    } catch (err: unknown) {
      setRemoveError(err instanceof Error ? err.message : String(err));
    } finally {
      setRemovingCustom(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="基金与 ETF 观察"
        subtitle="用净值、费率、回撤与风险调整收益认识一只基金；ETF 的实时 K 线可在「行情」与「实验室」查看。"
        actions={
          <button type="button" className="btn" onClick={overview.reload} disabled={overview.loading}>
            <RefreshCw size={14} className={overview.loading ? 'spin' : ''} />
            刷新
          </button>
        }
      />

      {data?.disclaimer && (
        <div
          className={`banner ${
            data.is_demo || data.stale_count > 0 ? 'banner-warn' : 'banner-info'
          }`}
        >
          <BookOpen size={16} />
          <div>
            <strong>
              {data.mixed
                ? '部分演示数据提示：'
                : data.is_demo
                  ? '演示数据提示：'
                  : data.stale_count > 0
                    ? '数据时效提示：'
                    : '真实净值数据说明：'}
            </strong>
            {data.disclaimer}
            {data.data_as_of && (
              <span>
                {' '}当前净值数据截至 <span className="num">{data.data_as_of}</span>。
              </span>
            )}
            <button type="button" className="link-btn" onClick={() => navigate('/learn/03-funds-and-etf')}>
              阅读《基金与 ETF 入门》
            </button>
          </div>
        </div>
      )}

      {summary && data && (
        <div className="stat-cards">
          <div className="stat-card">
            <div className="stat-label">样本基金</div>
            <div className="stat-card-value num">{summary.count} <span className="unit">只</span></div>
            <div className="stat-card-sub">
              {data.mixed
                ? `真实 ${data.real_count} 只 · 演示回退 ${data.demo_count} 只`
                : data.is_demo
                  ? '演示模式样本（全部为模拟数据）'
                  : `覆盖主动权益 / 指数 / 债券 / 商品 / QDII / 其他 · 数据截至 ${data.data_as_of ?? '—'}${
                      myFundCount > 0 ? ` · 含我的基金 ${myFundCount} 只` : ''
                    }`}
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均近 1 年收益</div>
            <div className={`stat-card-value num ${pctClass(summary.avg_return_1y)}`}>{fmtPct(summary.avg_return_1y)}</div>
            <div className="stat-card-sub">
              {allDemo
                ? '演示样本的算术平均，不代表真实基金'
                : `真实基金算术平均（样本 ${sampleCount} 只，不含演示行）`}
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均管理费率</div>
            <div className="stat-card-value num">{formatFee(summary.avg_fee_rate)}</div>
            <div className="stat-card-sub">管理费从基金资产中每日计提；不含托管费与销售服务费</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均教学星级</div>
            <div className="stat-card-value num">
              {summary.avg_rating > 0 ? summary.avg_rating.toFixed(2) : '—'} <span className="unit">/ 5</span>
            </div>
            <div className="stat-card-sub">
              {allDemo
                ? '演示星级（模拟数据）'
                : '本页真实基金近 3 年夏普分位排名（方法演示，非晨星官方评级）'}
            </div>
          </div>
        </div>
      )}

      {overview.loading && !overview.data && <LoadingState text="正在加载基金数据…" />}
      {overview.error && !overview.data && (
        <ErrorState message={overview.error} onRetry={overview.reload} />
      )}

      {overview.data && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">基金对比表</div>
              <div className="panel-subtitle">点击任意一行，在下方查看净值走势与指标说明。</div>
            </div>
            <SourceBadge isDemo={overview.data.is_demo} sourceLabel={overview.data.source_label} />
          </div>

          <FundSearchBox onSelectSymbol={handleSearchSelect} onChanged={overview.reload} />

          <div className="filter-row">
            <div className="chip-row">
              {categories.map((item) => (
                <button
                  type="button"
                  key={item}
                  className={`chip ${category === item ? 'active' : ''}`}
                  onClick={() => setCategory(item)}
                >
                  {item}
                </button>
              ))}
            </div>
            <div className="search-field filter-search">
              <Search size={14} className="search-icon" />
              <input
                className="input search-input"
                placeholder="筛选基金名称 / 代码 / 公司"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                aria-label="筛选基金"
              />
            </div>
          </div>

          <div className="fund-compare-bar">
            <span className="muted small-text">基金对比（勾选 2–4 只）：</span>
            {compareCodes.length === 0 ? (
              <span className="muted small-text">尚未选择</span>
            ) : (
              compareCodes.map((code) => {
                const fund = funds.find((item) => item.code === code);
                return (
                  <span key={code} className="compare-chip">
                    <span>{fund?.name ?? code}</span>
                    <button
                      type="button"
                      aria-label={`移出对比：${fund?.name ?? code}`}
                      onClick={() => toggleCompare(code)}
                    >
                      ×
                    </button>
                  </span>
                );
              })
            )}
            <button
              type="button"
              className="btn btn-sm"
              disabled={compareCodes.length < 2}
              onClick={() => setCompareOpen(true)}
            >
              开始对比（{compareCodes.length}/4）
            </button>
            {compareCodes.length > 0 && (
              <button type="button" className="link-btn" onClick={clearCompare}>
                清空
              </button>
            )}
            {compareCodes.length >= 4 && (
              <span className="muted small-text">已达 4 只上限</span>
            )}
          </div>

          {filtered.length === 0 ? (
            <EmptyState message="没有符合筛选条件的基金，试试清空搜索或切换类别。" />
          ) : (
            <div className="table-scroll">
              <table className="data-table fund-table">
                <thead>
                  <tr>
                    <th className="compare-check-head">对比</th>
                    <th>基金</th>
                    <th>类别</th>
                    <th className="align-right">近 1 年</th>
                    <th className="align-right">近 3 年年化</th>
                    <th className="align-right">最大回撤</th>
                    <th className="align-right">年化波动</th>
                    <th className="align-right">夏普</th>
                    <th className="align-right">管理费率</th>
                    <th>教学星级</th>
                    <th className="align-right">规模</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((fund) => {
                    const isSelected = selected?.symbol === fund.symbol;
                    return (
                      <tr
                        key={fund.symbol}
                        className={`clickable-row ${isSelected ? 'selected-row' : ''}`}
                        tabIndex={0}
                        aria-label={`查看 ${fund.name} 净值与指标${fund.is_demo ? '（演示数据）' : ''}`}
                        onClick={() => setSelectedSymbol(fund.symbol)}
                        onKeyDown={(event) => activateOnKey(event, () => setSelectedSymbol(fund.symbol))}
                      >
                        <td
                          className="compare-check-cell"
                          onClick={(event) => event.stopPropagation()}
                        >
                          <input
                            type="checkbox"
                            checked={compareCodes.includes(fund.code)}
                            disabled={
                              !compareCodes.includes(fund.code) && compareCodes.length >= 4
                            }
                            aria-label={`加入对比：${fund.name}`}
                            onChange={() => toggleCompare(fund.code)}
                          />
                        </td>
                        <td>
                          <div className="cell-title">
                            <span className="cell-name">{fund.name}</span>
                            {fund.is_demo && <span className="badge badge-demo">演示</span>}
                            {!fund.is_demo && fund.stale && <span className="badge badge-warn">缓存</span>}
                            {fund.is_custom && <span className="badge badge-live">我的基金</span>}
                          </div>
                          <div className="cell-sub num" title={fund.nav_date ? `净值日期 ${fund.nav_date}` : undefined}>
                            {fund.code} · {fund.company}
                          </div>
                        </td>
                        <td><span className="badge badge-muted">{fund.category}</span></td>
                        <td className={`align-right num ${pctClass(fund.metrics.return_1y)}`}>{fmtPct(fund.metrics.return_1y)}</td>
                        <td className={`align-right num ${pctClass(fund.metrics.return_3y_annualized)}`}>{fmtPct(fund.metrics.return_3y_annualized)}</td>
                        <td className={`align-right num ${pctClass(fund.metrics.max_drawdown)}`}>{fmtPct(fund.metrics.max_drawdown)}</td>
                        <td className="align-right num">{formatVol(fund.metrics.annualized_vol)}</td>
                        <td className="align-right num">{fmtNumber(fund.metrics.sharpe, 2)}</td>
                        <td className="align-right num">{formatFee(fund.fee_rate)}</td>
                        <td>
                          {fund.rating != null ? (
                            <span className="stars" title={fund.rating_note}>{stars(fund.rating)}</span>
                          ) : (
                            <span className="muted" title={fund.rating_note}>—</span>
                          )}
                        </td>
                        <td
                          className="align-right num"
                          title={fund.aum_date ? `规模截至 ${fund.aum_date}` : fund.is_demo ? '演示规模' : undefined}
                        >
                          {formatAum(fund.aum)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <p className="footnote">
            {allDemo ? (
              <>
                指标口径：演示模式按日频模拟净值计算；夏普比率使用 2% 无风险利率；费率为年管理费率（演示）。
                演示数字不代表任何真实基金。
              </>
            ) : (
              <>
                指标口径：真实行按东方财富公开日频累计净值计算（近 3 年区间，252 交易日年化）；近 1/3/6 月与 1 年按自然日窗口近似；
                夏普比率使用 2% 无风险利率；累计净值近似包含现金分红但未按红利再投资复利。教学星级为本页真实基金样本内近 3 年夏普分位排名
                （非晨星官方评级），<strong>不是买入信号</strong>。演示/缓存行已在对应行标注。
              </>
            )}{' '}
            <GlossaryLink id="fund-nav" label="基金净值与指标口径" />
          </p>
        </section>
      )}

      {compareOpen && compareCodes.length >= 2 && (
        <div className="fund-compare-wrap">
          <FundComparePanel codes={compareCodes} onClose={() => setCompareOpen(false)} />
        </div>
      )}

      {selected && (
        <section className="panel fund-detail-panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">
                {selected.name}
                <span className="badge badge-type">{selected.category}</span>
                {selected.is_custom && <span className="badge badge-live">我的基金</span>}
                {selected.rating != null && (
                  <span className="stars" title={selected.rating_note}>{stars(selected.rating)}</span>
                )}
              </div>
              <div className="panel-subtitle">
                <span className="num">{selected.code}</span> · {selected.company} · {selected.risk}
                {selected.nav_date && (
                  <> · 净值日期 <span className="num">{selected.nav_date}</span></>
                )}
              </div>
            </div>
            <div className="fund-detail-badges">
              {selected.is_custom && (
                <>
                  {confirmRemove ? (
                    <span className="fund-remove-confirm">
                      <span className="small-text">确认移除？</span>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        disabled={removingCustom}
                        onClick={() => void handleRemoveCustom(selected.code)}
                      >
                        {removingCustom ? '移除中…' : '确认移除'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={removingCustom}
                        onClick={() => setConfirmRemove(false)}
                      >
                        取消
                      </button>
                    </span>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setConfirmRemove(true)}
                    >
                      移除我的基金
                    </button>
                  )}
                </>
              )}
              {selected.stale && <span className="badge badge-warn">缓存数据</span>}
              <SourceBadge isDemo={selected.is_demo} sourceLabel={selected.source_label} />
            </div>
          </div>

          {removeError && <div className="error-text small-text">移除失败：{removeError}</div>}

          {(selected.data_note || selected.rating_note) && (
            <div
              className={`banner ${
                selected.is_demo || selected.stale ? 'banner-warn' : 'banner-info'
              } compact-banner`}
            >
              <div>
                {selected.data_note && (
                  <div><strong>数据说明：</strong>{selected.data_note}</div>
                )}
                {selected.rating_note && (
                  <div><strong>星级口径：</strong>{selected.rating_note}</div>
                )}
              </div>
            </div>
          )}

          <div className="fund-detail-grid">
            <div>
              <div className="sub-panel-title">
                {selected.nav_basis === 'cumulative_nav'
                  ? `累计净值走势（月度采样${selected.nav_date ? ` · 截至 ${selected.nav_date}` : ''}）`
                  : '单位净值走势（月度采样 · 演示模拟）'}
              </div>
              {navOption ? (
                <EChart option={navOption} height={300} />
              ) : (
                <LoadingState text="正在生成净值曲线…" compact />
              )}
              <div className="metric-strip">
                <div className="stat-box">
                  <div className="stat-label">近 1 月</div>
                  <div className={`stat-value ${pctClass(selected.metrics.return_1m)}`}>{fmtPct(selected.metrics.return_1m)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">近 3 月</div>
                  <div className={`stat-value ${pctClass(selected.metrics.return_3m)}`}>{fmtPct(selected.metrics.return_3m)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">近 6 月</div>
                  <div className={`stat-value ${pctClass(selected.metrics.return_6m)}`}>{fmtPct(selected.metrics.return_6m)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">近 1 年收益</div>
                  <div className={`stat-value ${pctClass(selected.metrics.return_1y)}`}>{fmtPct(selected.metrics.return_1y)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">近 3 年年化</div>
                  <div className={`stat-value ${pctClass(selected.metrics.return_3y_annualized)}`}>{fmtPct(selected.metrics.return_3y_annualized)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">最大回撤</div>
                  <div className={`stat-value ${pctClass(selected.metrics.max_drawdown)}`}>{fmtPct(selected.metrics.max_drawdown)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">年化波动</div>
                  <div className="stat-value">{formatVol(selected.metrics.annualized_vol)}</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">夏普比率</div>
                  <div className="stat-value">{fmtNumber(selected.metrics.sharpe, 2)}</div>
                </div>
              </div>
            </div>

            <div className="fund-info">
              <p className="fund-desc">{selected.description}</p>
              <dl className="kv">
                <dt>{selected.is_demo ? '单位净值（模拟）' : '单位净值'}</dt>
                <dd className="num">{fmtPrice(selected.latest_nav, 4)}</dd>
                <dt>{selected.is_demo ? '累计净值（模拟）' : '累计净值'}</dt>
                <dd className="num">{fmtPrice(selected.latest_cumulative_nav, 4)}</dd>
                <dt>业绩基准</dt>
                <dd>{selected.benchmark}</dd>
                <dt>基金公司</dt>
                <dd>{selected.company}</dd>
                <dt>风险等级</dt>
                <dd>{selected.risk}</dd>
                <dt>管理费率</dt>
                <dd className="num">
                  {formatFee(selected.fee_rate)}
                  {selected.fee_source === 'catalog' && (
                    <span className="muted">（目录参考，档案页未取到）</span>
                  )}
                </dd>
                {selected.custody_fee != null && (
                  <>
                    <dt>托管费率</dt>
                    <dd className="num">{formatFee(selected.custody_fee)}</dd>
                  </>
                )}
                {selected.sales_service_fee != null && (
                  <>
                    <dt>销售服务费率</dt>
                    <dd className="num">{formatFee(selected.sales_service_fee)}</dd>
                  </>
                )}
                <dt>{selected.is_demo ? '基金规模（演示）' : '基金规模'}</dt>
                <dd className="num">
                  {formatAum(selected.aum)}
                  {selected.aum_date && (
                    <span className="muted">（截至 {selected.aum_date}）</span>
                  )}
                </dd>
                <dt>基金经理</dt>
                <dd>
                  {selected.managers.length > 0 ? selected.managers.join('、') : '—'}
                </dd>
                <dt>教学星级</dt>
                <dd>
                  {selected.rating != null
                    ? `${stars(selected.rating)}（${selected.rating} 星）`
                    : '—'}
                </dd>
              </dl>
              <div className="callout">
                <div className="callout-title">怎么看这只基金？</div>
                <ul className="plain-list">
                  <li>先看<strong>最大回撤</strong>：它描述最坏情况下你要承受多深的浮亏。</li>
                  <li>再看<strong>费率</strong>：长期持有中，1.5% 与 0.5% 的差距会被复利放大。</li>
                  <li>最后看<strong>同类排名与风格</strong>：星级只在同类基金之间比较，不代表未来收益。</li>
                </ul>
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => navigate('/learn/03-funds-and-etf')}
                >
                  打开《基金与 ETF 入门》 <BookOpen size={12} />
                </button>
                <GlossaryLink id="fund-nav" label="基金净值与指标口径" />
              </div>
            </div>
          </div>
        </section>
      )}

      {selected && <FundResearchPanel key={selected.code} code={selected.code} />}

      <section className="panel roadmap-panel">
        <div className="panel-header">
          <div className="panel-title">基金模块进展与后续方向</div>
        </div>
        <div className="roadmap-list">
          <div className="roadmap-item">
            <span className="badge badge-live">已完成</span>
            <span>S5-001：接入场外基金真实净值/累计净值、阶段收益、回撤、波动与夏普比率；每只基金独立缓存，失败时依次回退缓存或明确标注的演示数据。</span>
          </div>
          <div className="roadmap-item">
            <span className="badge badge-live">已完成</span>
            <span>S5-002：沪深 ETF 资料页（行情页「ETF 资料」）接入折溢价/IOPV、跟踪指数与 1y/3y 跟踪误差、管理/托管费与季报前十大股票/债券持仓；债券/黄金/QDII 明确显示未计算原因。</span>
          </div>
          <div className="roadmap-item">
            <span className="badge badge-live">已完成</span>
            <span>S5-003：基金深度研究（本页下方）——风险调整收益（含索提诺/正收益日占比）、教学星级解释、简化风格箱（前十大持仓市值/PE/PB 代理，方法演示、非晨星官方）与同类组经理/规模/费率对比。</span>
          </div>
          <div className="roadmap-item">
            <span className="badge badge-muted">暂缓</span>
            <span>衍生品专题仍按 2026-12-20 决定暂缓；Electron 安装包与自动更新按用户意见不急。</span>
          </div>
        </div>
      </section>
    </div>
  );
}
