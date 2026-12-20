import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { RefreshCw, TrendingUp } from 'lucide-react';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import type { FundFlowDay, FundFlowResponse } from '../../types';
import { EChart } from '../EChart';
import { SourceBadge } from '../SourceBadge';
import { GlossaryLink } from '../GlossaryLink';
import { EmptyState, ErrorState, LoadingState } from '../StateViews';

function fmtFlow(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  if (abs >= 1e8) return `${sign}${(abs / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${sign}${(abs / 1e4).toFixed(0)} 万`;
  return `${sign}${abs.toFixed(0)}`;
}

function flowClass(value: number | null | undefined): string {
  if (value == null || value === 0) return 'muted';
  return value > 0 ? 'up' : 'down';
}

const WINDOWS: { key: '1' | '3' | '5' | '10'; label: string }[] = [
  { key: '1', label: '今日' },
  { key: '3', label: '3 日' },
  { key: '5', label: '5 日' },
  { key: '10', label: '10 日' },
];

const BREAKDOWN: {
  key: 'super_large_net' | 'large_net' | 'medium_net' | 'small_net';
  ratioKey: 'super_large_ratio' | 'large_ratio' | 'medium_ratio' | 'small_ratio';
  label: string;
}[] = [
  { key: 'super_large_net', ratioKey: 'super_large_ratio', label: '超大单' },
  { key: 'large_net', ratioKey: 'large_ratio', label: '大单' },
  { key: 'medium_net', ratioKey: 'medium_ratio', label: '中单' },
  { key: 'small_net', ratioKey: 'small_ratio', label: '小单' },
];

function flowTooltip(day: FundFlowDay): string {
  const rows: [string, number | null][] = [
    ['主力净流入', day.main_net],
    ['超大单', day.super_large_net],
    ['大单', day.large_net],
    ['中单', day.medium_net],
    ['小单', day.small_net],
  ];
  const pct = day.pct_chg != null ? `${day.pct_chg > 0 ? '+' : ''}${day.pct_chg.toFixed(2)}%` : '—';
  const pctColor = (day.pct_chg ?? 0) >= 0 ? '#f87171' : '#34d399';
  return `
    <div style="min-width:190px">
      <div style="font-weight:600;color:#e2e8f0;margin-bottom:4px">${day.date}
        <span style="font-weight:400;color:${pctColor};margin-left:6px">${pct}</span>
      </div>
      <div style="display:grid;grid-template-columns:auto auto;gap:2px 12px;font-size:11px">
        ${rows
          .map(
            ([label, value]) =>
              `<span>${label}</span><b style="color:${(value ?? 0) >= 0 ? '#f87171' : '#34d399'}">${fmtFlow(value)}</b>`,
          )
          .join('')}
      </div>
    </div>`;
}

export function FundFlowPanel({ symbol }: { symbol: string }) {
  const state = useApi(
    () => api.get<FundFlowResponse>(`/api/instruments/${encodeURIComponent(symbol)}/fundflow?days=30`),
    [symbol],
  );
  const data = state.data;

  const chartOption = useMemo<EChartsOption | null>(() => {
    if (!data || data.days.length === 0) return null;
    const recent = data.days.slice(-10);
    const values = recent.map((day) =>
      day.main_net == null ? 0 : Number((day.main_net / 1e8).toFixed(2)),
    );
    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 64, right: 18, top: 18, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: '#0d1522',
        borderColor: '#263043',
        textStyle: { color: '#cbd5e1', fontSize: 11 },
        formatter: (params: unknown) => {
          const list = (Array.isArray(params) ? params : [params]) as { dataIndex?: number }[];
          const index = list[0]?.dataIndex ?? -1;
          const day = index >= 0 ? recent[index] : undefined;
          return day ? flowTooltip(day) : '';
        },
      },
      xAxis: {
        type: 'category',
        data: recent.map((day) => day.date.slice(5)),
        axisLine: { lineStyle: { color: '#263043' } },
        axisTick: { show: false },
        axisLabel: { color: '#7c8aa0', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        splitNumber: 4,
        axisLabel: {
          color: '#7c8aa0',
          fontSize: 10,
          formatter: (value: string | number) => `${Number(value).toFixed(1)} 亿`,
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      series: [
        {
          name: '主力净流入',
          type: 'bar',
          data: values.map((value) => ({
            value,
            itemStyle: {
              color: value >= 0 ? 'rgba(245,72,74,0.78)' : 'rgba(22,199,132,0.78)',
            },
          })),
          barMaxWidth: 26,
        },
      ],
    };
  }, [data]);

  return (
    <div className="fundflow-layout">
      <section className="panel">
        <div className="tape-head">
          <div className="panel-title">
            <TrendingUp size={15} className="accent-icon" />
            个股资金流
            <span className="muted small-text">按成交金额分档估算 · 非真实机构账户</span>
          </div>
          <div className="tape-head-right">
            {data && <SourceBadge isDemo={data.is_demo} sourceLabel={data.source_label} />}
            {data?.stale && <span className="badge badge-warn">缓存 · 可能延迟</span>}
            <button type="button" className="btn btn-sm" onClick={() => state.reload()}>
              <RefreshCw size={13} className={state.loading ? 'spin' : ''} />
              刷新
            </button>
          </div>
        </div>

        {state.error && !data && <ErrorState message={state.error} onRetry={state.reload} />}
        {state.loading && !data && <LoadingState text="加载个股资金流…" />}
        {data?.is_demo && (
          <div className="banner banner-warn compact-banner">
            当前资金流为演示数据：东方财富资金流接口暂不可用（可能限流）或已开启强制演示模式，请勿据此判断真实资金动向。
          </div>
        )}

        {data && (
          <>
            <div className="flow-window-grid">
              {WINDOWS.map(({ key, label }) => {
                const window = data.windows[key];
                const span =
                  window?.start_date === window?.end_date
                    ? window?.end_date
                    : `${window?.start_date ?? '—'} ~ ${window?.end_date ?? '—'}`;
                return (
                  <div key={key} className="flow-window-card">
                    <div className="flow-window-label">{label}主力净流入</div>
                    <div className={`flow-window-value num ${flowClass(window?.main_net)}`}>
                      {fmtFlow(window?.main_net)}
                    </div>
                    <div className="flow-window-sub num">
                      {span} · {window?.days ?? 0} 个交易日
                    </div>
                  </div>
                );
              })}
            </div>

            {data.latest && (
              <div className="flow-breakdown">
                <div className="flow-breakdown-head">
                  <span className="peer-title">今日分单净流入（{data.latest.date}）</span>
                  <span className="muted small-text num">
                    收盘 {data.latest.close != null ? data.latest.close.toFixed(2) : '—'} · 涨跌幅{' '}
                    {data.latest.pct_chg != null
                      ? `${data.latest.pct_chg > 0 ? '+' : ''}${data.latest.pct_chg.toFixed(2)}%`
                      : '—'}{' '}
                    · 主力净占比{' '}
                    {data.latest.main_ratio != null ? `${data.latest.main_ratio.toFixed(2)}%` : '—'}
                  </span>
                </div>
                <div className="flow-breakdown-grid">
                  {BREAKDOWN.map(({ key, ratioKey, label }) => {
                    const value = data.latest?.[key] ?? null;
                    const ratio = data.latest?.[ratioKey] ?? null;
                    return (
                      <div key={key} className="flow-breakdown-card">
                        <div className="flow-window-label">{label}净流入</div>
                        <div className={`flow-breakdown-value num ${flowClass(value)}`}>
                          {fmtFlow(value)}
                        </div>
                        <div className="flow-window-sub num">
                          净占比 {ratio != null ? `${ratio > 0 ? '+' : ''}${ratio.toFixed(2)}%` : '—'}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="flow-chart-head">
              <span className="peer-title">近 10 个交易日主力净流入（亿元）</span>
              <span className="muted small-text">红柱净流入 / 绿柱净流出；悬停查看分单明细</span>
            </div>
            {chartOption ? (
              <EChart option={chartOption} height={280} />
            ) : (
              <EmptyState message="暂无资金流数据。" />
            )}
            <p className="footnote">{data.note}</p>
            <div className="glossary-link-row glossary-link-row-pad">
              <GlossaryLink id="main-inflow" label="主力净流入" />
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
