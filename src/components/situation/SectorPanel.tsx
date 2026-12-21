import { useState } from 'react';
import { Layers } from 'lucide-react';
import { api } from '../../api/client';
import { useLiveApi } from '../../hooks/useLiveApi';
import { navigate } from '../../hooks/useHashRoute';
import { activateOnKey } from '../../lib/a11y';
import type { SectorsResponse } from '../../types';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { LoadingState, ErrorState, EmptyState } from '../StateViews';
import { fmtPctPoint, pctClass } from '../../lib/format';

const KINDS = [
  { key: 'industry', label: '行业' },
  { key: 'concept', label: '概念' },
  { key: 'region', label: '地区' },
];

function formatInflow(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  const abs = Math.abs(value);
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)} 万`;
  return `${sign}${abs.toFixed(0)}`;
}

interface SectorPanelProps {
  trading: boolean;
  refreshNonce: number;
}

export function SectorPanel({ trading, refreshNonce }: SectorPanelProps) {
  const [kind, setKind] = useState<'industry' | 'concept' | 'region'>('industry');
  const interval = trading ? 30000 : 300000;
  const sectors = useLiveApi(
    () => api.get<SectorsResponse>(`/api/market/sectors?kind=${kind}&limit=12`),
    [kind, refreshNonce],
    interval,
  );
  const data = sectors.data;

  return (
    <PanelShell
      title="板块主线"
      icon={<Layers size={15} className="accent-icon" />}
      meta={<DataMeta data={data} />}
      actions={
        <div className="seg" role="group" aria-label="板块类型">
          {KINDS.map((item) => (
            <button
              type="button"
              key={item.key}
              className={kind === item.key ? 'active' : ''}
              onClick={() => setKind(item.key as typeof kind)}
            >
              {item.label}
            </button>
          ))}
        </div>
      }
      explain={
        <>
          <p><strong>看什么：</strong>行业 / 概念 / 地区板块的当日涨幅、主力净流入与领涨股。板块行可点击查看成分股（东财源 Top 20；新浪备用源最多 100 只），领涨股可点击进入个股详情。</p>
          <p><strong>口径：</strong>板块行情优先来自东方财富板块列表；东财限流时行业 / 概念 / 地区都会切换新浪备用源（来源徽标显示“新浪财经（备用源）”，不提供主力净流入，显示 —）。主力净流入为东方财富估算口径（通常为超大单 + 大单净额，不等于机构真实持仓变化）；“领涨股”为板块内当日涨幅居前的样本股。</p>
          <p><strong>限制：</strong>当前公开接口未提供“风格板块”列表，因此本版只做行业 / 概念 / 地区；榜单仅展示涨幅靠前的板块，不代表全部板块，也不构成推荐。</p>
          <p className="glossary-link-row">
            <GlossaryLink id="sectors" label="板块主线" />
            <GlossaryLink id="main-inflow" label="主力净流入" />
            <GlossaryLink id="provenance" label="数据溯源" />
          </p>
        </>
      }
    >
      {!data && sectors.loading && <LoadingState text="加载板块行情…" />}
      {!data && sectors.error && <ErrorState message={sectors.error} onRetry={sectors.reload} />}
      {data && data.items.length === 0 && <EmptyState message="暂无板块数据" />}
      {data && data.items.length > 0 && (
        <>
          <div className="table-scroll sector-scroll">
            <table className="data-table sector-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>板块</th>
                  <th className="align-right">涨幅</th>
                  <th className="align-right">主力净流入</th>
                  <th>领涨股</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item, index) => (
                  <tr
                    key={item.code}
                    className="clickable-row"
                    tabIndex={0}
                    aria-label={`查看 ${item.name} 板块成分`}
                    onClick={() => navigate(`/sector/${item.code}`)}
                    onKeyDown={(event) => activateOnKey(event, () => navigate(`/sector/${item.code}`))}
                    title={`查看 ${item.name} 板块成分`}
                  >
                    <td className="num muted">{index + 1}</td>
                    <td>
                      <div className="cell-title">
                        <span className="cell-name">{item.name}</span>
                        <span className="cell-sub num">{item.code}</span>
                      </div>
                    </td>
                    <td className={`align-right num ${pctClass(item.pct_chg)}`}>{fmtPctPoint(item.pct_chg)}</td>
                    <td className={`align-right num ${pctClass(item.main_inflow)}`}>{formatInflow(item.main_inflow)}</td>
                    <td>
                      {item.lead_stock ? (
                        <button
                          type="button"
                          className="leader-link"
                          title={`查看 ${item.lead_stock.name}`}
                          onClick={(event) => {
                            event.stopPropagation();
                            navigate(`/market/${item.lead_stock?.symbol}`);
                          }}
                        >
                          <span>{item.lead_stock.name}</span>
                          <span className={`num ${pctClass(item.lead_stock.pct_chg)}`}>{fmtPctPoint(item.lead_stock.pct_chg)}</span>
                        </button>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {sectors.error && <div className="error-text small-text">刷新失败，显示上次数据：{sectors.error}</div>}
          <p className="footnote">
            点击板块行查看成分股 · 点击领涨股直达个股详情 · 主力净流入为估算口径（新浪备用源无此字段时显示 —），点击右上角 ? 查看说明。
          </p>
        </>
      )}
    </PanelShell>
  );
}
