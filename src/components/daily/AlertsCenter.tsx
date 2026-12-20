import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Bell,
  CheckCheck,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { ALERTS_CHANGED_EVENT } from '../../hooks/useAlertMonitor';
import { navigate } from '../../hooks/useHashRoute';
import { fmtDateTime } from '../../lib/format';
import { GlossaryLink } from '../GlossaryLink';
import { InstrumentSearch } from '../InstrumentSearch';
import { SourceBadge } from '../SourceBadge';
import { EmptyState, LoadingState } from '../StateViews';
import type {
  AlertEvaluateResponse,
  AlertLogEntry,
  AlertLogResponse,
  AlertRule,
  AlertRuleTypeDef,
  AlertRulesResponse,
  AlertSettings,
  AlertStatus,
  Instrument,
  WatchlistResponse,
} from '../../types';

interface WatchLite {
  symbol: string;
  name: string;
  group: string;
  currency?: string;
}

interface ScopeSymbol {
  symbol: string;
  name: string;
}

function logUrl(limit: number, filter: string): string {
  const params = new URLSearchParams({ limit: String(limit) });
  if (filter && filter !== 'all') params.set('rule_id', filter);
  return `/api/daily/alerts/log?${params.toString()}`;
}

function formatScope(rule: AlertRule, watchItems: WatchLite[]): string {
  const scope = rule.scope || { type: 'symbol', symbols: [], groups: [] };
  if (scope.type === 'symbol') {
    const symbols = scope.symbols || [];
    if (!symbols.length) return '未指定标的';
    return symbols
      .map((symbol) => {
        const match = watchItems.find((item) => item.symbol === symbol);
        return match ? `${match.name}（${symbol}）` : symbol;
      })
      .join('、');
  }
  const groups = scope.groups || [];
  return groups.length ? `自选分组：${groups.join('、')}` : '全部自选';
}

function scopeBadgeText(scope: AlertRule['scope']): string {
  if (!scope) return '';
  return scope.type === 'watchlist' ? '自选/分组' : '指定标的';
}

function thresholdText(rule: AlertRule, typeDefs: AlertRuleTypeDef[]): string {
  const def = typeDefs.find((item) => item.type === rule.type);
  if (!def || !def.needs_value) return '';
  const value = rule.params?.value;
  if (value == null) return '';
  const sign = rule.type === 'pct_change_down' ? '≤ -' : rule.type === 'price_below' ? '≤' : rule.type === 'price_above' ? '≥' : '≥';
  return `阈值 ${sign} ${value}${def.unit ? ` ${def.unit}` : ''}`;
}

function snapshotSummary(snapshot: Record<string, unknown> | undefined): string {
  if (!snapshot) return '—';
  const parts: string[] = [];
  if (snapshot.price != null) parts.push(`最新价 ${snapshot.price}`);
  if (snapshot.currency && snapshot.currency === 'HKD') parts.push('港元');
  if (snapshot.pct_chg != null && typeof snapshot.pct_chg === 'number') {
    parts.push(`涨跌幅 ${snapshot.pct_chg >= 0 ? '+' : ''}${snapshot.pct_chg.toFixed(2)}%`);
  }
  if (snapshot.amplitude != null && typeof snapshot.amplitude === 'number') {
    parts.push(`振幅 ${snapshot.amplitude.toFixed(2)}%`);
  }
  if (snapshot.volume_ratio != null && typeof snapshot.volume_ratio === 'number') {
    parts.push(`量比 ${snapshot.volume_ratio.toFixed(2)}`);
  }
  if (snapshot.threshold != null) parts.push(`阈值 ${snapshot.threshold}`);
  if (snapshot.title) parts.push(`标题「${String(snapshot.title)}」`);
  if (snapshot.category) parts.push(`类别 ${String(snapshot.category)}`);
  if (snapshot.importance) parts.push(String(snapshot.importance) === 'high' ? '规则标为重要' : '普通');
  return parts.join(' · ') || '—';
}

interface AlertsCenterProps {
  initialSymbol?: string;
}

export function AlertsCenter({ initialSymbol }: AlertsCenterProps) {
  const [rulesData, setRulesData] = useState<AlertRulesResponse | null>(null);
  const [logData, setLogData] = useState<AlertLogResponse | null>(null);
  const [status, setStatus] = useState<AlertStatus | null>(null);
  const [watchItems, setWatchItems] = useState<WatchLite[]>([]);
  const [watchLoaded, setWatchLoaded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [logFilter, setLogFilter] = useState('all');
  const [evalResult, setEvalResult] = useState<AlertEvaluateResponse | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [scopeType, setScopeType] = useState<'symbol' | 'watchlist'>('symbol');
  const [scopeSymbols, setScopeSymbols] = useState<ScopeSymbol[]>([]);
  const [scopeGroups, setScopeGroups] = useState<string[]>([]);
  const [ruleType, setRuleType] = useState('price_above');
  const [value, setValue] = useState('');
  const [cooldown, setCooldown] = useState('60');
  const [note, setNote] = useState('');

  const aliveRef = useRef(true);
  const prefillRef = useRef<string | null>(null);

  const rules = rulesData?.rules ?? [];
  const ruleTypes = rulesData?.rule_types ?? [];
  const settings: AlertSettings = rulesData?.settings ?? { desktop_notify: false };
  const watchGroups = useMemo(
    () => Array.from(new Set(watchItems.map((item) => item.group || '默认分组'))),
    [watchItems],
  );
  const currentTypeDef = useMemo(
    () => ruleTypes.find((item) => item.type === ruleType) ?? ruleTypes[0],
    [ruleTypes, ruleType],
  );
  const typeLabel = useCallback(
    (type: string) => ruleTypes.find((item) => item.type === type)?.label ?? type,
    [ruleTypes],
  );

  const loadWatchItems = useCallback(async () => {
    try {
      const response = await api.get<WatchlistResponse>('/api/watchlist');
      const items: WatchLite[] = (response.items ?? []).map((item) => ({
        symbol: item.symbol,
        name: item.name,
        group: item.group || '默认分组',
        currency: item.currency,
      }));
      setWatchItems(items);
      return items;
    } catch {
      return [];
    }
  }, []);

  const refreshLight = useCallback(async () => {
    try {
      const [rulesResp, logResp, statusResp] = await Promise.all([
        api.get<AlertRulesResponse>('/api/daily/alerts/rules'),
        api.get<AlertLogResponse>(logUrl(100, logFilter)),
        api.get<AlertStatus>('/api/daily/alerts/status'),
      ]);
      setRulesData(rulesResp);
      setLogData(logResp);
      setStatus(statusResp);
    } catch {
      /* polling refresh is best-effort */
    }
  }, [logFilter]);

  // Initial load: rules + log + status + watchlist groups; opening the alerts
  // center marks existing unread log entries as read (new triggers after that
  // stay unread until marked / seen here).
  useEffect(() => {
    aliveRef.current = true;
    (async () => {
      try {
        const [rulesResp, logResp, statusResp, watchResp] = await Promise.all([
          api.get<AlertRulesResponse>('/api/daily/alerts/rules'),
          api.get<AlertLogResponse>(logUrl(100, 'all')),
          api.get<AlertStatus>('/api/daily/alerts/status'),
          api.get<WatchlistResponse>('/api/watchlist'),
        ]);
        if (!aliveRef.current) return;
        setRulesData(rulesResp);
        setLogData(logResp);
        setStatus(statusResp);
        const items: WatchLite[] = (watchResp.items ?? []).map((item) => ({
          symbol: item.symbol,
          name: item.name,
          group: item.group || '默认分组',
          currency: item.currency,
        }));
        setWatchItems(items);
        if (logResp.unread_count > 0) {
          try {
            await api.post('/api/daily/alerts/log/read');
            window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
            const [log2, status2] = await Promise.all([
              api.get<AlertLogResponse>(logUrl(100, 'all')),
              api.get<AlertStatus>('/api/daily/alerts/status'),
            ]);
            if (aliveRef.current) {
              setLogData(log2);
              setStatus(status2);
            }
          } catch {
            /* keep unread state if marking read fails */
          }
        }
      } catch (err) {
        if (aliveRef.current) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (aliveRef.current) {
          setWatchLoaded(true);
          setLoading(false);
        }
      }
    })();
    return () => {
      aliveRef.current = false;
    };
  }, []);

  // Reload the log when the rule filter changes.
  useEffect(() => {
    if (loading) return;
    let cancelled = false;
    api
      .get<AlertLogResponse>(logUrl(100, logFilter))
      .then((response) => {
        if (!cancelled) setLogData(response);
      })
      .catch(() => {
        /* keep previous log */
      });
    return () => {
      cancelled = true;
    };
  }, [logFilter, loading]);

  // Periodic refresh so background poll evaluations / status changes show up.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void refreshLight();
    }, 15000);
    const onChanged = () => {
      void refreshLight();
    };
    window.addEventListener(ALERTS_CHANGED_EVENT, onChanged);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(ALERTS_CHANGED_EVENT, onChanged);
    };
  }, [refreshLight]);

  // Prefill from watchlist row "设置预警" entry (after watchlist names load).
  useEffect(() => {
    if (!initialSymbol || prefillRef.current === initialSymbol || !watchLoaded) return;
    prefillRef.current = initialSymbol;
    const match = watchItems.find((item) => item.symbol === initialSymbol);
    setEditingId(null);
    setFormOpen(true);
    setName(`${match?.name ?? initialSymbol} 提醒`);
    setEnabled(true);
    setScopeType('symbol');
    setScopeSymbols([{ symbol: initialSymbol, name: match?.name ?? initialSymbol }]);
    setScopeGroups([]);
    setRuleType('price_above');
    setValue('');
    setCooldown('60');
    setNote('');
    setError(null);
    setInfo(`已为 ${match?.name ?? initialSymbol} 预填规则作用域；选择类型与阈值后保存即可。`);
  }, [initialSymbol, watchItems, watchLoaded]);

  function resetForm() {
    setEditingId(null);
    setName('');
    setEnabled(true);
    setScopeType('symbol');
    setScopeSymbols([]);
    setScopeGroups([]);
    setRuleType('price_above');
    setValue('');
    setCooldown('60');
    setNote('');
  }

  function openCreate() {
    resetForm();
    setFormOpen(true);
    setError(null);
    setInfo(null);
  }

  function openEdit(rule: AlertRule) {
    setEditingId(rule.id);
    setName(rule.name);
    setEnabled(rule.enabled);
    setScopeType(rule.scope?.type === 'watchlist' ? 'watchlist' : 'symbol');
    setScopeSymbols(
      (rule.scope?.symbols ?? []).map((symbol) => {
        const match = watchItems.find((item) => item.symbol === symbol);
        return { symbol, name: match?.name ?? symbol };
      }),
    );
    setScopeGroups(rule.scope?.groups ?? []);
    setRuleType(rule.type);
    setValue(rule.params?.value != null ? String(rule.params.value) : '');
    setCooldown(String(rule.cooldown_minutes ?? 60));
    setNote(rule.note ?? '');
    setFormOpen(true);
    setError(null);
    setInfo(null);
  }

  function handleTypeChange(nextType: string) {
    setRuleType(nextType);
    const def = ruleTypes.find((item) => item.type === nextType);
    if (!def?.needs_value) setValue('');
    const currentCooldown = Number(cooldown);
    if (nextType === 'new_announcement' && (!Number.isFinite(currentCooldown) || currentCooldown < 60)) {
      setCooldown('60');
    }
    if (nextType === 'news_keyword' && (!Number.isFinite(currentCooldown) || currentCooldown < 5)) {
      setCooldown('5');
    }
  }

  async function submitRule(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setInfo(null);
    if (!name.trim()) {
      setError('请填写规则名称（1–40 个字符）。');
      return;
    }
    if (scopeType === 'symbol' && scopeSymbols.length === 0) {
      setError('请至少搜索并添加一个标的。');
      return;
    }
    if (scopeType === 'watchlist' && watchItems.length === 0) {
      setError('自选列表为空，无法创建自选作用域规则。');
      return;
    }
    if (currentTypeDef?.needs_value) {
      const numeric = Number(value);
      if (value.trim() === '' || !Number.isFinite(numeric)) {
        setError(`请填写有效的数字阈值（${currentTypeDef.param_label}）。`);
        return;
      }
      if (currentTypeDef.min != null && numeric < currentTypeDef.min) {
        setError(`${currentTypeDef.param_label}不能小于 ${currentTypeDef.min}。`);
        return;
      }
      if (currentTypeDef.max != null && numeric > currentTypeDef.max) {
        setError(`${currentTypeDef.param_label}不能大于 ${currentTypeDef.max}。`);
        return;
      }
    }
    const cooldownNumber = Number(cooldown);
    if (!Number.isInteger(cooldownNumber) || cooldownNumber < 1 || cooldownNumber > 1440) {
      setError('冷却时间需为 1–1440 之间的整数分钟。');
      return;
    }
    const payload = {
      name: name.trim(),
      enabled,
      scope:
        scopeType === 'symbol'
          ? { type: 'symbol', symbols: scopeSymbols.map((item) => item.symbol), groups: [] }
          : { type: 'watchlist', symbols: [], groups: scopeGroups },
      type: ruleType,
      params: currentTypeDef?.needs_value ? { value: Number(value) } : {},
      cooldown_minutes: cooldownNumber,
      note: note.trim(),
    };
    setBusy(true);
    try {
      if (editingId) {
        await api.put(`/api/daily/alerts/rules/${encodeURIComponent(editingId)}`, payload);
        setInfo('预警规则已更新。');
      } else {
        await api.post('/api/daily/alerts/rules', payload);
        setInfo('预警规则已创建；规则触发只表示值得研究，不构成买卖建议。');
      }
      setFormOpen(false);
      resetForm();
      await refreshLight();
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggleRule(rule: AlertRule) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      await api.put(`/api/daily/alerts/rules/${encodeURIComponent(rule.id)}`, { enabled: !rule.enabled });
      await refreshLight();
      setInfo(rule.enabled ? `已停用规则「${rule.name}」。` : `已启用规则「${rule.name}」。`);
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function deleteRule(rule: AlertRule) {
    if (busy) return;
    if (!window.confirm(`确定删除规则「${rule.name}」吗？已有触发日志不会随之删除。`)) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      await api.del(`/api/daily/alerts/rules/${encodeURIComponent(rule.id)}`);
      if (logFilter === rule.id) setLogFilter('all');
      if (editingId === rule.id) {
        setFormOpen(false);
        resetForm();
      }
      await refreshLight();
      setInfo(`已删除规则「${rule.name}」。`);
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function runEvaluate() {
    if (evaluating) return;
    setEvaluating(true);
    setError(null);
    setInfo(null);
    try {
      const result = await api.post<AlertEvaluateResponse>('/api/daily/alerts/evaluate');
      if (!aliveRef.current) return;
      setEvalResult(result);
      setInfo(
        `评估完成：启用规则 ${result.rules_enabled} 条，新触发 ${result.triggers.length} 条，冷却抑制 ${result.suppressed_cooldown} 条，跳过 ${result.skipped.length} 条。`,
      );
      await Promise.all([refreshLight(), loadWatchItems()]);
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setEvaluating(false);
    }
  }

  async function markRead() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const response = await api.post<{ ok: boolean; marked: number }>('/api/daily/alerts/log/read');
      setInfo(`已将 ${response.marked} 条触发日志标为已读。`);
      await refreshLight();
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function clearLog() {
    if (busy) return;
    if (!window.confirm('确定清空全部触发日志吗？清空后不可恢复（规则不受影响）。')) return;
    setBusy(true);
    setError(null);
    try {
      const response = await api.post<{ ok: boolean; cleared: number }>('/api/daily/alerts/log/clear');
      setEvalResult(null);
      setInfo(`已清空 ${response.cleared} 条触发日志。`);
      await refreshLight();
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDesktopToggle(next: boolean) {
    if (busy) return;
    setError(null);
    setInfo(null);
    if (next) {
      if (typeof Notification === 'undefined') {
        setError('当前环境不支持系统通知，桌面通知保持关闭；应用内提示仍会显示。');
        return;
      }
      let permission = Notification.permission;
      if (permission === 'default') {
        try {
          permission = await Notification.requestPermission();
        } catch {
          permission = 'denied';
        }
      }
      if (permission !== 'granted') {
        setError('系统未授予通知权限，桌面通知保持关闭；应用内提示仍会显示。');
        return;
      }
    }
    setBusy(true);
    try {
      const response = await api.patch<{ ok: boolean; settings: AlertSettings }>(
        '/api/daily/alerts/settings',
        { desktop_notify: next },
      );
      setRulesData((prev) => (prev ? { ...prev, settings: response.settings } : prev));
      setInfo(
        next
          ? '已开启桌面通知（仅应用运行时且交易时段评估命中时提醒；应用关闭后不会监控）。'
          : '已关闭桌面通知（应用内提示仍会显示）。',
      );
      window.dispatchEvent(new CustomEvent(ALERTS_CHANGED_EVENT));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const logItems = logData?.items ?? [];
  const unreadCount = logData?.unread_count ?? 0;

  return (
    <div className="alerts-center">
      {error && (
        <div className="banner banner-warn compact-banner">
          <span>{error}</span>
          <button type="button" className="link-btn" onClick={() => setError(null)}>
            关闭
          </button>
        </div>
      )}
      {info && (
        <div className="banner banner-info compact-banner">
          <span>{info}</span>
          <button type="button" className="link-btn" onClick={() => setInfo(null)}>
            关闭
          </button>
        </div>
      )}

      <div className="banner banner-warn compact-banner alerts-notice">
        <Bell size={14} />
        <span>
          <strong>应用关闭后不会监控：</strong>自动评估仅在你打开应用、页面可见且处于交易时段时每 25 秒运行一次；休市不会自动评估（可手动评估最新快照）。规则触发只表示“值得看一眼”，不是买卖建议，更不会自动下单。
        </span>
      </div>

      <div className="alerts-grid">
        <div className="alerts-main">
          <section className="panel alerts-toolbar">
            <div className="alerts-toolbar-row">
              <button type="button" className="btn btn-primary" onClick={openCreate} disabled={busy}>
                <Plus size={14} />
                新建规则
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => void runEvaluate()}
                disabled={evaluating || busy || loading}
              >
                <Play size={14} />
                {evaluating ? '评估中…' : '立即评估'}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  void refreshLight();
                  void loadWatchItems();
                }}
                disabled={busy || evaluating}
              >
                <RefreshCw size={14} />
                刷新
              </button>
              <span className="muted small-text alerts-market-state">
                市场状态：
                {status?.market_status
                  ? `${status.market_status.label} · ${status.market_status.trade_date}`
                  : '读取中…'}
              </span>
            </div>
            <div className="alerts-toolbar-row alerts-settings-row">
              <label className="alerts-check" title="可选，默认关闭；需要系统通知权限；仅应用运行时有效">
                <input
                  type="checkbox"
                  checked={Boolean(settings.desktop_notify)}
                  disabled={busy || loading}
                  onChange={(event) => void handleDesktopToggle(event.target.checked)}
                />
                桌面通知（可选，默认关）
              </label>
              <span className="muted small-text">
                规则 {rules.length} 条 · 启用 {rules.filter((rule) => rule.enabled).length} 条 · 今日触发{' '}
                {status?.today_trigger_count ?? 0} 次 · 未读 {unreadCount} 条
              </span>
            </div>

            {evalResult && (
              <div className="alerts-eval-result">
                <div className="alerts-eval-summary">
                  <strong>本次评估：</strong>启用规则 {evalResult.rules_enabled} 条 · 新触发{' '}
                  {evalResult.triggers.length} 条 · 冷却抑制 {evalResult.suppressed_cooldown} 条 · 跳过{' '}
                  {evalResult.skipped.length} 条
                </div>
                <div className="muted small-text">
                  市场状态：{evalResult.market_status.label}（{evalResult.market_status.trade_date}） · 数据来源：
                  {evalResult.source_label || '—'}
                  {evalResult.is_demo ? '（含演示数据）' : ''} · 评估时间 {fmtDateTime(evalResult.evaluated_at)}
                </div>
                {evalResult.notes.length > 0 && (
                  <ul className="alerts-eval-notes">
                    {evalResult.notes.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                )}
                {evalResult.skipped.length > 0 && (
                  <details className="alerts-eval-skipped">
                    <summary>查看跳过明细（{evalResult.skipped.length} 条：字段缺失 / 作用域为空 / 基线建立等）</summary>
                    <ul>
                      {evalResult.skipped.map((item, index) => (
                        <li key={`${item.rule_id}-${item.symbol}-${index}`}>
                          {item.rule_name}
                          {item.symbol ? ` · ${item.name || ''} ${item.symbol}` : ''}：{item.reason}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            )}
          </section>

          {formOpen && (
            <form className="panel alerts-form" onSubmit={submitRule} noValidate aria-label={editingId ? '编辑预警规则' : '新建预警规则'}>
              <div className="alerts-form-head">
                <h3>{editingId ? '编辑预警规则' : '新建预警规则'}</h3>
                <button
                  type="button"
                  className="icon-btn"
                  title="关闭表单"
                  aria-label="关闭规则表单"
                  onClick={() => {
                    setFormOpen(false);
                    resetForm();
                  }}
                >
                  <X size={14} />
                </button>
              </div>
              <div className="alerts-form-grid">
                <label className="alerts-field">
                  <span>规则名称</span>
                  <input
                    className="input"
                    value={name}
                    maxLength={40}
                    placeholder="如：茅台价格进入关注区"
                    aria-label="规则名称"
                    onChange={(event) => setName(event.target.value)}
                  />
                </label>
                <label className="alerts-check alerts-enabled-check">
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(event) => setEnabled(event.target.checked)}
                  />
                  保存后启用
                </label>
                <div className="alerts-field alerts-field-wide">
                  <span>作用域（只评估这些标的；不会扩展到全市场）</span>
                  <div className="seg" role="group" aria-label="规则作用域">
                    <button
                      type="button"
                      className={scopeType === 'symbol' ? 'active' : ''}
                      onClick={() => setScopeType('symbol')}
                    >
                      指定标的
                    </button>
                    <button
                      type="button"
                      className={scopeType === 'watchlist' ? 'active' : ''}
                      onClick={() => setScopeType('watchlist')}
                    >
                      自选 / 分组
                    </button>
                  </div>
                  {scopeType === 'symbol' ? (
                    <div className="alerts-scope-symbols">
                      {scopeSymbols.length > 0 && (
                        <div className="alerts-chip-row">
                          {scopeSymbols.map((item) => (
                            <span className="chip chip-sm alerts-symbol-chip" key={item.symbol}>
                              {item.name}
                              <span className="muted"> {item.symbol}</span>
                              <button
                                type="button"
                                className="chip-x"
                                aria-label={`移除标的 ${item.symbol}`}
                                onClick={() => setScopeSymbols((prev) => prev.filter((entry) => entry.symbol !== item.symbol))}
                              >
                                <X size={10} />
                              </button>
                            </span>
                          ))}
                        </div>
                      )}
                      <InstrumentSearch
                        placeholder="搜索并添加标的（代码 / 名称 / 拼音，如 600519、gzmt、510300）"
                        onSelect={(instrument: Instrument) => {
                          setScopeSymbols((prev) =>
                            prev.some((entry) => entry.symbol === instrument.symbol)
                              ? prev
                              : [...prev, { symbol: instrument.symbol, name: instrument.name }],
                          );
                        }}
                      />
                      <p className="muted small-text">最多 20 个标的；可搜索添加任意可解析的 A 股 / 指数 / ETF / 港股（港股价格按港元）。</p>
                    </div>
                  ) : (
                    <div className="alerts-group-picker">
                      <button
                        type="button"
                        className={`chip chip-sm ${scopeGroups.length === 0 ? 'active' : ''}`}
                        onClick={() => setScopeGroups([])}
                      >
                        全部自选
                      </button>
                      {watchGroups.map((group) => (
                        <button
                          type="button"
                          key={group}
                          className={`chip chip-sm ${scopeGroups.includes(group) ? 'active' : ''}`}
                          onClick={() =>
                            setScopeGroups((prev) =>
                              prev.includes(group) ? prev.filter((entry) => entry !== group) : [...prev, group],
                            )
                          }
                        >
                          {group}
                        </button>
                      ))}
                      <p className="muted small-text">
                        不选分组 = 全部自选；选择分组后只评估这些分组内的自选标的（当前自选 {watchItems.length} 只）。
                      </p>
                    </div>
                  )}
                </div>
                <label className="alerts-field">
                  <span>规则类型</span>
                  <select
                    className="input"
                    value={ruleType}
                    aria-label="规则类型"
                    onChange={(event) => handleTypeChange(event.target.value)}
                  >
                    {ruleTypes.map((item) => (
                      <option key={item.type} value={item.type}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
                {currentTypeDef?.needs_value && (
                  <label className="alerts-field">
                    <span>
                      {currentTypeDef.param_label}
                      {currentTypeDef.unit ? `（${currentTypeDef.unit}）` : ''}
                    </span>
                    <input
                      className="input"
                      type="number"
                      value={value}
                      min={currentTypeDef.min ?? undefined}
                      max={currentTypeDef.max ?? undefined}
                      step={currentTypeDef.step ?? 'any'}
                      placeholder={
                        currentTypeDef.min != null && currentTypeDef.max != null
                          ? `${currentTypeDef.min} – ${currentTypeDef.max}`
                          : undefined
                      }
                      aria-label={currentTypeDef.param_label || '阈值'}
                      onChange={(event) => setValue(event.target.value)}
                    />
                  </label>
                )}
                <label className="alerts-field">
                  <span>冷却时间（分钟，1–1440）</span>
                  <input
                    className="input"
                    type="number"
                    min={
                      ruleType === 'new_announcement' ? 60 : ruleType === 'news_keyword' ? 5 : 1
                    }
                    max={1440}
                    step={1}
                    value={cooldown}
                    aria-label="冷却时间（分钟）"
                    onChange={(event) => setCooldown(event.target.value)}
                  />
                </label>
                <label className="alerts-field alerts-field-wide">
                  <span>备注（可选，≤300 字）</span>
                  <input
                    className="input"
                    value={note}
                    maxLength={300}
                    placeholder="例如：经营数据跟踪，不是买卖理由"
                    aria-label="规则备注"
                    onChange={(event) => setNote(event.target.value)}
                  />
                </label>
              </div>
              <p className="muted small-text alerts-type-desc">{currentTypeDef?.description}</p>
              <div className="alerts-form-actions">
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  <Save size={14} />
                  {busy ? '保存中…' : editingId ? '更新规则' : '保存规则'}
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => {
                    setFormOpen(false);
                    resetForm();
                  }}
                >
                  取消
                </button>
              </div>
            </form>
          )}

          <section className="panel alerts-rules-panel">
            <div className="alerts-panel-head">
              <h3>规则列表（{rules.length}）</h3>
              <span className="muted small-text">仅保存在本机 data/daily/alerts.json</span>
            </div>
            {loading && !rulesData && <LoadingState text="正在加载预警规则…" />}
            {!loading && rulesData && rules.length === 0 && (
              <EmptyState
                message="还没有预警规则。可以为自选设置简单规则（价格 / 涨跌幅 / 振幅 / 量比 / 新公告 / 快讯关键词）；规则命中只表示值得研究，不是买卖建议。"
                icon={<Bell size={20} />}
              />
            )}
            {rules.length > 0 && (
              <div className="alerts-rule-list">
                {rules.map((rule) => (
                  <div className={`alerts-rule ${rule.enabled ? '' : 'is-disabled'}`} key={rule.id}>
                    <div className="alerts-rule-main">
                      <div className="alerts-rule-title">
                        <label className="alerts-switch" title={rule.enabled ? '点击停用' : '点击启用'}>
                          <input
                            type="checkbox"
                            checked={rule.enabled}
                            disabled={busy}
                            aria-label={`${rule.enabled ? '停用' : '启用'}规则 ${rule.name}`}
                            onChange={() => void toggleRule(rule)}
                          />
                        </label>
                        <strong>{rule.name}</strong>
                        {!rule.enabled && <span className="badge badge-muted">已停用</span>}
                        <span className="badge badge-muted">{typeLabel(rule.type)}</span>
                        {thresholdText(rule, ruleTypes) && (
                          <span className="badge badge-muted">{thresholdText(rule, ruleTypes)}</span>
                        )}
                        <span className="badge badge-muted">{scopeBadgeText(rule.scope)}</span>
                      </div>
                      <div className="alerts-rule-meta muted small-text">
                        <span>作用域：{formatScope(rule, watchItems)}</span>
                        <span>冷却：{rule.cooldown_minutes} 分钟</span>
                        {rule.last_triggered_at ? (
                          <span>最近触发：{fmtDateTime(rule.last_triggered_at)}</span>
                        ) : (
                          <span>尚未触发</span>
                        )}
                      </div>
                      {rule.note && <div className="alerts-rule-note muted small-text">备注：{rule.note}</div>}
                    </div>
                    <div className="alerts-rule-actions">
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() => openEdit(rule)}
                      >
                        <Pencil size={12} />
                        编辑
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() => void deleteRule(rule)}
                      >
                        <Trash2 size={12} />
                        删除
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="panel alerts-log-panel">
            <div className="alerts-panel-head alerts-log-head">
              <h3>
                触发日志（{logData?.total ?? 0}
                {logFilter !== 'all' ? ` / 全部 ${logData?.all_total ?? 0}` : ''}）
              </h3>
              <div className="alerts-log-actions">
                <label className="alerts-log-filter">
                  <span className="muted small-text">规则</span>
                  <select
                    className="input"
                    value={logFilter}
                    aria-label="按规则筛选日志"
                    onChange={(event) => setLogFilter(event.target.value)}
                  >
                    <option value="all">全部规则</option>
                    {rules.map((rule) => (
                      <option key={rule.id} value={rule.id}>
                        {rule.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy || unreadCount === 0}
                  onClick={() => void markRead()}
                >
                  <CheckCheck size={13} />
                  全部标为已读{unreadCount > 0 ? `（${unreadCount}）` : ''}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy || logItems.length === 0}
                  onClick={() => void clearLog()}
                >
                  <Trash2 size={13} />
                  清空日志
                </button>
              </div>
            </div>
            {loading && !logData && <LoadingState text="正在加载触发日志…" />}
            {logData && logItems.length === 0 && (
              <EmptyState message="还没有触发记录。规则命中后（手动评估或交易时段自动评估）会写在这里；同一规则同一标的在冷却期内不会重复记录。" />
            )}
            {logItems.length > 0 && (
              <div className="alerts-log-list">
                {logItems.map((entry: AlertLogEntry) => (
                  <article className={`alerts-log-entry ${entry.read ? '' : 'is-unread'}`} key={entry.id}>
                    <div className="alerts-log-entry-head">
                      <span className="num muted small-text">{fmtDateTime(entry.triggered_at)}</span>
                      <strong>{entry.rule_name}</strong>
                      <span className="badge badge-muted">{typeLabel(entry.rule_type)}</span>
                      {!entry.read && <span className="badge badge-warn">未读</span>}
                      <button
                        type="button"
                        className="link-btn alerts-log-symbol"
                        onClick={() => navigate(`/market/${entry.symbol}`)}
                        title="查看标的行情"
                      >
                        {entry.name}（{entry.symbol}）
                      </button>
                      <SourceBadge isDemo={entry.is_demo} sourceLabel={entry.source_label} />
                      {entry.stale && <span className="badge badge-warn">缓存/过期</span>}
                    </div>
                    <div className="alerts-log-reason">{entry.reason}</div>
                    <div className="alerts-log-meta muted small-text">
                      <span>触发快照：{snapshotSummary(entry.snapshot)}</span>
                      <span>数据时间：{entry.data_time || '—'}</span>
                      <span>仅规则提示，不构成买卖建议</span>
                    </div>
                  </article>
                ))}
              </div>
            )}
            <p className="muted small-text alerts-log-foot">
              日志最多保留最近 1000 条；当前共 {logData?.all_total ?? 0} 条。每条触发都记录规则、快照值、来源、是否演示与数据时间，方便你回查“当时为什么提示”。
            </p>
          </section>
        </div>

        <aside className="alerts-side">
          <section className="panel alerts-side-card">
            <h3>评估与冷却规则</h3>
            <ul>
              <li>
                <strong>自动评估：</strong>仅在你打开应用、页面可见且处于交易时段时，每 25 秒评估一次启用的规则；休市或应用关闭后不会在后台监控。
              </li>
              <li>
                <strong>手动评估：</strong>任何时间都可以点击「立即评估」，休市时使用最近交易日快照，并在结果中注明。
              </li>
              <li>
                <strong>冷却：</strong>同一规则同一标的在冷却期内只记录一次；冷却状态持久化，应用重启不会重置。
              </li>
              <li>
                <strong>公告 / 快讯：</strong>首次评估先建立基线，之后出现新公告或新快讯命中才触发；快讯仅关键词匹配、可能不完整。
              </li>
              <li>
                <strong>字段缺失：</strong>振幅、量比等字段若快照未提供，会跳过并写入跳过明细，不伪造触发。
              </li>
            </ul>
          </section>
          <section className="panel alerts-side-card">
            <h3>口径与提示</h3>
            <p className="muted small-text">
              预警只描述“你设置的规则被满足”，不预测涨跌、不构成买卖建议、不自动下单。所有规则、设置与日志保存在本机。
            </p>
            <div className="alerts-side-links">
              <GlossaryLink id="alert-rule" label="预警规则与冷却" />
              <GlossaryLink id="provenance" label="数据溯源" />
              <GlossaryLink id="demo-data" label="演示数据" />
              <GlossaryLink id="news" label="快讯与公告" />
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
