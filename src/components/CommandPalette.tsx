import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import {
  BookMarked,
  BookOpen,
  Bot,
  CandlestickChart,
  CornerDownLeft,
  FileText,
  FlaskConical,
  Landmark,
  LayoutDashboard,
  ListChecks,
  Search,
  Settings,
  TrendingUp,
} from 'lucide-react';
import { api } from '../api/client';
import { navigate } from '../hooks/useHashRoute';
import type { DocMeta, Instrument } from '../types';
import { TYPE_LABELS } from '../lib/format';
import { GLOSSARY_ENTRIES } from '../lib/glossary';

interface PaletteItem {
  id: string;
  group: '页面' | '标的' | '教程' | '概念';
  title: string;
  subtitle?: string;
  onSelect: () => void;
}

const PAGE_ITEMS: { title: string; subtitle: string; path: string; keywords: string; icon: typeof LayoutDashboard }[] = [
  { title: '态势全景', subtitle: '一屏看懂今天：分时 / 广度 / 板块 / 异动 / 自选 / 快讯', path: '/', keywords: '全景 首页 总览 态势 dashboard situation', icon: LayoutDashboard },
  { title: '行情详情 · 沪深300', subtitle: 'K 线、复权、区间统计', path: '/market/sh.000300', keywords: '行情 k线 沪深300 market', icon: CandlestickChart },
  { title: '基金与 ETF 观察', subtitle: '基金对比与净值（当前为演示数据）', path: '/funds', keywords: '基金 etf funds', icon: Landmark },
  { title: '研究实验室', subtitle: '风险收益对比、相关性矩阵', path: '/lab', keywords: '实验室 对比 相关性 风险 lab', icon: FlaskConical },
  { title: '策略回测', subtitle: '双均线回测与错误示范对照', path: '/backtest', keywords: '回测 双均线 策略 backtest', icon: TrendingUp },
  { title: '日常 · 每日复盘', subtitle: '每日复盘 / 预警中心 / 条件选股 / 决策日志（本机）', path: '/daily', keywords: '日常 每日复盘 复盘 草稿 预警 条件选股 筛选 选股 决策日志 研究日志 偏差 journal', icon: ListChecks },
  { title: '学习中心', subtitle: '系统课程、经典专著研读（投资科学 / Hull 衍生品）、学习路径与概念词典', path: '/learn', keywords: '学习 教程 文档 learn docs 词典 口径 glossary 概念 指标 公式 名词 词条 说明 投资科学 期权 期货 衍生品 Hull 随机过程 BSM 希腊字母 VaR', icon: BookOpen },
  { title: 'AI 助手', subtitle: '用自然语言读取本机数据、技能、MCP 工具与模型配置', path: '/assistant', keywords: 'ai 助手 智能体 agent 大模型 llm mcp 技能 skill 提问 问答 assistant', icon: Bot },
  { title: '设置与数据源', subtitle: '数据源状态、缓存、口径与合规', path: '/settings', keywords: '设置 数据源 缓存 settings', icon: Settings },
];

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
}

export function CommandPalette({ open, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [docs, setDocs] = useState<DocMeta[]>([]);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30);
    api
      .get<{ items: DocMeta[] }>('/api/docs')
      .then((response) => setDocs(response.items))
      .catch(() => setDocs([]));
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const term = query.trim();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const params = new URLSearchParams({ limit: '8' });
        if (term) params.set('q', term);
        const response = await api.get<{ items: Instrument[] }>(`/api/instruments?${params.toString()}`);
        if (!cancelled) setInstruments(response.items);
      } catch {
        if (!cancelled) setInstruments([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, term ? 120 : 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, open]);

  const items = useMemo<PaletteItem[]>(() => {
    if (!open) return [];
    const term = query.trim().toLowerCase();
    const result: PaletteItem[] = [];

    PAGE_ITEMS.filter((page) => {
      if (!term) return true;
      return `${page.title} ${page.subtitle} ${page.keywords}`.toLowerCase().includes(term);
    }).forEach((page) => {
      const Icon = page.icon;
      result.push({
        id: `page:${page.path}`,
        group: '页面',
        title: page.title,
        subtitle: page.subtitle,
        onSelect: () => navigate(page.path),
      });
      void Icon;
    });

    instruments.forEach((instrument) => {
      result.push({
        id: `inst:${instrument.symbol}`,
        group: '标的',
        title: instrument.name,
        subtitle: `${instrument.code}${instrument.pinyin ? ` · ${instrument.pinyin.toUpperCase()}` : ''} · ${TYPE_LABELS[instrument.type] ?? instrument.type} · ${instrument.asset_class}`,
        onSelect: () => navigate(`/market/${instrument.symbol}`),
      });
    });

    docs
      .filter((doc) => {
        if (!term) return false;
        return `${doc.title} ${doc.summary} ${doc.category}`.toLowerCase().includes(term);
      })
      .slice(0, 6)
      .forEach((doc) => {
        result.push({
          id: `doc:${doc.slug}`,
          group: '教程',
          title: doc.title,
          subtitle: `课程 · ${doc.category} · 约 ${doc.read_minutes} 分钟`,
          onSelect: () => navigate(`/learn/${doc.slug}`),
        });
      });

    if (term) {
      GLOSSARY_ENTRIES.filter((entry) =>
        `${entry.term} ${entry.short} ${entry.category} ${entry.id}`
          .toLowerCase()
          .includes(term),
      )
        .slice(0, 6)
        .forEach((entry) => {
          result.push({
            id: `glossary:${entry.id}`,
            group: '概念',
            title: entry.term,
            subtitle: `概念词典 · ${entry.category} · /${entry.id}`,
            onSelect: () => navigate(`/learn/glossary/${entry.id}`),
          });
        });
    }

    return result;
  }, [open, query, instruments, docs]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    function handleKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      } else if (event.key === 'ArrowDown') {
        event.preventDefault();
        setActive((value) => Math.min(value + 1, Math.max(items.length - 1, 0)));
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        setActive((value) => Math.max(value - 1, 0));
      } else if (event.key === 'Enter') {
        event.preventDefault();
        const selected = items[active];
        if (selected) {
          selected.onSelect();
          onClose();
        }
      }
    }
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, items, active, onClose]);

  if (!open) return null;

  return (
    <div
      className="command-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="command-modal" role="dialog" aria-modal="true" aria-label="全局搜索">
        <div className="command-input-row">
          <Search size={16} className="search-icon-static" />
          <input
            ref={inputRef}
            className="command-input"
            placeholder="搜索代码 / 名称 / 拼音首字母（A 股 · 港股 · 指数 · ETF），或输入“回测”“最大回撤”查课程与概念"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Escape') {
                event.preventDefault();
                onClose();
              } else if (event.key === 'ArrowDown') {
                event.preventDefault();
                setActive((value) => Math.min(value + 1, Math.max(items.length - 1, 0)));
              } else if (event.key === 'ArrowUp') {
                event.preventDefault();
                setActive((value) => Math.max(value - 1, 0));
              } else if (event.key === 'Enter') {
                event.preventDefault();
                const selected = items[active];
                if (selected) {
                  selected.onSelect();
                  onClose();
                }
              }
            }}
          />
          {loading && <span className="spinner small" />}
          <kbd>Esc</kbd>
        </div>
        <div className="command-results">
          {items.length === 0 && (
            <div className="command-empty">{loading ? '搜索中…' : '没有匹配结果，试试输入代码、名称或“回测 / 教程”。'}</div>
          )}
          {items.map((item, index) => (
            <Fragment key={item.id}>
              {(index === 0 || items[index - 1].group !== item.group) && (
                <div className="command-group-label">{item.group}</div>
              )}
              <button
                type="button"
                className={`command-item ${index === active ? 'active' : ''}`}
                onMouseEnter={() => setActive(index)}
                onClick={() => {
                  item.onSelect();
                  onClose();
                }}
              >
                <span className="command-item-icon">
                  {item.group === '页面'
                    ? <LayoutDashboard size={14} />
                    : item.group === '标的'
                      ? <CandlestickChart size={14} />
                      : item.group === '概念'
                        ? <BookMarked size={14} />
                        : <FileText size={14} />}
                </span>
                <span className="command-item-main">
                  <span className="command-item-title">{item.title}</span>
                  {item.subtitle && <span className="command-item-sub">{item.subtitle}</span>}
                </span>
                {index === active && <CornerDownLeft size={13} className="muted" />}
              </button>
            </Fragment>
          ))}
        </div>
        <div className="command-footer">
          <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
          <span><kbd>Enter</kbd> 打开</span>
          <span><kbd>Esc</kbd> 关闭</span>
        </div>
      </div>
    </div>
  );
}
