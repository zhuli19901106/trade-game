import { Fragment } from 'react';
import { FlaskConical, Layers, RefreshCw, Star, Users } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type { FundPeerRow, FundResearchResponse } from '../../types';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { ErrorState, LoadingState } from '../StateViews';
import { fmtNumber, fmtPct, pctClass, stars } from '../../lib/format';

const SIZES: { key: 'large' | 'mid' | 'small'; label: string }[] = [
  { key: 'large', label: '大盘' },
  { key: 'mid', label: '中盘' },
  { key: 'small', label: '小盘' },
];

const STYLES: { key: 'value' | 'blend' | 'growth'; label: string }[] = [
  { key: 'value', label: '价值' },
  { key: 'blend', label: '平衡' },
  { key: 'growth', label: '成长' },
];

function fmtFee(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(2)}%`;
}

function fmtRate(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

/** Weights from the API are already percentage points (e.g. 3.56 = 3.56%). */
function fmtWeightPct(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${value.toFixed(digits)}%`;
}

function rankLabel(row: FundPeerRow, key: string): string {
  const rank = row.ranks?.[key];
  return rank ? `${rank.rank}/${rank.total}` : '—';
}

export function FundResearchPanel({ code }: { code: string }) {
  const state = useApi(
    () => api.get<FundResearchResponse>(`/api/funds/${encodeURIComponent(code)}/research`),
    [code],
  );
  const data = state.data;

  return (
    <section className="panel fund-research-panel">
      <div className="tape-head">
        <div className="panel-title">
          <FlaskConical size={15} className="accent-icon" />
          基金深度研究
          <span className="muted small-text">
            同类对比 · 简化风格箱 · 教学星级解释 · 风险调整收益
          </span>
        </div>
        <div className="tape-head-right">
          {data && <SourceBadge isDemo={data.is_demo} sourceLabel={data.source_label} />}
          {data?.stale && <span className="badge badge-warn">缓存 · 可能滞后</span>}
          <button type="button" className="btn btn-sm" onClick={() => state.reload()}>
            <RefreshCw size={13} className={state.loading ? 'spin' : ''} />
            刷新
          </button>
        </div>
      </div>

      {state.error && !data && <ErrorState message={state.error} onRetry={state.reload} />}
      {state.loading && !data && (
        <LoadingState text="正在计算深度研究（同类对比 / 风格箱 / 评级解释）…" />
      )}

      {data && (
        <>
          {(data.is_demo || data.stale || data.data_notes.length > 0) && (
            <div
              className={`banner ${data.is_demo || data.stale ? 'banner-warn' : 'banner-info'} compact-banner`}
            >
              <div>
                <strong>
                  {data.is_demo ? '演示数据提示：' : data.stale ? '缓存数据提示：' : '研究口径说明：'}
                </strong>
                {data.fund.data_note ||
                  (data.is_demo
                    ? '当前为演示模式：深度研究中的风险指标、风格箱、评级解释与同类对比均为程序模拟，不代表真实基金。'
                    : '')}
                {data.data_notes.length > 0 ? ` ${data.data_notes.join(' ')}` : ''}
              </div>
            </div>
          )}

          <div className="fund-research-meta muted small-text">
            <span>研究对象：{data.name}（{data.code}）</span>
            <span>同类组：{data.peers.label}</span>
            <span>数据截至：<span className="num">{data.data_as_of ?? '—'}</span></span>
            <span className="badge badge-warn">方法演示 · 非晨星官方评级 / 风格箱</span>
          </div>

          <div className="fund-research-section">
            <div className="sub-panel-title">风险调整收益（近 3 年）</div>
            <div className="stat-cards">
              <div className="stat-card">
                <div className="stat-label">近 3 年年化</div>
                <div className={`stat-card-value num ${pctClass(data.risk_stats.return_3y_annualized)}`}>
                  {fmtPct(data.risk_stats.return_3y_annualized)}
                </div>
                <div className="stat-card-sub">
                  {data.risk_stats.start ?? '—'} ~ {data.risk_stats.end ?? '—'} · {data.risk_stats.trading_days} 个交易日
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">年化波动</div>
                <div className="stat-card-value num">{fmtRate(data.risk_stats.annualized_vol)}</div>
                <div className="stat-card-sub">日收益样本标准差 × √252</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">夏普比率</div>
                <div className="stat-card-value num">{fmtNumber(data.risk_stats.sharpe, 2)}</div>
                <div className="stat-card-sub">（年化收益 − 2%）÷ 年化波动</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">索提诺比率</div>
                <div className="stat-card-value num">{fmtNumber(data.risk_stats.sortino, 2)}</div>
                <div className="stat-card-sub">（年化收益 − 2%）÷ 下行偏差</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">最大回撤</div>
                <div className={`stat-card-value num ${pctClass(data.risk_stats.max_drawdown)}`}>
                  {fmtPct(data.risk_stats.max_drawdown)}
                </div>
                <div className="stat-card-sub">累计净值从历史高点最大跌幅</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">卡玛比率</div>
                <div className="stat-card-value num">{fmtNumber(data.risk_stats.calmar, 2)}</div>
                <div className="stat-card-sub">年化收益 ÷ |最大回撤|</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">正收益日占比</div>
                <div className="stat-card-value num">{fmtRate(data.risk_stats.positive_day_ratio, 1)}</div>
                <div className="stat-card-sub">
                  最好 {fmtPct(data.risk_stats.best_day)} / 最差 {fmtPct(data.risk_stats.worst_day)}
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">阶段收益</div>
                <div className="stat-table-inline num">
                  <span>近 1 月 {fmtPct(data.fund.return_1m)}</span>
                  <span>近 3 月 {fmtPct(data.fund.return_3m)}</span>
                  <span>近 6 月 {fmtPct(data.fund.return_6m)}</span>
                  <span>近 1 年 {fmtPct(data.fund.return_1y)}</span>
                </div>
                <div className="stat-card-sub">与上方基金详情阶段收益同口径（自然日窗口近似）</div>
              </div>
            </div>
            <p className="footnote">
              口径：{data.risk_stats.basis}；索提诺以 2% 为最低可接受收益（下行偏差按低于 2%/252 的日收益计算）。
              历史统计不代表未来；演示/缓存数据不得用于真实判断。
            </p>
          </div>

          <div className="fund-research-section">
            <div className="sub-panel-title">
              <Star size={14} className="accent-icon" />
              教学星级解释
              <span className="badge badge-warn">非晨星官方评级</span>
            </div>
            <div className="fund-research-two-col">
              <div className="callout">
                <div className="callout-title">
                  当前教学星级：{data.rating_explanation.rating != null
                    ? `${stars(data.rating_explanation.rating)} ${data.rating_explanation.rating} 星`
                    : '—'}
                </div>
                <p>{data.rating_explanation.explanation}</p>
              </div>
              <div className="research-mini-cards">
                <div className="research-mini-card">
                  <span>全样本夏普排名</span>
                  <strong className="num">
                    {data.rating_explanation.sample_rank
                      ? `${data.rating_explanation.sample_rank}/${data.rating_explanation.sample_size}`
                      : '—'}
                  </strong>
                  <small>本页真实基金样本（n={data.rating_explanation.sample_size}）</small>
                </div>
                <div className="research-mini-card">
                  <span>分位</span>
                  <strong className="num">
                    {data.rating_explanation.sample_percentile != null
                      ? `${(data.rating_explanation.sample_percentile * 100).toFixed(0)}%`
                      : '—'}
                  </strong>
                  <small>用于映射 1–5 星教学星级</small>
                </div>
                <div className="research-mini-card">
                  <span>同类组夏普排名</span>
                  <strong className="num">
                    {data.rating_explanation.peer_rank
                      ? `${data.rating_explanation.peer_rank}/${data.rating_explanation.peer_total}`
                      : '—'}
                  </strong>
                  <small>{data.rating_explanation.peer_group} · 样本少，不改变星级</small>
                </div>
              </div>
            </div>
            <details className="etf-details">
              <summary>晨星官方评级还包含什么？（本页未复现）</summary>
              <ul className="plain-list">
                {data.rating_explanation.missing_for_official.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </details>
          </div>

          <div className="fund-research-section">
            <div className="sub-panel-title">
              <Layers size={14} className="accent-icon" />
              简化风格箱
              <span className="badge badge-muted">前十大持仓代理</span>
              <span className="badge badge-warn">非晨星官方风格箱</span>
              {data.style_box.is_demo && <span className="badge badge-demo">演示</span>}
              {data.style_box.stale && <span className="badge badge-warn">缓存</span>}
              {data.style_box.fund_type && (
                <span className="muted small-text">基金类型：{data.style_box.fund_type}</span>
              )}
            </div>
            {data.style_box.available ? (
              <>
                <div className="fund-research-two-col">
                  <div className="style-box-wrap">
                    <div
                      className="style-matrix"
                      role="table"
                      aria-label="简化风格箱（方法演示，非晨星官方风格箱）"
                    >
                      <div className="style-cell style-head" role="columnheader" />
                      {STYLES.map((style) => (
                        <div key={style.key} className="style-cell style-head" role="columnheader">
                          {style.label}
                        </div>
                      ))}
                      {SIZES.map((size) => (
                        <Fragment key={size.key}>
                          <div className="style-cell style-head" role="rowheader">
                            {size.label}
                          </div>
                          {STYLES.map((style) => {
                            const active =
                              data.style_box.size_key === size.key &&
                              data.style_box.style_key === style.key;
                            return (
                              <div
                                key={style.key}
                                role="cell"
                                className={`style-cell ${active ? 'active' : ''}`}
                                title={`${size.label} · ${style.label}${active ? '（当前代理）' : ''}`}
                              >
                                {active ? `${size.label} · ${style.label}` : ''}
                              </div>
                            );
                          })}
                        </Fragment>
                      ))}
                    </div>
                    <div className="style-box-conclusion">
                      代理结论：<strong>{data.style_box.size} · {data.style_box.style}</strong>
                      <span className="muted small-text">
                        {' '}（前十大持仓加权中位数；方法演示）
                      </span>
                    </div>
                  </div>
                  <dl className="kv">
                    <dt>加权中位总市值</dt>
                    <dd className="num">
                      {data.style_box.metrics.weighted_median_market_cap_yi != null
                        ? `${fmtNumber(data.style_box.metrics.weighted_median_market_cap_yi, 2)} 亿元`
                        : '—'}
                    </dd>
                    <dt>加权中位 PE</dt>
                    <dd className="num">
                      {fmtNumber(data.style_box.metrics.weighted_median_pe, 2)}
                    </dd>
                    <dt>加权中位 PB</dt>
                    <dd className="num">
                      {fmtNumber(data.style_box.metrics.weighted_median_pb, 2)}
                    </dd>
                    <dt>匹配持仓</dt>
                    <dd className="num">
                      {data.style_box.metrics.matched_holdings ?? 0} 只（权重{' '}
                      {fmtWeightPct(data.style_box.metrics.matched_weight_pct)} / 前十大{' '}
                      {fmtWeightPct(data.style_box.metrics.top10_weight_pct)}）
                    </dd>
                    <dt>持仓报告期</dt>
                    <dd className="num">{data.style_box.report_date ?? '—'}</dd>
                    <dt>基金类型</dt>
                    <dd>{data.style_box.fund_type ?? '—'}</dd>
                  </dl>
                </div>
                {data.style_box.holdings_preview.length > 0 && (
                  <details className="etf-details">
                    <summary>用于风格代理的前十大持仓（{data.style_box.holdings_preview.length} 只）</summary>
                    <div className="table-scroll">
                      <table className="data-table style-holdings-table">
                        <thead>
                          <tr>
                            <th>#</th>
                            <th>代码</th>
                            <th>名称</th>
                            <th className="align-right">占净值比例</th>
                            <th className="align-right">总市值（亿元）</th>
                            <th className="align-right">PE</th>
                            <th className="align-right">PB</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.style_box.holdings_preview.map((item, index) => (
                            <tr key={`${item.code}-${index}`}>
                              <td className="num">{index + 1}</td>
                              <td className="num">{item.code ?? '—'}</td>
                              <td>{item.name}</td>
                              <td className="align-right num">{fmtWeightPct(item.weight_pct)}</td>
                              <td className="align-right num">
                                {item.market_cap_yi != null ? fmtNumber(item.market_cap_yi, 2) : '—'}
                              </td>
                              <td className="align-right num">
                                {item.pe != null ? fmtNumber(item.pe, 2) : '—'}
                              </td>
                              <td className="align-right num">
                                {item.pb != null ? fmtNumber(item.pb, 2) : '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}
                <p className="footnote">{data.style_box.method}</p>
                <details className="etf-details">
                  <summary>风格箱口径与局限（{data.style_box.caveats.length} 条）</summary>
                  <ul className="plain-list">
                    {data.style_box.caveats.map((caveat, index) => (
                      <li key={index}>{caveat}</li>
                    ))}
                  </ul>
                </details>
              </>
            ) : (
              <div className="callout">
                <strong>未生成风格箱：</strong>
                {data.style_box.reason ?? '当前基金暂不适用简化股票风格箱。'}
              </div>
            )}
            <div className="glossary-link-row">
              <GlossaryLink id="fund-style-box" label="风格箱与教学星级" />
              <GlossaryLink id="sharpe-calmar" label="夏普 / 卡玛 / 索提诺" />
            </div>
          </div>

          <div className="fund-research-section">
            <div className="sub-panel-title">
              <Users size={14} className="accent-icon" />
              经理与规模历史
              {data.manager_profiles.is_demo && <span className="badge badge-demo">经理资料 · 演示</span>}
              {data.manager_history.is_demo && <span className="badge badge-demo">任职历史 · 演示</span>}
              {data.scale_history.is_demo && <span className="badge badge-demo">规模历史 · 演示</span>}
              {data.manager_history.stale && <span className="badge badge-warn">经理历史 · 缓存</span>}
              {data.scale_history.stale && <span className="badge badge-warn">规模历史 · 缓存</span>}
            </div>
            <div className="fund-research-two-col">
              <div>
                <div className="research-subhead">现任基金经理（源站展示口径）</div>
                {data.manager_profiles.available && data.manager_profiles.items.length > 0 ? (
                  <div className="manager-card-grid">
                    {data.manager_profiles.items.map((manager) => (
                      <div key={manager.name} className="manager-card">
                        <div className="manager-card-head">
                          <strong>{manager.name}</strong>
                          <span className="muted small-text">
                            从业年限（源站文本）：{manager.work_time ?? '—'}
                          </span>
                        </div>
                        <div className="muted small-text">
                          在管规模（源站，可能含共管基金）：{manager.fund_size ?? '—'}
                        </div>
                        {manager.profit_categories.length > 0 && (
                          <div className="manager-profit-row">
                            {manager.profit_categories.map((category, index) => {
                              const value = manager.profit_values[index];
                              const valueClass =
                                value == null ? '' : value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
                              return (
                                <span key={`${category}-${index}`}>
                                  {category}{' '}
                                  <b className={`num ${valueClass}`}>
                                    {value != null
                                      ? `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
                                      : '—'}
                                  </b>
                                </span>
                              );
                            })}
                          </div>
                        )}
                        {manager.profit_date && (
                          <div className="muted small-text">源站数据日期 {manager.profit_date}</div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="callout">
                    {data.manager_profiles.reason ?? '暂无现任基金经理详情。'}
                  </div>
                )}
                <p className="footnote">
                  {data.manager_profiles.note}
                  {data.manager_profiles.source_label
                    ? ` 来源：${data.manager_profiles.source_label}。`
                    : ''}
                </p>
              </div>
              <div>
                <div className="research-subhead">规模变动（近 5 个季度，净资产规模）</div>
                {data.scale_history.available && data.scale_history.items.length > 0 ? (
                  <div className="scale-history">
                    {(() => {
                      const maxAum = Math.max(
                        ...data.scale_history.items.map((item) => item.aum_yi ?? 0),
                        1,
                      );
                      return data.scale_history.items.map((item) => {
                        const width =
                          item.aum_yi != null
                            ? Math.max(4, Math.min(100, (item.aum_yi / maxAum) * 100))
                            : 0;
                        const momClass = item.mom == null
                          ? 'muted'
                          : item.mom.startsWith('-')
                            ? 'down'
                            : 'up';
                        return (
                          <div className="scale-history-row" key={item.date}>
                            <span className="num small-text">{item.date}</span>
                            <div className="scale-history-bar" aria-hidden="true">
                              <span style={{ width: `${width}%` }} />
                            </div>
                            <span className="num small-text">
                              {item.aum_yi != null ? `${item.aum_yi.toFixed(2)} 亿` : '—'}
                            </span>
                            <span className={`num small-text ${momClass}`}>
                              {item.mom ?? '—'}
                            </span>
                          </div>
                        );
                      });
                    })()}
                  </div>
                ) : (
                  <div className="callout">
                    {data.scale_history.reason ?? '暂无规模变动历史。'}
                  </div>
                )}
                <p className="footnote">
                  {data.scale_history.note}
                  {data.scale_history.source_label
                    ? ` 来源：${data.scale_history.source_label}。`
                    : ''}
                </p>
              </div>
            </div>

            <div className="research-subhead">
              基金经理变动一览
              {data.manager_history.available && (
                <span className="muted small-text">
                  共 {data.manager_history.items.length} 段任职记录，共管区间按多经理列示
                </span>
              )}
            </div>
            {data.manager_history.available && data.manager_history.items.length > 0 ? (
              <div className="table-scroll">
                <table className="data-table manager-history-table">
                  <thead>
                    <tr>
                      <th>起始期</th>
                      <th>截止期</th>
                      <th>基金经理</th>
                      <th>任职期间</th>
                      <th className="align-right">任职回报</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.manager_history.items.map((row, index) => (
                      <tr
                        key={`${row.start_date}-${index}`}
                        className={row.is_current ? 'selected-row' : ''}
                      >
                        <td className="num">{row.start_date}</td>
                        <td className="num">
                          {row.end_date ?? '至今'}
                          {row.is_current && (
                            <span className="badge badge-live manager-current-badge">现任</span>
                          )}
                        </td>
                        <td>{row.managers.length > 0 ? row.managers.join('、') : '—'}</td>
                        <td>{row.tenure_text ?? '—'}</td>
                        <td
                          className={`align-right num ${
                            row.return_pct == null
                              ? ''
                              : row.return_pct > 0
                                ? 'up'
                                : row.return_pct < 0
                                  ? 'down'
                                  : 'flat'
                          }`}
                        >
                          {row.return_pct != null
                            ? `${row.return_pct > 0 ? '+' : ''}${row.return_pct.toFixed(2)}%`
                            : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="callout">
                {data.manager_history.reason ?? '暂无基金经理变动记录。'}
              </div>
            )}
            <p className="footnote">
              来源：{data.manager_history.source_label ?? '—'}。
            </p>
            <details className="etf-details">
              <summary>经理变动口径与局限（{data.manager_history.caveats.length} 条）</summary>
              <ul className="plain-list">
                {data.manager_history.caveats.map((caveat, index) => (
                  <li key={index}>{caveat}</li>
                ))}
              </ul>
            </details>
          </div>

          <div className="fund-research-section">
            <div className="sub-panel-title">
              <Users size={14} className="accent-icon" />
              同类对比：经理 / 规模 / 费率 / 风险收益
              <span className="muted small-text">{data.peers.label}</span>
            </div>
            <div className="table-scroll">
              <table className="data-table fund-peers-table">
                <thead>
                  <tr>
                    <th>基金</th>
                    <th>现任经理</th>
                    <th className="align-right">规模（亿）</th>
                    <th className="align-right">管理费率</th>
                    <th className="align-right">近 1 年</th>
                    <th className="align-right">近 3 年年化</th>
                    <th className="align-right">夏普</th>
                    <th className="align-right">最大回撤</th>
                    <th>教学星级</th>
                  </tr>
                </thead>
                <tbody>
                  {data.peers.rows.map((row) => (
                    <tr key={row.code} className={row.selected ? 'selected-row' : ''}>
                      <td>
                        <div className="cell-title">
                          <span className="cell-name">{row.name}</span>
                          {row.is_demo && <span className="badge badge-demo">演示</span>}
                          {!row.is_demo && row.stale && <span className="badge badge-warn">缓存</span>}
                        </div>
                        <div className="cell-sub num">
                          {row.code} · {row.selected ? '当前研究' : `夏普 ${rankLabel(row, 'sharpe')}`}
                        </div>
                      </td>
                      <td>{row.managers.length > 0 ? row.managers.join('、') : '—'}</td>
                      <td className="align-right num">
                        {row.aum != null ? fmtNumber(row.aum, 2) : '—'}
                      </td>
                      <td className="align-right num">
                        {fmtFee(row.fee_rate)}
                        <div className="cell-sub">排名 {rankLabel(row, 'fee_rate')}</div>
                      </td>
                      <td className={`align-right num ${pctClass(row.return_1y)}`}>
                        {fmtPct(row.return_1y)}
                      </td>
                      <td className={`align-right num ${pctClass(row.return_3y_annualized)}`}>
                        {fmtPct(row.return_3y_annualized)}
                        <div className="cell-sub">
                          排名 {rankLabel(row, 'return_3y_annualized')}
                        </div>
                      </td>
                      <td className="align-right num">{fmtNumber(row.sharpe, 2)}</td>
                      <td className={`align-right num ${pctClass(row.max_drawdown)}`}>
                        {fmtPct(row.max_drawdown)}
                      </td>
                      <td>
                        {row.rating != null ? (
                          <span className="stars" title={row.rating_note}>{stars(row.rating)}</span>
                        ) : (
                          <span className="muted" title={row.rating_note}>—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="footnote">
              {data.peers.note} 经理为现任经理名单，未接入任职年限/变更历史；规模多为季末、与净值日期不同步；
              排名仅在本页同类组样本内按近 1 年 / 近 3 年年化 / 夏普 / 最大回撤（越高越好）与管理费率（越低越好）计算，并列同值取同名次。
            </p>
          </div>

          <div className="callout fund-research-caveats">
            <div className="callout-title">口径与局限</div>
            <ul className="plain-list">
              {data.caveats.map((caveat, index) => (
                <li key={index}>{caveat}</li>
              ))}
            </ul>
            <p className="footnote">{data.disclaimer}</p>
            <div className="glossary-link-row">
              <GlossaryLink id="fund-style-box" label="风格箱与教学星级" />
              <GlossaryLink id="fund-nav" label="基金净值口径" />
              <GlossaryLink id="sharpe-calmar" label="夏普 / 卡玛 / 索提诺" />
            </div>
          </div>
        </>
      )}

      {state.error && data && (
        <div className="error-text small-text">刷新失败，显示上次数据：{state.error}</div>
      )}
    </section>
  );
}
