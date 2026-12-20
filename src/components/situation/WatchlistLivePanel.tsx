import { Fragment, useMemo, useRef, useState } from 'react';
import type { ChangeEvent, DragEvent, KeyboardEvent } from 'react';
import {
  Activity,
  ArrowUp,
  Bell,
  Check,
  Download,
  FlaskConical,
  FolderInput,
  GripVertical,
  Pencil,
  Settings2,
  Star,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { navigate } from '../../hooks/useHashRoute';
import { useLiveApi } from '../../hooks/useLiveApi';
import type { UseLiveApiResult } from '../../hooks/useLiveApi';
import type {
  AlertRule,
  AlertRulesResponse,
  AlertStatus,
  Instrument,
  WatchlistExport,
  WatchlistResponse,
} from '../../types';
import { PanelShell, DataMeta } from './PanelShell';
import { GlossaryLink } from '../GlossaryLink';
import { InstrumentSearch } from '../InstrumentSearch';
import { Sparkline } from '../Sparkline';
import { LoadingState, ErrorState, EmptyState } from '../StateViews';
import { TYPE_LABELS, fmtCompact, fmtPrice, fmtPctPoint, pctClass } from '../../lib/format';

interface WatchlistLivePanelProps {
  watchlist: UseLiveApiResult<WatchlistResponse>;
  alertStatus?: AlertStatus | null;
}

interface ImportMeta {
  group?: string;
  note?: string;
  tags?: string[];
}

function parseImportFile(text: string): { symbols: string[]; meta: Record<string, ImportMeta> } {
  const parsed: unknown = JSON.parse(text);
  if (Array.isArray(parsed)) {
    return { symbols: parsed.map((item) => String(item)), meta: {} };
  }
  if (parsed && typeof parsed === 'object') {
    const record = parsed as { symbols?: unknown; meta?: unknown };
    const symbols = Array.isArray(record.symbols) ? record.symbols.map((item) => String(item)) : [];
    const rawMeta = record.meta && typeof record.meta === 'object' ? (record.meta as Record<string, unknown>) : {};
    const meta: Record<string, ImportMeta> = {};
    Object.entries(rawMeta).forEach(([symbol, value]) => {
      if (value && typeof value === 'object') {
        const entry = value as { group?: unknown; note?: unknown; tags?: unknown };
        meta[symbol] = {
          group: typeof entry.group === 'string' ? entry.group : undefined,
          note: typeof entry.note === 'string' ? entry.note : undefined,
          tags: Array.isArray(entry.tags) ? entry.tags.map((tag) => String(tag)) : undefined,
        };
      }
    });
    return { symbols, meta };
  }
  throw new Error('文件内容不是有效的自选备份');
}

const DEFAULT_GROUP = '默认分组';

export function WatchlistLivePanel({ watchlist, alertStatus }: WatchlistLivePanelProps) {
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);
  const [groupFilter, setGroupFilter] = useState('全部');
  const [editingSymbol, setEditingSymbol] = useState<string | null>(null);
  const [editGroup, setEditGroup] = useState('');
  const [editNote, setEditNote] = useState('');
  const [editTags, setEditTags] = useState('');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [batchGroup, setBatchGroup] = useState('观察');
  const [confirmBatchRemove, setConfirmBatchRemove] = useState(false);
  const [dragSymbol, setDragSymbol] = useState<string | null>(null);
  const [dragOverSymbol, setDragOverSymbol] = useState<string | null>(null);
  const [groupManagerOpen, setGroupManagerOpen] = useState(false);
  const [renamingGroup, setRenamingGroup] = useState<string | null>(null);
  const [renameTo, setRenameTo] = useState('');
  const [confirmDeleteGroup, setConfirmDeleteGroup] = useState<string | null>(null);
  const [importMode, setImportMode] = useState<'merge' | 'replace'>('merge');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const items = watchlist.data?.items ?? [];
  const alertRulesLive = useLiveApi(
    () => api.get<AlertRulesResponse>('/api/daily/alerts/rules'),
    [],
    60000,
  );
  const alertRules = useMemo<AlertRule[]>(
    () => alertRulesLive.data?.rules ?? [],
    [alertRulesLive.data],
  );
  const ruleCountBySymbol = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of items) {
      const group = item.group || DEFAULT_GROUP;
      let count = 0;
      for (const rule of alertRules) {
        if (!rule.enabled) continue;
        if (rule.scope.type === 'symbol') {
          if (rule.scope.symbols.includes(item.symbol)) count += 1;
        } else if (rule.scope.type === 'watchlist') {
          const groups = rule.scope.groups ?? [];
          if (groups.length === 0 || groups.includes(group)) count += 1;
        }
      }
      if (count > 0) counts.set(item.symbol, count);
    }
    return counts;
  }, [items, alertRules]);
  const enabledRuleCount =
    alertStatus?.enabled_rules ?? alertRules.filter((rule) => rule.enabled).length;
  const todayTriggerCount = alertStatus?.today_trigger_count ?? 0;

  const groups = useMemo(() => {
    const names = items.map((item) => item.group || DEFAULT_GROUP);
    return Array.from(new Set(names));
  }, [items]);
  const managedGroups = useMemo(() => groups.filter((group) => group !== DEFAULT_GROUP), [groups]);
  const activeGroup = groupFilter !== '全部' && groups.includes(groupFilter) ? groupFilter : '全部';
  const visibleItems = useMemo(
    () =>
      activeGroup === '全部'
        ? items
        : items.filter((item) => (item.group || DEFAULT_GROUP) === activeGroup),
    [items, activeGroup],
  );
  const selectedSymbols = useMemo(
    () => items.filter((item) => selected.has(item.symbol)).map((item) => item.symbol),
    [items, selected],
  );
  const allVisibleSelected =
    visibleItems.length > 0 && visibleItems.every((item) => selected.has(item.symbol));
  const canDrag = activeGroup === '全部' && !busy && editingSymbol === null;

  function applyWatchlist(response: WatchlistResponse) {
    watchlist.setData(response);
    const present = new Set(response.items.map((item) => item.symbol));
    setSelected((previous) => {
      const next = new Set(Array.from(previous).filter((symbol) => present.has(symbol)));
      return next.size === previous.size ? previous : next;
    });
    setConfirmBatchRemove(false);
  }

  function toggleSelect(symbol: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(symbol)) next.delete(symbol);
      else next.add(symbol);
      return next;
    });
    setConfirmBatchRemove(false);
  }

  function toggleSelectVisible() {
    setSelected((previous) => {
      const next = new Set(previous);
      if (allVisibleSelected) {
        visibleItems.forEach((item) => next.delete(item.symbol));
      } else {
        visibleItems.forEach((item) => next.add(item.symbol));
      }
      return next;
    });
    setConfirmBatchRemove(false);
  }

  async function addSymbol(instrument: Instrument) {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.post<WatchlistResponse>('/api/watchlist', {
        symbol: instrument.symbol,
      });
      applyWatchlist(response);
      setActionInfo(`已加入自选：${instrument.name}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeSymbol(symbol: string) {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.del<WatchlistResponse>(`/api/watchlist/${encodeURIComponent(symbol)}`);
      applyWatchlist(response);
      if (editingSymbol === symbol) setEditingSymbol(null);
      const removed = items.find((item) => item.symbol === symbol);
      setActionInfo(`已移除自选：${removed?.name || symbol}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function startEdit(symbol: string) {
    const item = items.find((entry) => entry.symbol === symbol);
    if (!item) return;
    setEditingSymbol(symbol);
    setEditGroup(item.group || DEFAULT_GROUP);
    setEditNote(item.note || '');
    setEditTags((item.tags || []).join(', '));
    setActionError(null);
    setActionInfo(null);
  }

  async function saveEdit(symbol: string) {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const tags = editTags
        .split(/[,，;；\s]+/)
        .map((tag) => tag.trim())
        .filter(Boolean);
      const response = await api.patch<WatchlistResponse>(
        `/api/watchlist/${encodeURIComponent(symbol)}`,
        { group: editGroup.trim(), note: editNote.trim(), tags },
      );
      applyWatchlist(response);
      setEditingSymbol(null);
      const saved = response.items.find((item) => item.symbol === symbol);
      setActionInfo(`已保存 ${saved?.name || symbol}：${saved?.group || DEFAULT_GROUP}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function persistOrder(nextSymbols: string[], message: string) {
    if (busy) return;
    if (nextSymbols.join(',') === items.map((item) => item.symbol).join(',')) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.post<WatchlistResponse>('/api/watchlist/reorder', {
        symbols: nextSymbols,
      });
      applyWatchlist(response);
      setActionInfo(message);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function moveSymbolBy(symbol: string, delta: number) {
    if (!canDrag) return;
    const order = items.map((item) => item.symbol);
    const index = order.indexOf(symbol);
    const target = index + delta;
    if (index < 0 || target < 0 || target >= order.length) return;
    [order[index], order[target]] = [order[target], order[index]];
    const moved = items.find((item) => item.symbol === symbol);
    void persistOrder(order, `已调整顺序：${moved?.name || symbol} 移至第 ${target + 1} 位`);
  }

  function handleDragStart(event: DragEvent<HTMLElement>, symbol: string) {
    if (!canDrag) {
      event.preventDefault();
      return;
    }
    setDragSymbol(symbol);
    setDragOverSymbol(null);
    event.dataTransfer.effectAllowed = 'move';
    try {
      event.dataTransfer.setData('text/plain', symbol);
    } catch {
      // Some synthetic drag events do not expose a writable dataTransfer.
    }
  }

  function handleDragOver(event: DragEvent<HTMLTableRowElement>, symbol: string) {
    if (!canDrag || !dragSymbol || dragSymbol === symbol) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    if (dragOverSymbol !== symbol) setDragOverSymbol(symbol);
  }

  function handleDrop(event: DragEvent<HTMLTableRowElement>, targetSymbol: string) {
    if (!canDrag) return;
    event.preventDefault();
    const source = dragSymbol;
    setDragSymbol(null);
    setDragOverSymbol(null);
    if (!source || source === targetSymbol) return;
    const order = items.map((item) => item.symbol).filter((symbol) => symbol !== source);
    const targetIndex = order.indexOf(targetSymbol);
    if (targetIndex < 0) return;
    order.splice(targetIndex, 0, source);
    const moved = items.find((item) => item.symbol === source);
    const target = items.find((item) => item.symbol === targetSymbol);
    void persistOrder(order, `已调整顺序：${moved?.name || source} 移至 ${target?.name || targetSymbol} 之前`);
  }

  function handleDragEnd() {
    setDragSymbol(null);
    setDragOverSymbol(null);
  }

  function handleDragKey(event: KeyboardEvent<HTMLButtonElement>, symbol: string) {
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
    event.preventDefault();
    moveSymbolBy(symbol, event.key === 'ArrowUp' ? -1 : 1);
  }

  async function submitRenameGroup(fromGroup: string) {
    if (busy) return;
    const target = renameTo.trim();
    if (!target) {
      setActionError('新分组名不能为空');
      return;
    }
    if (target === fromGroup) {
      setRenamingGroup(null);
      return;
    }
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.post<WatchlistResponse>('/api/watchlist/groups/rename', {
        from_name: fromGroup,
        to_name: target,
      });
      applyWatchlist(response);
      setRenamingGroup(null);
      setRenameTo('');
      if (activeGroup === fromGroup) setGroupFilter(target);
      setActionInfo(`已把分组「${fromGroup}」重命名为「${target}」（${response.affected ?? 0} 个标的）`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitDeleteGroup(group: string) {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.post<WatchlistResponse>('/api/watchlist/groups/delete', {
        name: group,
      });
      applyWatchlist(response);
      setConfirmDeleteGroup(null);
      if (activeGroup === group) setGroupFilter('全部');
      setActionInfo(`已删除分组「${group}」，${response.affected ?? 0} 个标的并入「${DEFAULT_GROUP}」`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function runBatch(action: 'remove' | 'set_group') {
    if (busy || selectedSymbols.length === 0) return;
    if (action === 'set_group' && !batchGroup.trim()) {
      setActionError('请填写要设置的分组名');
      return;
    }
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const response = await api.post<WatchlistResponse>('/api/watchlist/batch', {
        symbols: selectedSymbols,
        action,
        group: action === 'set_group' ? batchGroup.trim() : undefined,
      });
      applyWatchlist(response);
      const count = response.affected ?? selectedSymbols.length;
      if (action === 'remove') {
        setSelected(new Set());
        setActionInfo(`已批量移除 ${count} 个标的`);
      } else {
        setActionInfo(`已把 ${count} 个标的设为分组「${response.group || batchGroup.trim()}」`);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function exportWatchlist() {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const data = await api.get<WatchlistExport>('/api/watchlist/export');
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'watchlist-export.json';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setActionInfo(`已导出 ${data.symbols.length} 个标的（含顺序、分组、标签、备注）为 watchlist-export.json`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleImportFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      const parsed = parseImportFile(await file.text());
      if (parsed.symbols.length === 0) {
        throw new Error('文件中没有可导入的 symbols 列表');
      }
      const response = await api.post<WatchlistResponse>('/api/watchlist/import', {
        symbols: parsed.symbols,
        meta: parsed.meta,
        mode: importMode,
      });
      applyWatchlist(response);
      const skipped = response.skipped ?? [];
      setActionInfo(
        `已${importMode === 'replace' ? '覆盖' : '合并'}导入 ${response.imported ?? parsed.symbols.length} 个标的${
          skipped.length ? `，跳过无效代码 ${skipped.length} 个：${skipped.slice(0, 5).join('、')}` : ''
        }`,
      );
    } catch (err) {
      setActionError(err instanceof Error ? `导入失败：${err.message}` : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <PanelShell
      title={`自选观察池（${items.length}）`}
      icon={<Star size={15} className="accent-icon" />}
      meta={
        <DataMeta
          data={watchlist.data}
          extra={
            <button
              type="button"
              className="link-btn watch-alert-entry"
              title="打开预警中心（仅规则触发提示，不构成买卖建议）"
              onClick={() => navigate('/daily?tab=alerts')}
            >
              <Bell size={11} />
              预警 {enabledRuleCount} 条 · 今日触发 {todayTriggerCount} 次
            </button>
          }
        />
      }
      actions={
        <InstrumentSearch
          className="panel-search"
          placeholder="添加自选：代码 / 名称 / 拼音（如 gzmt、00700）"
          onSelect={(instrument) => void addSymbol(instrument)}
        />
      }
      explain={
        <>
          <p>
            <strong>这是什么：</strong>你的个人观察清单，保存在本机 <code>data/watchlist.json</code>
            ，可混合指数、ETF、股票；不连接券商账户，也不读取真实持仓。
          </p>
          <p>
            <strong>数据：</strong>最新价/涨跌幅/成交额/换手来自腾讯实时快照（休市显示最近交易日收盘）；迷你走势来自当日分时最近 30 个点。失败时回退缓存或演示数据。
          </p>
          <p>
            <strong>分组 / 标签 / 备注：</strong>点击行尾的铅笔按钮可编辑分组（如“核心 / 观察 / 银行”）、标签与备注，保存到本机文件；表格上方可按分组筛选，点击「管理分组」可重命名或删除分组（删除后成员并入默认分组，标签与备注保留）。
          </p>
          <p>
            <strong>排序与批量操作：</strong>在「全部」视图下，拖拽行首的拖拽手柄（或聚焦后按 ↑ / ↓）可调整显示顺序，顺序保存在本机；勾选多行后可批量设置分组或批量移除。按分组筛选时不可拖拽，避免与隐藏行顺序混淆。
          </p>
          <p>
            <strong>导入 / 导出：</strong>「导出」下载 JSON 备份（含顺序、自选代码与分组/标签/备注）；「导入」可勾选“覆盖导入”替换现有自选（默认合并），兼容只含字符串数组的旧格式，无效代码会被跳过并在页面提示。
          </p>
          <p>
            <strong>预警：</strong>行尾铃铛按钮可为该标的设置预警（跳到「日常 → 预警中心」并预填作用域）；规则与触发日志只保存在本机，仅应用运行时评估，触发只提示“值得研究”，不是买卖建议。
          </p>
          <p>
            <strong>用法：</strong>点击任意行查看 K 线/分时/公告；行尾按钮可直达「分时盘口」，铃铛设置预警，铅笔编辑分组/标签/备注，× 移除；右上角搜索可添加。
          </p>
          <p className="glossary-link-row">
            <GlossaryLink id="watchlist" label="自选观察池" />
            <GlossaryLink id="alert-rule" label="预警规则" />
            <GlossaryLink id="hk-market" label="港股口径" />
            <GlossaryLink id="provenance" label="数据溯源" />
          </p>
        </>
      }
    >
      {actionError && <div className="banner banner-warn compact-banner">{actionError}</div>}
      {actionInfo && <div className="watch-action-note">{actionInfo}</div>}
      {watchlist.loading && !watchlist.data && <LoadingState text="加载自选实时行情…" />}
      {watchlist.error && !watchlist.data && (
        <ErrorState message={watchlist.error} onRetry={watchlist.reload} />
      )}
      {watchlist.data && items.length === 0 && (
        <EmptyState message="自选列表为空，使用右上角搜索添加一个指数、ETF 或股票。" />
      )}
      {watchlist.data && items.length > 0 && (
        <>
          <div className="watch-toolbar">
            <div className="chip-row watch-group-chips" role="group" aria-label="按分组筛选">
              <button
                type="button"
                className={`chip chip-sm ${activeGroup === '全部' ? 'active' : ''}`}
                onClick={() => setGroupFilter('全部')}
              >
                全部（{items.length}）
              </button>
              {groups.map((group) => {
                const count = items.filter((item) => (item.group || DEFAULT_GROUP) === group).length;
                return (
                  <button
                    type="button"
                    key={group}
                    className={`chip chip-sm ${activeGroup === group ? 'active' : ''}`}
                    onClick={() => setGroupFilter(group)}
                  >
                    {group}（{count}）
                  </button>
                );
              })}
            </div>
            <div className="watch-toolbar-actions">
              <button
                type="button"
                className={`btn btn-sm ${groupManagerOpen ? 'btn-primary' : ''}`}
                disabled={busy}
                aria-expanded={groupManagerOpen}
                title="重命名或删除自定义分组"
                onClick={() => {
                  setGroupManagerOpen((open) => !open);
                  setRenamingGroup(null);
                  setConfirmDeleteGroup(null);
                }}
              >
                <Settings2 size={13} />
                管理分组
              </button>
              <label
                className="watch-import-mode"
                title="勾选后导入会替换当前全部自选与分组；默认合并到现有自选"
              >
                <input
                  type="checkbox"
                  checked={importMode === 'replace'}
                  onChange={(event) => setImportMode(event.target.checked ? 'replace' : 'merge')}
                />
                覆盖导入
              </label>
              <input
                ref={fileInputRef}
                type="file"
                accept="application/json,.json"
                className="watch-file-input"
                aria-label="导入自选 JSON 文件"
                onChange={(event) => void handleImportFile(event)}
              />
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => fileInputRef.current?.click()}
              >
                <Upload size={13} />
                导入
              </button>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void exportWatchlist()}>
                <Download size={13} />
                导出
              </button>
            </div>
          </div>

          {groupManagerOpen && (
            <div className="watch-group-manager">
              <div className="watch-group-manager-head">
                <span className="watch-group-manager-title">
                  <FolderInput size={13} className="accent-icon" /> 分组管理
                </span>
                <span className="muted small-text">
                  重命名会同步该组全部标的；删除分组会把成员并入「{DEFAULT_GROUP}」（保留标签与备注）
                </span>
                <button
                  type="button"
                  className="icon-btn"
                  title="收起分组管理"
                  aria-label="收起分组管理"
                  onClick={() => setGroupManagerOpen(false)}
                >
                  <X size={13} />
                </button>
              </div>
              {managedGroups.length === 0 ? (
                <div className="muted small-text">除「{DEFAULT_GROUP}」外暂无自定义分组；可用行内编辑或批量设置创建。</div>
              ) : (
                managedGroups.map((group) => {
                  const count = items.filter((item) => (item.group || DEFAULT_GROUP) === group).length;
                  return (
                    <div className="watch-group-row" key={group}>
                      {renamingGroup === group ? (
                        <>
                          <span className="watch-group-name">{group}（{count}）→</span>
                          <input
                            className="input watch-group-input"
                            value={renameTo}
                            maxLength={24}
                            aria-label={`新分组名（原 ${group}）`}
                            onChange={(event) => setRenameTo(event.target.value)}
                            onKeyDown={(event) => {
                              if (event.key === 'Enter') void submitRenameGroup(group);
                              if (event.key === 'Escape') setRenamingGroup(null);
                            }}
                          />
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={busy || !renameTo.trim()}
                            onClick={() => void submitRenameGroup(group)}
                          >
                            <Check size={13} />
                            保存
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() => setRenamingGroup(null)}
                          >
                            取消
                          </button>
                        </>
                      ) : (
                        <>
                          <span className="watch-group-name">
                            {group}（{count}）
                          </span>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() => {
                              setRenamingGroup(group);
                              setRenameTo(group);
                              setConfirmDeleteGroup(null);
                            }}
                          >
                            <Pencil size={12} />
                            重命名
                          </button>
                          {confirmDeleteGroup === group ? (
                            <>
                              <button
                                type="button"
                                className="btn btn-sm btn-danger"
                                disabled={busy}
                                onClick={() => void submitDeleteGroup(group)}
                              >
                                <Trash2 size={12} />
                                确认删除（并入{DEFAULT_GROUP}）
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => setConfirmDeleteGroup(null)}
                              >
                                取消
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busy}
                              onClick={() => {
                                setConfirmDeleteGroup(group);
                                setRenamingGroup(null);
                              }}
                            >
                              <Trash2 size={12} />
                              删除
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}

          <div className="watch-batch-bar">
            <label className="watch-select-all">
              <input
                type="checkbox"
                checked={allVisibleSelected}
                onChange={toggleSelectVisible}
                aria-label="全选当前列表标的"
              />
              全选{activeGroup === '全部' ? '' : `「${activeGroup}」`}
            </label>
            {selectedSymbols.length > 0 ? (
              <>
                <span className="watch-batch-count">已选 {selectedSymbols.length} 项</span>
                <span className="watch-batch-group">
                  <input
                    className="input watch-group-input"
                    list="watch-group-options"
                    value={batchGroup}
                    maxLength={24}
                    placeholder="目标分组"
                    aria-label="批量设置的目标分组"
                    onChange={(event) => setBatchGroup(event.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy || !batchGroup.trim()}
                    onClick={() => void runBatch('set_group')}
                  >
                    设为分组
                  </button>
                </span>
                {confirmBatchRemove ? (
                  <>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      disabled={busy}
                      onClick={() => void runBatch('remove')}
                    >
                      <Trash2 size={12} />
                      确认移除 {selectedSymbols.length} 项
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() => setConfirmBatchRemove(false)}
                    >
                      取消
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() => setConfirmBatchRemove(true)}
                  >
                    <Trash2 size={12} />
                    移除所选
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => {
                    setSelected(new Set());
                    setConfirmBatchRemove(false);
                  }}
                >
                  取消选择
                </button>
              </>
            ) : (
              <span className="muted small-text">
                勾选行首复选框可批量设置分组或批量移除；在「全部」视图拖拽行首手柄（或聚焦后按 ↑/↓）调整顺序
              </span>
            )}
            <datalist id="watch-group-options">
              {groups.map((group) => (
                <option key={group} value={group} />
              ))}
            </datalist>
          </div>

          {visibleItems.length === 0 ? (
            <EmptyState message={`分组「${activeGroup}」下暂无标的。`} />
          ) : (
            <div className="table-scroll watch-live-scroll">
              <table className="data-table compact-table watch-live-table">
                <thead>
                  <tr>
                    <th className="watch-select-col" aria-label="选择" />
                    <th className="watch-drag-col" aria-label="排序" />
                    <th>标的</th>
                    <th className="align-right">最新</th>
                    <th className="align-right">涨跌幅</th>
                    <th className="align-right">成交额</th>
                    <th className="align-right">换手</th>
                    <th>近30分走势</th>
                    <th aria-label="操作" />
                  </tr>
                </thead>
                <tbody>
                  {visibleItems.map((item) => {
                    const editing = editingSymbol === item.symbol;
                    const isSelected = selected.has(item.symbol);
                    return (
                      <Fragment key={item.symbol}>
                        <tr
                          className={`clickable-row ${isSelected ? 'row-selected' : ''} ${
                            dragSymbol === item.symbol ? 'dragging' : ''
                          } ${dragOverSymbol === item.symbol && dragSymbol !== item.symbol ? 'drag-over' : ''}`}
                          onClick={() => {
                            if (!editing) navigate(`/market/${item.symbol}`);
                          }}
                          onDragOver={(event) => handleDragOver(event, item.symbol)}
                          onDrop={(event) => handleDrop(event, item.symbol)}
                        >
                          <td className="watch-select-col" onClick={(event) => event.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={isSelected}
                              aria-label={`选择 ${item.name}`}
                              onChange={() => toggleSelect(item.symbol)}
                            />
                          </td>
                          <td className="watch-drag-col" onClick={(event) => event.stopPropagation()}>
                            <button
                              type="button"
                              className="icon-btn watch-drag-handle"
                              draggable={canDrag}
                              disabled={busy}
                              title={
                                activeGroup === '全部'
                                  ? '拖拽调整顺序；聚焦后按 ↑ / ↓ 也可移动'
                                  : '在「全部」视图可拖拽调整顺序'
                              }
                              aria-label={`调整 ${item.name} 的顺序`}
                              onDragStart={(event) => handleDragStart(event, item.symbol)}
                              onDragEnd={handleDragEnd}
                              onKeyDown={(event) => handleDragKey(event, item.symbol)}
                              onClick={(event) => event.stopPropagation()}
                            >
                              {canDrag ? <GripVertical size={14} /> : <ArrowUp size={13} />}
                            </button>
                          </td>
                          <td>
                            <div className="cell-title">
                              <span className="cell-name">{item.name}</span>
                              <span className="badge badge-type">{TYPE_LABELS[item.type] ?? item.type}</span>
                            </div>
                            <div className="cell-sub num">
                              {item.code} · {item.asset_class}
                              <span className="badge badge-muted watch-group-badge">
                                {item.group || DEFAULT_GROUP}
                              </span>
                              {item.is_demo && <span className="demo-inline">演示</span>}
                              {(ruleCountBySymbol.get(item.symbol) ?? 0) > 0 && (
                                <span
                                  className="watch-alert-mark"
                                  title={`有 ${ruleCountBySymbol.get(item.symbol)} 条启用的预警规则覆盖该标的（仅规则提示，不构成建议）`}
                                >
                                  <Bell size={11} /> 预警 {ruleCountBySymbol.get(item.symbol)}
                                </span>
                              )}
                            </div>
                            {((item.tags && item.tags.length > 0) || item.note) && (
                              <div className="watch-meta-line" title={item.note || undefined}>
                                {(item.tags ?? []).slice(0, 3).map((tag) => (
                                  <span key={tag} className="watch-tag">
                                    #{tag}
                                  </span>
                                ))}
                                {item.tags && item.tags.length > 3 && (
                                  <span className="watch-tag">+{item.tags.length - 3}</span>
                                )}
                                {item.note && <span className="watch-note">{item.note}</span>}
                              </div>
                            )}
                          </td>
                          <td className="align-right num">{fmtPrice(item.price)}</td>
                          <td className={`align-right num ${pctClass(item.pct_chg)}`}>
                            {fmtPctPoint(item.pct_chg)}
                          </td>
                          <td className="align-right num">
                            {fmtCompact(item.amount ?? null)}
                            {item.currency === 'HKD' && item.amount != null && (
                              <span className="muted small-text"> 港元</span>
                            )}
                          </td>
                          <td className="align-right num">
                            {item.turnover != null ? `${item.turnover.toFixed(2)}%` : '—'}
                          </td>
                          <td>
                            <Sparkline values={item.spark} width={72} height={24} />
                          </td>
                          <td className="align-right">
                            <span className="watch-row-actions">
                              <button
                                type="button"
                                className="icon-btn"
                                title="设置预警（打开预警中心）"
                                aria-label={`为 ${item.name} 设置预警`}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  navigate(`/daily?tab=alerts&symbol=${encodeURIComponent(item.symbol)}`);
                                }}
                              >
                                <Bell size={13} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn"
                                title="送入实验室（收益归因）"
                                aria-label={`将 ${item.name} 送入实验室归因`}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  navigate(
                                    `/lab?tab=attribution&symbols=${encodeURIComponent(item.symbol)}`,
                                  );
                                }}
                              >
                                <FlaskConical size={13} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn"
                                title="查看分时盘口"
                                aria-label={`查看 ${item.name} 分时盘口`}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  navigate(`/market/${item.symbol}?tab=tape`);
                                }}
                              >
                                <Activity size={13} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn"
                                title="编辑分组 / 标签 / 备注"
                                aria-label={`编辑自选 ${item.name}`}
                                disabled={busy}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  if (editing) setEditingSymbol(null);
                                  else startEdit(item.symbol);
                                }}
                              >
                                <Pencil size={13} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn"
                                title="移除自选"
                                aria-label={`移除自选 ${item.name}`}
                                disabled={busy}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  void removeSymbol(item.symbol);
                                }}
                              >
                                <X size={14} />
                              </button>
                            </span>
                          </td>
                        </tr>
                        {editing && (
                          <tr className="watch-edit-row">
                            <td colSpan={9}>
                              <div className="watch-edit-form">
                                <label>
                                  分组
                                  <input
                                    className="input watch-edit-input"
                                    list="watch-group-options"
                                    value={editGroup}
                                    maxLength={24}
                                    placeholder={DEFAULT_GROUP}
                                    onChange={(event) => setEditGroup(event.target.value)}
                                  />
                                </label>
                                <label>
                                  标签（逗号分隔）
                                  <input
                                    className="input watch-edit-input watch-edit-tags"
                                    value={editTags}
                                    placeholder="消费, 白酒"
                                    onChange={(event) => setEditTags(event.target.value)}
                                  />
                                </label>
                                <label className="watch-edit-note">
                                  备注
                                  <input
                                    className="input watch-edit-input watch-edit-note-input"
                                    value={editNote}
                                    maxLength={300}
                                    placeholder="例如：跟踪批价与分红（最多 300 字）"
                                    onChange={(event) => setEditNote(event.target.value)}
                                  />
                                </label>
                                <div className="watch-edit-actions">
                                  <button
                                    type="button"
                                    className="btn btn-sm btn-primary"
                                    disabled={busy}
                                    onClick={() => void saveEdit(item.symbol)}
                                  >
                                    <Check size={13} />
                                    保存
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-sm"
                                    disabled={busy}
                                    onClick={() => setEditingSymbol(null)}
                                  >
                                    取消
                                  </button>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {watchlist.error && (
            <div className="error-text small-text">刷新失败，显示上次数据：{watchlist.error}</div>
          )}
        </>
      )}
    </PanelShell>
  );
}
