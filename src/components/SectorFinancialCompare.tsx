import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Calculator, RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import type { SectorFinancialItem, SectorFundamentalsResponse } from '../types';
import { navigate } from '../hooks/useHashRoute';
import { activateOnKey } from '../lib/a11y';
import { SourceBadge } from './SourceBadge';
import { GlossaryLink } from './GlossaryLink';
import { EmptyState } from './StateViews';
import { fmtCompact, fmtNumber, fmtPctPoint, pctClass } from '../lib/format';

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

type FinSortKey =
  | 'default'
  | 'revenue'
  | 'revenue_yoy'
  | 'net_profit'
  | 'net_profit_yoy'
  | 'roe'
  | 'gross_margin'
  | 'net_margin'
  | 'debt_ratio';

function sortValue(item: SectorFinancialItem, key: FinSortKey): number | null {
  if (key === 'default') return null;
  const value = item[key];
  return value == null || !Number.isFinite(value) ? null : value;
}

export function SectorFinancialCompare({ code, sectorDisplayed }: { code: string; sectorDisplayed: number }) {
  const [limit, setLimit] = useState(10);
  const [data, setData] = useState<SectorFundamentalsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<FinSortKey>('default');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const [loadedCode, setLoadedCode] = useState<string | null>(null);

  const staleResult = data != null && loadedCode !== null && loadedCode !== code;

  async function load(nextLimit = limit) {
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<SectorFundamentalsResponse>(
        `/api/market/sector/${encodeURIComponent(code)}/fundamentals?limit=${nextLimit}`,
      );
      setData(response);
      setLoadedCode(code);
      setSortKey('default');
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : '加载失败');
    } finally {
      setLoading(false);
    }
  }

  const items = data?.items ?? [];
  const sorted = useMemo(() => {
    if (sortKey === 'default') return items;
    const factor = sortDir === 'desc' ? -1 : 1;
    return [...items].sort((a, b) => {
      const av = sortValue(a, sortKey);
      const bv = sortValue(b, sortKey);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return (av - bv) * factor;
    });
  }, [items, sortKey, sortDir]);

  function toggleSort(key: FinSortKey) {
    if (sortKey === key) {
      setSortDir((direction) => (direction === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
  }

  function sortIcon(key: FinSortKey) {
    if (sortKey !== key) return <ArrowUpDown size={11} className="th-sort-icon" />;
    return sortDir === 'desc' ? (
      <ArrowDown size={11} className="th-sort-icon active" />
    ) : (
      <ArrowUp size={11} className="th-sort-icon active" />
    );
  }

  function sortTh(label: string, key: FinSortKey, title: string) {
    return (
      <th className="align-right">
        <button
          type="button"
          className={`th-sort ${sortKey === key ? 'active' : ''}`}
          title={title}
          onClick={() => toggleSort(key)}
        >
          {label} {sortIcon(key)}
        </button>
      </th>
    );
  }

  const samples = data?.median_samples ?? {};
  const medians = data?.medians ?? null;
  const itemCount = items.length;

  return (
    <div className="peer-section sector-fin-section">
      <div className="peer-head">
        <span className="peer-title">
          <Calculator size={14} className="accent-icon" /> 财务摘要对比（F10）
        </span>
        <div className="sector-fin-controls">
          <label className="small-text muted" htmlFor="sector-fin-limit">
            样本数量
          </label>
          <select
            id="sector-fin-limit"
            className="input select-input sector-fin-select"
            value={limit}
            disabled={loading}
            onChange={(event) => {
              const next = Number(event.target.value);
              setLimit(next);
              if (data) void load(next);
            }}
          >
            <option value={5}>前 5 只</option>
            <option value={10}>前 10 只</option>
            <option value={15}>前 15 只</option>
            <option value={20}>前 20 只</option>
          </select>
          <button type="button" className="btn btn-sm" disabled={loading} onClick={() => void load()}>
            <RefreshCw size={12} className={loading ? 'spin' : ''} />
            {data ? '刷新财务摘要' : '加载财务摘要'}
          </button>
        </div>
      </div>
      {!data && !loading && !error && (
        <p className="sector-fin-hint">
          按板块展示顺序（涨幅降序）取前 {limit} 只成分股（当前展示 {sectorDisplayed} 只），逐只读取最新报告期的 F10
          财务指标并计算中位数。按需点击加载，避免一次请求过多标的；财务数据为报告期累计口径，混合报告期不可直接横比。
        </p>
      )}
      {loading && !data && <p className="sector-fin-hint">正在读取成分股最新财务指标（逐只缓存 1 小时/休市 6 小时）…</p>}
      {loading && data && <p className="sector-fin-hint">正在刷新财务摘要…</p>}
      {error && (
        <p className="error-text small-text">
          财务摘要加载失败：{error}（板块行情与上方内容不受影响）
        </p>
      )}
      {staleResult && (
        <p className="peer-note">当前显示的是上一个板块的财务摘要，请点击“刷新财务摘要”。</p>
      )}
      {data && !staleResult && (
        <>
          <div className="sector-fin-meta">
            <SourceBadge isDemo={data.is_demo} sourceLabel={data.source_label} />
            {data.stale && <span className="badge badge-warn">缓存</span>}
            <span className="muted small-text">
              {data.basis} · 纳入 {itemCount} 只
              {data.skipped.length > 0 ? ` · 未纳入 ${data.skipped.length} 只` : ''}
            </span>
          </div>
          {data.is_demo && (
            <div className="banner banner-warn compact-banner">
              {data.demo_count === itemCount && itemCount > 0
                ? '当前财务摘要为演示数据：仅用于界面演示与流程验证，不代表任何真实公司或真实财务状况。'
                : `部分成分股（${data.demo_count} / ${itemCount} 只）的财务数据为演示数据，已在表格中标注，不代表真实财务状况。`}
            </div>
          )}
          {data.period_mixed && (
            <div className="banner banner-warn compact-banner">
              注意：样本混合了多个报告期（{data.report_periods.join(' / ')}）。报告期为累计口径，不同报告期不能直接横比；
              请以各行“报告期”为准。
            </div>
          )}

          {medians && itemCount > 0 ? (
            <div className="peer-grid sector-fin-medians">
              {(
                [
                  ['roe', '加权 ROE 中位数', (v: number) => `${v.toFixed(2)}%`],
                  ['revenue_yoy', '营收同比中位数', (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`],
                  [
                    'net_profit_yoy',
                    '归母净利同比中位数',
                    (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`,
                  ],
                  ['gross_margin', '毛利率中位数', (v: number) => `${v.toFixed(2)}%`],
                ] as [keyof NonNullable<SectorFundamentalsResponse['medians']>, string, (v: number) => string][]
              ).map(([key, label, format]) => {
                const value = medians[key];
                const count = samples[key] ?? 0;
                const showClass = key === 'revenue_yoy' || key === 'net_profit_yoy';
                return (
                  <div className="peer-card" key={String(key)}>
                    <span className="peer-label">{label}</span>
                    <span className={`peer-value num ${showClass ? pctClass(value) : ''}`}>
                      {value != null ? format(value) : '—'}
                    </span>
                    <span className="peer-sub">
                      有效样本 {count} / {itemCount} 只（仅统计非空值）
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState message="该板块前几只成分股暂无可用的财务摘要（可能为 ETF / 指数 / 港股，或 F10 接口暂不可用）。" />
          )}

          {itemCount > 0 && (
            <div className="table-scroll">
              <table className="data-table sector-fin-table">
                <thead>
                  <tr>
                    <th>股票</th>
                    <th>报告期（公告日）</th>
                    {sortTh('营业总收入', 'revenue', '按营业总收入排序（报告期累计口径）')}
                    {sortTh('营收同比', 'revenue_yoy', '按营收同比排序；缺失值置底')}
                    {sortTh('归母净利润', 'net_profit', '按归母净利润排序（报告期累计口径）')}
                    {sortTh('净利同比', 'net_profit_yoy', '按归母净利润同比排序；缺失值置底')}
                    {sortTh('加权 ROE', 'roe', '按加权 ROE 排序（报告期累计未年化）；缺失值置底')}
                    {sortTh('毛利率', 'gross_margin', '按毛利率排序；缺失值置底')}
                    {sortTh('净利率', 'net_margin', '按净利率排序；缺失值置底')}
                    {sortTh('资产负债率', 'debt_ratio', '按资产负债率排序；缺失值置底')}
                    <th className="align-right">EPS</th>
                  </tr>
                </thead>
                <tbody>
                  {sorted.map((item) => (
                    <tr
                      key={item.symbol}
                      className="clickable-row"
                      tabIndex={0}
                      aria-label={`查看 ${item.name} 详情`}
                      onClick={() => navigate(`/market/${item.symbol}`)}
                      onKeyDown={(event) => activateOnKey(event, () => navigate(`/market/${item.symbol}`))}
                    >
                      <td>
                        <div className="cell-title">
                          <span className="cell-name">{item.name}</span>
                          {item.is_demo && <span className="badge badge-warn">演示</span>}
                        </div>
                        <div className="cell-sub num">
                          {item.code}
                          {item.pct_chg != null && (
                            <>
                              {' · '}
                              <span className={pctClass(item.pct_chg)}>{fmtPctPoint(item.pct_chg)}</span>
                            </>
                          )}
                        </div>
                      </td>
                      <td>
                        <div className="num">{item.report_name ?? '—'}</div>
                        <div className="cell-sub num">
                          {item.report_date ?? '—'}
                          {item.notice_date ? ` · 公告 ${item.notice_date}` : ''}
                        </div>
                      </td>
                      <td className="align-right num">{fmtYi(item.revenue)}</td>
                      <td className={`align-right num ${pctClass(item.revenue_yoy)}`}>
                        {fmtPctPoint(item.revenue_yoy)}
                      </td>
                      <td className="align-right num">{fmtYi(item.net_profit)}</td>
                      <td className={`align-right num ${pctClass(item.net_profit_yoy)}`}>
                        {fmtPctPoint(item.net_profit_yoy)}
                      </td>
                      <td className="align-right num">{fmtPct(item.roe)}</td>
                      <td className="align-right num">{fmtPct(item.gross_margin)}</td>
                      <td className="align-right num">{fmtPct(item.net_margin)}</td>
                      <td className="align-right num">
                        {fmtPct(item.debt_ratio)}
                        {item.debt_ratio != null && (
                          <div className="cell-sub">
                            速动 {item.quick_ratio != null ? fmtNumber(item.quick_ratio, 2) : '—'}
                          </div>
                        )}
                      </td>
                      <td className="align-right num">{item.eps != null ? fmtNumber(item.eps, 2) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {data.skipped.length > 0 && (
            <p className="sector-fin-hint">
              未纳入 {data.skipped.length} 只：
              {data.skipped
                .slice(0, 8)
                .map((entry) => `${entry.name ?? entry.symbol}（${entry.reason}）`)
                .join('；')}
              {data.skipped.length > 8 ? ' 等' : ''}
            </p>
          )}

          <p className="sector-fin-hint">{data.note}</p>
          <p className="sector-fin-hint">
            口径提示：财务指标与估值不是同一时间维度（估值见个股「基本面」tab 的行情快照）；中位数对极端值更稳健，但样本为
            板块展示的涨幅头部成分股，存在选择偏差。点击任意行进入个股详情查看完整公司概况与 8 期财务表。
          </p>
          <div className="glossary-link-row">
            <GlossaryLink id="fundamentals" label="基本面指标" />
            <GlossaryLink id="pe-turnover" label="市盈率/换手率" />
            <GlossaryLink id="provenance" label="数据溯源" />
          </div>
        </>
      )}
    </div>
  );
}
