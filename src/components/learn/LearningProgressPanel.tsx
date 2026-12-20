import { useMemo } from 'react';
import {
  ArrowRight,
  BookMarked,
  CheckCircle2,
  Circle,
  ListChecks,
  RotateCcw,
} from 'lucide-react';
import { navigate } from '../../hooks/useHashRoute';
import type { LearningProgress } from '../../types';

export interface WeekOneTaskDef {
  id: string;
  day: string;
  title: string;
  detail: string;
  target: string;
  linkLabel: string;
  optional?: boolean;
}

export const WEEK1_TASKS: WeekOneTaskDef[] = [
  {
    id: 'week1-day1',
    day: '第 1 天',
    title: '浏览态势全景与设置',
    detail: '看指数分时、市场广度与温度、板块主线、异动与自选；试一下 Ctrl+K 搜索。',
    target: '/',
    linkLabel: '去态势全景',
  },
  {
    id: 'week1-day2',
    day: '第 2 天',
    title: '对比前复权与不复权',
    detail: '在行情页对比 510300 的「前复权 vs 不复权」，记录曲线差异与原因。',
    target: '/market/sh.510300',
    linkLabel: '打开 510300 行情',
  },
  {
    id: 'week1-day3',
    day: '第 3 天',
    title: '运行「股债金组合」',
    detail: '在实验室策略回测运行 60/20/20 组合，记录收益、回撤与相关性。',
    target: '/lab?tab=strategies',
    linkLabel: '去策略回测',
  },
  {
    id: 'week1-day4',
    day: '第 4 天',
    title: '阅读《基金与 ETF 入门》',
    detail: '在基金页找出费率最高与最低的样本，再读对应章节。',
    target: '/funds',
    linkLabel: '打开基金页',
  },
  {
    id: 'week1-day5',
    day: '第 5 天',
    title: '写一份实验记录',
    detail: '写下本周最意外的一个发现 + 下周想弄清楚的 3 个问题。',
    target: '/daily?tab=journal',
    linkLabel: '去决策日志',
  },
  {
    id: 'week1-day6',
    day: '第 6 天',
    title: '跑一次默认双均线回测（可选）',
    detail: '对比「正确口径」与「错误示范」的收益、费用与回撤差异。',
    target: '/backtest',
    linkLabel: '打开策略回测',
    optional: true,
  },
];

interface LearningProgressPanelProps {
  progress: LearningProgress | null;
  loading: boolean;
  saving: boolean;
  docCount: number;
  conceptCount: number;
  onToggleTask: (taskId: string) => void;
  onReset: () => void;
}

export function LearningProgressPanel({
  progress,
  loading,
  saving,
  docCount,
  conceptCount,
  onToggleTask,
  onReset,
}: LearningProgressPanelProps) {
  const doneTaskIds = useMemo(
    () => new Set((progress?.tasks ?? []).map((task) => task.id)),
    [progress],
  );
  const chaptersRead = (progress?.chapters_read ?? []).length;
  const conceptsRead = (progress?.concepts_read ?? []).length;
  const tasksDone = (progress?.tasks ?? []).length;
  const quizzes = progress?.quizzes ?? [];
  const quizzesCorrect = quizzes.filter((quiz) => quiz.correct === true).length;
  const chaptersPct = docCount > 0 ? Math.min(100, Math.round((chaptersRead / docCount) * 100)) : 0;
  const conceptsPct =
    conceptCount > 0 ? Math.min(100, Math.round((conceptsRead / conceptCount) * 100)) : 0;
  const tasksPct = Math.min(100, Math.round((tasksDone / WEEK1_TASKS.length) * 100));

  return (
    <section className="panel learn-progress-panel" aria-label="我的学习进度">
      <div className="learn-progress-head">
        <div>
          <h2>
            <ListChecks size={17} />
            我的学习进度
          </h2>
          <p className="muted small-text">
            章节已读、第一周任务、概念已读与自测自评仅保存在本机{' '}
            <code>data/daily/learning_progress.json</code>，用于自我跟踪——已勾选不代表掌握，自测题为自评记录，不构成成绩或投资建议。
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          disabled={!progress || saving}
          onClick={onReset}
        >
          <RotateCcw size={13} />
          清空学习进度
        </button>
      </div>

      {loading && !progress && <p className="muted small-text">正在读取学习进度…</p>}

      <div className="learn-progress-stats">
        <div className="learn-progress-stat">
          <span className="learn-progress-pct num">{chaptersPct}%</span>
          <span className="learn-progress-label">
            <CheckCircle2 size={13} /> 章节已读
          </span>
          <span className="muted small-text num">
            {progress ? `${chaptersRead} / ${docCount || 10} 章` : '—'}
          </span>
        </div>
        <div className="learn-progress-stat">
          <span className="learn-progress-pct num">{conceptsPct}%</span>
          <span className="learn-progress-label">
            <BookMarked size={13} /> 概念已读
          </span>
          <span className="muted small-text num">
            {progress ? `${conceptsRead} / ${conceptCount} 条` : '—'}
          </span>
        </div>
        <div className="learn-progress-stat">
          <span className="learn-progress-pct num">{tasksPct}%</span>
          <span className="learn-progress-label">
            <ListChecks size={13} /> 第一周任务
          </span>
          <span className="muted small-text num">
            {progress ? `${tasksDone} / ${WEEK1_TASKS.length} 项` : '—'}
          </span>
        </div>
        <div className="learn-progress-stat">
          <span className="learn-progress-pct num">{quizzes.length}</span>
          <span className="learn-progress-label">
            <Circle size={13} /> 自测已作答题目
          </span>
          <span className="muted small-text">
            {progress ? `自评正确 ${quizzesCorrect} 题（仅自评）` : '—'}
          </span>
        </div>
      </div>

      <div className="learn-task-block">
        <div className="learn-task-head">
          <h3>第一周：六个小任务</h3>
          <span className="muted small-text">勾选仅作自我跟踪；可随时取消</span>
        </div>
        <div className="learn-task-list">
          {WEEK1_TASKS.map((task) => {
            const done = doneTaskIds.has(task.id);
            return (
              <div key={task.id} className={`learn-task-row ${done ? 'is-done' : ''}`}>
                <button
                  type="button"
                  className="learn-task-toggle"
                  aria-pressed={done}
                  aria-label={`${done ? '取消完成' : '标记完成'}：${task.day} ${task.title}`}
                  disabled={!progress || saving}
                  onClick={() => onToggleTask(task.id)}
                >
                  {done ? <CheckCircle2 size={17} /> : <Circle size={17} />}
                  <span className="learn-task-body">
                    <span className="learn-task-title">
                      <span className="learn-task-day">{task.day}</span>
                      {task.title}
                      {done && <span className="learn-task-done-badge">已完成</span>}
                    </span>
                    <span className="learn-task-detail">{task.detail}</span>
                  </span>
                </button>
                <button
                  type="button"
                  className="btn btn-sm learn-task-link"
                  onClick={() => navigate(task.target)}
                >
                  {task.linkLabel}
                  <ArrowRight size={12} />
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
