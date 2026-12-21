import { useMemo, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowUp, ArrowUpDown, FlaskConical, Layers } from 'lucide-react';
import { api } from '../api/client';
import { useLiveApi } from '../hooks/useLiveApi';
import { navigate } from '../hooks/useHashRoute';
import { activateOnKey } from '../lib/a11y';
import type { SectorDetailResponse } from '../types';
import { PageHeader } from '../components/PageHeader';
import { PanelShell, DataMeta } from '../components/situation/PanelShell';
import { GlossaryLink } from '../components/GlossaryLink';
import { SectorFinancialCompare } from '../components/SectorFinancialCompare';
import { LoadingState, ErrorState, EmptyState } from '../components/StateViews';
import {
  digitsForPrice,
  fmtCompact,
  fmtNumber,
  fmtPrice,
  fmtPctPoint,
  pctClass,
} from '../lib/format';

function formatFlow(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  const abs = Math.abs(value);
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)} 万`;
  return `${sign}${abs.toFixed(0)}`;
}

function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

type SortKey = 'default' | 'pct_chg' | 'price' | 'amount' | 'turnover' | 'pe';

export function SectorPage({ code }: { code: string }) {
  const sector = useLiveApi(
    () => api.get<SectorDetailResponse>(`/api/market/sector/${encodeURIComponent(code)}`),
    [code],
    60000,
  );
  const [sortKey, setSortKey] = useState<SortKey>('default');
  const [sortDir, setSortDir] = useState<'desc' | 'asc'>('desc');
  const data = sector.data;
  const stats = data?.stats ?? null;
  const isSina = data?.source === 'sina';
  const displayed = data?.members.length ?? 0;
  const total = data?.members_total ?? null;
  const members = data?.members ?? [];

  const sortedMembers = useMemo(() => {
    if (sortKey === 'default') return members;
    const factor = sortDir === 'desc' ? -1 : 1;
    return [...members].sort((a, b) => {
      const av = a[sortKey] as number | null | undefined;
      const bv = b[sortKey] as number | null | undefined;
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return (av - bv) * factor;
    });
  }, [members, sortKey, sortDir]);

  const peers = useMemo(() => {
    const pes = members
      .map((item) => item.pe)
      .filter((value): value is number => value != null && Number.isFinite(value) && value > 0);
    const turnovers = members
      .map((item) => item.turnover)
      .filter((value): value is number => value != null && Number.isFinite(value));
    const amounts = members
      .map((item) => item.amount)
      .filter((value): value is number => value != null && Number.isFinite(value));
    const withPct = members.filter((item) => item.pct_chg != null);
    const top = withPct.length
      ? withPct.reduce((best, item) => ((item.pct_chg ?? -Infinity) > (best.pct_chg ?? -Infinity) ? item : best))
      : null;
    const bottom = withPct.length
      ? withPct.reduce((worst, item) => ((item.pct_chg ?? Infinity) < (worst.pct_chg ?? Infinity) ? item : worst))
      : null;
    return {
      peCount: pes.length,
      peMedian: median(pes),
      turnoverMedian: median(turnovers),
      turnoverCount: turnovers.length,
      amountMedian: median(amounts),
      amountCount: amounts.length,
      top,
      bottom,
    };
  }, [members]);

  const topGainerSymbol =
    data?.lead_stock?.symbol ??
    members.reduce<string | null>((best, item) => {
      if (item.pct_chg == null) return best;
      if (!best) return item.symbol;
      const bestItem = members.find((entry) => entry.symbol === best);
      return (item.pct_chg ?? -Infinity) > (bestItem?.pct_chg ?? -Infinity) ? item.symbol : best;
    }, null);

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((direction) => (direction === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
  }

  function sortIcon(key: SortKey) {
    if (sortKey !== key) return <ArrowUpDown size={11} className="th-sort-icon" />;
    return sortDir === 'desc' ? (
      <ArrowDown size={11} className="th-sort-icon active" />
    ) : (
      <ArrowUp size={11} className="th-sort-icon active" />
    );
  }

  return (
    <div className="page sector-page">
      <nav className="breadcrumb" aria-label="面包屑">
        <button type="button" className="link-btn" onClick={() => navigate('/')}>
          态势全景
        </button>
        <span className="muted">/</span>
        <span className="muted">板块主线</span>
        <span className="muted">/</span>
        <span className="breadcrumb-current">{data?.name || code}</span>
      </nav>
      <PageHeader
        title={data ? `板块详情 · ${data.name}` : `板块详情 · ${code}`}
        subtitle="查看板块涨幅、主力净流入（估算）与成分股统计；点击成分股进入个股详情。"
        actions={
          <>
            {data?.lead_stock?.symbol && (
              <button
                type="button"
                className="btn"
                title="把领涨股带入研究实验室的收益归因（Beta / Alpha）页签"
                onClick={() =>
                  navigate(
                    `/lab?tab=attribution&symbols=${encodeURIComponent(data.lead_stock?.symbol ?? '')}`,
                  )
                }
              >
                <FlaskConical size={14} />
                领涨股送入实验室
              </button>
            )}
            <button type="button" className="btn" onClick={() => navigate('/')}>
              <ArrowLeft size={14} />
              返回态势全景
            </button>
          </>
        }
      />
      <PanelShell
        title={data ? `${data.name}（${data.code}）` : code}
        icon={<Layers size={15} className="accent-icon" />}
        meta={<DataMeta data={data} />}
        explain={
          <>
            <p>
              <strong>数据：</strong>行业 / 概念 / 地域板块优先来自东方财富板块列表 / 成分接口；东财限流时<strong>三类板块</strong>都会自动切换
              <strong>新浪备用源</strong>（来源徽标显示“新浪财经（备用源）”：行业走 newSinaHy，概念 / 地域走 newFLJK，代码分别为
              <code>new_xxx</code> / <code>gn_xxx</code> / <code>diyu_xxx</code>）。新浪源提供成分股涨幅、最新价、成交额、换手率、市盈率，但
              <strong>不提供主力净流入</strong>（显示 —）；若新浪备用源也失败则回退缓存或演示数据（带「演示」标记）。
            </p>
            <p>
              <strong>统计口径：</strong>上涨 / 下跌 / 平盘、平均涨跌幅与合计成交额<strong>仅统计下方表格中展示的成分股</strong>
              （行业新浪源在总数 ≤ 100 时为全部成分股，否则为按涨幅排序前 100；东财源按涨幅取前 20）。若只覆盖部分成分股，上方会标注“部分数据，不代表全板块”。
            </p>
            <p>
              <strong>用途与局限：</strong>从板块主线或板块快讯下钻，看看这条线里哪些股票在领涨、成交与估值大致如何；板块分类与涨跌幅口径由数据源定义，不构成推荐。
            </p>
            <p>
              <strong>财务摘要对比：</strong>按需读取展示成分股前 N 只的东财 F10 最新报告期数据（与个股「基本面」tab
              共用逐只缓存），展示 ROE、营收/净利同比、毛利率/净利率、资产负债率的中位数与明细。报告期为累计口径、各公司可能不同期，混合报告期会明确提示；样本为涨幅头部，存在选择偏差，不代表全板块。
            </p>
            <p className="glossary-link-row">
              <GlossaryLink id="sectors" label="板块主线" />
              <GlossaryLink id="main-inflow" label="主力净流入" />
              <GlossaryLink id="pe-turnover" label="市盈率/换手率" />
              <GlossaryLink id="provenance" label="数据溯源" />
            </p>
          </>
        }
      >
        {!data && sector.loading && <LoadingState text="加载板块成分…" />}
        {!data && sector.error && <ErrorState message={sector.error} onRetry={sector.reload} />}
        {data && (
          <>
            <div className="stat-grid sector-stat-grid">
              <div className="stat-box">
                <div className="stat-label">板块涨幅</div>
                <div className={`stat-value ${pctClass(data.pct_chg)}`}>{fmtPctPoint(data.pct_chg)}</div>
              </div>
              <div className="stat-box">
                <div className="stat-label">主力净流入（估算）</div>
                <div className={`stat-value ${pctClass(data.main_inflow)}`}>
                  {formatFlow(data.main_inflow)}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">成分股（展示 / 总数）</div>
                <div className="stat-value stat-value-small">
                  {displayed}
                  {total != null ? ` / ${total}` : ''}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">上涨 / 下跌 / 平盘</div>
                <div className="stat-value stat-value-small">
                  {stats ? (
                    <>
                      <span className="up num">{stats.up}</span> / <span className="down num">{stats.down}</span> /{' '}
                      <span className="muted num">{stats.flat}</span>
                    </>
                  ) : (
                    '—'
                  )}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">平均涨跌幅（展示成分股）</div>
                <div className={`stat-value ${pctClass(stats?.avg_pct)}`}>
                  {fmtPctPoint(stats?.avg_pct)}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">领涨股</div>
                {data.lead_stock ? (
                  <button
                    type="button"
                    className="sector-stat-btn"
                    title="进入个股详情"
                    onClick={() => navigate(`/market/${data.lead_stock?.symbol ?? ''}`)}
                  >
                    <span className="sector-lead-name">{data.lead_stock.name}</span>{' '}
                    <span className={`num ${pctClass(data.lead_stock.pct_chg)}`}>
                      {fmtPctPoint(data.lead_stock.pct_chg)}
                    </span>
                  </button>
                ) : (
                  <div className="stat-value stat-value-small">—</div>
                )}
              </div>
            </div>

            {stats && (
              <p className="sector-stats-line">
                统计口径：{stats.basis}
                {stats.partial ? ' · 部分数据，不代表全板块' : ''}；展示成分股合计成交额{' '}
                {fmtCompact(stats.amount_total)}
                {stats.amount_total != null ? ' 元' : ''}
                {isSina && '；新浪备用源无主力净流入字段（显示 —）'}
              </p>
            )}

            {stats && displayed > 0 && (
              <div className="peer-section">
                <div className="peer-head">
                  <span className="peer-title">同业对比（展示成分股）</span>
                  <span className="muted small-text">中位数对极端值更稳健；亏损 / 缺失的 PE 剔除，仅作相对参考</span>
                </div>
                <div className="peer-grid">
                  <div className="peer-card">
                    <span className="peer-label">市盈率中位数</span>
                    <span className="peer-value num">
                      {peers.peMedian != null ? fmtNumber(peers.peMedian, 2) : '—'}
                    </span>
                    <span className="peer-sub">
                      有效样本 {peers.peCount} / {displayed} 只（剔除 ≤0 与缺失）
                    </span>
                  </div>
                  <div className="peer-card">
                    <span className="peer-label">换手率中位数</span>
                    <span className="peer-value num">
                      {peers.turnoverMedian != null ? `${peers.turnoverMedian.toFixed(2)}%` : '—'}
                    </span>
                    <span className="peer-sub">
                      有效样本 {peers.turnoverCount} / {displayed} 只
                    </span>
                  </div>
                  <div className="peer-card">
                    <span className="peer-label">成交额中位数</span>
                    <span className="peer-value num">{fmtCompact(peers.amountMedian)}</span>
                    <span className="peer-sub">
                      有效样本 {peers.amountCount} / {displayed} 只
                    </span>
                  </div>
                  <div className="peer-card">
                    <span className="peer-label">展示成分中领涨 / 最弱</span>
                    <span className="peer-value peer-value-small">
                      {peers.top ? (
                        <button
                          type="button"
                          className="peer-stock-btn"
                          onClick={() => navigate(`/market/${peers.top?.symbol ?? ''}`)}
                        >
                          <span className="num">{peers.top.name}</span>{' '}
                          <span className={`num ${pctClass(peers.top.pct_chg)}`}>
                            {fmtPctPoint(peers.top.pct_chg)}
                          </span>
                        </button>
                      ) : (
                        '—'
                      )}
                    </span>
                    <span className="peer-sub">
                      {peers.bottom
                        ? `最弱：${peers.bottom.name} ${fmtPctPoint(peers.bottom.pct_chg)}`
                        : '—'}
                    </span>
                  </div>
                </div>
                {stats.partial && (
                  <p className="peer-note">
                    注意：以上对比仅基于展示的 {displayed} 只（{stats.basis}），若为涨幅头部样本则存在选择偏差，不代表全板块平均水平。
                  </p>
                )}
              </div>
            )}

            {displayed === 0 ? (
              <EmptyState message="该板块暂无成分数据，或接口暂不可用。" />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>股票</th>
                      <th className="align-right">
                        <button
                          type="button"
                          className={`th-sort ${sortKey === 'price' ? 'active' : ''}`}
                          title="按最新价排序（再次点击切换升序/降序）"
                          onClick={() => toggleSort('price')}
                        >
                          最新价 {sortIcon('price')}
                        </button>
                      </th>
                      <th className="align-right">
                        <button
                          type="button"
                          className={`th-sort ${sortKey === 'pct_chg' ? 'active' : ''}`}
                          title="按涨跌幅排序（再次点击切换升序/降序）"
                          onClick={() => toggleSort('pct_chg')}
                        >
                          涨跌幅 {sortIcon('pct_chg')}
                        </button>
                      </th>
                      <th className="align-right">
                        <button
                          type="button"
                          className={`th-sort ${sortKey === 'amount' ? 'active' : ''}`}
                          title="按成交额排序（再次点击切换升序/降序）"
                          onClick={() => toggleSort('amount')}
                        >
                          成交额 {sortIcon('amount')}
                        </button>
                      </th>
                      <th className="align-right">
                        <button
                          type="button"
                          className={`th-sort ${sortKey === 'turnover' ? 'active' : ''}`}
                          title="按换手率排序（再次点击切换升序/降序）"
                          onClick={() => toggleSort('turnover')}
                        >
                          换手率 {sortIcon('turnover')}
                        </button>
                      </th>
                      <th className="align-right">
                        <button
                          type="button"
                          className={`th-sort ${sortKey === 'pe' ? 'active' : ''}`}
                          title="按市盈率排序（原始数值，含亏损负值；再次点击切换升序/降序）"
                          onClick={() => toggleSort('pe')}
                        >
                          市盈率 {sortIcon('pe')}
                        </button>
                      </th>
                      <th className="align-right">主力净流入（估算）</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedMembers.map((member, index) => (
                      <tr
                        key={member.symbol}
                        className="clickable-row"
                        tabIndex={0}
                        aria-label={`查看 ${member.name} 详情`}
                        onClick={() => navigate(`/market/${member.symbol}`)}
                        onKeyDown={(event) => activateOnKey(event, () => navigate(`/market/${member.symbol}`))}
                      >
                        <td className="num muted">{index + 1}</td>
                        <td>
                          <div className="cell-title">
                            <span className="cell-name">{member.name}</span>
                            {member.symbol === topGainerSymbol && (member.pct_chg ?? 0) > 0 && (
                              <span className="badge badge-muted">领涨</span>
                            )}
                            <span className="cell-sub num">{member.code}</span>
                          </div>
                        </td>
                        <td className="align-right num">{fmtPrice(member.price, digitsForPrice(member.price))}</td>
                        <td className={`align-right num ${pctClass(member.pct_chg)}`}>
                          {fmtPctPoint(member.pct_chg)}
                        </td>
                        <td className="align-right num">{fmtCompact(member.amount)}</td>
                        <td className="align-right num">
                          {member.turnover != null ? `${member.turnover.toFixed(2)}%` : '—'}
                        </td>
                        <td className="align-right num">
                          {member.pe != null ? fmtNumber(member.pe, 2) : '—'}
                        </td>
                        <td className={`align-right num ${pctClass(member.main_inflow)}`}>
                          {formatFlow(member.main_inflow)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {sector.error && (
              <div className="error-text small-text">刷新失败，显示上次数据：{sector.error}</div>
            )}
            {data.is_demo && (
              <div className="muted small-text">当前为演示数据：非真实板块与成分股。</div>
            )}
            {members.length > 0 && <SectorFinancialCompare code={data.code} sectorDisplayed={members.length} />}
            <p className="footnote">
              提示：成分股按涨幅降序排列；未收录在本地目录的股票会在点击后通过实时行情识别并进入详情页；日线历史不可用时自动回退演示数据。市盈率与涨跌幅口径来自数据源（腾讯 / 东财 / 新浪），不同软件可能不一致。
            </p>
          </>
        )}
      </PanelShell>
    </div>
  );
}
