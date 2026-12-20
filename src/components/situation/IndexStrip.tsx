import { navigate } from '../../hooks/useHashRoute';
import { useLiveApi } from '../../hooks/useLiveApi';
import { api } from '../../api/client';
import type { IndexStripResponse } from '../../types';
import { Sparkline } from '../Sparkline';
import { DataMeta } from './PanelShell';
import { fmtCompact, fmtPrice, fmtPctPoint, pctClass } from '../../lib/format';

interface IndexStripProps {
  trading: boolean;
  refreshNonce: number;
}

export function IndexStrip({ trading, refreshNonce }: IndexStripProps) {
  const interval = trading ? 5000 : 60000;
  const strip = useLiveApi(
    () => api.get<IndexStripResponse>('/api/market/index-strip'),
    [refreshNonce],
    interval,
  );
  const data = strip.data;

  return (
    <section className="index-strip-wrap" aria-label="主要指数">
      {!data && strip.loading && (
        <div className="index-strip">
          {Array.from({ length: 8 }).map((_, index) => (
            <div key={index} className="index-pill skeleton-index" />
          ))}
        </div>
      )}
      {!data && strip.error && (
        <div className="panel">
          <div className="state-box compact error-box">
            <span>指数快照加载失败：{strip.error}</span>
            <button type="button" className="btn btn-sm" onClick={strip.reload}>重试</button>
          </div>
        </div>
      )}
      {data && (
        <>
          <div className="index-strip">
            {data.items.map((item) => (
              <button
                type="button"
                key={item.symbol}
                className="index-pill"
                onClick={() => navigate(`/market/${item.symbol}`)}
                title={`查看 ${item.name} 详情`}
              >
                <div className="index-pill-top">
                  <span className="index-pill-name">{item.name}</span>
                  <span className="index-pill-code num">{item.code}</span>
                </div>
                <div className="index-pill-main">
                  <span className="index-pill-price num">{fmtPrice(item.price, 2)}</span>
                  <span className={`index-pill-pct num ${pctClass(item.pct_chg)}`}>
                    {fmtPctPoint(item.pct_chg)}
                  </span>
                </div>
                <div className="index-pill-bottom">
                  <span className="muted small-text num">额 {fmtCompact(item.amount)}</span>
                  {item.spark.length > 1 ? (
                    <Sparkline values={item.spark} width={54} height={18} />
                  ) : (
                    <span className={`index-pill-dot ${pctClass(item.pct_chg)}`} />
                  )}
                </div>
              </button>
            ))}
          </div>
          <div className="index-strip-meta">
            <DataMeta data={data} />
            {strip.error && <span className="error-text">刷新失败：{strip.error}</span>}
          </div>
        </>
      )}
    </section>
  );
}
