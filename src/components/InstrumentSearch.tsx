import { useEffect, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';
import { api } from '../api/client';
import type { Instrument } from '../types';
import { TYPE_LABELS } from '../lib/format';

interface InstrumentSearchProps {
  onSelect: (instrument: Instrument) => void;
  placeholder?: string;
  className?: string;
  autoFocus?: boolean;
}

const TYPE_ORDER = ['index', 'etf', 'stock', 'fund'];

export function InstrumentSearch({
  onSelect,
  placeholder = '搜索代码 / 名称 / 拼音首字母（如 600519、gzmt、00700、茅台）',
  className = '',
  autoFocus = false,
}: InstrumentSearchProps) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Instrument[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const requestSeq = useRef(0);

  async function load(term: string) {
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: '14' });
      if (term.trim()) params.set('q', term.trim());
      const response = await api.get<{ items: Instrument[] }>(`/api/instruments?${params.toString()}`);
      if (seq === requestSeq.current) {
        const sorted = [...response.items].sort(
          (a, b) => TYPE_ORDER.indexOf(a.type) - TYPE_ORDER.indexOf(b.type),
        );
        setResults(sorted);
        setOpen(true);
      }
    } catch (err) {
      if (seq === requestSeq.current) {
        setError(err instanceof Error ? err.message : String(err));
        setResults([]);
        setOpen(true);
      }
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }

  useEffect(() => {
    const term = query.trim();
    if (!term) return;
    const timer = window.setTimeout(() => {
      void load(term);
    }, 180);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  useEffect(() => {
    function handleMouseDown(event: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', handleMouseDown);
    return () => document.removeEventListener('mousedown', handleMouseDown);
  }, []);

  function choose(instrument: Instrument) {
    onSelect(instrument);
    requestSeq.current += 1;
    setOpen(false);
    setQuery('');
    setResults([]);
    setLoading(false);
  }

  return (
    <div ref={wrapRef} className={`instrument-search ${className}`}>
      <div className="search-field">
        <Search size={15} className="search-icon" />
        <input
          className="input search-input"
          value={query}
          placeholder={placeholder}
          autoFocus={autoFocus}
          aria-label="搜索标的"
          onChange={(event) => {
            const next = event.target.value;
            setQuery(next);
            // Invalidate any in-flight request for a previous term and drop stale
            // options immediately so Enter cannot pick an unrelated instrument.
            requestSeq.current += 1;
            setResults([]);
            setError(null);
            if (!next.trim()) {
              setOpen(false);
              setLoading(false);
              return;
            }
            setOpen(false);
          }}
          onFocus={() => {
            if (results.length === 0 && !loading) {
              void load(query);
            } else {
              setOpen(true);
            }
          }}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setOpen(false);
            if (event.key === 'Enter' && results.length > 0) choose(results[0]);
          }}
        />
        {loading && <span className="spinner small" />}
        {query && !loading && (
          <button
            type="button"
            className="icon-btn search-clear"
            aria-label="清空搜索"
            onClick={() => {
              requestSeq.current += 1;
              setQuery('');
              setResults([]);
              setOpen(false);
              setLoading(false);
            }}
          >
            <X size={14} />
          </button>
        )}
      </div>
      {open && (
        <div className="search-dropdown" role="listbox">
          {error && <div className="search-hint error-text">{error}</div>}
          {!error && results.length === 0 && !loading && (
            <div className="search-hint">没有匹配的标的</div>
          )}
          {results.map((instrument) => (
            <button
              type="button"
              key={instrument.symbol}
              className="search-option"
              role="option"
              onClick={() => choose(instrument)}
            >
              <span className="search-option-main">
                <span className="search-option-name">{instrument.name}</span>
                <span className="search-option-code num">
                  {instrument.code}
                  {instrument.pinyin ? ` · ${instrument.pinyin.toUpperCase()}` : ''}
                </span>
              </span>
              <span className="search-option-meta">
                <span className="badge badge-type">{TYPE_LABELS[instrument.type] ?? instrument.type}</span>
                <span className="search-option-class">{instrument.asset_class}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
