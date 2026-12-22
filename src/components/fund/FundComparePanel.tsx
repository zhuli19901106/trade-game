import { useCallback, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { RefreshCw, Scale, X } from 'lucide-react';
import { api } from '../../api/client';
import type { FundCompareItem, FundCompareResponse } from '../../types';
import { ErrorState, LoadingState } from '../StateViews';
import { GlossaryLink } from '../GlossaryLink';
import { fmtDateTime, fmtNumber, fmtPct, pctClass, stars } from '../../lib/format';

function fmtFee(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(2)}%`;
}

function fmtRate(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function fmtAum(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  return `${fmtNumber(value, 2)} 亿`;
}

interface CompareRow {
  label: string;
  render: (item: FundCompareItem) => ReactNode;
}

const ROWS: CompareRow[] = [
  {
    label: '类别 / 类型',
    render: (item) => item.fund.category ?? '—',
  },
  {
    label: '现任经理',
    render: (item) => {
      const names = item.fund.managers.join('、') || '—';
      const profile = item.manager_profiles.items[0];
      return (
        <>
          <div>{names}</div>
          {profile?.work_time && (
            <div className="cell-sub">从业年限（源站）：{profile.work_time}</div>
          )}
        </>
      );
    },
  },
  {
    label: '规模',
    render: (item) => (
      <>
        <div className="num">{fmtAum(item.fund.aum)}</div>
        {item.fund.aum_date && <div className="cell-sub num">截至 {item.fund.aum_date}</div>}
      </>
    ),
  },
  {
    label: '管理费率',
    render: (item) => <span className="num">{fmtFee(item.fund.fee_rate)}</span>,
  },
  {
    label: '教学星级（非晨星官方）',
    render: (item) => (
      <>
        {item.fund.rating != null ? (
          <>
            <span className="stars">{stars(item.fund.rating)}</span>{' '}
            <span className="num">{item.fund.rating} 星</span>
          </>
        ) : (
          '—'
        )}
        <div className="cell-sub">样本内近 3 年夏普分位</div>
      </>
    ),
  },
  {
    label: '近 1 月',
    render: (item) => (
      <span className={`num ${pctClass(item.fund.return_1m)}`}>{fmtPct(item.fund.return_1m)}</span>
    ),
  },
  {
    label: '近 3 月',
    render: (item) => (
      <span className={`num ${pctClass(item.fund.return_3m)}`}>{fmtPct(item.fund.return_3m)}</span>
    ),
  },
  {
    label: '近 6 月',
    render: (item) => (
      <span className={`num ${pctClass(item.fund.return_6m)}`}>{fmtPct(item.fund.return_6m)}</span>
    ),
  },
  {
    label: '近 1 年',
    render: (item) => (
      <span className={`num ${pctClass(item.fund.return_1y)}`}>{fmtPct(item.fund.return_1y)}</span>
    ),
  },
  {
    label: '近 3 年年化',
    render: (item) => (
      <span className={`num ${pctClass(item.risk_stats.return_3y_annualized)}`}>
        {fmtPct(item.risk_stats.return_3y_annualized)}
      </span>
    ),
  },
  {
    label: '年化波动',
    render: (item) => <span className="num">{fmtRate(item.risk_stats.annualized_vol)}</span>,
  },
  {
    label: '夏普比率',
    render: (item) => <span className="num">{fmtNumber(item.risk_stats.sharpe, 2)}</span>,
  },
  {
    label: '索提诺比率',
    render: (item) => <span className="num">{fmtNumber(item.risk_stats.sortino, 2)}</span>,
  },
  {
    label: '最大回撤',
    render: (item) => (
      <span className={`num ${pctClass(item.risk_stats.max_drawdown)}`}>
        {fmtPct(item.risk_stats.max_drawdown)}
      </span>
    ),
  },
  {
    label: '卡玛比率',
    render: (item) => <span className="num">{fmtNumber(item.risk_stats.calmar, 2)}</span>,
  },
  {
    label: '正收益日占比',
    render: (item) => (
      <span className="num">{fmtRate(item.risk_stats.positive_day_ratio, 1)}</span>
    ),
  },
  {
    label: '全样本夏普排名 / 分位',
    render: (item) =>
      item.rating_explanation.sample_rank ? (
        <>
          <div className="num">
            {item.rating_explanation.sample_rank}/{item.rating_explanation.sample_size}
          </div>
          {item.rating_explanation.sample_percentile != null && (
            <div className="cell-sub num">
              样本内分位 {(item.rating_explanation.sample_percentile * 100).toFixed(0)}%（非晨星官方）
            </div>
          )}
        </>
      ) : (
        '—'
      ),
  },
  {
    label: '同类组夏普排名',
    render: (item) => (
      <>
        {item.rating_explanation.peer_rank
          ? `${item.rating_explanation.peer_rank}/${item.rating_explanation.peer_total}`
          : '—'}
        <div className="cell-sub">{item.rating_explanation.peer_group} · 样本较小</div>
      </>
    ),
  },
  {
    label: '简化风格箱（前十大持仓代理）',
    render: (item) =>
      item.style_box.available ? (
        <>
          <strong>{item.style_box.size} · {item.style_box.style}</strong>
          <div className="cell-sub">
            中位市值 {fmtNumber(item.style_box.metrics.weighted_median_market_cap_yi, 2)} 亿 · PE{' '}
            {fmtNumber(item.style_box.metrics.weighted_median_pe, 2)}
          </div>
        </>
      ) : (
        <span className="muted">{item.style_box.reason ?? '未生成'}</span>
      ),
  },
  {
    label: '数据状态',
    render: (item) => (
      <>
        {item.is_demo && <span className="badge badge-demo">演示</span>}
        {!item.is_demo && item.stale && <span className="badge badge-warn">缓存</span>}
        {!item.is_demo && !item.stale && <span className="badge badge-live">真实</span>}
      </>
    ),
  },
];

export function FundComparePanel({
  codes,
  onClose,
}: {
  codes: string[];
  onClose?: () => void;
}) {
  const key = codes.join(',');
  const [data, setData] = useState<FundCompareResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .post<FundCompareResponse>('/api/funds/compare', { codes })
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  return (
    <section className="panel fund-compare-panel">
      <div className="tape-head">
        <div className="panel-title">
          <Scale size={15} className="accent-icon" />
          基金对比（{codes.length} 只）
          <span className="muted small-text">并排比较只做数值对照，不构成推荐或买卖建议</span>
        </div>
        <div className="tape-head-right">
          {data?.is_demo && <span className="badge badge-demo">含演示数据</span>}
          {data?.stale && <span className="badge badge-warn">含缓存数据</span>}
          <button type="button" className="btn btn-sm" onClick={reload} disabled={loading}>
            <RefreshCw size={13} className={loading ? 'spin' : ''} />
            刷新
          </button>
          {onClose && (
            <button type="button" className="btn btn-sm" onClick={onClose}>
              <X size={13} />
              收起对比
            </button>
          )}
        </div>
      </div>

      {loading && !data && <LoadingState text="正在加载基金对比数据（含风险指标/风格箱/经理信息）…" />}
      {error && !data && <ErrorState message={error} onRetry={reload} />}

      {data && (
        <>
          <div className="table-scroll">
            <table className="data-table fund-compare-table">
              <thead>
                <tr>
                  <th>指标</th>
                  {data.items.map((item) => (
                    <th key={item.fund.code}>
                      <div className="cell-title">
                        <span className="cell-name">{item.fund.name}</span>
                        {item.is_demo && <span className="badge badge-demo">演示</span>}
                        {!item.is_demo && item.stale && <span className="badge badge-warn">缓存</span>}
                      </div>
                      <div className="cell-sub num">
                        {item.fund.code} · {item.fund.category}
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ROWS.map((row) => (
                  <tr key={row.label}>
                    <td className="fund-compare-label">{row.label}</td>
                    {data.items.map((item) => (
                      <td key={`${row.label}-${item.fund.code}`} className="fund-compare-cell">
                        {row.render(item)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="footnote">
            数据生成时间 <span className="num">{fmtDateTime(data.generated_at)}</span>；各项来源/缓存/演示状态见列头与数据状态行。
          </p>
          <div className="callout">
            <div className="callout-title">对比口径与局限</div>
            <ul className="plain-list">
              {data.caveats.map((caveat, index) => (
                <li key={index}>{caveat}</li>
              ))}
            </ul>
            <p className="footnote">{data.disclaimer}</p>
            <div className="glossary-link-row">
              <GlossaryLink id="fund-style-box" label="风格箱与教学星级" />
              <GlossaryLink id="sharpe-calmar" label="夏普 / 卡玛 / 索提诺" />
              <GlossaryLink id="fund-nav" label="基金净值口径" />
            </div>
          </div>
        </>
      )}

      {error && data && (
        <div className="error-text small-text">刷新失败，显示上次数据：{error}</div>
      )}
    </section>
  );
}
