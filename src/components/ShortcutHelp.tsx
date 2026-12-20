import { BookMarked, Keyboard, X } from 'lucide-react';
import { navigate } from '../hooks/useHashRoute';

interface ShortcutHelpProps {
  open: boolean;
  onClose: () => void;
  navLabels: string[];
}

export function ShortcutHelp({ open, onClose, navLabels }: ShortcutHelpProps) {
  if (!open) return null;
  return (
    <div
      className="shortcut-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="shortcut-modal" role="dialog" aria-modal="true" aria-label="快捷键与帮助">
        <div className="shortcut-head">
          <div className="shortcut-title">
            <Keyboard size={16} />
            <span>快捷键与帮助</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="关闭快捷键帮助">
            <X size={15} />
          </button>
        </div>

        <div className="shortcut-grid">
          <section>
            <h3>全局快捷键</h3>
            <ul className="shortcut-list">
              <li>
                <span className="shortcut-keys">
                  <kbd>Ctrl</kbd>
                  <kbd>K</kbd>
                </span>
                <span>打开全局搜索（代码 / 中文名 / 拼音首字母 / 完整拼音）</span>
              </li>
              <li>
                <span className="shortcut-keys">
                  <kbd>?</kbd>
                </span>
                <span>打开本帮助</span>
              </li>
              <li>
                <span className="shortcut-keys">
                  <kbd>G</kbd>
                  <span className="muted">然后</span>
                  <kbd>1</kbd>–<kbd>{navLabels.length}</kbd>
                </span>
                <span>切换到对应页面（见右表）</span>
              </li>
              <li>
                <span className="shortcut-keys">
                  <kbd>Esc</kbd>
                </span>
                <span>关闭弹窗 / 下拉 / 搜索面板</span>
              </li>
            </ul>
            <p className="shortcut-note">在输入框中打字时不会触发单键快捷键；Ctrl+K 任意位置可用。</p>
          </section>

          <section>
            <h3>页面快捷键（G + 数字）</h3>
            <ul className="shortcut-list">
              {navLabels.map((label, index) => (
                <li key={label}>
                  <span className="shortcut-keys">
                    <kbd>G</kbd>
                    <kbd>{index + 1}</kbd>
                  </span>
                  <span>{label}</span>
                </li>
              ))}
            </ul>
          </section>

          <section>
            <h3>搜索面板（Ctrl+K）</h3>
            <ul className="shortcut-list">
              <li>
                <span className="shortcut-keys">
                  <kbd>↑</kbd>
                  <kbd>↓</kbd>
                </span>
                <span>在结果中上下移动</span>
              </li>
              <li>
                <span className="shortcut-keys">
                  <kbd>Enter</kbd>
                </span>
                <span>打开当前高亮结果（标的 / 页面 / 课程 / 概念）</span>
              </li>
              <li>
                <span className="shortcut-keys">
                  <kbd>Esc</kbd>
                </span>
                <span>关闭搜索面板</span>
              </li>
            </ul>
          </section>

          <section>
            <h3>口径与帮助</h3>
            <ul className="shortcut-list">
              <li>
                <span className="shortcut-keys">
                  <kbd>?</kbd>
                </span>
                <span>各面板标题旁的 ? 按钮可展开口径摘要并跳转词条</span>
              </li>
            </ul>
            <button
              type="button"
              className="btn btn-sm shortcut-glossary-btn"
              onClick={() => {
                onClose();
                navigate('/learn/glossary');
              }}
            >
              <BookMarked size={13} />
              打开学习中心 · 概念词典
            </button>
          </section>
        </div>

        <div className="shortcut-foot">
          提示：当前所有行情、指标与回测仅用于学习研究，不构成投资建议；演示数据均会明确标注。
        </div>
      </div>
    </div>
  );
}
