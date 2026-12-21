import { useEffect, useMemo, useState } from 'react';
import type { AnchorHTMLAttributes, ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowLeft,
  ArrowRight,
  BookMarked,
  BookOpen,
  Check,
  CheckCircle2,
  Circle,
  Clock,
  FlaskConical,
  Library,
  ListChecks,
  RotateCcw,
} from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import { navigate } from '../hooks/useHashRoute';
import type { DocItem, DocMeta, LearningProgress, LearningProgressUpdate, LearningQuiz } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState, LoadingState } from '../components/StateViews';
import { ChapterQuiz } from '../components/learn/ChapterQuiz';
import { GlossaryView } from '../components/learn/GlossaryView';
import { LearningProgressPanel } from '../components/learn/LearningProgressPanel';
import { GLOSSARY_CATEGORIES, GLOSSARY_ENTRIES } from '../lib/glossary';

type MarkdownLinkProps = AnchorHTMLAttributes<HTMLAnchorElement> & { node?: unknown };

function MarkdownLink(props: MarkdownLinkProps) {
  const { node, href, children, ...rest } = props;
  void node;
  const external = typeof href === 'string' && /^https?:\/\//.test(href);
  return (
    <a
      href={href}
      {...rest}
      target={external ? '_blank' : undefined}
      rel={external ? 'noreferrer' : undefined}
    >
      {children}
    </a>
  );
}

const READ_STORAGE_KEY = 'tg.learn.progress.v1';

function loadReadSlugs(): string[] {
  try {
    const raw = window.localStorage.getItem(READ_STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : [];
  } catch {
    return [];
  }
}

function saveReadSlugs(slugs: string[]) {
  try {
    window.localStorage.setItem(READ_STORAGE_KEY, JSON.stringify(slugs));
  } catch {
    /* 本地存储不可用时静默失败，不影响阅读 */
  }
}

interface StageDef {
  key: string;
  index: string;
  title: string;
  description: string;
  slugs: string[];
}

const LEARNING_STAGES: StageDef[] = [
  {
    key: 'foundation',
    index: '阶段一',
    title: '入门与市场规则',
    description: '先弄清软件怎么用、市场里有哪些品种，以及交易制度如何影响你的每一笔成交假设。',
    slugs: ['00-start-here', '01-market-and-rules'],
  },
  {
    key: 'market',
    index: '阶段二',
    title: '看懂行情与产品',
    description: '从 K 线四个价格和复权口径出发，再理解公募基金、ETF 与联接基金的净值、费率与跟踪误差。',
    slugs: ['02-kline-and-adjust', '03-funds-and-etf'],
  },
  {
    key: 'measure',
    index: '阶段三',
    title: '度量风险与组合配置',
    description: '把“涨了多少、波动多大、最惨亏多少”变成可计算指标，并理解分散化、再平衡与定投的组合纪律。',
    slugs: ['04-risk-and-return', '05-asset-allocation'],
  },
  {
    key: 'method',
    index: '阶段四',
    title: '研究方法、回测与实验记录',
    description: '识别回测的常见偏差，理解数据源与可复现实验，最后把结论写进一份经得起复查的实验档案。',
    slugs: ['06-backtest-pitfalls', '08-data-and-methods', '09-experiment-template'],
  },
  {
    key: 'extend',
    index: '选读',
    title: '拓展：期货与期权',
    description: '了解保证金、基差、展期与期权 Greeks 的基本机制和风险边界——知道它们是什么，也知道为什么暂不纳入本项目回测。',
    slugs: ['07-futures-and-options'],
  },
];

interface BookTrackDef {
  key: string;
  bookTitle: string;
  author: string;
  originalTitle: string;
  tagline: string;
  description: string;
  slugs: string[];
}

const BOOK_TRACKS: BookTrackDef[] = [
  {
    key: 'investment-science',
    bookTitle: '《投资科学》',
    author: 'David G. Luenberger',
    originalTitle: 'Investment Science',
    tagline: '现金流折现 → 风险与效用 → 组合/CAPM/APT → 绩效评价 → 衍生品与风险管理',
    description:
      '顺着 Luenberger 的统一框架，把确定性现金流、固定收益、均值—方差组合、CAPM/APT、绩效评价与无套利衍生品定价连成一条线；每讲配原创数值示例、常见误区与可复现练习，是进入量化金融的理论骨架。',
    slugs: [
      '10-investment-science-cashflow',
      '11-investment-science-utility-portfolio',
      '12-investment-science-capm-apt',
      '13-investment-science-performance',
      '14-investment-science-derivatives',
      '15-investment-science-risk-capstone',
    ],
  },
  {
    key: 'hull-derivatives',
    bookTitle: '《期权、期货及其他衍生品》',
    author: 'John C. Hull',
    originalTitle: 'Options, Futures, and Other Derivatives',
    tagline: '期货与套保 → 利率与互换 → 期权与二叉树 → BSM 与 Greeks → 波动率微笑/策略/数值方法 → 信用风险与 VaR',
    description:
      '按 Hull 的市场机制与定价脉络，系统研读远期/期货、利率与互换、期权性质与二叉树、Black-Scholes-Merton 与希腊字母、波动率微笑与策略、信用衍生品与 VaR/风险管理。理论演练为主，不接真实衍生品交易或回测。',
    slugs: [
      '16-hull-futures-hedging',
      '17-hull-rates-swaps',
      '18-hull-options-binomial',
      '19-hull-bsm-greeks',
      '20-hull-volatility-strategies',
      '21-hull-credit-risk-var',
    ],
  },
];

function nodeText(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join('');
  if (node && typeof node === 'object' && 'props' in node) {
    return nodeText((node as { props?: { children?: ReactNode } }).props?.children);
  }
  return '';
}

function stripInlineMarkdown(text: string): string {
  return text
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .trim();
}

function headingId(text: string): string {
  const slug = stripInlineMarkdown(text)
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]/gu, '')
    .trim()
    .replace(/\s+/g, '-');
  return `sec-${slug || 'section'}`;
}

interface TocItem {
  level: 2 | 3;
  text: string;
  id: string;
}

function extractToc(markdown: string): TocItem[] {
  const items: TocItem[] = [];
  let inFence = false;
  for (const line of markdown.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (trimmed.startsWith('```') || trimmed.startsWith('~~~')) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const h2 = /^##\s+(.+?)\s*$/.exec(line);
    if (h2) {
      const text = stripInlineMarkdown(h2[1]);
      items.push({ level: 2, text, id: headingId(text) });
      continue;
    }
    const h3 = /^###\s+(.+?)\s*$/.exec(line);
    if (h3) {
      const text = stripInlineMarkdown(h3[1]);
      items.push({ level: 3, text, id: headingId(text) });
    }
  }
  return items;
}

function scrollToHeading(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function createDocComponents() {
  return {
    a: MarkdownLink,
    h2: ({ children }: { children?: ReactNode }) => (
      <h2 id={headingId(nodeText(children))}>{children}</h2>
    ),
    h3: ({ children }: { children?: ReactNode }) => (
      <h3 id={headingId(nodeText(children))}>{children}</h3>
    ),
  };
}

function LearnTabs({
  view,
  docCount,
  readCount,
}: {
  view: 'catalog' | 'glossary';
  docCount: number;
  readCount: number;
}) {
  return (
    <div className="learn-tabs" role="tablist" aria-label="学习中心分区">
      <div className="learn-tab-group">
        <button
          type="button"
          role="tab"
          aria-selected={view !== 'glossary'}
          className={`learn-tab ${view !== 'glossary' ? 'active' : ''}`}
          onClick={() => navigate('/learn')}
        >
          <BookOpen size={15} />
          课程与学习路径
          <span className="learn-tab-count num">{docCount || 10} 章</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={view === 'glossary'}
          className={`learn-tab ${view === 'glossary' ? 'active' : ''}`}
          onClick={() => navigate('/learn/glossary')}
        >
          <BookMarked size={15} />
          概念词典
          <span className="learn-tab-count num">{GLOSSARY_ENTRIES.length} 条</span>
        </button>
      </div>
      <div className="learn-tab-progress muted small-text">
        <ListChecks size={13} />
        课程进度 <strong className="num">{readCount}</strong> / {docCount || 10} 章
      </div>
    </div>
  );
}

function LearnCatalog({
  docList,
  readSlugs,
  docsLoading,
  docsError,
  onRetry,
  progress,
  progressLoading,
  progressSaving,
  onToggleTask,
  onResetProgress,
}: {
  docList: DocMeta[];
  readSlugs: string[];
  docsLoading: boolean;
  docsError: string | null;
  onRetry: () => void;
  progress: LearningProgress | null;
  progressLoading: boolean;
  progressSaving: boolean;
  onToggleTask: (taskId: string) => void;
  onResetProgress: () => void;
}) {
  const readSet = useMemo(() => new Set(readSlugs), [readSlugs]);
  const totalMinutes = docList.reduce((sum, doc) => sum + doc.read_minutes, 0);
  const percent = docList.length ? Math.round((readSlugs.filter((slug) => docList.some((doc) => doc.slug === slug)).length / docList.length) * 100) : 0;
  const nextDoc = docList.find((doc) => !readSet.has(doc.slug)) ?? docList[0];
  const docBySlug = useMemo(() => new Map(docList.map((doc) => [doc.slug, doc])), [docList]);
  const stagedSlugs = useMemo(
    () =>
      new Set([
        ...LEARNING_STAGES.flatMap((stage) => stage.slugs),
        ...BOOK_TRACKS.flatMap((track) => track.slugs),
      ]),
    [],
  );
  const otherDocs = docList.filter((doc) => !stagedSlugs.has(doc.slug));
  const glossaryCounts = useMemo(
    () =>
      GLOSSARY_CATEGORIES.map((category) => ({
        category,
        count: GLOSSARY_ENTRIES.filter((entry) => entry.category === category).length,
      })),
    [],
  );

  const renderDocCard = (doc: DocMeta, compact = false) => {
    const done = readSet.has(doc.slug);
    return (
      <button
        type="button"
        key={doc.slug}
        className={`learn-chapter-card ${done ? 'is-done' : ''} ${compact ? 'compact' : ''}`}
        onClick={() => navigate(`/learn/${doc.slug}`)}
      >
        <span className="learn-chapter-index num">{String(doc.order).padStart(2, '0')}</span>
        <span className="learn-chapter-body">
          <span className="learn-chapter-title">
            {doc.title}
            {done && (
              <span className="learn-done-badge">
                <Check size={11} />
                已读
              </span>
            )}
          </span>
          <span className="learn-chapter-summary">{doc.summary}</span>
          <span className="learn-chapter-meta">
            <span className="badge badge-muted">{doc.category}</span>
            <span className="muted">
              <Clock size={11} /> 约 {doc.read_minutes} 分钟
            </span>
          </span>
        </span>
        <ArrowRight size={15} className="learn-chapter-arrow" />
      </button>
    );
  };

  return (
    <div className="learn-catalog">
      <section className="panel learn-hero">
        <div className="learn-hero-main">
          <div className="learn-hero-eyebrow">系统课程 · 经典专著研读 · 从零基础到可复现研究</div>
          <h2>一套课程，一个知识库，一条从“看得懂”到“验得清”的学习路径</h2>
          <p>
            学习中心把{'\u300c'}基础课程{'\u300d'}、{'\u300c'}经典专著研读{'\u300d'}与{'\u300c'}概念词典{'\u300d'}放在同一个入口：
            基础课程从软件操作讲起，经典研读顺着 Luenberger《投资科学》与 Hull《期权、期货及其他衍生品》的脉络系统展开；每讲给出学习目标、核心概念、动手练习与自测题，遇到不熟悉的指标、公式或数据口径，可直接在同一页切换到概念词典查阅定义、来源与局限。
          </p>
          <div className="learn-hero-actions">
            {nextDoc && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => navigate(`/learn/${nextDoc.slug}`)}
              >
                {readSet.size === 0 ? '从第 1 章开始' : '继续学习'}：{nextDoc.title}
                <ArrowRight size={14} />
              </button>
            )}
            <button type="button" className="btn" onClick={() => navigate('/learn/glossary')}>
              <BookMarked size={14} />
              打开概念词典
            </button>
          </div>
        </div>
        <div className="learn-hero-stats">
          <div className="learn-stat">
            <span className="learn-stat-value num">{docList.length || 22}</span>
            <span className="learn-stat-label">课程章节</span>
          </div>
          <div className="learn-stat">
            <span className="learn-stat-value num">{totalMinutes || '—'}</span>
            <span className="learn-stat-label">总阅读分钟</span>
          </div>
          <div className="learn-stat">
            <span className="learn-stat-value num">{GLOSSARY_ENTRIES.length}</span>
            <span className="learn-stat-label">概念词条</span>
          </div>
          <div className="learn-stat">
            <span className="learn-stat-value num">{percent}%</span>
            <span className="learn-stat-label">已读进度</span>
          </div>
          <div className="learn-progress-track" aria-label="学习进度">
            <span style={{ width: `${percent}%` }} />
          </div>
          <span className="muted small-text">
            已读 {readSlugs.filter((slug) => docList.some((doc) => doc.slug === slug)).length} / {docList.length || 22} 章（进度保存在本机后端，刷新保留）
          </span>
        </div>
      </section>

      <LearningProgressPanel
        progress={progress}
        loading={progressLoading}
        saving={progressSaving}
        docCount={docList.length}
        conceptCount={GLOSSARY_ENTRIES.length}
        onToggleTask={onToggleTask}
        onReset={onResetProgress}
      />

      {docsLoading && !docList.length && <LoadingState text="正在加载课程目录…" />}
      {docsError && !docList.length && <ErrorState message={docsError} onRetry={onRetry} />}

      {docList.length > 0 && (
        <>
          <section className="learn-section">
            <div className="learn-section-head">
              <div>
                <h2>学习路径</h2>
                <p className="muted">
                  建议按阶段顺序阅读：先弄清规则与工具，再学度量与配置，最后进入回测、数据方法与实验记录；标记“已读”仅代表你完成阅读，不代表掌握，请配合自测题与动手步骤检验。
                </p>
              </div>
            </div>
            <div className="learn-stages">
              {LEARNING_STAGES.map((stage) => {
                const stageDocs = stage.slugs
                  .map((slug) => docBySlug.get(slug))
                  .filter((doc): doc is DocMeta => Boolean(doc));
                if (!stageDocs.length) return null;
                const stageDone = stageDocs.filter((doc) => readSet.has(doc.slug)).length;
                return (
                  <div key={stage.key} className="panel learn-stage">
                    <div className="learn-stage-head">
                      <div>
                        <span className="learn-stage-index">{stage.index}</span>
                        <h3>{stage.title}</h3>
                      </div>
                      <span className="muted small-text num">
                        {stageDone}/{stageDocs.length} 已读
                      </span>
                    </div>
                    <p className="learn-stage-desc">{stage.description}</p>
                    <div className="learn-stage-docs">
                      {stageDocs.map((doc) => renderDocCard(doc, true))}
                    </div>
                  </div>
                );
              })}
              {otherDocs.length > 0 && (
                <div className="panel learn-stage">
                  <div className="learn-stage-head">
                    <div>
                      <span className="learn-stage-index">其他</span>
                      <h3>更多章节</h3>
                    </div>
                  </div>
                  <div className="learn-stage-docs">{otherDocs.map((doc) => renderDocCard(doc, true))}</div>
                </div>
              )}
            </div>
          </section>

          <section className="learn-section learn-books-section">
            <div className="learn-section-head">
              <div>
                <h2>经典专著研读</h2>
                <p className="muted">
                  顺着两部量化金融经典著作的脉络系统研读：先读《投资科学》打牢现金流、风险、组合与衍生品定价骨架，再进入 Hull 的衍生品市场机制、二叉树/BSM、Greeks、波动率微笑与信用/VaR 风险管理。全部为提高原创中文讲义；衍生品部分仅理论演练（本项目暂不接入衍生品交易/回测）。
                </p>
              </div>
            </div>
            <div className="learn-book-tracks">
              {BOOK_TRACKS.map((track) => {
                const trackDocs = track.slugs
                  .map((slug) => docBySlug.get(slug))
                  .filter((doc): doc is DocMeta => Boolean(doc));
                if (!trackDocs.length) return null;
                const trackDone = trackDocs.filter((doc) => readSet.has(doc.slug)).length;
                return (
                  <div key={track.key} className="panel learn-book-track">
                    <div className="learn-book-track-head">
                      <div>
                        <span className="learn-book-track-kicker">
                          经典研读 · {track.originalTitle}
                        </span>
                        <h3>
                          {track.bookTitle}
                          <span className="learn-book-author"> · {track.author}</span>
                        </h3>
                        <p className="learn-book-track-desc">{track.description}</p>
                      </div>
                      <span className="muted small-text num learn-book-track-progress">
                        {trackDone}/{trackDocs.length} 已读
                      </span>
                    </div>
                    <div className="learn-book-track-tagline">{track.tagline}</div>
                    <div className="learn-book-track-docs">
                      {trackDocs.map((doc) => renderDocCard(doc, true))}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="learn-two-col">
            <div className="panel learn-guide-card">
              <h3>
                <Library size={16} />
                怎么用好这个学习中心
              </h3>
              <ol className="learn-guide-list">
                <li>
                  <strong>先读一小节，再动手验证。</strong>
                  每章末尾的「在软件里动手」都指向具体页面（全景 / 行情 / 基金 / 实验室 / 策略回测），把抽象概念落到真实界面上。
                </li>
                <li>
                  <strong>遇到陌生指标，就地查概念词典。</strong>
                  课程里的术语与顶部「概念词典」使用同一套口径；各数据面板标题旁的 <code>?</code> 与文中的概念链接也会把你带到对应词条（定义、公式、来源与局限）。
                </li>
                <li>
                  <strong>自测题先写答案再看参考答案。</strong>
                  每章自测题后附参考答案与解析；答不上来的地方，回到对应小节或词条重读一遍。
                </li>
                <li>
                  <strong>用实验记录沉淀发现。</strong>
                  完成第 10 章模板后，可把回测/因子/事件研究保存进实验室的「实验档案」，形成可复现的研究记录。
                </li>
                <li>
                  <strong>按需进入经典研读。</strong>
                  《投资科学》偏理论骨架与均衡定价；Hull 偏衍生品市场机制与定价/风险。先理解假设与公式来源，再用自测题和纸面练习检验；衍生品章节不提供交易建议，本项目也不接入衍生品回测。
                </li>
              </ol>
            </div>
            <div className="panel learn-guide-card">
              <h3>
                <BookMarked size={16} />
                概念词典速查
              </h3>
              <p className="muted small-text">
                共 {GLOSSARY_ENTRIES.length} 个词条，覆盖指标定义、计算公式、数据来源、演示/备用口径与使用局限。
              </p>
              <div className="learn-glossary-grid">
                {glossaryCounts.map((item) => (
                  <button
                    type="button"
                    key={item.category}
                    className="learn-glossary-cat"
                    onClick={() => navigate('/learn/glossary')}
                  >
                    <span>{item.category}</span>
                    <span className="num muted small-text">{item.count} 条</span>
                  </button>
                ))}
              </div>
              <div className="learn-guide-actions">
                <button type="button" className="btn btn-sm" onClick={() => navigate('/learn/glossary')}>
                  <BookMarked size={13} />
                  浏览全部词条
                </button>
                <button type="button" className="btn btn-sm" onClick={() => navigate('/lab')}>
                  <FlaskConical size={13} />
                  去实验室实践
                </button>
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function LearnReader({
  doc,
  docList,
  readSlugs,
  onToggleRead,
  progress,
  progressSaving,
  onSaveAnswer,
  onAssess,
}: {
  doc: DocItem;
  docList: DocMeta[];
  readSlugs: string[];
  onToggleRead: (slug: string) => void;
  progress: LearningProgress | null;
  progressSaving: boolean;
  onSaveAnswer: (quizId: string, answer: string) => Promise<boolean>;
  onAssess: (quizId: string, correct: boolean) => Promise<boolean>;
}) {
  const readSet = useMemo(() => new Set(readSlugs), [readSlugs]);
  const currentIndex = docList.findIndex((item) => item.slug === doc.slug);
  const prevDoc = currentIndex > 0 ? docList[currentIndex - 1] : null;
  const nextDoc = currentIndex >= 0 && currentIndex < docList.length - 1 ? docList[currentIndex + 1] : null;
  const toc = useMemo(
    () => extractToc(doc.content).filter((item) => item.level === 2),
    [doc.content],
  );
  const components = useMemo(() => createDocComponents(), []);
  const done = readSet.has(doc.slug);
  const doneCount = docList.filter((item) => readSet.has(item.slug)).length;

  return (
    <div className="learn-grid">
      <aside className="panel learn-nav">
        <div className="learn-nav-head">
          <div className="learn-nav-title">课程目录</div>
          <button type="button" className="link-btn small-text" onClick={() => navigate('/learn')}>
            总览
          </button>
        </div>
        <div className="learn-nav-progress muted small-text">
          已读 {doneCount}/{docList.length} 章
        </div>
        <div className="learn-nav-list">
          {docList.map((item) => {
            const itemDone = readSet.has(item.slug);
            const active = item.slug === doc.slug;
            return (
              <button
                type="button"
                key={item.slug}
                className={`learn-nav-item ${active ? 'active' : ''} ${itemDone ? 'is-done' : ''}`}
                onClick={() => navigate(`/learn/${item.slug}`)}
              >
                <span className="learn-nav-index num">
                  {String(item.order).padStart(2, '0')} · {item.category} · 约 {item.read_minutes} 分钟
                  {itemDone && <Check size={11} className="learn-nav-check" />}
                </span>
                <span className="learn-nav-name">{item.title}</span>
              </button>
            );
          })}
        </div>
        <div className="learn-nav-foot">
          <button type="button" className="btn btn-sm learn-nav-glossary-btn" onClick={() => navigate('/learn/glossary')}>
            <BookMarked size={13} />
            查概念词典
          </button>
          <p className="footnote">
            课程源文件在 <code>docs/tutorial/</code>，修改 Markdown 后刷新即可更新；进度保存在本机。
          </p>
        </div>
      </aside>

      <section className="panel doc-panel">
        <div className="doc-meta">
          <span className="badge badge-muted">{doc.category}</span>
          <span className="muted">
            <Clock size={12} /> 约 {doc.read_minutes} 分钟
          </span>
          <span className="muted num">
            第 {doc.order} 章{currentIndex >= 0 ? ` / 共 ${docList.length} 章` : ''}
          </span>
          {done && (
            <span className="learn-reader-done">
              <CheckCircle2 size={13} />
              已标记为已读
            </span>
          )}
        </div>

        {toc.length > 1 && (
          <details className="doc-toc" open>
            <summary>本章目录</summary>
            <div className="doc-toc-list">
              {toc.map((item) => (
                <button
                  type="button"
                  key={`${item.level}-${item.id}`}
                  className={`doc-toc-item level-${item.level}`}
                  onClick={() => scrollToHeading(item.id)}
                >
                  {item.text}
                </button>
              ))}
            </div>
          </details>
        )}

        <article className="markdown">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
            {doc.content}
          </ReactMarkdown>
        </article>

        <ChapterQuiz
          slug={doc.slug}
          markdown={doc.content}
          quizzes={progress?.quizzes ?? []}
          disabled={!progress}
          saving={progressSaving}
          onSaveAnswer={onSaveAnswer}
          onAssess={onAssess}
        />

        <div className={`doc-complete-bar ${done ? 'is-done' : ''}`}>
          <div className="doc-complete-text">
            {done ? (
              <>
                <CheckCircle2 size={16} />
                <span>本章已标记为已读。读完后试着合上页面，用自己的话复述核心概念并完成自测题。</span>
              </>
            ) : (
              <>
                <Circle size={16} />
                <span>读完本章并完成动手步骤与自测题后，可标记为已读（保存在本机后端 data/daily/learning_progress.json，仅用于跟踪学习进度）。</span>
              </>
            )}
          </div>
          <button
            type="button"
            className={`btn ${done ? '' : 'btn-primary'}`}
            onClick={() => onToggleRead(doc.slug)}
          >
            {done ? (
              <>
                <RotateCcw size={14} />
                取消已读标记
              </>
            ) : (
              <>
                <Check size={14} />
                标记本章为已读
              </>
            )}
          </button>
        </div>

        <div className="doc-footer">
          {prevDoc ? (
            <button type="button" className="btn" onClick={() => navigate(`/learn/${prevDoc.slug}`)}>
              <ArrowLeft size={14} />
              {prevDoc.title}
            </button>
          ) : (
            <span />
          )}
          {nextDoc ? (
            <button type="button" className="btn btn-primary" onClick={() => navigate(`/learn/${nextDoc.slug}`)}>
              {nextDoc.title}
              <ArrowRight size={14} />
            </button>
          ) : (
            <button type="button" className="btn btn-primary" onClick={() => navigate('/lab')}>
              去实验室实践
              <ArrowRight size={14} />
            </button>
          )}
        </div>
      </section>
    </div>
  );
}

interface LearnPageProps {
  slug?: string;
  view?: 'catalog' | 'glossary';
  glossaryId?: string;
}

export function LearnPage({ slug, view, glossaryId }: LearnPageProps) {
  const docs = useApi(() => api.get<{ items: DocMeta[] }>('/api/docs'), []);
  const docList = docs.data?.items ?? [];
  const [legacyRead, setLegacyRead] = useState<string[]>(() => loadReadSlugs());
  const [progress, setProgress] = useState<LearningProgress | null>(null);
  const [progressLoading, setProgressLoading] = useState(true);
  const [progressSaving, setProgressSaving] = useState(false);
  const [progressError, setProgressError] = useState<string | null>(null);

  async function loadProgress() {
    setProgressLoading(true);
    try {
      let current = await api.get<LearningProgress>('/api/daily/learning/progress');
      const legacy = loadReadSlugs();
      if (legacy.length > 0) {
        // One-time migration of the pre-M5 localStorage chapter read marks.
        const merged = [...current.chapters_read];
        for (const item of legacy) {
          if (!merged.includes(item)) merged.push(item);
        }
        if (merged.length > current.chapters_read.length) {
          current = await api.patch<LearningProgress>('/api/daily/learning/progress', {
            chapters_read: merged,
          });
        }
        try {
          window.localStorage.removeItem(READ_STORAGE_KEY);
        } catch {
          /* ignore storage errors */
        }
        setLegacyRead([]);
      }
      setProgress(current);
      setProgressError(null);
    } catch (err) {
      setProgressError(
        `学习进度读写失败：${err instanceof Error ? err.message : String(err)}。已临时使用本机旧进度标记；新修改可能无法保存。`,
      );
    } finally {
      setProgressLoading(false);
    }
  }

  useEffect(() => {
    void loadProgress();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function patchProgress(partial: LearningProgressUpdate): Promise<LearningProgress | null> {
    setProgressSaving(true);
    try {
      const updated = await api.patch<LearningProgress>('/api/daily/learning/progress', partial);
      setProgress(updated);
      setProgressError(null);
      return updated;
    } catch (err) {
      setProgressError(`保存学习进度失败：${err instanceof Error ? err.message : String(err)}`);
      return null;
    } finally {
      setProgressSaving(false);
    }
  }

  const readSlugs = progress ? progress.chapters_read : legacyRead;

  const activeView: 'catalog' | 'glossary' = view === 'glossary' ? 'glossary' : 'catalog';
  const activeSlug = activeView === 'catalog' ? slug ?? '' : '';
  const doc = useApi(
    () =>
      activeSlug
        ? api.get<DocItem>(`/api/docs/${encodeURIComponent(activeSlug)}`)
        : Promise.resolve(null),
    [activeSlug],
  );

  const toggleRead = async (targetSlug: string) => {
    const next = readSlugs.includes(targetSlug)
      ? readSlugs.filter((item) => item !== targetSlug)
      : [...readSlugs, targetSlug];
    if (!progress) {
      setLegacyRead(next);
      saveReadSlugs(next);
      return;
    }
    await patchProgress({ chapters_read: next });
  };

  const toggleTask = async (taskId: string) => {
    if (!progress) return;
    const exists = progress.tasks.some((task) => task.id === taskId);
    const next = exists
      ? progress.tasks.filter((task) => task.id !== taskId)
      : [...progress.tasks, { id: taskId, done_at: new Date().toISOString() }];
    await patchProgress({ tasks: next });
  };

  const toggleConceptRead = async (conceptId: string) => {
    if (!progress) return;
    const next = progress.concepts_read.includes(conceptId)
      ? progress.concepts_read.filter((item) => item !== conceptId)
      : [...progress.concepts_read, conceptId];
    await patchProgress({ concepts_read: next });
  };

  const saveQuizAnswer = async (quizId: string, answer: string): Promise<boolean> => {
    if (!progress) return false;
    const existing = progress.quizzes.find((quiz) => quiz.id === quizId);
    const entry: LearningQuiz = {
      id: quizId,
      answer: answer.slice(0, 2000),
      correct: existing?.correct ?? null,
      attempts: Math.min(10000, (existing?.attempts ?? 0) + 1),
      last_at: new Date().toISOString(),
    };
    const quizzes = existing
      ? progress.quizzes.map((quiz) => (quiz.id === quizId ? entry : quiz))
      : [...progress.quizzes, entry];
    const updated = await patchProgress({ quizzes });
    return Boolean(updated);
  };

  const assessQuiz = async (quizId: string, correct: boolean): Promise<boolean> => {
    if (!progress) return false;
    const existing = progress.quizzes.find((quiz) => quiz.id === quizId);
    if (!existing) return false;
    const quizzes = progress.quizzes.map((quiz) =>
      quiz.id === quizId ? { ...quiz, correct, last_at: new Date().toISOString() } : quiz,
    );
    const updated = await patchProgress({ quizzes });
    return Boolean(updated);
  };

  const resetProgress = async () => {
    if (
      !window.confirm(
        '确定清空学习进度吗？会清除章节已读、概念已读、第一周任务与自测作答记录（仅本机，不可恢复）。',
      )
    ) {
      return;
    }
    if (!progress) {
      setLegacyRead([]);
      saveReadSlugs([]);
      return;
    }
    const updated = await patchProgress({
      tasks: [],
      quizzes: [],
      concepts_read: [],
      chapters_read: [],
    });
    if (updated) setLegacyRead([]);
  };

  return (
    <div className="page learn-page">
      <PageHeader
        title="学习中心"
        subtitle={`成体系的教学独立模块：基础课程 + 经典专著研读（《投资科学》《期权、期货及其他衍生品》）+ 概念词典（${GLOSSARY_ENTRIES.length} 词条）+ 软件动手 + 自测题。`}
      />
      <LearnTabs view={activeView} docCount={docList.length} readCount={readSlugs.length} />
      {progressError && (
        <div className="banner banner-warn compact-banner">
          <span>{progressError}</span>
          <button type="button" className="link-btn" onClick={() => void loadProgress()}>
            重试
          </button>
        </div>
      )}

      {activeView === 'glossary' ? (
        <div className="glossary-page learn-glossary">
          <GlossaryView
            focusId={glossaryId}
            readIds={progress?.concepts_read ?? []}
            onToggleRead={progress ? (id) => void toggleConceptRead(id) : undefined}
          />
        </div>
      ) : activeSlug ? (
        <>
          {doc.loading && !doc.data && (
            <div className="panel">
              <LoadingState text="正在加载章节…" />
            </div>
          )}
          {doc.error && (
            <div className="panel">
              <ErrorState message={doc.error} onRetry={doc.reload} />
              <div className="state-actions">
                <button type="button" className="btn" onClick={() => navigate('/learn')}>
                  <ArrowLeft size={14} />
                  返回课程总览
                </button>
              </div>
            </div>
          )}
          {doc.data && (
            <LearnReader
              key={doc.data.slug}
              doc={doc.data}
              docList={docList}
              readSlugs={readSlugs}
              onToggleRead={(target) => void toggleRead(target)}
              progress={progress}
              progressSaving={progressSaving}
              onSaveAnswer={saveQuizAnswer}
              onAssess={assessQuiz}
            />
          )}
        </>
      ) : (
        <LearnCatalog
          docList={docList}
          readSlugs={readSlugs}
          docsLoading={docs.loading}
          docsError={docs.error}
          onRetry={docs.reload}
          progress={progress}
          progressLoading={progressLoading}
          progressSaving={progressSaving}
          onToggleTask={(taskId) => void toggleTask(taskId)}
          onResetProgress={() => void resetProgress()}
        />
      )}
    </div>
  );
}
