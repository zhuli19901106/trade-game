import type { KlineBar } from '../types';

/**
 * Technical indicators computed in the browser from the currently displayed
 * K-line series. All functions return arrays aligned with the input bars and
 * use `null` where there is not enough history (never 0-filled).
 */

export type IndicatorKey = 'macd' | 'kdj' | 'rsi' | 'boll' | 'wr' | 'cci' | 'dmi' | 'none';

export interface IndicatorParamDef {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  default: number;
}

export type IndicatorParamValues = Record<string, number>;
export type IndicatorParamMap = Record<Exclude<IndicatorKey, 'none'>, IndicatorParamValues>;

/** Editable parameters (defaults follow common A-share terminal conventions). */
export const INDICATOR_PARAM_DEFS: Record<Exclude<IndicatorKey, 'none'>, IndicatorParamDef[]> = {
  macd: [
    { key: 'fast', label: '快线', min: 2, max: 60, step: 1, default: 12 },
    { key: 'slow', label: '慢线', min: 3, max: 120, step: 1, default: 26 },
    { key: 'signal', label: '信号', min: 2, max: 60, step: 1, default: 9 },
  ],
  kdj: [
    { key: 'period', label: '周期', min: 3, max: 60, step: 1, default: 9 },
    { key: 'kSmooth', label: 'K 平滑', min: 2, max: 20, step: 1, default: 3 },
    { key: 'dSmooth', label: 'D 平滑', min: 2, max: 20, step: 1, default: 3 },
  ],
  rsi: [
    { key: 'p1', label: 'RSI1', min: 2, max: 60, step: 1, default: 6 },
    { key: 'p2', label: 'RSI2', min: 3, max: 120, step: 1, default: 12 },
    { key: 'p3', label: 'RSI3', min: 4, max: 240, step: 1, default: 24 },
  ],
  boll: [
    { key: 'period', label: '周期', min: 5, max: 120, step: 1, default: 20 },
    { key: 'multiplier', label: '倍数', min: 0.5, max: 5, step: 0.1, default: 2 },
  ],
  wr: [{ key: 'period', label: '周期', min: 3, max: 120, step: 1, default: 10 }],
  cci: [{ key: 'period', label: '周期', min: 3, max: 120, step: 1, default: 14 }],
  dmi: [
    { key: 'period', label: 'N', min: 3, max: 60, step: 1, default: 14 },
    { key: 'adxPeriod', label: 'ADX 平滑', min: 2, max: 30, step: 1, default: 6 },
  ],
};

export function defaultIndicatorParams(): IndicatorParamMap {
  const result = {} as IndicatorParamMap;
  (Object.keys(INDICATOR_PARAM_DEFS) as Exclude<IndicatorKey, 'none'>[]).forEach((key) => {
    const values: IndicatorParamValues = {};
    INDICATOR_PARAM_DEFS[key].forEach((def) => {
      values[def.key] = def.default;
    });
    result[key] = values;
  });
  return result;
}

export const INDICATOR_OPTIONS: { key: IndicatorKey; label: string }[] = [
  { key: 'macd', label: 'MACD' },
  { key: 'kdj', label: 'KDJ' },
  { key: 'rsi', label: 'RSI' },
  { key: 'boll', label: 'BOLL' },
  { key: 'wr', label: 'WR' },
  { key: 'cci', label: 'CCI' },
  { key: 'dmi', label: 'DMI' },
  { key: 'none', label: '无指标' },
];

export interface BollResult {
  mid: (number | null)[];
  upper: (number | null)[];
  lower: (number | null)[];
}

export interface MacdResult {
  dif: (number | null)[];
  dea: (number | null)[];
  hist: (number | null)[];
}

export interface KdjResult {
  k: (number | null)[];
  d: (number | null)[];
  j: (number | null)[];
}

export interface RsiResult {
  periods: number[];
  lines: (number | null)[][];
}

export interface DmiResult {
  pdi: (number | null)[];
  mdi: (number | null)[];
  adx: (number | null)[];
}

export function ema(values: number[], period: number): number[] {
  if (values.length === 0) return [];
  const alpha = 2 / (period + 1);
  const out: number[] = [values[0]];
  for (let i = 1; i < values.length; i += 1) {
    out.push(alpha * values[i] + (1 - alpha) * out[i - 1]);
  }
  return out;
}

function smaAt(values: number[], index: number, period: number): number | null {
  if (index + 1 < period) return null;
  let sum = 0;
  for (let i = index - period + 1; i <= index; i += 1) sum += values[i];
  return sum / period;
}

/** BOLL(N, K): mid = SMA(close, N); bands = mid ± K × population std of the window. */
export function boll(closes: number[], period = 20, multiplier = 2): BollResult {
  const mid: (number | null)[] = [];
  const upper: (number | null)[] = [];
  const lower: (number | null)[] = [];
  for (let i = 0; i < closes.length; i += 1) {
    const mean = smaAt(closes, i, period);
    if (mean == null) {
      mid.push(null);
      upper.push(null);
      lower.push(null);
      continue;
    }
    let variance = 0;
    for (let j = i - period + 1; j <= i; j += 1) {
      variance += (closes[j] - mean) ** 2;
    }
    const std = Math.sqrt(variance / period);
    mid.push(mean);
    upper.push(mean + multiplier * std);
    lower.push(mean - multiplier * std);
  }
  return { mid, upper, lower };
}

/** MACD(fast, slow, signal): DIF = EMA(fast) − EMA(slow); DEA = EMA(DIF, signal); HIST = (DIF − DEA) × 2. */
export function macd(closes: number[], fast = 12, slow = 26, signal = 9): MacdResult {
  if (closes.length === 0) return { dif: [], dea: [], hist: [] };
  const emaFast = ema(closes, fast);
  const emaSlow = ema(closes, slow);
  const dif = closes.map((_, i) => emaFast[i] - emaSlow[i]);
  const dea = ema(dif, signal);
  const hist = dif.map((value, i) => (value - dea[i]) * 2);
  return { dif, dea, hist };
}

/** KDJ(N, kSmooth, dSmooth): RSV over N bars; K/D smoothed; J = 3K − 2D (seed 50). */
export function kdj(bars: KlineBar[], period = 9, kSmooth = 3, dSmooth = 3): KdjResult {
  const k: (number | null)[] = [];
  const d: (number | null)[] = [];
  const j: (number | null)[] = [];
  let prevK = 50;
  let prevD = 50;
  for (let i = 0; i < bars.length; i += 1) {
    const start = Math.max(0, i - period + 1);
    let highest = -Infinity;
    let lowest = Infinity;
    for (let n = start; n <= i; n += 1) {
      if (bars[n].high > highest) highest = bars[n].high;
      if (bars[n].low < lowest) lowest = bars[n].low;
    }
    const range = highest - lowest;
    const rsv = range > 0 ? ((bars[i].close - lowest) / range) * 100 : 50;
    prevK = ((kSmooth - 1) * prevK + rsv) / kSmooth;
    prevD = ((dSmooth - 1) * prevD + prevK) / dSmooth;
    k.push(prevK);
    d.push(prevD);
    j.push(3 * prevK - 2 * prevD);
  }
  return { k, d, j };
}

/** Wilder RSI(N): first value at index N; avgLoss = 0 → 100 (or 50 when both are 0). */
export function rsi(closes: number[], period = 14): (number | null)[] {
  const out: (number | null)[] = new Array(closes.length).fill(null);
  if (closes.length <= period) return out;
  let gainSum = 0;
  let lossSum = 0;
  for (let i = 1; i <= period; i += 1) {
    const diff = closes[i] - closes[i - 1];
    if (diff >= 0) gainSum += diff;
    else lossSum -= diff;
  }
  let avgGain = gainSum / period;
  let avgLoss = lossSum / period;
  const value = () => {
    if (avgLoss === 0) return avgGain === 0 ? 50 : 100;
    const rs = avgGain / avgLoss;
    return 100 - 100 / (1 + rs);
  };
  out[period] = value();
  for (let i = period + 1; i < closes.length; i += 1) {
    const diff = closes[i] - closes[i - 1];
    const gain = diff > 0 ? diff : 0;
    const loss = diff < 0 ? -diff : 0;
    avgGain = (avgGain * (period - 1) + gain) / period;
    avgLoss = (avgLoss * (period - 1) + loss) / period;
    out[i] = value();
  }
  return out;
}

export function rsiSet(closes: number[], periods: number[] = [6, 12, 24]): RsiResult {
  return { periods, lines: periods.map((period) => rsi(closes, period)) };
}

/**
 * Williams %R(N): (HHV(H, N) − close) / (HHV(H, N) − LLV(L, N)) × −100.
 * Range −100..0; values above −20 are commonly treated as overbought and
 * below −80 as oversold (experience thresholds, not signals).
 */
export function wr(bars: KlineBar[], period = 10): (number | null)[] {
  return bars.map((bar, i) => {
    if (i + 1 < period) return null;
    let highest = -Infinity;
    let lowest = Infinity;
    for (let n = i - period + 1; n <= i; n += 1) {
      if (bars[n].high > highest) highest = bars[n].high;
      if (bars[n].low < lowest) lowest = bars[n].low;
    }
    const range = highest - lowest;
    if (range <= 0) return -50;
    return ((highest - bar.close) / range) * -100;
  });
}

/**
 * CCI(N): (TP − SMA(TP, N)) / (0.015 × mean absolute deviation of TP),
 * where TP = (high + low + close) / 3. Typically ±100 are used as
 * experience thresholds.
 */
export function cci(bars: KlineBar[], period = 14): (number | null)[] {
  const tp = bars.map((bar) => (bar.high + bar.low + bar.close) / 3);
  return tp.map((value, i) => {
    const mean = smaAt(tp, i, period);
    if (mean == null) return null;
    let deviation = 0;
    for (let n = i - period + 1; n <= i; n += 1) deviation += Math.abs(tp[n] - mean);
    const md = deviation / period;
    if (md === 0) return 0;
    return (value - mean) / (0.015 * md);
  });
}

/**
 * DMI / ADX (Wilder): TR, +DM, −DM are Wilder-smoothed over N; +DI/−DI from
 * smoothed DM / TR; DX = |+DI − −DI| / (+DI + −DI) × 100; ADX is a Wilder
 * average of DX over adxPeriod.
 */
export function dmi(bars: KlineBar[], period = 14, adxPeriod = 6): DmiResult {
  const n = bars.length;
  const pdi: (number | null)[] = new Array(n).fill(null);
  const mdi: (number | null)[] = new Array(n).fill(null);
  const adx: (number | null)[] = new Array(n).fill(null);
  if (n <= period) return { pdi, mdi, adx };

  const tr: number[] = new Array(n).fill(0);
  const plusDm: number[] = new Array(n).fill(0);
  const minusDm: number[] = new Array(n).fill(0);
  for (let i = 1; i < n; i += 1) {
    const high = bars[i].high;
    const low = bars[i].low;
    const prevClose = bars[i - 1].close;
    tr[i] = Math.max(high - low, Math.abs(high - prevClose), Math.abs(low - prevClose));
    const upMove = high - bars[i - 1].high;
    const downMove = bars[i - 1].low - low;
    plusDm[i] = upMove > downMove && upMove > 0 ? upMove : 0;
    minusDm[i] = downMove > upMove && downMove > 0 ? downMove : 0;
  }

  let smoothedTr = 0;
  let smoothedPlus = 0;
  let smoothedMinus = 0;
  for (let i = 1; i <= period; i += 1) {
    smoothedTr += tr[i];
    smoothedPlus += plusDm[i];
    smoothedMinus += minusDm[i];
  }
  const dxValues: (number | null)[] = new Array(n).fill(null);
  const writeDi = (i: number) => {
    if (smoothedTr <= 0) {
      pdi[i] = 0;
      mdi[i] = 0;
      dxValues[i] = 0;
      return;
    }
    const p = (smoothedPlus / smoothedTr) * 100;
    const m = (smoothedMinus / smoothedTr) * 100;
    pdi[i] = p;
    mdi[i] = m;
    const sum = p + m;
    dxValues[i] = sum > 0 ? (Math.abs(p - m) / sum) * 100 : 0;
  };
  writeDi(period);
  for (let i = period + 1; i < n; i += 1) {
    smoothedTr = smoothedTr - smoothedTr / period + tr[i];
    smoothedPlus = smoothedPlus - smoothedPlus / period + plusDm[i];
    smoothedMinus = smoothedMinus - smoothedMinus / period + minusDm[i];
    writeDi(i);
  }

  const firstAdxIndex = period + adxPeriod - 1;
  if (firstAdxIndex < n) {
    let sum = 0;
    for (let i = period; i <= firstAdxIndex; i += 1) sum += dxValues[i] ?? 0;
    let prevAdx = sum / adxPeriod;
    adx[firstAdxIndex] = prevAdx;
    for (let i = firstAdxIndex + 1; i < n; i += 1) {
      prevAdx = ((adxPeriod - 1) * prevAdx + (dxValues[i] ?? 0)) / adxPeriod;
      adx[i] = prevAdx;
    }
  }
  return { pdi, mdi, adx };
}
