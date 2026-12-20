import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BookmarkPlus,
  Play,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { navigate } from '../../hooks/useHashRoute';
import { fmtDateTime, fmtPctPoint, fmtPrice, pctClass, TYPE_LABELS } from '../../lib/format';
import { GlossaryLink } from '../GlossaryLink';
import { InstrumentSearch } from '../InstrumentSearch';
import { SourceBadge } from '../SourceBadge';
import { EmptyState, LoadingState } from '../StateViews';
import type {
  Instrument,
  ScreenerCondition,
  ScreenerMetaResponse,
  ScreenerPoolResponse,
  ScreenerPreset,
  ScreenerPresetSaveResponse,
  ScreenerPresetsResponse,
  ScreenerRunResponse,
  WatchlistResponse,
} from '../../types';

interface ConditionRow {
  field: string;
  op: string;
  value: string;
  value2: string;
}

interface WatchLite {
  symbol: string;
  name: string;
  group: string;
}

function buildConditionRows(conditions: ScreenerCondition[]): ConditionRow[] {
  return conditions.map((item) => ({
    field: item.field,
    op: item.op,
    value: String(item.value ?? ''),
    value2: item.value2 != null ? String(item.value2) : '',
  }));
}

function opNeedsSecond(op: string): boolean {
  return op === 'between';
}

export function ScreenerCenter() {
  const [meta, setMeta] = useState<ScreenerMetaResponse | null>(null);
  const [pool, setPool] = useState<ScreenerPoolResponse | null>(null);
  const [presets, setPresets] = useState<ScreenerPresetsResponse | null>(null);
  const [watchItems, setWatchItems] = useState<WatchLite[]>([]);
  const [conditions, setConditions] = useState<ConditionRow[]>([
    { field: 'pct_chg', op: '>=', value: '0', value2: '' },
  ]);
  const [poolType, setPoolType] = useState('watchlist');
  const [poolGroup, setPoolGroup] = useState('');
  const [sortField, setSortField] = useState('pct_chg');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [limit, setLimit] = useState('50');
  const [presetName, setPresetName] = useState('');
  const [result, setResult] = useState<ScreenerRunResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const aliveRef = useRef(true);

  const fields = meta?.fields ?? [];
  const ops = meta?.ops ?? [];
  const pools = meta?.pools ?? [];
  const maxConditions = meta?.limits.max_conditions ?? 8;
  const maxPool = pool?.max ?? meta?.limits.max_pool ?? 100;
  const watchGroups = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of watchItems) {
      const group = item.group || '默认分组';
      map.set(group, (map.get(group) ?? 0) + 1);
    }
    return Array.from(map.entries()).map(([name, count]) => ({ name, count }));
  }, [watchItems]);

  const loadPresets = useCallback(async () => {
    try {
      const response = await api.get<ScreenerPresetsResponse>('/api/daily/screener/presets');
      if (aliveRef.current) setPresets(response);
    } catch {
      /* presets are secondary; keep main screener usable */
    }
  }, []);

  useEffect(() => {
    aliveRef.current = true;
    (async () => {
      try {
        const [metaResp, poolResp, presetsResp, watchResp] = await Promise.all([
          api.get<ScreenerMetaResponse>('/api/daily/screener/fields'),
          api.get<ScreenerPoolResponse>('/api/daily/screener/pool'),
          api.get<ScreenerPresetsResponse>('/api/daily/screener/presets'),
          api.get<WatchlistResponse>('/api/watchlist'),
        ]);
        if (!aliveRef.current) return;
        setMeta(metaResp);
        setPool(poolResp);
        setPresets(presetsResp);
        setWatchItems(
          (watchResp.items ?? []).map((item) => ({
            symbol: item.symbol,
            name: item.name,
            group: item.group || '默认分组',
          })),
        );
        if (metaResp.fields.length && !metaResp.fields.some((item) => item.key === 'pct_chg')) {
          setConditions([{ field: metaResp.fields[0].key, op: metaResp.ops[0]?.key ?? '>', value: '0', value2: '' }]);
        }
      } catch (err) {
        if (aliveRef.current) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (aliveRef.current) setLoading(false);
      }
    })();
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const fieldLabel = useCallback(
    (key: string) => fields.find((item) => item.key === key)?.label ?? key,
    [fields],
  );

  function updateCondition(index: number, patch: Partial<ConditionRow>) {
    setConditions((prev) => prev.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }

  function addCondition() {
    if (conditions.length >= maxConditions) {
      setError(`筛选条件最多 ${maxConditions} 个。`);
      return;
    }
    setConditions((prev) => [...prev, { field: 'pct_chg', op: '>=', value: '0', value2: '' }]);
  }

  function removeCondition(index: number) {
    setConditions((prev) => (prev.length <= 1 ? prev : prev.filter((_, i) => i !== index)));
  }

  function buildPayload(): {
    pool: { type: string; group?: string };
    conditions: ScreenerCondition[];
    sort: { field: string; order: 'asc' | 'desc' };
    limit: number;
  } | null {
    if (poolType === 'watchlist_group' && !poolGroup) {
      setError('请选择自选分组。');
      return null;
    }
    if (poolType === 'custom' && (!pool || pool.symbols.length === 0)) {
      setError('手动关注池为空，请先在右侧「手动关注池」搜索添加标的。');
      return null;
    }
    if (conditions.length < 1) {
      setError('请至少添加 1 个筛选条件。');
      return null;
    }
    if (conditions.length > maxConditions) {
      setError(`筛选条件最多 ${maxConditions} 个。`);
      return null;
    }
    const normalized: ScreenerCondition[] = [];
    for (let index = 0; index < conditions.length; index += 1) {
      const row = conditions[index];
      const value = Number(row.value);
      if (row.value.trim() === '' || !Number.isFinite(value)) {
        setError(`第 ${index + 1} 个条件需要填写有效数值阈值。`);
        return null;
      }
      let value2: number | null = null;
      if (opNeedsSecond(row.op)) {
        const second = Number(row.value2);
        if (row.value2.trim() === '' || !Number.isFinite(second)) {
          setError(`第 ${index + 1} 个条件（介于）需要填写上限。`);
          return null;
        }
        if (value > second) {
          setError(`第 ${index + 1} 个条件（介于）要求下限 ≤ 上限。`);
          return null;
        }
        value2 = second;
      }
      normalized.push({
        field: row.field,
        op: row.op,
        value,
        ...(opNeedsSecond(row.op) ? { value2 } : {}),
      });
    }
    const limitNumber = Number(limit);
    if (!Number.isInteger(limitNumber) || limitNumber < 1 || limitNumber > 100) {
      setError('显示条数需在 1–100 之间。');
      return null;
    }
    return {
      pool: poolType === 'watchlist_group' ? { type: poolType, group: poolGroup } : { type: poolType },
      conditions: normalized,
      sort: { field: sortField, order: sortOrder },
      limit: limitNumber,
    };
  }

  async function runScreener() {
    if (running) return;
    setError(null);
    setInfo(null);
    const payload = buildPayload();
    if (!payload) return;
    setRunning(true);
    try {
      const response = await api.post<ScreenerRunResponse>('/api/daily/screener/run', payload);
      if (!aliveRef.current) return;
      setResult(response);
      setInfo(
        `筛选完成：候选 ${response.candidate_count} 只，实际评估 ${response.evaluated_count} 只，命中 ${response.matched_count} 只，跳过 ${response.skipped.length} 只。`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }

  async function refreshPool() {
    try {
      const response = await api.get<ScreenerPoolResponse>('/api/daily/screener/pool');
      if (aliveRef.current) setPool(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function addToPool(instrument: Instrument) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.post<ScreenerPoolResponse>('/api/daily/screener/pool', {
        action: 'add',
        symbols: [instrument.symbol],
      });
      setPool(response);
      if ((response.skipped ?? []).length > 0) {
        setError(response.skipped?.[0]?.reason || '加入关注池失败');
      } else {
        setInfo(`已加入手动关注池：${instrument.name}（${instrument.symbol}）。`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeFromPool(symbol: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const response = await api.post<ScreenerPoolResponse>('/api/daily/screener/pool', {
        action: 'remove',
        symbols: [symbol],
      });
      setPool(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function clearPool() {
    if (busy || !pool?.symbols.length) return;
    if (!window.confirm('确定清空手动关注池吗？只清空关注池列表，不影响自选与筛选方案。')) return;
    setBusy(true);
    setError(null);
    try {
      const response = await api.post<ScreenerPoolResponse>('/api/daily/screener/pool', { action: 'clear' });
      setPool(response);
      setInfo('已清空手动关注池。');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function savePreset() {
    if (busy) return;
    setError(null);
    setInfo(null);
    const name = presetName.trim();
    if (!name) {
      setError('请填写方案名称（1–40 字）。');
      return;
    }
    const payload = buildPayload();
    if (!payload) return;
    setBusy(true);
    try {
      const response = await api.post<ScreenerPresetSaveResponse>('/api/daily/screener/presets', {
        ...payload,
        name,
      });
      setPresetName('');
      await loadPresets();
      setInfo(`已保存筛选方案「${response.preset.name}」。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function applyPreset(preset: ScreenerPreset) {
    setPoolType(preset.pool.type || 'watchlist');
    setPoolGroup(preset.pool.group || '');
    setConditions(
      buildConditionRows(
        preset.conditions.length
          ? preset.conditions
          : [{ field: 'pct_chg', op: '>=', value: 0, value2: null }],
      ),
    );
    setSortField(preset.sort?.field || 'pct_chg');
    setSortOrder(preset.sort?.order === 'asc' ? 'asc' : 'desc');
    setLimit(String(preset.limit || 50));
    setResult(null);
    setError(null);
    setInfo(`已载入方案「${preset.name}」：点击「运行筛选」执行。`);
  }

  async function deletePreset(preset: ScreenerPreset) {
    if (busy) return;
    if (!window.confirm(`确定删除筛选方案「${preset.name}」吗？`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.del(`/api/daily/screener/presets/${encodeURIComponent(preset.id)}`);
      await loadPresets();
      setInfo(`已删除筛选方案「${preset.name}」。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function addToWatchlist(symbol: string, name: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      await api.post('/api/watchlist', { symbol });
      setInfo(`已加入自选：${name}（${symbol}）。`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function addSingleToPool(symbol: string, name: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const response = await api.post<ScreenerPoolResponse>('/api/daily/screener/pool', {
        action: 'add',
        symbols: [symbol],
      });
      setPool(response);
      if ((response.skipped ?? []).length > 0) {
        setError(response.skipped?.[0]?.reason || '加入关注池失败');
      } else {
        setInfo(`已加入手动关注池：${name}（${symbol}）。`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const conditionCountLabel = `${conditions.length}/${maxConditions}`;

  return (
    <div className="screener-center">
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

      <div className="banner banner-warn compact-banner screener-disclaimer">
        <span>
          <strong>筛选线索，不是推荐：</strong>只在你选择的候选池内按条件筛选，不覆盖全市场，未做历史收益外推，不构成任何买卖建议。缺失字段或没有行情的标的进入「跳过明细」，不会默认命中。
        </span>
      </div>

      <div className="screener-grid">
        <div className="screener-main">
          <section className="panel screener-builder">
            <div className="screener-panel-head">
              <h3>条件选股</h3>
              <span className="muted small-text">候选池 + 1–{maxConditions} 个 AND 条件 · 仅快照字段</span>
            </div>
            {loading && !meta && <LoadingState text="正在加载字段与候选池…" />}
            {meta && (
              <>
                <div className="screener-block">
                  <div className="screener-block-title">候选池</div>
                  <div className="seg" role="group" aria-label="候选池">
                    {pools.map((item) => (
                      <button
                        type="button"
                        key={item.type}
                        className={poolType === item.type ? 'active' : ''}
                        disabled={!item.available}
                        title={item.note}
                        onClick={() => setPoolType(item.type)}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                  {poolType === 'watchlist' && (
                    <p className="muted small-text screener-block-note">
                      当前自选 {watchItems.length} 只；全部自选都会评估；不使用全市场扫描。
                    </p>
                  )}
                  {poolType === 'watchlist_group' && (
                    <div className="screener-inline-field">
                      <label className="alerts-field">
                        <span>自选分组</span>
                        <select
                          className="input"
                          value={poolGroup}
                          aria-label="自选分组"
                          onChange={(event) => setPoolGroup(event.target.value)}
                        >
                          <option value="">请选择分组</option>
                          {watchGroups.map((group) => (
                            <option key={group.name} value={group.name}>
                              {group.name}（{group.count} 只）
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                  )}
                  {poolType === 'custom' && (
                    <p className="muted small-text screener-block-note">
                      当前手动关注池 {pool?.symbols.length ?? 0} 只（最多 {maxPool} 只）；可在右侧「手动关注池」添加或移除，再运行筛选。
                    </p>
                  )}
                  {pools.find((item) => item.type === 'sector') && (
                    <p className="muted small-text screener-block-note">
                      板块成分池（P1）暂未启用：依赖成分接口可用性与覆盖范围，需先确认后再开放；全市场扫描同样不在 v1 范围。
                    </p>
                  )}
                </div>

                <div className="screener-block">
                  <div className="screener-block-head">
                    <span className="screener-block-title">筛选条件（全部满足 AND）· {conditionCountLabel}</span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={conditions.length >= maxConditions}
                      onClick={addCondition}
                    >
                      <Plus size={12} />
                      添加条件
                    </button>
                  </div>
                  <div className="screener-condition-list">
                    {conditions.map((row, index) => (
                      <div className="screener-condition-row" key={index}>
                        <select
                          className="input"
                          aria-label={`条件 ${index + 1} 字段`}
                          value={row.field}
                          onChange={(event) => updateCondition(index, { field: event.target.value })}
                        >
                          {fields.map((field) => (
                            <option key={field.key} value={field.key}>
                              {field.label}（{field.unit}）
                            </option>
                          ))}
                        </select>
                        <select
                          className="input screener-op-select"
                          aria-label={`条件 ${index + 1} 运算符`}
                          value={row.op}
                          onChange={(event) =>
                            updateCondition(index, {
                              op: event.target.value,
                              value2: opNeedsSecond(event.target.value) ? row.value2 : '',
                            })
                          }
                        >
                          {ops.map((op) => (
                            <option key={op.key} value={op.key}>
                              {op.label}
                            </option>
                          ))}
                        </select>
                        <input
                          className="input"
                          type="number"
                          step="any"
                          value={row.value}
                          aria-label={`条件 ${index + 1} 阈值`}
                          placeholder="阈值"
                          onChange={(event) => updateCondition(index, { value: event.target.value })}
                        />
                        {opNeedsSecond(row.op) && (
                          <input
                            className="input"
                            type="number"
                            step="any"
                            value={row.value2}
                            aria-label={`条件 ${index + 1} 上限`}
                            placeholder="上限"
                            onChange={(event) => updateCondition(index, { value2: event.target.value })}
                          />
                        )}
                        <button
                          type="button"
                          className="icon-btn"
                          title="删除该条件"
                          aria-label={`删除条件 ${index + 1}`}
                          disabled={conditions.length <= 1}
                          onClick={() => removeCondition(index)}
                        >
                          <X size={13} />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="screener-block screener-sort-row">
                  <label className="alerts-field">
                    <span>排序字段</span>
                    <select
                      className="input"
                      aria-label="排序字段"
                      value={sortField}
                      onChange={(event) => setSortField(event.target.value)}
                    >
                      {fields.map((field) => (
                        <option key={field.key} value={field.key}>
                          {field.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="alerts-field">
                    <span>排序方向</span>
                    <select
                      className="input"
                      aria-label="排序方向"
                      value={sortOrder}
                      onChange={(event) => setSortOrder(event.target.value === 'asc' ? 'asc' : 'desc')}
                    >
                      <option value="desc">降序（高 → 低）</option>
                      <option value="asc">升序（低 → 高）</option>
                    </select>
                  </label>
                  <label className="alerts-field">
                    <span>显示条数</span>
                    <select
                      className="input"
                      aria-label="显示条数"
                      value={limit}
                      onChange={(event) => setLimit(event.target.value)}
                    >
                      {['10', '20', '50', '100'].map((value) => (
                        <option key={value} value={value}>
                          {value} 条
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    className="btn btn-primary screener-run-btn"
                    disabled={running || loading || busy}
                    onClick={() => void runScreener()}
                  >
                    <Play size={14} />
                    {running ? '筛选中…' : '运行筛选'}
                  </button>
                </div>
              </>
            )}
          </section>

          {result && (
            <section className="panel screener-results">
              <div className="screener-panel-head">
                <h3>
                  筛选结果（命中 {result.matched_count} / 评估 {result.evaluated_count} / 候选{' '}
                  {result.candidate_count}）
                </h3>
                <div className="screener-result-meta">
                  <SourceBadge isDemo={result.is_demo} sourceLabel={result.source_label} />
                  {result.stale && <span className="badge badge-warn">缓存 · 可能延迟</span>}
                  <span className="muted small-text num">
                    数据日 {result.trade_date || '—'} · 生成 {fmtDateTime(result.generated_at)}
                  </span>
                </div>
              </div>
              <p className="muted small-text screener-coverage-note">{result.coverage_note}</p>
              {result.is_demo && (
                <div className="banner banner-warn compact-banner">
                  含演示数据：带「演示数据」徽标的行来自程序模拟，仅用于界面演示与流程验证，不能作为任何真实判断依据。
                </div>
              )}
              {result.items.length === 0 ? (
                <EmptyState message="没有命中条件的标的。可调整条件、阈值或候选池后重试；字段缺失/无行情的标的会进入下方跳过明细，而不是命中或未命中。" />
              ) : (
                <div className="screener-table-wrap">
                  <table className="data-table compact-table screener-result-table">
                    <thead>
                      <tr>
                        <th>标的</th>
                        <th className="align-right">最新价</th>
                        <th className="align-right">涨跌幅</th>
                        <th>命中原因（可对照快照复算）</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.items.map((item) => (
                        <tr key={item.symbol}>
                          <td>
                            <div className="cell-title">
                              <button
                                type="button"
                                className="link-btn screener-name-btn"
                                onClick={() => navigate(`/market/${item.symbol}`)}
                                title="查看标的详情"
                              >
                                {item.name}
                              </button>
                              <span className="badge badge-type">{TYPE_LABELS[item.type] ?? item.type}</span>
                              {item.is_demo && <span className="demo-inline">演示</span>}
                              {item.currency === 'HKD' && <span className="badge badge-muted">港元</span>}
                            </div>
                            <div className="cell-sub num">
                              {item.code} · {item.symbol}
                              {item.group ? ` · ${item.group}` : ''}
                            </div>
                          </td>
                          <td className="align-right num">
                            {fmtPrice(item.price)}
                            {item.currency === 'HKD' && <span className="muted small-text"> 港元</span>}
                          </td>
                          <td className={`align-right num ${pctClass(item.pct_chg)}`}>
                            {fmtPctPoint(item.pct_chg)}
                          </td>
                          <td>
                            <div className="screener-reasons">
                              {item.hit_reasons.map((reason, index) => (
                                <span className="screener-reason" key={index} title={`${reason.field} ${reason.op} ${reason.value}${reason.value2 != null ? `~${reason.value2}` : ''}，实际 ${reason.actual}`}>
                                  {reason.text}
                                </span>
                              ))}
                            </div>
                            {Object.keys(item.fields).length > 0 && (
                              <div className="muted small-text screener-fields-line">
                                {Object.entries(item.fields)
                                  .map(([key, value]) => `${fieldLabel(key)}=${value}`)
                                  .join(' · ')}
                              </div>
                            )}
                          </td>
                          <td>
                            <div className="screener-row-actions">
                              <button
                                type="button"
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => void addToWatchlist(item.symbol, item.name)}
                              >
                                加入自选
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => void addSingleToPool(item.symbol, item.name)}
                              >
                                关注池
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => navigate(`/lab?tab=attribution&symbols=${encodeURIComponent(item.symbol)}`)}
                              >
                                送入实验室
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {result.skipped.length > 0 && (
                <details className="screener-skipped">
                  <summary>
                    查看跳过明细（{result.skipped.length} 只：字段缺失 / 无行情，不默认命中）
                  </summary>
                  <ul>
                    {result.skipped.map((item, index) => (
                      <li key={`${item.symbol}-${index}`}>
                        <strong>{item.name || item.symbol}</strong>（{item.symbol}）：{item.reason}
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              <details className="daily-caveats">
                <summary>口径与局限（{result.caveats.length} 条）</summary>
                <ul>
                  {result.caveats.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </details>
            </section>
          )}
        </div>

        <aside className="screener-side">
          <section className="panel screener-side-card">
            <div className="screener-side-head">
              <h3>
                手动关注池（{pool?.symbols.length ?? 0}/{maxPool}）
              </h3>
              <button
                type="button"
                className="link-btn small-text"
                onClick={() => void refreshPool()}
                disabled={busy}
              >
                <RefreshCw size={12} />
                刷新
              </button>
            </div>
            <InstrumentSearch
              placeholder="搜索并加入关注池（代码 / 名称 / 拼音）"
              onSelect={(instrument) => void addToPool(instrument)}
            />
            {pool && pool.items.length > 0 ? (
              <div className="screener-pool-list">
                {pool.items.map((item) => (
                  <span className="chip chip-sm screener-pool-chip" key={item.symbol}>
                    {item.name}
                    <span className="muted"> {item.symbol}</span>
                    <button
                      type="button"
                      className="chip-x"
                      title="从关注池移除"
                      aria-label={`从关注池移除 ${item.name}`}
                      disabled={busy}
                      onClick={() => void removeFromPool(item.symbol)}
                    >
                      <X size={10} />
                    </button>
                  </span>
                ))}
              </div>
            ) : (
              <p className="muted small-text">关注池为空。可用上方搜索添加不超过 {maxPool} 只标的；保存于本机 data/daily/screener_pool.json。</p>
            )}
            {pool && pool.items.length > 0 && (
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void clearPool()}>
                <Trash2 size={12} />
                清空关注池
              </button>
            )}
          </section>

          <section className="panel screener-side-card">
            <h3>筛选方案</h3>
            <div className="screener-preset-save">
              <input
                className="input"
                value={presetName}
                maxLength={40}
                placeholder="方案名称（如：自选强势股）"
                aria-label="筛选方案名称"
                onChange={(event) => setPresetName(event.target.value)}
              />
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void savePreset()}>
                <Save size={12} />
                保存当前方案
              </button>
            </div>
            {presets && presets.presets.length > 0 ? (
              <div className="screener-preset-list">
                {presets.presets.map((preset) => (
                  <div className="screener-preset-item" key={preset.id}>
                    <div className="screener-preset-main">
                      <strong>{preset.name}</strong>
                      <span className="muted small-text">
                        {preset.pool.type === 'custom'
                          ? '手动关注池'
                          : preset.pool.type === 'watchlist_group'
                            ? `自选分组：${preset.pool.group}`
                            : '全部自选'}{' '}
                        · {preset.conditions.length} 个条件 · 按{fieldLabel(preset.sort?.field || 'pct_chg')}
                        {preset.sort?.order === 'asc' ? '升序' : '降序'} · 前 {preset.limit} 条
                      </span>
                    </div>
                    <div className="screener-preset-actions">
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() => applyPreset(preset)}
                      >
                        <BookmarkPlus size={12} />
                        载入
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() => void deletePreset(preset)}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted small-text">还没有保存的筛选方案（最多 {meta?.limits.max_presets ?? 30} 个）。设置条件与排序后可保存，下次一键载入。</p>
            )}
          </section>

          <section className="panel screener-side-card">
            <h3>字段口径与说明</h3>
            <details className="screener-fields-details">
              <summary>可用字段（{fields.length} 个快照字段）</summary>
              <ul>
                {fields.map((field) => (
                  <li key={field.key}>
                    <strong>{field.label}</strong>（{field.unit}）：{field.note}
                  </li>
                ))}
              </ul>
            </details>
            <ul className="screener-rules-list">
              <li>v1 候选池仅支持全部自选、自选分组与手动关注池（≤{maxPool} 只）；板块成分池与全市场扫描暂不提供。</li>
              <li>条件之间是 AND（全部满足）；最多 {maxConditions} 个；缺失字段/无行情的标的进入跳过明细，不默认命中。</li>
              <li>结果是生成时的行情快照线索，不代表未来表现；演示数据仅用于流程验证。</li>
            </ul>
            <div className="alerts-side-links">
              <GlossaryLink id="screener" label="条件选股" />
              <GlossaryLink id="provenance" label="数据溯源" />
              <GlossaryLink id="demo-data" label="演示数据" />
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
