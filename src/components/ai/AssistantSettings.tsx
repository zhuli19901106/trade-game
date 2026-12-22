import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
  Wrench,
} from 'lucide-react';
import { api } from '../../api/client';
import type {
  AiConfigResponse,
  AiDiscoverResponse,
  AiMcpInfo,
  AiModelInfo,
  AiProfile,
  AiSkillDetail,
  AiSkillImportResponse,
  AiSkillsResponse,
  AiSkillToggleResponse,
  AiToolsResponse,
} from '../../types';

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/* ------------------------------------------------------------------ */
/* Model profiles                                                      */
/* ------------------------------------------------------------------ */

interface ProfileForm {
  id: string | null;
  name: string;
  base_url: string;
  model: string;
  temperature: string;
  max_tokens: string;
  context_window: string;
}

function formFromProfile(profile: AiProfile): ProfileForm {
  return {
    id: profile.id,
    name: profile.name,
    base_url: profile.base_url,
    model: profile.model,
    temperature: String(profile.temperature ?? 0.3),
    max_tokens: profile.max_tokens == null ? '' : String(profile.max_tokens),
    context_window: profile.context_window ? String(profile.context_window) : '',
  };
}

function emptyForm(defaults: AiConfigResponse['defaults']): ProfileForm {
  return {
    id: null,
    name: '新模型配置',
    base_url: defaults.base_url || 'https://api.openai.com/v1',
    model: '',
    temperature: String(defaults.temperature ?? 0.3),
    max_tokens: '',
    context_window: '',
  };
}

export function ModelSettingsPanel({
  config,
  onReload,
}: {
  config: AiConfigResponse;
  onReload: () => Promise<void>;
}) {
  const active = config.profiles.find((item) => item.is_active) ?? config.profiles[0];
  const [form, setForm] = useState<ProfileForm>(() => (active ? formFromProfile(active) : emptyForm(config.defaults)));
  const [apiKey, setApiKey] = useState('');
  const [clearKey, setClearKey] = useState(false);
  const [discovered, setDiscovered] = useState<AiModelInfo[]>(() =>
    (active?.last_models ?? []).map((id) => ({ id })),
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const editingProfile = form.id ? config.profiles.find((item) => item.id === form.id) : undefined;

  function selectProfile(id: string) {
    setMessage(null);
    setError(null);
    setApiKey('');
    setClearKey(false);
    if (id === '__new__') {
      setForm(emptyForm(config.defaults));
      setDiscovered([]);
      return;
    }
    const target = config.profiles.find((item) => item.id === id);
    if (!target) return;
    setForm(formFromProfile(target));
    setDiscovered((target.last_models ?? []).map((model) => ({ id: model })));
  }

  async function activateProfile() {
    if (!form.id) {
      setError('请先保存新配置，再设为当前模型');
      return;
    }
    setBusy('activate');
    setError(null);
    setMessage(null);
    try {
      await api.patch('/api/ai/config', { active_profile_id: form.id });
      await onReload();
      setMessage('已设为当前对话使用的模型配置');
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function discoverModels() {
    if (!form.base_url.trim()) {
      setError('请先填写 API Base');
      return;
    }
    setBusy('discover');
    setError(null);
    setMessage(null);
    try {
      const payload: Record<string, unknown> = {
        base_url: form.base_url.trim(),
      };
      if (form.id) payload.profile_id = form.id;
      if (apiKey.trim()) payload.api_key = apiKey.trim();
      const result = await api.post<AiDiscoverResponse>('/api/ai/models/discover', payload);
      setDiscovered(result.models);
      if (!form.model.trim() && result.models.length > 0) {
        setForm((prev) => ({ ...prev, model: result.models[0].id }));
      }
      await onReload();
      setMessage(result.message || `发现 ${result.count} 个模型`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function saveProfile(activate: boolean) {
    if (!form.name.trim()) {
      setError('请填写配置名称');
      return;
    }
    if (!form.base_url.trim()) {
      setError('请填写 API Base');
      return;
    }
    setBusy(activate ? 'save-activate' : 'save');
    setError(null);
    setMessage(null);
    try {
      const temperature = Number(form.temperature);
      const payload: Record<string, unknown> = {
        name: form.name.trim(),
        base_url: form.base_url.trim(),
        model: form.model.trim(),
        temperature: Number.isFinite(temperature) ? temperature : 0.3,
        max_tokens: form.max_tokens.trim() ? Number(form.max_tokens) : null,
        context_window: form.context_window.trim() ? Number(form.context_window) : 0,
      };
      if (apiKey.trim()) payload.api_key = apiKey.trim();
      if (form.id) {
        if (clearKey) payload.clear_api_key = true;
        if (activate) payload.activate = true;
        const result = await api.put<{ profile: AiProfile; config: AiConfigResponse }>(
          `/api/ai/profiles/${form.id}`,
          payload,
        );
        setForm(formFromProfile(result.profile));
        setDiscovered((result.profile.last_models ?? []).map((id) => ({ id })));
      } else {
        const result = await api.post<{ profile: AiProfile; config: AiConfigResponse }>(
          '/api/ai/profiles',
          payload,
        );
        setForm(formFromProfile(result.profile));
        setDiscovered((result.profile.last_models ?? []).map((id) => ({ id })));
      }
      setApiKey('');
      setClearKey(false);
      await onReload();
      setMessage(activate ? '已保存并设为当前模型配置' : '模型配置已保存');
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function removeProfile() {
    if (!form.id) {
      setError('新配置尚未保存，无需删除');
      return;
    }
    if (config.profiles.length <= 1) {
      setError('至少保留一套模型配置');
      return;
    }
    if (!window.confirm(`确定删除模型配置「${editingProfile?.name ?? form.name}」吗？`)) return;
    setBusy('delete');
    setError(null);
    setMessage(null);
    try {
      const result = await api.del<{ removed: boolean; active_profile_id: string; config: AiConfigResponse }>(
        `/api/ai/profiles/${form.id}`,
      );
      await onReload();
      const nextConfig = result.config;
      const next = nextConfig.profiles.find((item) => item.id === nextConfig.active_profile_id) ?? nextConfig.profiles[0];
      if (next) {
        setForm(formFromProfile(next));
        setDiscovered((next.last_models ?? []).map((id) => ({ id })));
      }
      setApiKey('');
      setClearKey(false);
      setMessage('已删除模型配置');
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  const modelOptions = Array.from(
    new Set([...discovered.map((item) => item.id), ...(editingProfile?.last_models ?? []), form.model].filter(Boolean)),
  );

  return (
    <div className="ai-settings-panel">
      <div className="ai-settings-row">
        <div className="ai-field grow">
          <label htmlFor="ai-profile-select">配置</label>
          <select
            id="ai-profile-select"
            value={form.id ?? '__new__'}
            onChange={(event) => selectProfile(event.target.value)}
            disabled={busy !== null}
          >
            {config.profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.name} · {profile.model || '未选模型'}
                {profile.is_active ? '（当前）' : ''}
              </option>
            ))}
            <option value="__new__">＋ 新建模型配置…</option>
          </select>
        </div>
        <div className="ai-settings-actions">
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy !== null}
            onClick={() => selectProfile('__new__')}
          >
            ＋ 新建
          </button>
          {form.id && (
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy !== null}
              onClick={() => void activateProfile()}
            >
              {editingProfile?.is_active ? '已是当前' : '设为当前'}
            </button>
          )}
          {form.id && config.profiles.length > 1 && (
            <button
              type="button"
              className="btn btn-sm btn-danger"
              disabled={busy !== null}
              onClick={() => void removeProfile()}
            >
              <Trash2 size={13} /> 删除
            </button>
          )}
        </div>
      </div>

      <div className="ai-form-grid">
        <div className="ai-field">
          <label htmlFor="ai-profile-name">配置名称</label>
          <input
            id="ai-profile-name"
            value={form.name}
            onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
            placeholder="例如 本地网关 / OpenAI"
            maxLength={60}
          />
        </div>
        <div className="ai-field">
          <label htmlFor="ai-base-url">API Base（OpenAI 兼容）</label>
          <input
            id="ai-base-url"
            value={form.base_url}
            onChange={(event) => setForm((prev) => ({ ...prev, base_url: event.target.value }))}
            placeholder="https://api.openai.com/v1"
            spellCheck={false}
          />
          <span className="small-text muted">chat 路径：{form.base_url.replace(/\/$/, '') || '…'}/chat/completions；探测：/models</span>
        </div>
        <div className="ai-field">
          <label htmlFor="ai-api-key">API Key（仅本机保存，不回显）</label>
          <input
            id="ai-api-key"
            type="password"
            value={apiKey}
            onChange={(event) => {
              setApiKey(event.target.value);
              if (event.target.value) setClearKey(false);
            }}
            placeholder={
              editingProfile?.has_api_key
                ? `已保存 ${editingProfile.api_key_hint ?? '••••'}（留空保持不变）`
                : 'sk-...（本地模型可留空）'
            }
            autoComplete="off"
          />
          <span className="small-text muted">
            {editingProfile?.has_api_key
              ? '已保存密钥；留空不修改，输入新值将替换。'
              : '未保存密钥；本地/内网无鉴权接口可留空。'}
            {editingProfile?.has_api_key && (
              <label className="ai-inline-check">
                <input
                  type="checkbox"
                  checked={clearKey}
                  onChange={(event) => setClearKey(event.target.checked)}
                />{' '}
                保存时清除已保存密钥
              </label>
            )}
          </span>
        </div>
        <div className="ai-field">
          <label htmlFor="ai-model">模型</label>
          <div className="ai-model-row">
            <input
              id="ai-model"
              value={form.model}
              onChange={(event) => setForm((prev) => ({ ...prev, model: event.target.value }))}
              placeholder="例如 gpt-4o-mini / qwen2.5:7b"
              list="ai-model-options"
              spellCheck={false}
            />
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy !== null}
              onClick={() => void discoverModels()}
            >
              {busy === 'discover' ? <Loader2 size={13} className="spin" /> : <RefreshCw size={13} />}
              探测模型
            </button>
          </div>
          <datalist id="ai-model-options">
            {modelOptions.map((id) => (
              <option key={id} value={id} />
            ))}
          </datalist>
          {discovered.length > 0 && (
            <div className="ai-model-chips">
              {discovered.slice(0, 16).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`ai-chip ${form.model === item.id ? 'active' : ''}`}
                  onClick={() => setForm((prev) => ({ ...prev, model: item.id }))}
                  title={item.owned_by ? `owned_by: ${item.owned_by}` : item.id}
                >
                  {item.id}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="ai-field">
          <label htmlFor="ai-temperature">温度（0–2）</label>
          <input
            id="ai-temperature"
            type="number"
            min={0}
            max={2}
            step={0.1}
            value={form.temperature}
            onChange={(event) => setForm((prev) => ({ ...prev, temperature: event.target.value }))}
          />
        </div>
        <div className="ai-field">
          <label htmlFor="ai-max-tokens">最大输出 tokens（可选）</label>
          <input
            id="ai-max-tokens"
            type="number"
            min={1}
            max={200000}
            value={form.max_tokens}
            onChange={(event) => setForm((prev) => ({ ...prev, max_tokens: event.target.value }))}
            placeholder="留空使用模型默认"
          />
        </div>
        <div className="ai-field">
          <label htmlFor="ai-context-window">上下文窗口（可选，仅展示）</label>
          <input
            id="ai-context-window"
            type="number"
            min={0}
            max={4000000}
            value={form.context_window}
            onChange={(event) => setForm((prev) => ({ ...prev, context_window: event.target.value }))}
            placeholder="如 128000"
          />
        </div>
        <div className="ai-field">
          <label htmlFor="ai-max-steps">单轮最大工具步数（1–12）</label>
          <input
            id="ai-max-steps"
            type="number"
            min={1}
            max={12}
            value={config.max_steps}
            disabled
            title="可在配置接口调整，默认 8"
          />
        </div>
      </div>

      {error && (
        <div className="banner banner-warn compact-banner">
          <AlertTriangle size={14} /> <span>{error}</span>
        </div>
      )}
      {message && (
        <div className="banner banner-info compact-banner">
          <Check size={14} /> <span>{message}</span>
        </div>
      )}
      {editingProfile?.last_error && !error && (
        <div className="banner banner-warn compact-banner">
          <AlertTriangle size={14} /> <span>上次探测错误：{editingProfile.last_error}</span>
        </div>
      )}

      <div className="ai-settings-actions wrap">
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy !== null}
          onClick={() => void saveProfile(false)}
        >
          {busy === 'save' ? <Loader2 size={14} className="spin" /> : <Check size={14} />}
          保存配置
        </button>
        <button
          type="button"
          className="btn"
          disabled={busy !== null}
          onClick={() => void saveProfile(true)}
        >
          {busy === 'save-activate' ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
          保存并设为当前
        </button>
        <span className="muted small-text">
          当前生效：{active?.name ?? '—'}（{active?.model || '未配置模型'}）
          {active?.configured ? ' · 已就绪' : ' · 尚未配置'}
        </span>
      </div>
      <p className="footnote">
        API Key 使用当前用户 DPAPI 加密保存于本机 data/ai/config.json，不会返回给界面，也不会进入备份、诊断包或运行日志；请求只发送到你填写的 OpenAI 兼容接口。模型输出可能有误，不代表投资建议。
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Skills                                                              */
/* ------------------------------------------------------------------ */

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunk = 0x8000;
  for (let index = 0; index < bytes.length; index += chunk) {
    binary += String.fromCharCode(...bytes.subarray(index, index + chunk));
  }
  return btoa(binary);
}

export function SkillsSettingsPanel({
  skills,
  onSkillsChange,
}: {
  skills: AiSkillsResponse | null;
  onSkillsChange: (skills: AiSkillsResponse) => void;
}) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [viewing, setViewing] = useState<AiSkillDetail | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function viewSkill(name: string) {
    setBusy(`view:${name}`);
    setError(null);
    try {
      const detail = await api.get<AiSkillDetail>(`/api/ai/skills/${encodeURIComponent(name)}`);
      setViewing(detail);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function toggleSkill(name: string, enabled: boolean) {
    setBusy(`toggle:${name}`);
    setError(null);
    setMessage(null);
    try {
      const result = await api.patch<AiSkillToggleResponse>(
        `/api/ai/skills/${encodeURIComponent(name)}`,
        { enabled },
      );
      onSkillsChange(result.skills);
      setMessage(`${name} 已${enabled ? '启用' : '停用'}`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function deleteSkill(name: string) {
    if (!window.confirm(`确定删除自定义技能「${name}」吗？此操作只删除本机 data/ai/skills/ 下该技能目录。`)) return;
    setBusy(`delete:${name}`);
    setError(null);
    setMessage(null);
    try {
      const result = await api.del<{ removed: boolean; name: string; skills: AiSkillsResponse }>(
        `/api/ai/skills/${encodeURIComponent(name)}`,
      );
      onSkillsChange(result.skills);
      if (viewing?.name === name) setViewing(null);
      setMessage(`已删除技能 ${name}`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleImport(file: File | undefined) {
    if (!file) return;
    if (!/\.zip$/i.test(file.name)) {
      setError('仅支持导入 .zip 技能包');
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setError('技能包过大（上限 2 MB）');
      return;
    }
    setBusy('import');
    setError(null);
    setMessage(null);
    try {
      const contentBase64 = arrayBufferToBase64(await file.arrayBuffer());
      const result = await api.post<AiSkillImportResponse>('/api/ai/skills/import', {
        filename: file.name,
        content_base64: contentBase64,
      });
      onSkillsChange(result.skills);
      setMessage(`已导入自定义技能 ${result.name}（${result.files} 个文件）`);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  return (
    <div className="ai-settings-panel">
      <div className="ai-settings-row">
        <div className="small-text muted">
          内置 {skills?.builtin_count ?? 0} 个 · 自定义 {skills?.custom_count ?? 0} 个 · 已启用{' '}
          {skills?.enabled_count ?? 0} 个（提示词只注入名称与描述，正文由 skill_read 按需加载）
        </div>
        <div className="ai-settings-actions">
          <input
            ref={fileInputRef}
            type="file"
            accept=".zip,application/zip"
            className="ai-hidden-file"
            id="ai-skill-file"
            onChange={(event) => void handleImport(event.target.files?.[0])}
          />
          <button
            type="button"
            className="btn btn-sm btn-primary"
            disabled={busy !== null}
            onClick={() => fileInputRef.current?.click()}
          >
            {busy === 'import' ? <Loader2 size={13} className="spin" /> : <Upload size={13} />}
            导入技能 zip
          </button>
        </div>
      </div>

      {error && (
        <div className="banner banner-warn compact-banner">
          <AlertTriangle size={14} /> <span>{error}</span>
        </div>
      )}
      {message && (
        <div className="banner banner-info compact-banner">
          <Check size={14} /> <span>{message}</span>
        </div>
      )}

      <div className="ai-skill-list">
        {(skills?.items ?? []).map((skill) => (
          <div key={skill.name} className={`ai-skill-item ${skill.enabled ? '' : 'disabled'}`}>
            <div className="ai-skill-main">
              <div className="ai-skill-title">
                <BookOpen size={14} />
                <strong>{skill.name}</strong>
                <span className={`badge ${skill.builtin ? 'badge-live' : 'badge-warn'}`}>
                  {skill.builtin ? '内置' : '自定义'}
                </span>
                {!skill.enabled && <span className="badge badge-muted">已停用</span>}
              </div>
              <div className="small-text muted">{skill.description}</div>
            </div>
            <div className="ai-skill-actions">
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy !== null}
                onClick={() => void viewSkill(skill.name)}
              >
                {busy === `view:${skill.name}` ? <Loader2 size={12} className="spin" /> : '查看'}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy !== null}
                onClick={() => void toggleSkill(skill.name, !skill.enabled)}
              >
                {skill.enabled ? '停用' : '启用'}
              </button>
              {!skill.builtin && (
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  disabled={busy !== null}
                  onClick={() => void deleteSkill(skill.name)}
                >
                  <Trash2 size={12} />
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {viewing && (
        <div className="ai-skill-view">
          <div className="ai-settings-row">
            <strong>{viewing.name} · SKILL.md</strong>
            <button type="button" className="btn btn-sm" onClick={() => setViewing(null)}>
              收起
            </button>
          </div>
          <pre className="ai-pre">{viewing.body}</pre>
        </div>
      )}

      <p className="footnote">
        技能包结构：zip 顶层一个文件夹含 SKILL.md，或最外层直接是 SKILL.md；支持 .md/.txt/.json/.yaml/.yml/.csv/图片，禁止脚本/可执行文件、符号链接与 .. 路径。自定义技能保存在本机 data/ai/skills/。技能正文是操作指南，与系统规则冲突时以系统规则（只读、数据诚实、不构成投资建议）为准。
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* MCP + tools                                                         */
/* ------------------------------------------------------------------ */

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to legacy path
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

export function McpToolsPanel() {
  const [tools, setTools] = useState<AiToolsResponse | null>(null);
  const [mcp, setMcp] = useState<AiMcpInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      api.get<AiToolsResponse>('/api/ai/tools'),
      api.get<AiMcpInfo>('/api/ai/mcp/info'),
    ])
      .then(([toolResult, mcpResult]) => {
        if (cancelled) return;
        setTools(toolResult);
        setMcp(mcpResult);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(errText(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function copy(label: string, text: string) {
    const ok = await copyText(text);
    setCopied(ok ? label : null);
    if (ok) window.setTimeout(() => setCopied(null), 1600);
  }

  const grouped = (tools?.items ?? []).reduce<Record<string, AiToolsResponse['items']>>((acc, item) => {
    (acc[item.domain] ??= []).push(item);
    return acc;
  }, {});
  const domainLabels: Record<string, string> = {
    system: '系统与诊断',
    knowledge: '知识/教程/词典',
    skills: '技能',
    market: '行情与证据',
    funds: '基金',
    lab: '研究实验室',
    daily: '日常闭环',
  };

  if (loading) {
    return (
      <div className="ai-settings-panel">
        <div className="state-box">
          <Loader2 size={18} className="spin" /> 正在读取 MCP 与工具清单…
        </div>
      </div>
    );
  }
  if (error) {
    return (
      <div className="ai-settings-panel">
        <div className="banner banner-warn compact-banner">
          <AlertTriangle size={14} /> <span>{error}</span>
        </div>
      </div>
    );
  }

  return (
    <div className="ai-settings-panel">
      <section className="ai-mcp-box">
        <div className="ai-skill-title">
          <ShieldCheck size={15} className="accent-icon" />
          <strong>MCP 服务（本机只读）</strong>
          <span className="badge badge-live">{mcp?.protocol ?? 'mcp'}</span>
        </div>
        <div className="ai-field">
          <label>当前会话端点（Streamable HTTP JSON-RPC）</label>
          <div className="ai-model-row">
            <code className="ai-endpoint">{mcp?.endpoint ?? '—'}</code>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void copy('endpoint', mcp?.endpoint ?? '')}
            >
              {copied === 'endpoint' ? <Check size={13} /> : <Copy size={13} />}
              {copied === 'endpoint' ? '已复制' : '复制'}
            </button>
          </div>
        </div>
        <div className="ai-field">
          <label>MCP 客户端配置示例（本地端口随重启变化）</label>
          <pre className="ai-pre">{JSON.stringify(mcp?.sample_config ?? {}, null, 2)}</pre>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void copy('config', JSON.stringify(mcp?.sample_config ?? {}, null, 2))}
          >
            {copied === 'config' ? <Check size={13} /> : <Copy size={13} />}
            {copied === 'config' ? '已复制' : '复制配置'}
          </button>
        </div>
        <p className="footnote">{mcp?.note}</p>
      </section>

      <div className="ai-settings-row">
        <div className="small-text muted">
          共 {tools?.count ?? 0} 个只读工具 · 资源：教程 {mcp?.resources.docs ?? 0} 篇 + 技能{' '}
          {mcp?.resources.skills ?? 0} 个
        </div>
        <span className="badge badge-live">
          <Wrench size={12} /> 全部只读
        </span>
      </div>
      <p className="small-text muted">{tools?.note}</p>

      <div className="ai-tool-groups">
        {Object.entries(grouped).map(([domain, items]) => (
          <details key={domain} className="ai-tool-group" open={domain === 'market' || domain === 'daily'}>
            <summary>
              {domainLabels[domain] ?? domain}（{items.length}）
            </summary>
            <ul className="ai-tool-list">
              {items.map((item) => (
                <li key={item.name}>
                  <code>{item.name}</code>
                  <span className="small-text muted">{item.description}</span>
                </li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </div>
  );
}
