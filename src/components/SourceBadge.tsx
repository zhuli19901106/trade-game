interface SourceBadgeProps {
  isDemo?: boolean;
  sourceLabel?: string;
  className?: string;
}

export function SourceBadge({ isDemo = false, sourceLabel, className = '' }: SourceBadgeProps) {
  const demo = isDemo || sourceLabel?.includes('演示');
  const text = demo ? '演示数据' : sourceLabel || '真实数据';
  const title = demo
    ? '演示数据由程序模拟生成，仅用于界面演示与流程验证，不代表真实市场行情。'
    : `数据来源：${text}`;
  return (
    <span className={`badge ${demo ? 'badge-demo' : 'badge-live'} ${className}`} title={title}>
      <span className="dot" />
      {text}
    </span>
  );
}
