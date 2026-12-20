import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { ListChecks } from 'lucide-react';
import type { LearningQuiz } from '../../types';

function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('**')) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else {
      nodes.push(<code key={key}>{token.slice(1, -1)}</code>);
    }
    key += 1;
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

export interface SelfTestItem {
  id: string;
  number: number;
  question: string;
  answer: string;
}

function parseNumberedBlock(lines: string[]): Map<number, string> {
  const result = new Map<number, string>();
  let currentNumber: number | null = null;
  let currentText = '';
  const flush = () => {
    if (currentNumber !== null) {
      result.set(currentNumber, currentText.trim());
    }
  };
  for (const rawLine of lines) {
    const line = rawLine.trim();
    const match = /^(\d+)\.\s+(.*)$/.exec(line);
    if (match) {
      flush();
      currentNumber = Number(match[1]);
      currentText = match[2].trim();
    } else if (currentNumber !== null && line !== '') {
      currentText += ` ${line}`;
    }
  }
  flush();
  return result;
}

/**
 * Parse the chapter's `## 自测题` section (question list + `### 参考答案`).
 * If a chapter does not follow the template, an empty list is returned and
 * the reader stays unchanged -- we never fabricate questions or answers.
 */
export function parseSelfTest(slug: string, markdown: string): SelfTestItem[] {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const start = lines.findIndex((line) => /^##\s*自测题/.test(line.trim()));
  if (start < 0) return [];
  let end = lines.length;
  for (let index = start + 1; index < lines.length; index += 1) {
    if (/^##\s+/.test(lines[index].trim())) {
      end = index;
      break;
    }
  }
  let answerStart = -1;
  for (let index = start + 1; index < end; index += 1) {
    if (/^###\s*参考答案/.test(lines[index].trim())) {
      answerStart = index;
      break;
    }
  }
  const questionLines = lines.slice(start + 1, answerStart >= 0 ? answerStart : end);
  const answerLines = answerStart >= 0 ? lines.slice(answerStart + 1, end) : [];
  const questions = parseNumberedBlock(questionLines);
  const answers = parseNumberedBlock(answerLines);
  return [...questions.entries()]
    .sort((left, right) => left[0] - right[0])
    .map(([number, question]) => ({
      id: `${slug}#q${number}`,
      number,
      question,
      answer: answers.get(number) ?? '',
    }));
}

interface ChapterQuizProps {
  slug: string;
  markdown: string;
  quizzes: LearningQuiz[];
  disabled?: boolean;
  saving?: boolean;
  onSaveAnswer: (quizId: string, answer: string) => Promise<boolean>;
  onAssess: (quizId: string, correct: boolean) => Promise<boolean>;
}

export function ChapterQuiz({
  slug,
  markdown,
  quizzes,
  disabled,
  saving,
  onSaveAnswer,
  onAssess,
}: ChapterQuizProps) {
  const items = useMemo(() => parseSelfTest(slug, markdown), [slug, markdown]);
  const [answers, setAnswers] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    for (const quiz of quizzes) initial[quiz.id] = quiz.answer ?? '';
    return initial;
  });
  const [revealed, setRevealed] = useState<Set<string>>(() => new Set());
  const [busyId, setBusyId] = useState<string | null>(null);

  if (items.length === 0) return null;

  const quizById = new Map(quizzes.map((quiz) => [quiz.id, quiz]));
  const toggleReveal = (id: string) => {
    setRevealed((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleSubmit = async (id: string) => {
    if (busyId || disabled || saving) return;
    setBusyId(id);
    try {
      const ok = await onSaveAnswer(id, answers[id] ?? '');
      if (ok) {
        setRevealed((current) => new Set(current).add(id));
      }
    } finally {
      setBusyId(null);
    }
  };

  const handleAssess = async (id: string, correct: boolean) => {
    if (busyId || saving) return;
    setBusyId(id);
    try {
      await onAssess(id, correct);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="panel learn-quiz" aria-label="本章自测题">
      <div className="learn-quiz-head">
        <h3>
          <ListChecks size={16} />
          本章自测题（{items.length} 题）
        </h3>
        <p className="muted small-text">
          先写下自己的答案，再核对参考答案并自评「答对 / 答错」。作答与自评仅保存在本机学习进度中，用于自我复盘；不评分、不排名、不构成投资建议。
        </p>
      </div>
      <div className="learn-quiz-list">
        {items.map((item) => {
          const entry = quizById.get(item.id);
          const isRevealed = revealed.has(item.id) || entry?.correct != null;
          const statusText = entry
            ? entry.correct === true
              ? '自评：答对了'
              : entry.correct === false
                ? '自评：答错了'
                : '自评：未评估'
            : '';
          return (
            <div className={`learn-quiz-item ${entry ? 'is-answered' : ''}`} key={item.id}>
              <div className="learn-quiz-question">
                <span className="learn-quiz-num num">{item.number}</span>
                <span>{renderInline(item.question)}</span>
              </div>
              <textarea
                className="input learn-quiz-input"
                rows={2}
                maxLength={2000}
                placeholder="先写下你的答案（可留空；仅本机保存）"
                aria-label={`自测题 ${item.number} 我的答案`}
                value={answers[item.id] ?? ''}
                disabled={disabled}
                onChange={(event) =>
                  setAnswers((current) => ({ ...current, [item.id]: event.target.value }))
                }
              />
              <div className="learn-quiz-actions">
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  disabled={disabled || busyId === item.id || saving}
                  onClick={() => void handleSubmit(item.id)}
                >
                  {busyId === item.id
                    ? '保存中…'
                    : entry
                      ? `重新提交并查看参考答案（已作答 ${entry.attempts} 次）`
                      : '提交并查看参考答案'}
                </button>
                {entry && <span className="learn-quiz-status muted small-text">{statusText}</span>}
                {!isRevealed && (
                  <button
                    type="button"
                    className="link-btn small-text"
                    onClick={() => toggleReveal(item.id)}
                  >
                    查看参考答案（不记录）
                  </button>
                )}
              </div>
              {isRevealed && (
                <div className="learn-quiz-answer">
                  <div className="learn-quiz-answer-label">参考答案</div>
                  <p>{item.answer ? renderInline(item.answer) : '（本章未找到对应参考答案）'}</p>
                  {entry ? (
                    <div className="learn-quiz-assess">
                      <span className="muted small-text">看完答案，自评一下：</span>
                      <button
                        type="button"
                        className={`btn btn-sm ${entry.correct === true ? 'btn-primary is-active' : ''}`}
                        disabled={saving || busyId === item.id}
                        aria-pressed={entry.correct === true}
                        onClick={() => void handleAssess(item.id, true)}
                      >
                        我答对了
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${entry.correct === false ? 'is-active' : ''}`}
                        disabled={saving || busyId === item.id}
                        aria-pressed={entry.correct === false}
                        onClick={() => void handleAssess(item.id, false)}
                      >
                        我答错了
                      </button>
                    </div>
                  ) : (
                    <p className="muted small-text">
                      提交作答后可记录作答次数并自评「答对 / 答错」。
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
