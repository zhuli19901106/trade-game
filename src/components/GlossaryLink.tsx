import { ArrowRight } from 'lucide-react';
import { navigate } from '../hooks/useHashRoute';

export function GlossaryLink({ id, label }: { id: string; label: string }) {
  return (
    <button
      type="button"
      className="link-btn glossary-link"
      onClick={() => navigate(`/learn/glossary/${id}`)}
    >
      <span>词典：{label}</span>
      <ArrowRight size={12} />
    </button>
  );
}
