import { useState } from 'react';
import { Eye, RotateCcw } from 'lucide-react';
import { DEFAULT_A11Y_PREFS, getA11yPrefs, saveA11yPrefs } from '../../lib/a11y';
import type { A11yPrefs } from '../../lib/a11y';

export function AccessibilityPanel() {
  const [prefs, setPrefs] = useState<A11yPrefs>(() => getA11yPrefs());
  const [savedNote, setSavedNote] = useState<string | null>(null);

  function update(patch: Partial<A11yPrefs>) {
    const next = saveA11yPrefs(patch);
    setPrefs(next);
    setSavedNote('显示偏好已保存到本机（localStorage）');
  }

  function reset() {
    const next = saveA11yPrefs({ ...DEFAULT_A11Y_PREFS });
    setPrefs(next);
    setSavedNote('已恢复默认显示偏好');
  }

  return (
    <section className="panel a11y-panel" aria-label="无障碍与显示设置">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Eye size={15} className="accent-icon" />
            无障碍与显示
          </div>
          <div className="panel-subtitle">
            本机显示偏好：涨跌方向符号、密度与动效。仅保存在本机浏览器 localStorage，不参与行情/指标计算，也不会上传。
          </div>
        </div>
        <button type="button" className="btn" onClick={reset}>
          <RotateCcw size={14} />
          恢复默认
        </button>
      </div>

      {savedNote && (
        <div className="banner banner-info compact-banner">
          <span>{savedNote}</span>
          <button type="button" className="link-btn" onClick={() => setSavedNote(null)}>
            关闭
          </button>
        </div>
      )}

      <div className="a11y-grid">
        <div className="a11y-row">
          <div className="a11y-copy">
            <strong>涨跌方向符号（▲ / ▼）</strong>
            <p className="muted small-text">
              在红涨绿跌和 +/- 符号之外，为涨跌/正负数值追加 ▲ / ▼，色觉差异下也能区分方向。默认开启。
            </p>
          </div>
          <div className="seg" role="group" aria-label="涨跌方向符号">
            <button
              type="button"
              className={prefs.dirGlyphs ? 'active' : ''}
              aria-pressed={prefs.dirGlyphs}
              onClick={() => update({ dirGlyphs: true })}
            >
              开启（▲▼）
            </button>
            <button
              type="button"
              className={!prefs.dirGlyphs ? 'active' : ''}
              aria-pressed={!prefs.dirGlyphs}
              onClick={() => update({ dirGlyphs: false })}
            >
              关闭
            </button>
          </div>
        </div>

        <div className="a11y-row">
          <div className="a11y-copy">
            <strong>界面密度</strong>
            <p className="muted small-text">
              紧凑模式减少页面留白、面板内边距与表格行高，在 1440×900 下同屏显示更多行；舒适模式保留默认间距。
            </p>
          </div>
          <div className="seg" role="group" aria-label="界面密度">
            <button
              type="button"
              className={prefs.density === 'comfortable' ? 'active' : ''}
              aria-pressed={prefs.density === 'comfortable'}
              onClick={() => update({ density: 'comfortable' })}
            >
              舒适（默认）
            </button>
            <button
              type="button"
              className={prefs.density === 'compact' ? 'active' : ''}
              aria-pressed={prefs.density === 'compact'}
              onClick={() => update({ density: 'compact' })}
            >
              紧凑
            </button>
          </div>
        </div>

        <div className="a11y-row">
          <div className="a11y-copy">
            <strong>减少动效</strong>
            <p className="muted small-text">
              关闭旋转/过渡等动画（系统若开启“减少动态效果”也会自动生效）。
            </p>
          </div>
          <div className="seg" role="group" aria-label="减少动效">
            <button
              type="button"
              className={!prefs.reduceMotion ? 'active' : ''}
              aria-pressed={!prefs.reduceMotion}
              onClick={() => update({ reduceMotion: false })}
            >
              跟随系统
            </button>
            <button
              type="button"
              className={prefs.reduceMotion ? 'active' : ''}
              aria-pressed={prefs.reduceMotion}
              onClick={() => update({ reduceMotion: true })}
            >
              减少动效
            </button>
          </div>
        </div>
      </div>

      <p className="footnote">
        键盘与焦点：全局提供“跳到主要内容”跳转链接（按 Tab 首先聚焦），按钮/输入/可点击表格行有清晰焦点环与 Enter/Space 激活；
        正文与弱化文字对比度已按 WCAG AA 方向调整。方向符号仅增强可读性，不构成买卖信号。
      </p>
    </section>
  );
}
