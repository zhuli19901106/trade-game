import { RefreshCw, Layers, Percent, Gauge } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type { EtfProfileResponse } from '../../types';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { ErrorState, LoadingState } from '../StateViews';
import { fmtDateTime, fmtNumber, fmtPct, fmtPrice, pctClass } from '../../lib/format';

function fmtFee(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(2)}%`;
}

function fmtPctNoSign(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function fmtYi(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${fmtNumber(value, digits)} 亿`;
}

function holdingKindLabel(kind: string | null): string {
  if (kind === 'jjcc') return '股票';
  if (kind === 'zqcc') return '债券';
  return '持仓';
}

export function EtfPanel({ symbol }: { symbol: string }) {
  const state = useApi(
    () => api.get<EtfProfileResponse>(`/api/instruments/${encodeURIComponent(symbol)}/etf`),
    [symbol],
  );
  const data = state.data;

  return (
    <div className="etf-layout">
      <section className="panel etf-panel">
        <div className="tape-head">
          <div className="panel-title">
            <Layers size={15} className="accent-icon" />
            ETF 资料
            <span className="muted small-text">折溢价 · 跟踪误差 · 费率 · 前十大持仓</span>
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
          <LoadingState text="正在加载 ETF 资料（净值、IOPV、指数日线与持仓）…" />
        )}

        {data && (
          <>
            {data.data_note && (
              <div
                className={`banner ${
                  data.is_demo || data.stale ? 'banner-warn' : 'banner-info'
                } compact-banner`}
              >
                <div>
                  <strong>
                    {data.is_demo ? '演示数据提示：' : data.stale ? '缓存数据提示：' : '数据说明：'}
                  </strong>
                  {data.data_note}
                </div>
              </div>
            )}

            <div className="etf-meta-line muted small-text">
              <span>{data.name}（{data.code}）</span>
              <span>{data.exchange ?? '—'}</span>
              <span>{data.asset_class ?? '—'}</span>
              <span>
                更新 <span className="num">{fmtDateTime(data.updated_at)}</span>
              </span>
            </div>

            <div className="etf-section">
              <div className="sub-panel-title">
                <Percent size={14} className="accent-icon" />
                折溢价与净值
                <span className="muted small-text">
                  口径：{data.premium.basis_label ?? '—'} · 频率：{data.premium.frequency ?? '—'} · 时间：{data.premium.as_of ?? '—'}
                </span>
              </div>
              <div className="stat-cards">
                <div className="stat-card">
                  <div className="stat-label">最新价</div>
                  <div className="stat-card-value num">{fmtPrice(data.premium.price, 3)}</div>
                  <div className="stat-card-sub">二级市场收盘 / 快照价</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">折溢价率</div>
                  <div
                    className={`stat-card-value num ${
                      data.premium.premium_rate != null &&
                      Math.abs(data.premium.premium_rate) >= 0.02
                        ? 'text-warn'
                        : ''
                    }`}
                  >
                    {fmtPct(data.premium.premium_rate)}
                  </div>
                  <div className="stat-card-sub">
                    最新价 ÷ {data.premium.basis === 'nav' ? '最新披露净值' : 'IOPV'} − 1；正溢价 / 负折价
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">IOPV 估值</div>
                  <div className="stat-card-value num">{fmtPrice(data.premium.iopv, 4)}</div>
                  <div className="stat-card-sub">行情源实时估算参考净值（非官方净值）</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">最新披露单位净值</div>
                  <div className="stat-card-value num">{fmtPrice(data.premium.latest_nav, 4)}</div>
                  <div className="stat-card-sub">
                    净值日期 <span className="num">{data.premium.nav_date ?? '—'}</span>
                  </div>
                </div>
              </div>
              <p className="footnote">
                {data.premium.note} 来源：{data.premium.source_label ?? '—'}。
              </p>
              <div className="glossary-link-row">
                <GlossaryLink id="etf-premium" label="ETF 折溢价与 IOPV" />
              </div>
            </div>

            <div className="etf-section">
              <div className="sub-panel-title">
                <Gauge size={14} className="accent-icon" />
                跟踪指数与跟踪误差
                {data.tracking.is_demo && <span className="badge badge-demo">演示</span>}
                {data.tracking.stale && <span className="badge badge-warn">缓存</span>}
                <span className="muted small-text">
                  跟踪标的：{data.tracking.target ?? '—'}
                  {data.tracking.index_name
                    ? ` · 对比指数：${data.tracking.index_name}（${data.tracking.index_symbol}）`
                    : ''}
                </span>
              </div>
              {data.tracking.available && data.tracking.windows.length > 0 ? (
                <div className="table-scroll">
                  <table className="data-table etf-tracking-table">
                    <thead>
                      <tr>
                        <th>窗口</th>
                        <th>区间</th>
                        <th className="align-right">交易日</th>
                        <th className="align-right">年化跟踪误差</th>
                        <th className="align-right">跟踪偏离</th>
                        <th className="align-right">基金区间收益</th>
                        <th className="align-right">指数区间收益</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.tracking.windows.map((window) => (
                        <tr key={window.key}>
                          <td>{window.label}</td>
                          <td className="num">
                            {window.start} ~ {window.end}
                          </td>
                          <td className="align-right num">{window.trading_days}</td>
                          <td className="align-right num">{fmtPctNoSign(window.tracking_error)}</td>
                          <td className={`align-right num ${pctClass(window.tracking_difference)}`}>
                            {fmtPct(window.tracking_difference)}
                          </td>
                          <td className={`align-right num ${pctClass(window.fund_return)}`}>
                            {fmtPct(window.fund_return)}
                          </td>
                          <td className={`align-right num ${pctClass(window.index_return)}`}>
                            {fmtPct(window.index_return)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="callout">
                  <strong>未计算跟踪误差：</strong>
                  {data.tracking.reason ?? '跟踪标的暂无可比指数日线。'}
                </div>
              )}
              <p className="footnote">
                方法：{data.tracking.method}。来源：{data.tracking.source_label ?? '—'}。
              </p>
              <details className="etf-details">
                <summary>跟踪误差口径与局限（{data.tracking.caveats.length} 条）</summary>
                <ul className="plain-list">
                  {data.tracking.caveats.map((caveat, index) => (
                    <li key={index}>{caveat}</li>
                  ))}
                </ul>
              </details>
              <div className="glossary-link-row">
                <GlossaryLink id="tracking-error" label="跟踪误差" />
              </div>
            </div>

            <div className="etf-two-col">
              <div className="etf-section">
                <div className="sub-panel-title">基金档案</div>
                <dl className="kv">
                  <dt>基金全称</dt>
                  <dd>{data.profile.full_name ?? '—'}</dd>
                  <dt>基金类型</dt>
                  <dd>{data.profile.fund_type ?? '—'}</dd>
                  <dt>成立日期</dt>
                  <dd className="num">{data.profile.inception_date ?? '—'}</dd>
                  <dt>成立规模</dt>
                  <dd>{data.profile.inception_scale ?? '—'}</dd>
                  <dt>净资产规模</dt>
                  <dd className="num">
                    {fmtYi(data.profile.aum)}
                    {data.profile.aum_date && (
                      <span className="muted">（截至 {data.profile.aum_date}）</span>
                    )}
                  </dd>
                  <dt>份额规模</dt>
                  <dd className="num">
                    {fmtYi(data.profile.shares, 4)}
                    {data.profile.shares_date && (
                      <span className="muted">（截至 {data.profile.shares_date}）</span>
                    )}
                  </dd>
                  <dt>基金管理人</dt>
                  <dd>{data.profile.company ?? '—'}</dd>
                  <dt>基金托管人</dt>
                  <dd>{data.profile.custodian ?? '—'}</dd>
                  <dt>基金经理</dt>
                  <dd>
                    {data.profile.managers.length > 0 ? data.profile.managers.join('、') : '—'}
                  </dd>
                  <dt>成立来分红</dt>
                  <dd>{data.profile.dividend ?? '—'}</dd>
                  <dt>业绩比较基准</dt>
                  <dd>{data.profile.benchmark ?? '—'}</dd>
                  <dt>跟踪标的</dt>
                  <dd>{data.profile.tracking_target ?? '—'}</dd>
                  {data.profile.objective && (
                    <>
                      <dt>投资目标</dt>
                      <dd>{data.profile.objective}</dd>
                    </>
                  )}
                </dl>
              </div>
              <div className="etf-section">
                <div className="sub-panel-title">费率结构</div>
                <dl className="kv">
                  <dt>管理费率</dt>
                  <dd className="num">{fmtFee(data.fees.management_fee)}</dd>
                  <dt>托管费率</dt>
                  <dd className="num">{fmtFee(data.fees.custody_fee)}</dd>
                  <dt>销售服务费率</dt>
                  <dd className="num">{fmtFee(data.fees.sales_service_fee)}</dd>
                  <dt>最高认购费率</dt>
                  <dd className="num">{fmtFee(data.fees.subscription_fee_max)}</dd>
                  <dt>最高赎回费率</dt>
                  <dd className="num">{fmtFee(data.fees.redemption_fee_max)}</dd>
                </dl>
                <p className="footnote">
                  {data.fees.note} 来源：{data.fees.source_label ?? '—'}。
                </p>
              </div>
            </div>

            <div className="etf-section">
              <div className="sub-panel-title">
                前十大持仓
                {data.holdings.kind && (
                  <span className="badge badge-muted">{holdingKindLabel(data.holdings.kind)}</span>
                )}
                {data.holdings.is_demo && <span className="badge badge-demo">演示</span>}
                {data.holdings.report_date && (
                  <span className="muted small-text">
                    报告期 <span className="num">{data.holdings.report_date}</span>
                    {data.holdings.period_label ? ` · ${data.holdings.period_label}` : ''}
                  </span>
                )}
              </div>
              {data.holdings.items.length > 0 ? (
                <>
                  <div className="table-scroll">
                    <table className="data-table etf-holdings-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>代码</th>
                          <th>名称</th>
                          <th className="align-right">占净值比例</th>
                          <th className="align-right">持有数量（万股）</th>
                          <th className="align-right">持仓市值（万元）</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.holdings.items.map((item) => (
                          <tr key={`${item.rank}-${item.code}`}>
                            <td className="num">{item.rank}</td>
                            <td className="num">{item.code ?? '—'}</td>
                            <td>{item.name}</td>
                            <td className="align-right num">
                              {item.weight_pct != null ? `${item.weight_pct.toFixed(2)}%` : '—'}
                            </td>
                            <td className="align-right num">
                              {item.shares_wan != null ? fmtNumber(item.shares_wan, 2) : '—'}
                            </td>
                            <td className="align-right num">
                              {item.market_value_wan != null
                                ? fmtNumber(item.market_value_wan, 2)
                                : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="footnote">
                    前十大合计占净值{' '}
                    {data.holdings.top10_weight_pct != null
                      ? `${data.holdings.top10_weight_pct.toFixed(2)}%`
                      : '—'}
                    。{data.holdings.note}
                  </p>
                </>
              ) : (
                <div className="callout">{data.holdings.note}</div>
              )}
            </div>

            <div className="callout etf-caveats">
              <div className="callout-title">口径与局限</div>
              <ul className="plain-list">
                {data.caveats.map((caveat, index) => (
                  <li key={index}>{caveat}</li>
                ))}
              </ul>
              <p className="footnote">{data.disclaimer}</p>
            </div>
          </>
        )}

        {state.error && data && (
          <div className="error-text small-text">刷新失败，显示上次数据：{state.error}</div>
        )}
      </section>
    </div>
  );
}
