import type { KeyboardEvent } from 'react';

/**
 * Local display / accessibility preferences (PLT-005).
 *
 * Stored only in localStorage; never uploaded and never affects data or
 * calculations. Applied to <html data-density / data-dir-glyphs /
 * data-reduce-motion> so CSS can respond without re-rendering every page.
 */

export type DensityMode = 'comfortable' | 'compact';

export interface A11yPrefs {
  density: DensityMode;
  dirGlyphs: boolean;
  reduceMotion: boolean;
}

export const A11Y_STORAGE_KEY = 'tg.a11y.v1';

export const DEFAULT_A11Y_PREFS: A11yPrefs = {
  density: 'comfortable',
  dirGlyphs: true,
  reduceMotion: false,
};

export function normalizeA11yPrefs(raw: unknown): A11yPrefs {
  const input = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
  return {
    density: input.density === 'compact' ? 'compact' : 'comfortable',
    dirGlyphs: typeof input.dirGlyphs === 'boolean' ? input.dirGlyphs : DEFAULT_A11Y_PREFS.dirGlyphs,
    reduceMotion: typeof input.reduceMotion === 'boolean' ? input.reduceMotion : DEFAULT_A11Y_PREFS.reduceMotion,
  };
}

export function loadA11yPrefs(): A11yPrefs {
  if (typeof localStorage === 'undefined') return { ...DEFAULT_A11Y_PREFS };
  try {
    const raw = localStorage.getItem(A11Y_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_A11Y_PREFS };
    return normalizeA11yPrefs(JSON.parse(raw));
  } catch {
    return { ...DEFAULT_A11Y_PREFS };
  }
}

export function applyA11yPrefs(prefs: A11yPrefs): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  root.dataset.density = prefs.density;
  root.dataset.dirGlyphs = prefs.dirGlyphs ? 'on' : 'off';
  root.dataset.reduceMotion = prefs.reduceMotion ? 'on' : 'off';
}

let currentPrefs: A11yPrefs | null = null;

export function initA11yPrefs(): A11yPrefs {
  if (!currentPrefs) currentPrefs = loadA11yPrefs();
  applyA11yPrefs(currentPrefs);
  return { ...currentPrefs };
}

export function getA11yPrefs(): A11yPrefs {
  if (!currentPrefs) return initA11yPrefs();
  return { ...currentPrefs };
}

export function saveA11yPrefs(patch: Partial<A11yPrefs>): A11yPrefs {
  const next = normalizeA11yPrefs({ ...getA11yPrefs(), ...patch });
  currentPrefs = next;
  applyA11yPrefs(next);
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(A11Y_STORAGE_KEY, JSON.stringify(next));
    }
  } catch {
    // localStorage may be unavailable; in-memory preference still applies.
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent<A11yPrefs>('tg-a11y-changed', { detail: { ...next } }));
  }
  return { ...next };
}

/** Keyboard activation for focusable table rows (Enter / Space). */
export function activateOnKey(event: KeyboardEvent<HTMLElement>, action: () => void): void {
  if (event.target !== event.currentTarget) return;
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    action();
  }
}
