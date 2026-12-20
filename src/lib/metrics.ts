import type { KlineBar } from '../types';

export interface KlineSummary {
  totalReturn: number;
  maxDrawdown: number;
  annualizedVol: number;
  periodHigh: number;
  periodLow: number;
  avgAmount: number | null;
  firstDate: string;
  lastDate: string;
  lastClose: number;
  periodChange: number;
  periodChangePct: number;
}

export function summarizeBars(bars: KlineBar[]): KlineSummary | null {
  if (bars.length < 2) return null;
  const first = bars[0];
  const last = bars[bars.length - 1];
  let peak = first.close;
  let maxDrawdown = 0;
  let high = first.high;
  let low = first.low;
  let amountSum = 0;
  let amountCount = 0;

  for (const bar of bars) {
    if (bar.close > peak) peak = bar.close;
    const drawdown = bar.close / peak - 1;
    if (drawdown < maxDrawdown) maxDrawdown = drawdown;
    if (bar.high > high) high = bar.high;
    if (bar.low < low) low = bar.low;
    if (bar.amount != null && Number.isFinite(bar.amount)) {
      amountSum += bar.amount;
      amountCount += 1;
    }
  }

  const returns: number[] = [];
  for (let i = 1; i < bars.length; i += 1) {
    const prev = bars[i - 1].close;
    if (prev > 0) returns.push(bars[i].close / prev - 1);
  }
  let annualizedVol = 0;
  if (returns.length > 1) {
    const mean = returns.reduce((sum, value) => sum + value, 0) / returns.length;
    const variance =
      returns.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (returns.length - 1);
    annualizedVol = Math.sqrt(variance) * Math.sqrt(252);
  }

  const totalReturn = last.close / first.close - 1;
  return {
    totalReturn,
    maxDrawdown,
    annualizedVol,
    periodHigh: high,
    periodLow: low,
    avgAmount: amountCount > 0 ? amountSum / amountCount : null,
    firstDate: first.date,
    lastDate: last.date,
    lastClose: last.close,
    periodChange: last.close - first.close,
    periodChangePct: totalReturn * 100,
  };
}

export function movingAverage(bars: KlineBar[], window: number): (number | null)[] {
  const closes = bars.map((bar) => bar.close);
  const result: (number | null)[] = [];
  let sum = 0;
  for (let i = 0; i < closes.length; i += 1) {
    sum += closes[i];
    if (i >= window) sum -= closes[i - window];
    result.push(i >= window - 1 ? sum / window : null);
  }
  return result;
}

export function normalizedSeries(values: number[]): number[] {
  if (values.length === 0) return [];
  const base = values[0];
  return values.map((value) => value / base);
}

export interface LabInsight {
  label: string;
  detail: string;
  symbol?: string;
  secondary?: string;
}

export interface LabPairCorrelation {
  a: string;
  aName: string;
  b: string;
  bName: string;
  value: number;
}
