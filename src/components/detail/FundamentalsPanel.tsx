import { Building2, RefreshCw } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type { FundamentalsResponse } from '../../types';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';
import { fmtCompact, fmtNumber, fmtPctPoint, fmtPrice, pctClass } from '../../lib/format';

function fmtYi(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs >= 1e12) return `${(value / 1e12).toFixed(2)} 万亿`;
  if (abs >= 1e8) return `${(value / 1e8).toFixed(2)} 亿`;
  return fmtCompact(value);
}

function fmtPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value.toFixed(digits)}%`;
}

export function FundamentalsPanel({ symbol }: { symbol: string }) {
  const state = useApi(
    () => api.get<FundamentalsResponse>(`/api/instruments/${encodeURIComponent(symbol)}/fundamentals`),
    [symbol],
  );
  const data = state.data;
  const latest = data?.reports[0] ?? null;
  const profile = data?.profile;
  const valuation = data?.valuation;

  const profileRows: { label: string; value: string | null }[] = profile
    ? [
        {
          label: '公司全称',
          value: profile.org_name
            ? `${profile.org_name}${profile.org_name_en ? `（${profile.org_name_en}）` : ''}`
            : null,
        },
        { label: '曾用名', value: profile.former_name },
        { label: '所属行业（东财）', value: profile.industry },
        { label: '所属行业（证监会）', value: profile.industry_csrc },
        {
          label: '上市市场',
          value: [profile.market, profile.security_type].filter(Boolean).join(' · ') || null,
        },
        {
          label: '成立 / 上市日期',
          value:
            profile.found_date || profile.listing_date
              ? `${profile.found_date ?? '—'} / ${profile.listing_date ?? '—'}${
                  profile.issue_price != null ? `（发行价 ${fmtNumber(profile.issue_price, 2)} 元）` : ''
                }`
              : null,
        },
        {
          label: '董事长 / 总经理',
          value:
            profile.chairman || profile.president
              ? `${profile.chairman ?? '—'} / ${profile.president ?? '—'}`
              : null,
        },
        {
          label: '董秘 / 法定代表人',
          value:
            profile.secretary || profile.legal_person
              ? `${profile.secretary ?? '—'} / ${profile.legal_person ?? '—'}`
              : null,
        },
        {
          label: '注册资本',
          value: profile.reg_capital != null ? `${fmtYi(profile.reg_capital * 10000)} 元` : null,
        },
        {
          label: '员工人数',
          value: profile.employees != null ? `${profile.employees.toLocaleString('zh-CN')} 人` : null,
        },
        { label: '办公地址', value: profile.address },
        { label: '注册地址', value: profile.reg_address },
        { label: '公司官网', value: profile.website },
        { label: '邮箱 / 电话', value: [profile.email, profile.phone].filter(Boolean).join(' / ') || null },
      ].filter((row) => row.value)
    : [];

  return (
    <div className="fundamentals-layout">
      <section className="panel">
        <div className="tape-head">
          <div className="panel-title">
            <Building2 size={15} className="accent-icon" />
            基本面摘要
            <span className="muted small-text">公司概况 · 财务指标 · 估值快照</span>
          </div>
          <div className="tape-head-right">
            {data && <SourceBadge isDemo={data.is_demo} sourceLabel={data.source_label} />}
            {data?.stale && <span className="badge badge-warn">缓存</span>}
            <button type="button" className="btn btn-sm" onClick={() => state.reload()}>
              <RefreshCw size={13} className={state.loading ? 'spin' : ''} />
              刷新
            </button>
          </div>
        </div>

        {state.error && !data && <ErrorState message={state.error} onRetry={state.reload} />}
        {state.loading && !data && <LoadingState text="加载基本面与财务指标…" />}
        {data?.is_demo && (
          <div className="banner banner-warn compact-banner">
            当前基本面为演示数据：仅用于界面演示与流程验证，不代表任何真实公司或真实财务状况。
          </div>
        )}

        {data && (
          <>
            {latest && (
              <div className="flow-window-grid fund-highlights">
                <div className="flow-window-card">
                  <div className="flow-window-label">营业总收入（{latest.report_name}）</div>
                  <div className="flow-window-value num">{fmtYi(latest.revenue)}</div>
                  <div className="flow-window-sub num">
                    同比 <span className={pctClass(latest.revenue_yoy)}>{fmtPctPoint(latest.revenue_yoy)}</span> ·
                    公告日 {latest.notice_date ?? '—'}
                  </div>
                </div>
                <div className="flow-window-card">
                  <div className="flow-window-label">归母净利润（{latest.report_name}）</div>
                  <div className="flow-window-value num">{fmtYi(latest.net_profit)}</div>
                  <div className="flow-window-sub num">
                    同比 <span className={pctClass(latest.net_profit_yoy)}>{fmtPctPoint(latest.net_profit_yoy)}</span>
                    {latest.deducted_profit != null && (
                      <> · 扣非 {fmtYi(latest.deducted_profit)}</>
                    )}
                  </div>
                </div>
                <div className="flow-window-card">
                  <div className="flow-window-label">加权 ROE（{latest.report_name}）</div>
                  <div className="flow-window-value num">{fmtPct(latest.roe)}</div>
                  <div className="flow-window-sub num">
                    报告期累计 · 非年化；每股净资产 {fmtNumber(latest.bps, 2)}
                  </div>
                </div>
                <div className="flow-window-card">
                  <div className="flow-window-label">毛利率 / 净利率</div>
                  <div className="flow-window-value num">{fmtPct(latest.gross_margin)}</div>
                  <div className="flow-window-sub num">
                    净利率 {fmtPct(latest.net_margin)} · 资产负债率 {fmtPct(latest.debt_ratio)}
                  </div>
                </div>
              </div>
            )}

            <div className="fund-two-col">
              <div className="fund-block">
                <div className="fund-block-title">公司概况</div>
                {profileRows.length > 0 ? (
                  <dl className="kv fund-kv">
                    {profileRows.map((row) => (
                      <div key={row.label} className="fund-kv-row">
                        <dt>{row.label}</dt>
                        <dd>{row.value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : (
                  <EmptyState message="公司概况暂不可用（财务指标不受影响）。" />
                )}
                {profile?.business_scope && (
                  <details className="fund-details">
                    <summary>经营范围</summary>
                    <p>{profile.business_scope}</p>
                  </details>
                )}
              </div>

              <div className="fund-block">
                <div className="fund-block-title">
                  估值快照
                  <span className="muted small-text">
                    腾讯行情快照{valuation?.timestamp ? ` · ${valuation.timestamp}` : ''}（与财报期不同步）
                  </span>
                </div>
                {valuation ? (
                  <div className="fund-valuation-grid">
                    <div className="flow-window-card">
                      <div className="flow-window-label">最新价</div>
                      <div className="flow-window-value num">{fmtPrice(valuation.price, 2)}</div>
                      <div className="flow-window-sub">元</div>
                    </div>
                    <div className="flow-window-card">
                      <div className="flow-window-label">市盈率 PE</div>
                      <div className="flow-window-value num">
                        {valuation.pe != null ? fmtNumber(valuation.pe, 2) : '—'}
                      </div>
                      <div className="flow-window-sub">快照口径，亏损可能为负</div>
                    </div>
                    <div className="flow-window-card">
                      <div className="flow-window-label">市净率 PB</div>
                      <div className="flow-window-value num">
                        {valuation.pb != null ? fmtNumber(valuation.pb, 2) : '—'}
                      </div>
                      <div className="flow-window-sub">快照口径</div>
                    </div>
                    <div className="flow-window-card">
                      <div className="flow-window-label">总市值</div>
                      <div className="flow-window-value num">{fmtYi(valuation.total_market_cap)}</div>
                      <div className="flow-window-sub num">
                        流通 {fmtYi(valuation.float_market_cap)}
                      </div>
                    </div>
                  </div>
                ) : (
                  <EmptyState message="暂无估值快照（行情源不可用或为演示模式）。" />
                )}
                {profile?.profile && (
                  <div className="fund-profile-text">
                    <div className="fund-block-title">公司简介</div>
                    <p>{profile.profile}</p>
                  </div>
                )}
              </div>
            </div>

            <div className="fund-block">
              <div className="fund-block-title">
                主要财务指标
                <span className="muted small-text">
                  报告期累计口径 · 最近 {data.reports.length} 期 · 按公告日期披露（非实时）
                </span>
              </div>
              <div className="table-scroll">
                <table className="data-table compact-table fund-table">
                  <thead>
                    <tr>
                      <th>报告期</th>
                      <th>公告日</th>
                      <th className="align-right">营业总收入</th>
                      <th className="align-right">营收同比</th>
                      <th className="align-right">归母净利润</th>
                      <th className="align-right">净利同比</th>
                      <th className="align-right">扣非净利润</th>
                      <th className="align-right">加权 ROE</th>
                      <th className="align-right">毛利率</th>
                      <th className="align-right">净利率</th>
                      <th className="align-right">资产负债率</th>
                      <th className="align-right">基本 EPS</th>
                      <th className="align-right">每股净资产</th>
                      <th className="align-right">每股经营现金流</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.reports.map((row) => (
                      <tr key={row.report_date ?? row.report_name}>
                        <td>
                          <div className="cell-title">
                            <span className="cell-name">{row.report_name}</span>
                          </div>
                          <div className="cell-sub num">{row.report_date}</div>
                        </td>
                        <td className="num muted">{row.notice_date ?? '—'}</td>
                        <td className="align-right num">{fmtYi(row.revenue)}</td>
                        <td className={`align-right num ${pctClass(row.revenue_yoy)}`}>
                          {fmtPctPoint(row.revenue_yoy)}
                        </td>
                        <td className="align-right num">{fmtYi(row.net_profit)}</td>
                        <td className={`align-right num ${pctClass(row.net_profit_yoy)}`}>
                          {fmtPctPoint(row.net_profit_yoy)}
                        </td>
                        <td className="align-right num">{fmtYi(row.deducted_profit)}</td>
                        <td className="align-right num">{fmtPct(row.roe)}</td>
                        <td className="align-right num">{fmtPct(row.gross_margin)}</td>
                        <td className="align-right num">{fmtPct(row.net_margin)}</td>
                        <td className="align-right num">{fmtPct(row.debt_ratio)}</td>
                        <td className="align-right num">{row.eps != null ? fmtNumber(row.eps, 2) : '—'}</td>
                        <td className="align-right num">{row.bps != null ? fmtNumber(row.bps, 2) : '—'}</td>
                        <td className="align-right num">
                          {row.ocf_per_share != null ? fmtNumber(row.ocf_per_share, 2) : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <p className="footnote">{data.note}</p>
            <div className="glossary-link-row glossary-link-row-pad">
              <GlossaryLink id="fundamentals" label="基本面指标" />
              <GlossaryLink id="pe-turnover" label="市盈率/市净率" />
              <GlossaryLink id="provenance" label="数据溯源" />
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
