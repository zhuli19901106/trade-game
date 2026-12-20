import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { BookOpen, RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type { FundItem, FundsOverview } from '../types';
import { PageHeader } from '../components/PageHeader';
import { EChart } from '../components/EChart';
import { SourceBadge } from '../components/SourceBadge';
import { EmptyState, ErrorState, LoadingState } from '../components/StateViews';
import {
  fmtNumber,
  fmtPct,
  fmtPrice,
  pctClass,
  stars,
} from '../lib/format';

function formatFee(feeRate: number): string {
  return `${(feeRate * 100).toFixed(2)}%`;
}

function formatVol(value: number): string {
  return `${(value * 100).toFixed(2)}%`;
}

export function FundsPage() {
  const overview = useApi(() => api.get<FundsOverview>('/api/funds/overview'), []);
  const [category, setCategory] = useState('全部');
  const [query, setQuery] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);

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
    if (filtered.length === 0) return;
    if (!selectedSymbol || !filtered.some((fund) => fund.symbol === selectedSymbol)) {
      setSelectedSymbol(filtered[0].symbol);
    }
  }, [filtered, selectedSymbol]);

  const selected: FundItem | null =
    filtered.find((fund) => fund.symbol === selectedSymbol) ?? filtered[0] ?? null;

  const navOption = useMemo<EChartsOption | null>(() => {
    if (!selected) return null;
    const series = selected.nav_series;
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
          name: '单位净值',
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

  return (
    <div className="page">
      <PageHeader
        title="基金与 ETF 观察"
        subtitle="用净值、费率、回撤与评级认识一只基金；ETF 的实时 K 线可在「行情」与「实验室」查看。"
        actions={
          <button type="button" className="btn" onClick={overview.reload} disabled={overview.loading}>
            <RefreshCw size={14} className={overview.loading ? 'spin' : ''} />
            刷新
          </button>
        }
      />

      {overview.data?.disclaimer && (
        <div className="banner banner-warn">
          <BookOpen size={16} />
          <div>
            <strong>演示数据提示：</strong>
            {overview.data.disclaimer}
            <button type="button" className="link-btn" onClick={() => navigate('/learn/03-funds-and-etf')}>
              阅读《基金与 ETF 入门》
            </button>
          </div>
        </div>
      )}

      {summary && (
        <div className="stat-cards">
          <div className="stat-card">
            <div className="stat-label">样本基金</div>
            <div className="stat-card-value num">{summary.count} <span className="unit">只</span></div>
            <div className="stat-card-sub">覆盖主动权益 / 指数 / 债券 / 商品 / QDII</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均近 1 年收益</div>
            <div className={`stat-card-value num ${pctClass(summary.avg_return_1y)}`}>{fmtPct(summary.avg_return_1y)}</div>
            <div className="stat-card-sub">仅为演示样本的算术平均</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均年费率</div>
            <div className="stat-card-value num">{formatFee(summary.avg_fee_rate)}</div>
            <div className="stat-card-sub">费率会长期侵蚀复利，比较同类基金时要看</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">平均星级</div>
            <div className="stat-card-value num">{summary.avg_rating.toFixed(2)} <span className="unit">/ 5</span></div>
            <div className="stat-card-sub">晨星式评级：同类风险调整后收益排名</div>
          </div>
        </div>
      )}

      {overview.loading && !overview.data && <LoadingState text="正在加载基金样本…" />}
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

          {filtered.length === 0 ? (
            <EmptyState message="没有符合筛选条件的基金，试试清空搜索或切换类别。" />
          ) : (
            <div className="table-scroll">
              <table className="data-table fund-table">
                <thead>
                  <tr>
                    <th>基金</th>
                    <th>类别</th>
                    <th className="align-right">近 1 年</th>
                    <th className="align-right">近 3 年年化</th>
                    <th className="align-right">最大回撤</th>
                    <th className="align-right">年化波动</th>
                    <th className="align-right">夏普</th>
                    <th className="align-right">年费率</th>
                    <th>星级</th>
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
                        onClick={() => setSelectedSymbol(fund.symbol)}
                      >
                        <td>
                          <div className="cell-title">
                            <span className="cell-name">{fund.name}</span>
                          </div>
                          <div className="cell-sub num">{fund.code} · {fund.company}</div>
                        </td>
                        <td><span className="badge badge-muted">{fund.category}</span></td>
                        <td className={`align-right num ${pctClass(fund.metrics.return_1y)}`}>{fmtPct(fund.metrics.return_1y)}</td>
                        <td className={`align-right num ${pctClass(fund.metrics.return_3y_annualized)}`}>{fmtPct(fund.metrics.return_3y_annualized)}</td>
                        <td className="align-right num down">{fmtPct(fund.metrics.max_drawdown)}</td>
                        <td className="align-right num">{formatVol(fund.metrics.annualized_vol)}</td>
                        <td className="align-right num">{fmtNumber(fund.metrics.sharpe, 2)}</td>
                        <td className="align-right num">{formatFee(fund.fee_rate)}</td>
                        <td>
                          <span className="stars" title={`晨星式星级（演示）：${fund.rating} 星`}>{stars(fund.rating)}</span>
                        </td>
                        <td className="align-right num">{fmtNumber(fund.aum, 1)} 亿</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <p className="footnote">
            指标口径：收益与回撤按日频模拟净值计算；夏普比率使用 2% 无风险利率；费率为年管理费率（演示）。
            晨星星级衡量同类基金的风险调整后收益，<strong>不是买入信号</strong>，详见学习中心。
          </p>
        </section>
      )}

      {selected && (
        <section className="panel fund-detail-panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">
                {selected.name}
                <span className="badge badge-type">{selected.category}</span>
                <span className="stars">{stars(selected.rating)}</span>
              </div>
              <div className="panel-subtitle">
                <span className="num">{selected.code}</span> · {selected.company} · {selected.risk}
              </div>
            </div>
            <SourceBadge isDemo={selected.is_demo} sourceLabel="演示数据" />
          </div>

          <div className="fund-detail-grid">
            <div>
              <div className="sub-panel-title">净值走势（月度采样 · 模拟）</div>
              {navOption ? (
                <EChart option={navOption} height={300} />
              ) : (
                <LoadingState text="正在生成净值曲线…" compact />
              )}
              <div className="metric-strip">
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
                  <div className="stat-value down">{fmtPct(selected.metrics.max_drawdown)}</div>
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
                <dt>业绩基准</dt>
                <dd>{selected.benchmark}</dd>
                <dt>基金公司</dt>
                <dd>{selected.company}</dd>
                <dt>风险等级</dt>
                <dd>{selected.risk}</dd>
                <dt>年管理费率</dt>
                <dd className="num">{formatFee(selected.fee_rate)}</dd>
                <dt>演示规模</dt>
                <dd className="num">{fmtNumber(selected.aum, 1)} 亿元</dd>
                <dt>单位净值（模拟）</dt>
                <dd className="num">{fmtPrice(selected.nav_series[selected.nav_series.length - 1]?.nav ?? null, 4)}</dd>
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
              </div>
            </div>
          </div>
        </section>
      )}

      <section className="panel roadmap-panel">
        <div className="panel-header">
          <div className="panel-title">基金模块后续方向（已按 2026-12-20 规划暂缓）</div>
        </div>
        <div className="roadmap-list">
          <div className="roadmap-item">
            <span className="badge badge-muted">后续 · 暂缓</span>
            <span>接入场外基金历史净值（AkShare 基金接口 / 其他公开源），替换当前模拟净值；按 2026-12-20 决定暂缓，不阻塞日常闭环阶段。</span>
          </div>
          <div className="roadmap-item">
            <span className="badge badge-muted">后续 · 暂缓</span>
            <span>把 ETF 的折溢价、跟踪误差与费率纳入同一张对比表。</span>
          </div>
          <div className="roadmap-item">
            <span className="badge badge-muted">后续 · 暂缓</span>
            <span>研究晨星星级、基金经理变更与未来收益的关系（学习中心可先看方法论）。</span>
          </div>
        </div>
      </section>
    </div>
  );
}
