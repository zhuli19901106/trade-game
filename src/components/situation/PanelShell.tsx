import { useState } from 'react';
import type { ReactNode } from 'react';
import { HelpCircle } from 'lucide-react';
import { SourceBadge } from '../SourceBadge';

export interface DataMetaShape {
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
  as_of?: string;
  trade_date?: string;
}

function formatClock(iso?: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function DataMeta({ data, extra }: { data?: DataMetaShape | null; extra?: ReactNode }) {
  if (!data) return null;
  const updated = formatClock(data.as_of);
  return (
    <span className="data-meta">
      <SourceBadge isDemo={data.is_demo} sourceLabel={data.source_label} />
      {data.stale && <span className="badge badge-warn">缓存 · 可能延迟</span>}
      {data.trade_date && <span className="muted small-text num">数据日 {data.trade_date}</span>}
      {updated && <span className="muted small-text num">刷新 {updated}</span>}
      {extra}
    </span>
  );
}

interface PanelShellProps {
  title: ReactNode;
  icon?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  explain?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function PanelShell({ title, icon, meta, actions, explain, className = '', children }: PanelShellProps) {
  const [showExplain, setShowExplain] = useState(false);
  return (
    <section className={`panel panel-shell ${className}`}>
      <div className="panel-header panel-shell-header">
        <div className="panel-heading">
          <div className="panel-title">
            {icon}
            <span>{title}</span>
            {explain && (
              <button
                type="button"
                className="meta-help"
                title="查看口径与说明"
                aria-label="查看口径与说明"
                onClick={() => setShowExplain((value) => !value)}
              >
                <HelpCircle size={13} />
              </button>
            )}
          </div>
          {meta && <div className="panel-meta-row">{meta}</div>}
        </div>
        {actions && <div className="panel-actions">{actions}</div>}
      </div>
      {showExplain && explain && <div className="panel-explain callout">{explain}</div>}
      {children}
    </section>
  );
}
