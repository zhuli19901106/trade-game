import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  AlertTriangle,
  Bot,
  BookOpen,
  Check,
  Copy,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  Settings,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';
import { getApiBaseUrl, api } from '../api/client';
import { fmtDateTime } from '../lib/format';
import { PageHeader } from '../components/PageHeader';
import {
  McpToolsPanel,
  ModelSettingsPanel,
  SkillsSettingsPanel,
} from '../components/ai/AssistantSettings';
import type {
  AiConfigResponse,
  AiMessage,
  AiSessionDetail,
  AiSessionListResponse,
  AiSessionSummary,
  AiSkillsResponse,
  AiSource,
} from '../types';

interface UiTrace {
  id: string;
  name: string;
  arguments: string;
  status: 'running' | 'done' | 'error';
  ok?: boolean;
  meta?: AiSource | null;
  preview?: string;
  message?: string | null;
}

interface UiMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  streaming?: boolean;
  stopped?: boolean;
  trace: UiTrace[];
  sources: AiSource[];
  meta?: Record<string, unknown> | null;
  error?: string | null;
}

interface AiStreamEvent {
  type: string;
  session?: { id: string; title: string; created_at: string; updated_at: string };
  text?: string;
  id?: string;
  name?: string;
  arguments?: Record<string, unknown>;
  raw_arguments?: string;
  ok?: boolean;
  meta?: AiSource | null;
  preview?: string;
  error?: string;
  session_id?: string;
  title?: string;
  sources?: AiSource[];
  steps?: number;
  usage?: Record<string, unknown> | null;
  message?:
    | string
    | {
        id?: string;
        role?: string;
        content?: string;
        sources?: AiSource[];
        meta?: Record<string, unknown> | null;
      }
    | null;
}

const QUICK_PROMPTS = [
  '用三句话概括今天的市场状态与主要指数（标注来源与时间）',
  '查看我的自选与预警摘要，列出值得研究的 3 个问题',
  '介绍易方达消费行业股票A（110022）的深度研究要点与局限',
  '对比 110022 与 519736 的关键指标（不构成推荐）',
  '把「自选里涨幅大于 2% 的股票」转成条件选股 JSON 并用候选池验证（只展示不保存）',
  '解释夏普比率、索提诺比率和卡玛比率的区别',
];

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function newId(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function cleanContext(path?: string, title?: string): string {
  if (!path) return '';
  const label = (title || path).trim();
  return `当前页面：${label}（路由 #${path}）`;
}

function formatArguments(raw: string): string {
  if (!raw) return '{}';
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

function sessionToUi(messages: AiMessage[]): UiMessage[] {
  const out: UiMessage[] = [];
  let currentAssistant: UiMessage | null = null;
  for (const message of messages) {
    if (message.role === 'user') {
      currentAssistant = null;
      out.push({
        id: message.id || newId('user'),
        role: 'user',
        content: message.content || '',
        trace: [],
        sources: [],
      });
      continue;
    }
    if (message.role === 'assistant') {
      if (!currentAssistant) {
        currentAssistant = {
          id: message.id || newId('assistant'),
          role: 'assistant',
          content: '',
          trace: [],
          sources: [],
        };
        out.push(currentAssistant);
      }
      if (message.content) currentAssistant.content += message.content;
      if (message.tool_calls) {
        for (const call of message.tool_calls) {
          currentAssistant.trace.push({
            id: call.id,
            name: call.function?.name || 'unknown',
            arguments: formatArguments(call.function?.arguments || ''),
            status: 'done',
          });
        }
      }
      if (message.sources?.length) currentAssistant.sources = message.sources;
      if (message.meta) currentAssistant.meta = message.meta;
      continue;
    }
    if (message.role === 'tool' && currentAssistant) {
      const item = currentAssistant.trace.find((trace) => trace.id === message.tool_call_id);
      const toolMeta = (message.meta ?? {}) as { ok?: boolean; meta?: AiSource | null };
      if (item) {
        item.status = toolMeta.ok === false ? 'error' : 'done';
        item.ok = toolMeta.ok !== false;
        item.meta = toolMeta.meta ?? null;
        item.preview = (message.content || '').slice(0, 800);
      } else {
        currentAssistant.trace.push({
          id: message.tool_call_id || newId('tool'),
          name: message.name || 'tool',
          arguments: '',
          status: toolMeta.ok === false ? 'error' : 'done',
          ok: toolMeta.ok !== false,
          meta: toolMeta.meta ?? null,
          preview: (message.content || '').slice(0, 800),
        });
      }
    }
  }
  return out;
}

function usageText(meta?: Record<string, unknown> | null): string {
  if (!meta) return '';
  const parts: string[] = [];
  if (typeof meta.model === 'string' && meta.model) parts.push(`模型 ${meta.model}`);
  if (typeof meta.steps === 'number') parts.push(`${meta.steps} 步工具`);
  const usage = meta.usage as Record<string, unknown> | undefined;
  if (usage && typeof usage.total_tokens === 'number') parts.push(`${usage.total_tokens} tokens`);
  return parts.join(' · ');
}

export function AssistantPage({
  contextPath,
  contextTitle,
}: {
  contextPath?: string;
  contextTitle?: string;
}) {
  const [config, setConfig] = useState<AiConfigResponse | null>(null);
  const [skills, setSkills] = useState<AiSkillsResponse | null>(null);
  const [sessions, setSessions] = useState<AiSessionSummary[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionTitle, setSessionTitle] = useState('新对话');
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingSessions, setLoadingSessions] = useState(false);
  const [selectedSkill, setSelectedSkill] = useState('');
  const [contextText, setContextText] = useState(() => cleanContext(contextPath, contextTitle));
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState<'model' | 'skills' | 'mcp'>('model');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setContextText(cleanContext(contextPath, contextTitle));
  }, [contextPath, contextTitle]);

  const loadConfig = useCallback(async () => {
    const result = await api.get<AiConfigResponse>('/api/ai/config');
    setConfig(result);
  }, []);

  const loadSkills = useCallback(async () => {
    const result = await api.get<AiSkillsResponse>('/api/ai/skills');
    setSkills(result);
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      const result = await api.get<AiSessionListResponse>('/api/ai/sessions?limit=40');
      setSessions(result.items);
    } catch {
      // session list failure should not block chat
    }
  }, []);

  useEffect(() => {
    void Promise.all([loadConfig(), loadSkills(), loadSessions()]).catch((err: unknown) => {
      setError(`读取 AI 配置失败：${errText(err)}`);
    });
  }, [loadConfig, loadSkills, loadSessions]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'auto' });
  }, [messages]);

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );

  const activeProfile = useMemo(
    () => config?.profiles.find((item) => item.is_active) ?? config?.profiles[0] ?? null,
    [config],
  );
  const usableProfile = Boolean(activeProfile?.configured);
  const enabledSkills = useMemo(
    () => (skills?.items ?? []).filter((item) => item.enabled),
    [skills],
  );

  function updateAssistant(id: string, updater: (message: UiMessage) => UiMessage) {
    setMessages((prev) => prev.map((item) => (item.id === id ? updater(item) : item)));
  }

  function handleStreamEvent(event: AiStreamEvent, assistantId: string) {
    if (event.type === 'session' && event.session) {
      setSessionId(event.session.id);
      setSessionTitle(event.session.title || '新对话');
      return;
    }
    if (event.type === 'delta') {
      const text = String(event.text || '');
      if (!text) return;
      updateAssistant(assistantId, (item) => ({ ...item, content: item.content + text }));
      return;
    }
    if (event.type === 'tool_call') {
      const callId = String(event.id || newId('call'));
      const trace: UiTrace = {
        id: callId,
        name: String(event.name || 'unknown'),
        arguments: formatArguments(String(event.raw_arguments ?? JSON.stringify(event.arguments ?? {}))),
        status: 'running',
      };
      updateAssistant(assistantId, (item) => ({
        ...item,
        trace: item.trace.some((entry) => entry.id === callId)
          ? item.trace
          : [...item.trace, trace],
      }));
      return;
    }
    if (event.type === 'tool_result') {
      const callId = String(event.id || '');
      updateAssistant(assistantId, (item) => {
        const existing = item.trace.find((entry) => entry.id === callId);
        const updated: UiTrace = {
          id: callId || newId('call'),
          name: existing?.name || String(event.name || 'unknown'),
          arguments: existing?.arguments || '',
          status: event.ok ? 'done' : 'error',
          ok: Boolean(event.ok),
          meta: event.meta ?? existing?.meta ?? null,
          preview: event.preview || existing?.preview,
          message: typeof event.message === 'string' ? event.message : null,
        };
        return {
          ...item,
          trace: existing
            ? item.trace.map((entry) => (entry.id === callId ? updated : entry))
            : [...item.trace, updated],
        };
      });
      return;
    }
    if (event.type === 'done') {
      const doneMessage = event.message && typeof event.message === 'object' ? event.message : null;
      const finalContent = typeof doneMessage?.content === 'string' ? doneMessage.content : null;
      const finalSources = doneMessage?.sources ?? event.sources ?? [];
      updateAssistant(assistantId, (item) => ({
        ...item,
        content: finalContent != null ? finalContent : item.content,
        sources: finalSources,
        meta: doneMessage?.meta ?? item.meta,
        streaming: false,
      }));
      if (event.session_id) setSessionId(event.session_id);
      if (event.title) setSessionTitle(event.title);
      void loadSessions();
      return;
    }
    if (event.type === 'error') {
      const message = String(event.message || '助手调用失败');
      updateAssistant(assistantId, (item) => ({
        ...item,
        streaming: false,
        error: message,
      }));
      setError(message);
    }
  }

  async function sendMessage(promptOverride?: string) {
    const content = (promptOverride ?? input).trim();
    if (!content || streaming) return;
    if (!config) {
      setError('正在读取 AI 配置，请稍候');
      return;
    }
    if (!usableProfile) {
      setError('尚未配置可用模型：请先在「配置」中填写 API Base 与模型名（可探测模型列表）。');
      setSettingsTab('model');
      setSettingsOpen(true);
      return;
    }
    const userMsg: UiMessage = {
      id: newId('user'),
      role: 'user',
      content,
      trace: [],
      sources: [],
    };
    const assistantId = newId('assistant');
    const assistantMsg: UiMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      streaming: true,
      trace: [],
      sources: [],
    };
    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput('');
    setStreaming(true);
    setError(null);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await fetch(`${getApiBaseUrl()}/api/ai/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId ?? undefined,
          message: content,
          context: contextText || undefined,
          skill: selectedSkill || undefined,
          stream: true,
        }),
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = `请求失败（HTTP ${response.status}）`;
        try {
          const payload = (await response.json()) as { detail?: unknown };
          if (typeof payload?.detail === 'string') detail = payload.detail;
        } catch {
          // keep generic
        }
        throw new Error(detail);
      }
      if (!response.body) throw new Error('浏览器不支持流式响应');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      const handleBlock = (block: string) => {
        for (const line of block.split('\n')) {
          if (!line.startsWith('data:')) continue;
          const raw = line.slice(5).trim();
          if (!raw) continue;
          try {
            const event = JSON.parse(raw) as AiStreamEvent;
            handleStreamEvent(event, assistantId);
          } catch {
            // ignore malformed SSE fragment
          }
        }
      };
      let finished = false;
      while (!finished) {
        const { done, value } = await reader.read();
        if (done) {
          finished = true;
        } else {
          buffer += decoder.decode(value ?? new Uint8Array(), { stream: true });
        }
        if (finished) buffer += decoder.decode();
        let separator = buffer.indexOf('\n\n');
        while (separator >= 0) {
          const block = buffer.slice(0, separator);
          buffer = buffer.slice(separator + 2);
          handleBlock(block);
          separator = buffer.indexOf('\n\n');
        }
      }
      if (buffer.trim()) handleBlock(buffer);
      updateAssistant(assistantId, (item) => ({ ...item, streaming: false }));
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        updateAssistant(assistantId, (item) => ({
          ...item,
          streaming: false,
          stopped: true,
        }));
      } else {
        const message = errText(err);
        updateAssistant(assistantId, (item) => ({
          ...item,
          streaming: false,
          error: message,
        }));
        setError(message);
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      void loadSessions();
    }
  }

  function stopStreaming() {
    abortRef.current?.abort();
  }

  function startNewChat() {
    if (streaming) {
      abortRef.current?.abort();
      setStreaming(false);
    }
    setSessionId(null);
    setSessionTitle('新对话');
    setMessages([]);
    setError(null);
    setSelectedSkill('');
    inputRef.current?.focus();
  }

  async function openSession(id: string) {
    if (streaming) {
      abortRef.current?.abort();
      setStreaming(false);
    }
    setLoadingSessions(true);
    setError(null);
    try {
      const detail = await api.get<AiSessionDetail>(`/api/ai/sessions/${id}`);
      setSessionId(detail.id);
      setSessionTitle(detail.title);
      setMessages(sessionToUi(detail.messages));
      setSelectedSkill('');
    } catch (err) {
      setError(`打开会话失败：${errText(err)}`);
    } finally {
      setLoadingSessions(false);
    }
  }

  async function deleteSession(id: string, title: string) {
    if (!window.confirm(`确定删除会话「${title || '新对话'}」吗？删除后无法恢复。`)) return;
    setError(null);
    try {
      await api.del(`/api/ai/sessions/${id}`);
      if (id === sessionId) startNewChat();
      void loadSessions();
    } catch (err) {
      setError(`删除会话失败：${errText(err)}`);
    }
  }

  async function copyMessage(id: string, content: string) {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1500);
    } catch {
      setCopiedId(null);
    }
  }

  function openSettings(tab: 'model' | 'skills' | 'mcp') {
    setSettingsTab(tab);
    setSettingsOpen(true);
  }

  return (
    <div className="page assistant-page">
      <PageHeader
        title="AI 助手"
        subtitle="用自然语言读取 Trade Game 本机数据、教程与概念词典；工具全部只读，引用来源与演示/缓存标注，不构成投资建议。"
        actions={
          <>
            {activeProfile && (
              <span className={`market-state-pill ${usableProfile ? 'live' : ''}`} title={activeProfile.base_url}>
                <span className="dot" />
                {usableProfile
                  ? `${activeProfile.name} · ${activeProfile.model}`
                  : '模型未配置'}
              </span>
            )}
            <button type="button" className="btn" onClick={() => openSettings('model')}>
              <Settings size={14} />
              模型与技能
            </button>
            <button type="button" className="btn btn-primary" onClick={startNewChat}>
              <Plus size={14} />
              新对话
            </button>
          </>
        }
      />

      {error && (
        <div className="banner banner-warn compact-banner">
          <AlertTriangle size={14} />
          <span>{error}</span>
          <button type="button" className="link-btn" onClick={() => setError(null)}>
            关闭
          </button>
        </div>
      )}

      <div className="ai-layout">
        <aside className="panel ai-session-panel" aria-label="会话列表">
          <div className="ai-session-head">
            <div className="panel-title">
              <MessageSquare size={15} className="accent-icon" />
              会话
            </div>
            <button type="button" className="btn btn-sm" onClick={startNewChat}>
              <Plus size={13} /> 新对话
            </button>
          </div>
          {loadingSessions && sessions.length === 0 && (
            <div className="state-box">
              <Loader2 size={16} className="spin" /> 读取会话…
            </div>
          )}
          {sessions.length === 0 ? (
            <p className="muted small-text ai-session-empty">还没有历史会话；发送第一条消息后会保存在本机 data/ai/sessions/。</p>
          ) : (
            <div className="ai-session-list">
              {sessions.map((item) => (
                <div key={item.id} className={`ai-session-item ${item.id === sessionId ? 'active' : ''}`}>
                  <button
                    type="button"
                    className="ai-session-open"
                    onClick={() => void openSession(item.id)}
                    aria-label={`打开会话：${item.title}`}
                  >
                    <span className="ai-session-title">{item.title}</span>
                    <span className="ai-session-preview">{item.preview || '暂无消息'}</span>
                    <span className="ai-session-meta num">
                      {fmtDateTime(item.updated_at)} · {item.message_count} 条
                    </span>
                  </button>
                  <button
                    type="button"
                    className="icon-btn ai-session-delete"
                    title="删除会话"
                    aria-label={`删除会话：${item.title}`}
                    onClick={() => void deleteSession(item.id, item.title)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="ai-session-foot">
            <div className="small-text muted">
              <ShieldCheck size={13} /> 所有工具只读：不会修改自选、预警、复盘、日志或我的基金。
            </div>
            <div className="small-text muted">
              <Wrench size={13} /> 工具与公开数据可能回退演示/缓存，回答会标注来源与时间。
            </div>
          </div>
        </aside>

        <section className="panel ai-chat-panel" aria-label="AI 对话">
          <div className="ai-chat-head">
            <div>
              <div className="panel-title">
                <Bot size={16} className="accent-icon" />
                {sessionTitle}
              </div>
              <div className="small-text muted">
                {activeProfile
                  ? `当前模型：${activeProfile.name}（${activeProfile.model || '未选模型'}）`
                  : '尚未配置模型'}
                {config ? ` · ${config.status.tools_count} 个只读工具` : ''}
                {skills ? ` · ${skills.enabled_count} 个启用技能` : ''}
              </div>
            </div>
            <div className="ai-chat-head-actions">
              <button type="button" className="btn btn-sm" onClick={() => openSettings('skills')}>
                <BookOpen size={13} /> 技能
              </button>
              <button type="button" className="btn btn-sm" onClick={() => openSettings('mcp')}>
                <Wrench size={13} /> MCP / 工具
              </button>
            </div>
          </div>

          <div className="ai-messages" ref={scrollRef}>
            {messages.length === 0 ? (
              <div className="ai-welcome">
                <div className="ai-welcome-icon">
                  <Sparkles size={22} />
                </div>
                <h2>今天想研究什么？</h2>
                <p className="muted">
                  我可以读取全景指数、板块、自选、预警、基金研究、每日复盘、学习进度与实验档案，并把结果整理成可复核的要点。
                </p>
                {!usableProfile && config && (
                  <div className="banner banner-warn compact-banner ai-config-warning">
                    <AlertTriangle size={14} />
                    <span>
                      还没有可用的模型配置。请填写 OpenAI 兼容的 API Base、API Key（本地模型可留空）与模型名，可点「探测模型」自动获取列表。
                    </span>
                    <button type="button" className="btn btn-sm btn-primary" onClick={() => openSettings('model')}>
                      配置模型
                    </button>
                  </div>
                )}
                <div className="ai-quick-prompts">
                  {QUICK_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      className="ai-quick-prompt"
                      disabled={streaming || !usableProfile}
                      onClick={() => void sendMessage(prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
                <div className="ai-capability-grid">
                  <div>
                    <ShieldCheck size={14} /> <strong>只读边界</strong>
                    <span>只读取本机与公开数据，不会替你修改任何记录。</span>
                  </div>
                  <div>
                    <BookOpen size={14} /> <strong>口径可查</strong>
                    <span>回答引用来源、时间、演示/缓存标记与词典/教程口径。</span>
                  </div>
                  <div>
                    <Wrench size={14} /> <strong>MCP 可达</strong>
                    <span>同一套只读工具也通过本机 MCP 端点向外部智能体开放。</span>
                  </div>
                </div>
              </div>
            ) : (
              messages.map((message) => (
                <div key={message.id} className={`ai-message ${message.role}`}>
                  <div className="ai-message-avatar">
                    {message.role === 'user' ? '你' : <Bot size={15} />}
                  </div>
                  <div className="ai-message-body">
                    <div className="ai-message-role">
                      {message.role === 'user' ? '你' : 'Trade Game 助手'}
                      {message.streaming && (
                        <span className="ai-streaming-chip">
                          <Loader2 size={11} className="spin" /> 生成中
                        </span>
                      )}
                      {message.stopped && <span className="badge badge-muted">已停止生成</span>}
                    </div>
                    {message.role === 'user' ? (
                      <div className="ai-user-bubble">{message.content}</div>
                    ) : (
                      <>
                        {message.trace.length > 0 && (
                          <details className="ai-trace" open={Boolean(message.streaming)}>
                            <summary>
                              <Wrench size={13} /> 工具调用（{message.trace.length}）
                            </summary>
                            <div className="ai-trace-list">
                              {message.trace.map((trace) => (
                                <div key={trace.id} className={`ai-trace-item ${trace.status}`}>
                                  <div className="ai-trace-head">
                                    <code>{trace.name}</code>
                                    <span
                                      className={`badge ${
                                        trace.status === 'running'
                                          ? 'badge-muted'
                                          : trace.status === 'error'
                                            ? 'badge-error'
                                            : 'badge-live'
                                      }`}
                                    >
                                      {trace.status === 'running'
                                        ? '执行中'
                                        : trace.status === 'error'
                                          ? '失败'
                                          : '完成'}
                                    </span>
                                    {trace.meta && (
                                      <>
                                        <span className="badge badge-muted">{trace.meta.source_label}</span>
                                        {trace.meta.is_demo && <span className="badge badge-demo">演示数据</span>}
                                        {trace.meta.stale && <span className="badge badge-warn">缓存数据</span>}
                                        {trace.meta.as_of && (
                                          <span className="small-text muted num">{trace.meta.as_of}</span>
                                        )}
                                      </>
                                    )}
                                  </div>
                                  {trace.arguments && trace.arguments !== '{}' && (
                                    <pre className="ai-trace-args">{trace.arguments.slice(0, 800)}</pre>
                                  )}
                                  {trace.message && <div className="error-text small-text">{trace.message}</div>}
                                  {trace.preview && (
                                    <details className="ai-trace-preview">
                                      <summary>结果摘要</summary>
                                      <pre>{trace.preview}</pre>
                                    </details>
                                  )}
                                </div>
                              ))}
                            </div>
                          </details>
                        )}
                        {(message.content || message.streaming) && (
                          <div className="markdown ai-message-markdown">
                            {message.content ? (
                              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                            ) : (
                              <p className="muted small-text">
                                {message.trace.some((item) => item.status === 'running')
                                  ? '正在调用本机工具读取数据…'
                                  : '正在思考…'}
                              </p>
                            )}
                          </div>
                        )}
                        {message.error && (
                          <div className="banner banner-warn compact-banner">
                            <AlertTriangle size={14} /> <span>{message.error}</span>
                          </div>
                        )}
                        {message.sources.length > 0 && (
                          <div className="ai-sources">
                            <span className="small-text muted">来源：</span>
                            {message.sources.map((source, index) => (
                              <span key={index} className="ai-source-chip">
                                {source.source_label}
                                {source.as_of ? ` · ${source.as_of}` : ''}
                                {source.is_demo && <span className="badge badge-demo">演示数据</span>}
                                {source.stale && <span className="badge badge-warn">缓存数据</span>}
                              </span>
                            ))}
                          </div>
                        )}
                        {message.role === 'assistant' && message.content && (
                          <div className="ai-message-foot">
                            <span className="small-text muted">{usageText(message.meta)}</span>
                            <button
                              type="button"
                              className="link-btn small-text"
                              onClick={() => void copyMessage(message.id, message.content)}
                            >
                              {copiedId === message.id ? <Check size={12} /> : <Copy size={12} />}
                              {copiedId === message.id ? '已复制' : '复制回答'}
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="ai-composer">
            {contextText && (
              <div className="ai-context-row">
                <span className="ai-context-chip">
                  <Sparkles size={12} /> {contextText}
                  <button
                    type="button"
                    aria-label="移除页面上下文"
                    title="移除页面上下文"
                    onClick={() => setContextText('')}
                  >
                    <X size={12} />
                  </button>
                </span>
              </div>
            )}
            <div className="ai-composer-row">
              <textarea
                ref={inputRef}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault();
                    void sendMessage();
                  }
                }}
                placeholder={
                  usableProfile
                    ? '问市场、自选、预警、基金、复盘、指标口径…（Enter 发送，Shift+Enter 换行）'
                    : '请先配置模型（右上角「模型与技能」）'
                }
                rows={3}
                maxLength={12000}
                aria-label="输入给 AI 助手的问题"
              />
              <div className="ai-composer-side">
                <select
                  value={selectedSkill}
                  onChange={(event) => setSelectedSkill(event.target.value)}
                  aria-label="指定技能（可选）"
                  title="指定技能：会把该技能正文注入本轮系统提示；默认由助手按描述按需读取技能"
                >
                  <option value="">技能：自动</option>
                  {enabledSkills.map((skill) => (
                    <option key={skill.name} value={skill.name}>
                      {skill.name}
                    </option>
                  ))}
                </select>
                {streaming ? (
                  <button type="button" className="btn btn-danger" onClick={stopStreaming}>
                    <Square size={14} /> 停止
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={!input.trim() || !usableProfile}
                    onClick={() => void sendMessage()}
                  >
                    <Send size={14} /> 发送
                  </button>
                )}
              </div>
            </div>
            <div className="ai-composer-hint small-text muted">
              <span>AI 只读使用本机工具与公开数据；请自行核对来源与口径，不构成投资建议。</span>
              <button type="button" className="link-btn" onClick={() => openSettings('mcp')}>
                <Wrench size={12} /> 查看 MCP 地址与工具清单
              </button>
            </div>
          </div>
        </section>
      </div>

      {settingsOpen && (
        <div
          className="ai-settings-overlay"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSettingsOpen(false);
          }}
        >
          <div className="ai-settings-modal" role="dialog" aria-modal="true" aria-label="AI 助手设置">
            <div className="ai-settings-head">
              <div className="panel-title">
                <Settings size={15} className="accent-icon" />
                模型、技能与智能可达性
              </div>
              <button
                type="button"
                className="icon-btn"
                aria-label="关闭 AI 设置"
                onClick={() => setSettingsOpen(false)}
              >
                <X size={16} />
              </button>
            </div>
            <div className="seg ai-settings-tabs" role="group" aria-label="AI 设置页签">
              <button
                type="button"
                className={settingsTab === 'model' ? 'active' : ''}
                onClick={() => setSettingsTab('model')}
              >
                模型配置
              </button>
              <button
                type="button"
                className={settingsTab === 'skills' ? 'active' : ''}
                onClick={() => setSettingsTab('skills')}
              >
                技能（{skills?.items.length ?? 0}）
              </button>
              <button
                type="button"
                className={settingsTab === 'mcp' ? 'active' : ''}
                onClick={() => setSettingsTab('mcp')}
              >
                MCP 与工具
              </button>
            </div>
            <div className="ai-settings-body">
              {settingsTab === 'model' && config && (
                <ModelSettingsPanel config={config} onReload={loadConfig} />
              )}
              {settingsTab === 'skills' && (
                <SkillsSettingsPanel skills={skills} onSkillsChange={setSkills} />
              )}
              {settingsTab === 'mcp' && <McpToolsPanel />}
            </div>
            <div className="ai-settings-foot">
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  void loadConfig();
                  void loadSkills();
                  void loadSessions();
                }}
              >
                <RefreshCw size={13} /> 刷新配置/技能/会话
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setSettingsOpen(false)}>
                完成
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
