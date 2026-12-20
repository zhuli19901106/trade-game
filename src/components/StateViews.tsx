import type { ReactNode } from 'react';
import { AlertTriangle, Inbox } from 'lucide-react';

export function LoadingState({ text = '正在加载…', compact = false }: { text?: string; compact?: boolean }) {
  return (
    <div className={compact ? 'state-box compact' : 'state-box'} role="status">
      <span className="spinner" />
      <span>{text}</span>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="state-box error-box" role="alert">
      <AlertTriangle size={20} />
      <div>{message}</div>
      {onRetry && (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          重试
        </button>
      )}
    </div>
  );
}

export function EmptyState({ message, icon }: { message: string; icon?: ReactNode }) {
  return (
    <div className="state-box">
      {icon ?? <Inbox size={20} />}
      <div>{message}</div>
    </div>
  );
}
