import { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { Plus, Search, X } from 'lucide-react';
import { api } from '../../api/client';
import type { FundMyResponse, FundSearchItem, FundSearchResponse } from '../../types';
import { fmtPrice } from '../../lib/format';

interface FundSearchBoxProps {
  onSelectSymbol: (symbol: string) => void;
  onChanged: () => void;
}

export function FundSearchBox({ onSelectSymbol, onChanged }: FundSearchBoxProps) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<FundSearchItem[]>([]);
  const [meta, setMeta] = useState<FundSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [addingCode, setAddingCode] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const requestSeq = useRef(0);

  async function runSearch(raw: string) {
    const q = raw.trim();
    const seq = ++requestSeq.current;
    if (!q) {
      setResults([]);
      setMeta(null);
      setSearching(false);
      setSearchError(null);
      return;
    }
    setSearching(true);
    setSearchError(null);
    try {
      const response = await api.get<FundSearchResponse>(
        `/api/funds/search?q=${encodeURIComponent(q)}&limit=8`,
      );
      if (seq !== requestSeq.current) return;
      setResults(response.items);
      setMeta(response);
    } catch (err: unknown) {
      if (seq !== requestSeq.current) return;
      setResults([]);
      setMeta(null);
      setSearchError(err instanceof Error ? err.message : String(err));
    } finally {
      if (seq === requestSeq.current) setSearching(false);
    }
  }

  useEffect(() => {
    const trimmed = query.trim();
    setActionError(null);
    setActionMessage(null);
    if (!trimmed) {
      requestSeq.current += 1;
      setResults([]);
      setMeta(null);
      setSearching(false);
      setSearchError(null);
      return;
    }
    const handle = window.setTimeout(() => {
      void runSearch(trimmed);
    }, 250);
    return () => window.clearTimeout(handle);
  }, [query]);

  async function handleAdd(code: string) {
    setAddingCode(code);
    setActionError(null);
    setActionMessage(null);
    try {
      const response = await api.post<FundMyResponse>('/api/funds/my', { code });
      const symbol = `fund.${code}`;
      setActionMessage(response.note || '已加入「我的基金」');
      onChanged();
      onSelectSymbol(symbol);
      await runSearch(query.trim());
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setAddingCode(null);
    }
  }

  function handleSelect(item: FundSearchItem) {
    onSelectSymbol(item.symbol);
    setActionMessage(null);
    setActionError(null);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault();
      const trimmed = query.trim();
      if (/^\d{6}$/.test(trimmed)) {
        void handleAdd(trimmed);
      }
    }
  }

  const hasQuery = query.trim().length > 0;

  return (
    <div className="fund-search-box">
      <div className="fund-search-row">
        <div className="search-field fund-search-input">
          <Search size={14} className="search-icon" />
          <input
            className="input search-input"
            placeholder="搜索场外基金：6 位代码 / 名称 / 拼音（如 009265、易方达消费）；回车可直接按代码加入"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleKeyDown}
            aria-label="搜索场外基金"
          />
          {hasQuery && (
            <button
              type="button"
              className="fund-search-clear"
              aria-label="清空基金搜索"
              onClick={() => setQuery('')}
            >
              <X size={13} />
            </button>
          )}
        </div>
        {searching && <span className="muted small-text">搜索中…</span>}
      </div>
      {searchError && <div className="error-text small-text">搜索失败：{searchError}</div>}
      {actionError && <div className="error-text small-text">{actionError}</div>}
      {actionMessage && <div className="research-mini-note small-text">{actionMessage}</div>}

      {hasQuery && meta && (
        <div className="fund-search-results">
          <div className="fund-search-meta muted small-text">
            <span>
              来源：{meta.source_label}
              {meta.is_demo ? '（演示模式，不访问网络）' : ''} · 共 {results.length} 条
            </span>
            <span>{meta.note}</span>
          </div>
          {results.length === 0 && !searching ? (
            <div className="callout compact-banner">
              未找到匹配的场外基金。可检查代码/名称，或稍后重试远程搜索。
            </div>
          ) : (
            <ul className="fund-search-list">
              {results.map((item) => (
                <li key={item.code} className="fund-search-item">
                  <div className="fund-search-item-main">
                    <div className="cell-title">
                      <span className="cell-name">{item.name}</span>
                      {item.is_etf && <span className="badge badge-warn">场内 ETF</span>}
                      {item.is_catalog && <span className="badge badge-muted">本地样本</span>}
                      {item.is_custom && <span className="badge badge-live">我的基金</span>}
                      {!item.is_catalog && !item.is_custom && !item.is_etf && (
                        <span className="badge badge-type">远程搜索</span>
                      )}
                    </div>
                    <div className="cell-sub num">
                      {item.code}
                      {item.type ? ` · ${item.type}` : ''}
                      {item.company ? ` · ${item.company}` : ''}
                      {item.manager ? ` · 经理 ${item.manager}` : ''}
                      {item.nav != null
                        ? ` · 最新净值 ${fmtPrice(item.nav, 4)}${item.nav_date ? `（${item.nav_date}）` : ''}`
                        : ''}
                    </div>
                  </div>
                  <div className="fund-search-item-actions">
                    {item.is_etf ? (
                      <span className="muted small-text">请到行情页查看「ETF 资料」</span>
                    ) : item.is_catalog || item.is_custom ? (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => handleSelect(item)}
                      >
                        查看
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={addingCode === item.code}
                        onClick={() => void handleAdd(item.code)}
                      >
                        <Plus size={12} />
                        {addingCode === item.code ? '加入中…' : '加入我的基金'}
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
