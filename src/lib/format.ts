export const TYPE_LABELS: Record<string, string> = {
  index: '指数',
  etf: 'ETF',
  stock: '股票',
  fund: '基金',
};

export function digitsForPrice(price: number | null | undefined): number {
  if (price == null || Number.isNaN(price)) return 2;
  return Math.abs(price) < 10 ? 3 : 2;
}

export function fmtPrice(value: number | null | undefined, digits?: number): string {
  if (value == null || Number.isNaN(value)) return '—';
  const places = digits ?? digitsForPrice(value);
  return value.toLocaleString('zh-CN', {
    minimumFractionDigits: places,
    maximumFractionDigits: places,
  });
}

/** Format a ratio (0.1234 -> +12.34%) */
export function fmtPct(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${(value * 100).toFixed(digits)}%`;
}

/** Format a value already expressed in percentage points (1.23 -> +1.23%) */
export function fmtPctPoint(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
}

export function fmtNumber(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '—';
  return value.toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtCompact(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return '—';
  const abs = Math.abs(value);
  if (abs >= 1e12) return `${(value / 1e12).toFixed(2)} 万亿`;
  if (abs >= 1e8) return `${(value / 1e8).toFixed(2)} 亿`;
  if (abs >= 1e4) return `${(value / 1e4).toFixed(2)} 万`;
  return value.toFixed(0);
}

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString('zh-CN', { hour12: false });
}

export function pctClass(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value) || value === 0) return 'flat';
  return value > 0 ? 'up' : 'down';
}

export function stars(rating: number): string {
  const full = Math.max(0, Math.min(5, Math.round(rating)));
  return `${'★'.repeat(full)}${'☆'.repeat(5 - full)}`;
}

export const CHART_COLORS = ['#38bdf8', '#f59e0b', '#a78bfa', '#34d399', '#f472b6', '#facc15'];
export const UP_COLOR = '#f5484a';
export const DOWN_COLOR = '#16c784';

export function truncate(text: string, maxLength: number): string {
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength - 1)}…`;
}
