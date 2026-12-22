import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import {
  Bell,
  BookOpen,
  Bot,
  CandlestickChart,
  FlaskConical,
  Keyboard,
  Landmark,
  LayoutDashboard,
  LayoutGrid,
  ListChecks,
  Search,
  Settings,
  TrendingUp,
  WifiOff,
  X,
} from 'lucide-react';
import { useApi } from './hooks/useApi';
import { useAlertMonitor } from './hooks/useAlertMonitor';
import { navigate, useHashRoute } from './hooks/useHashRoute';
import { api } from './api/client';
import { markAppMounted } from './lib/perf';
import type { SystemStatus } from './types';
import { SituationPage } from './pages/SituationPage';
import { SectorPage } from './pages/SectorPage';
import { MarketPage } from './pages/MarketPage';
import { FundsPage } from './pages/FundsPage';
import { LabPage } from './pages/LabPage';
import type { LabTab } from './pages/LabPage';
import { BacktestPage } from './pages/BacktestPage';
import { DailyPage } from './pages/DailyPage';
import { LearnPage } from './pages/LearnPage';
import { AssistantPage } from './pages/AssistantPage';
import { SettingsPage } from './pages/SettingsPage';
import { CommandPalette } from './components/CommandPalette';
import { ShortcutHelp } from './components/ShortcutHelp';

interface NavItem {
  key: string;
  label: string;
  icon: typeof LayoutDashboard;
  path: string;
}

const NAV_ITEMS: NavItem[] = [
  { key: 'situation', label: '全景', icon: LayoutDashboard, path: '/' },
  { key: 'market', label: '行情', icon: CandlestickChart, path: '/market/sh.000300' },
  { key: 'funds', label: '基金', icon: Landmark, path: '/funds' },
  { key: 'lab', label: '实验室', icon: FlaskConical, path: '/lab' },
  { key: 'backtest', label: '策略回测', icon: TrendingUp, path: '/backtest' },
  { key: 'daily', label: '日常', icon: ListChecks, path: '/daily' },
  { key: 'learn', label: '学习中心', icon: BookOpen, path: '/learn' },
  { key: 'assistant', label: 'AI 助手', icon: Bot, path: '/assistant' },
  { key: 'settings', label: '设置', icon: Settings, path: '/settings' },
];

const PAGE_TITLES: Record<string, string> = {
  '': '态势全景',
  sector: '板块详情',
  market: '行情详情',
  funds: '基金与 ETF',
  lab: '研究实验室',
  backtest: '策略回测',
  daily: '日常',
  learn: '学习中心',
  glossary: '学习中心 · 概念词典',
  assistant: 'AI 助手',
  settings: '设置与数据源',
};

function App() {
  const route = useHashRoute();
  const status = useApi(() => api.get<SystemStatus>('/api/system/status'), []);
  const alertMonitor = useAlertMonitor();
  const contentRef = useRef<HTMLElement>(null);
  const lastMarketSymbol = useRef('sh.000300');
  const [commandOpen, setCommandOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const closeCommand = useCallback(() => setCommandOpen(false), []);
  const closeHelp = useCallback(() => setHelpOpen(false), []);

  const first = route.segments[0] ?? '';
  if (first === 'market' && route.segments[1]) {
    lastMarketSymbol.current = route.segments[1];
  }

  useEffect(() => {
    markAppMounted();
  }, []);

  useEffect(() => {
    contentRef.current?.scrollTo({ top: 0 });
    document.title = `${PAGE_TITLES[first] ?? 'Trade Game'} · Trade Game`;
  }, [first, route.path]);

  useEffect(() => {
    let gPressedAt = 0;
    function handleKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setHelpOpen(false);
        setCommandOpen((value) => !value);
        return;
      }
      if (commandOpen) return;
      if (helpOpen) {
        if (event.key === 'Escape') {
          event.preventDefault();
          setHelpOpen(false);
        }
        return;
      }
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.key === '?') {
        event.preventDefault();
        gPressedAt = 0;
        setHelpOpen(true);
        return;
      }
      if (event.key.toLowerCase() === 'g') {
        gPressedAt = Date.now();
        return;
      }
      if (gPressedAt && Date.now() - gPressedAt <= 900) {
        gPressedAt = 0;
        // event.code is layout-independent: Digit1..Digit9 (top row or numpad).
        const digit = /^(?:Digit|Numpad)([1-9])$/.exec(event.code);
        if (!digit) return;
        const item = NAV_ITEMS[Number(digit[1]) - 1];
        if (!item) return;
        event.preventDefault();
        setHelpOpen(false);
        navigate(item.key === 'market' ? `/market/${lastMarketSymbol.current}` : item.path);
      }
    }
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [commandOpen, helpOpen]);

  let page: ReactElement;
  if (first === '') {
    page = <SituationPage onOpenSearch={() => setCommandOpen(true)} />;
  } else if (first === 'sector') {
    page = <SectorPage code={route.segments[1] ?? ''} />;
  } else if (first === 'market') {
    page = <MarketPage symbol={route.segments[1] ?? 'sh.000300'} tab={route.query.get('tab')} />;
  } else if (first === 'funds') {
    page = <FundsPage />;
  } else if (first === 'lab') {
    const rawTab = route.query.get('tab');
    const validTabs = ['compare', 'attribution', 'factors', 'strategies', 'events', 'archive'];
    const initialTab = rawTab && validTabs.includes(rawTab) ? (rawTab as LabTab) : undefined;
    const rawSymbols = route.query.get('symbols');
    const initialSymbols = rawSymbols
      ? rawSymbols
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean)
      : undefined;
    page = (
      <LabPage
        key={`${initialTab ?? 'compare'}|${rawSymbols ?? ''}`}
        initialTab={initialTab}
        initialSymbols={initialSymbols}
      />
    );
  } else if (first === 'backtest') {
    page = <BacktestPage />;
  } else if (first === 'daily') {
    const rawTab = route.query.get('tab');
    const dailyTab =
      rawTab === 'alerts'
        ? 'alerts'
        : rawTab === 'screener'
          ? 'screener'
          : rawTab === 'journal'
            ? 'journal'
            : 'review';
    const dailySymbol = route.query.get('symbol')?.trim() || undefined;
    page = <DailyPage tab={dailyTab} symbol={dailySymbol} />;
  } else if (first === 'learn') {
    if (route.segments[1] === 'glossary') {
      page = <LearnPage view="glossary" glossaryId={route.segments[2]} />;
    } else {
      page = <LearnPage slug={route.segments[1]} />;
    }
  } else if (first === 'glossary') {
    // 兼容旧版口径词典链接（#/glossary/:id）：统一落到学习中心的概念词典视图
    page = <LearnPage view="glossary" glossaryId={route.segments[1]} />;
  } else if (first === 'assistant') {
    const rawContext = route.query.get('context') || '';
    const contextPath = rawContext.startsWith('/') ? rawContext : undefined;
    const contextTitle = route.query.get('title') || undefined;
    page = <AssistantPage contextPath={contextPath} contextTitle={contextTitle} />;
  } else if (first === 'settings') {
    page = <SettingsPage />;
  } else {
    page = (
      <div className="page">
        <div className="panel">
          <div className="state-box">
            <LayoutGrid size={20} />
            <div>页面不存在：{route.path}</div>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => navigate('/')}>
              返回全景
            </button>
          </div>
        </div>
      </div>
    );
  }

  const statusData = status.data;
  let pillClass = 'pill-ok';
  let pillText = '自动数据源';
  if (status.error && !statusData) {
    pillClass = 'pill-error';
    pillText = '后端未连接';
  } else if (statusData?.runtime.force_demo) {
    pillClass = 'pill-warn';
    pillText = '演示模式';
  } else if (status.loading && !statusData) {
    pillClass = 'pill-muted';
    pillText = '正在连接…';
  }

  return (
    <div className="app-shell">
      <button
        type="button"
        className="skip-link"
        onClick={() => {
          const main = document.getElementById('main-content');
          if (main instanceof HTMLElement) {
            main.focus();
            main.scrollIntoView({ block: 'start' });
          }
        }}
      >
        跳到主要内容
      </button>
      <header className="titlebar">
        <div className="titlebar-left">
          <span className="brand-mark">TG</span>
          <span className="brand-name">Trade Game</span>
          <span className="brand-divider" />
          <span className="brand-sub">个人金融实验室</span>
        </div>
        <div className="titlebar-right">
          <span className={`topbar-pill ${pillClass}`}>
            {status.error && !statusData ? <WifiOff size={12} /> : <span className="dot" />}
            {pillText}
          </span>
          {first !== 'assistant' && (
            <button
              type="button"
              className="btn btn-sm titlebar-ai-btn"
              title="把当前页面作为上下文，向 AI 助手提问"
              onClick={() => {
                const currentPath = first === '' ? '/' : route.path;
                const title = PAGE_TITLES[first] ?? '';
                navigate(
                  `/assistant?context=${encodeURIComponent(currentPath)}&title=${encodeURIComponent(title)}`,
                );
              }}
            >
              <Bot size={13} />
              问 AI
            </button>
          )}
          <span className="topbar-version num">v{statusData?.app.version ?? '0.1.0'} · 只读研究版</span>
        </div>
      </header>

      <div className="app-body">
        <aside className="sidebar" aria-label="侧边栏">
          <button type="button" className="sidebar-search" onClick={() => setCommandOpen(true)}>
            <Search size={14} aria-hidden="true" />
            <span>股票 / 代码 / 拼音首字母</span>
            <kbd>Ctrl K</kbd>
          </button>
          <nav className="sidebar-nav" aria-label="主导航">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active =
                item.key === 'situation'
                  ? first === ''
                  : item.key === 'market'
                    ? first === 'market' || first === 'sector'
                    : item.key === 'learn'
                      ? first === 'learn' || first === 'glossary'
                      : first === item.key;
              const target =
                item.key === 'market' ? `/market/${lastMarketSymbol.current}` : item.path;
              return (
                <button
                  type="button"
                  key={item.key}
                  className={`nav-item ${active ? 'active' : ''}`}
                  onClick={() => navigate(target)}
                  aria-current={active ? 'page' : undefined}
                >
                  <Icon size={16} className="nav-icon" />
                  <span className="nav-label">{item.label}</span>
                  {item.key === 'daily' && alertMonitor.unreadCount > 0 && (
                    <span
                      className="nav-badge num"
                      title={`${alertMonitor.unreadCount} 条未读预警触发`}
                    >
                      {alertMonitor.unreadCount > 99 ? '99+' : alertMonitor.unreadCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="sidebar-footer">
            <button type="button" className="sidebar-help-btn" onClick={() => setHelpOpen(true)}>
              <Keyboard size={13} />
              <span>快捷键与帮助</span>
              <kbd>?</kbd>
            </button>
            <div className="sidebar-status">
              <span className={`status-dot ${statusData ? (statusData.runtime.force_demo ? 'state-warn' : 'state-ok') : status.error ? 'state-error' : 'state-unknown'}`} />
              <span>
                {statusData
                  ? statusData.runtime.force_demo
                    ? '演示数据模式'
                    : '真实数据优先 · 自动回退'
                  : status.error
                    ? '后端未连接'
                    : '正在连接后端…'}
              </span>
            </div>
            <div className="sidebar-version">只读研究工具 · 不连接账户 · 不下单</div>
          </div>
        </aside>

        <main className="content" id="main-content" ref={contentRef} tabIndex={-1} aria-label="主要内容">
          {page}
        </main>
      </div>
      <CommandPalette open={commandOpen} onClose={closeCommand} />
      <ShortcutHelp open={helpOpen} onClose={closeHelp} navLabels={NAV_ITEMS.map((item) => item.label)} />
      {alertMonitor.toast && (
        <div className="alert-toast" role="status" aria-live="polite">
          <div className="alert-toast-head">
            <Bell size={15} />
            <strong>{alertMonitor.toast.title}</strong>
            <button
              type="button"
              className="icon-btn"
              title="关闭提示"
              aria-label="关闭预警提示"
              onClick={alertMonitor.dismissToast}
            >
              <X size={13} />
            </button>
          </div>
          <ul className="alert-toast-lines">
            {alertMonitor.toast.lines.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
          <div className="alert-toast-foot">
            <span>仅提示规则条件被满足，值得研究，不构成买卖建议。</span>
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                alertMonitor.dismissToast();
                navigate('/daily?tab=alerts');
              }}
            >
              查看预警中心
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
