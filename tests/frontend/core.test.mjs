import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

const root = process.cwd();
let server;
let fmt;
let metrics;
let indicators;
let glossary;
let a11y;

before(async () => {
  server = await createServer({
    root,
    appType: 'custom',
    logLevel: 'silent',
    server: { middlewareMode: true },
  });
  fmt = await server.ssrLoadModule('/src/lib/format.ts');
  metrics = await server.ssrLoadModule('/src/lib/metrics.ts');
  indicators = await server.ssrLoadModule('/src/lib/indicators.ts');
  glossary = await server.ssrLoadModule('/src/lib/glossary.ts');
  a11y = await server.ssrLoadModule('/src/lib/a11y.ts');
});

after(async () => {
  if (server) await server.close();
});

const close = (actual, expected, tolerance = 1e-8) => {
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} != ${expected} (±${tolerance})`);
};

function makeBars(length) {
  const bars = [];
  let price = 100;
  for (let i = 0; i < length; i += 1) {
    const drift = Math.sin(i * 0.7) * 2.2 + Math.cos(i * 0.21) * 0.8;
    const open = price;
    price = Math.max(20, price + drift);
    const close = price;
    const high = Math.max(open, close) + 0.6 + Math.abs(Math.sin(i));
    const low = Math.min(open, close) - 0.5 - Math.abs(Math.cos(i * 1.3));
    bars.push({ date: `2026-01-${String((i % 28) + 1).padStart(2, '0')}`, open, high, low, close, volume: 1000 + i, amount: 100000 + i * 100 });
  }
  return bars;
}

test('format helpers: ratios vs percentage points, price digits and null safety', () => {
  assert.equal(fmt.fmtPct(0.1234), '+12.34%');
  assert.equal(fmt.fmtPct(-0.01), '-1.00%');
  assert.equal(fmt.fmtPct(0), '0.00%');
  assert.equal(fmt.fmtPct(null), '—');
  assert.equal(fmt.fmtPctPoint(1.234), '+1.23%');
  assert.equal(fmt.fmtPctPoint(-0.5), '-0.50%');
  assert.equal(fmt.fmtPctPoint(undefined), '—');
  assert.equal(fmt.digitsForPrice(4.078), 3);
  assert.equal(fmt.digitsForPrice(10), 2);
  assert.equal(fmt.digitsForPrice(null), 2);
  assert.equal(fmt.fmtPrice(4.078), '4.078');
  assert.equal(fmt.fmtPrice(null), '—');
  assert.equal(fmt.fmtNumber(1234.5, 2), '1,234.50');
  assert.equal(fmt.fmtCompact(123456789), '1.23 亿');
  assert.equal(fmt.fmtCompact(123456), '12.35 万');
  assert.equal(fmt.fmtCompact(null), '—');
  assert.equal(fmt.pctClass(0.01), 'up');
  assert.equal(fmt.pctClass(-0.01), 'down');
  assert.equal(fmt.pctClass(0), 'flat');
  assert.equal(fmt.pctClass(null), 'flat');
  assert.equal([...fmt.stars(3.6)].filter((char) => char === '★').length, 4);
  assert.equal([...fmt.stars(9)].filter((char) => char === '★').length, 5);
  assert.equal(fmt.truncate('abcdef', 4), 'abc…');
  assert.equal(fmt.truncate('abc', 4), 'abc');
  assert.equal(fmt.fmtDateTime(''), '—');
  assert.equal(fmt.fmtDateTime('not-a-date'), 'not-a-date');
});

test('K-line summary and moving average / normalization', () => {
  const bars = [
    { date: 'd1', open: 10, high: 11, low: 9, close: 10, volume: 1, amount: 100 },
    { date: 'd2', open: 10.5, high: 12.5, low: 10, close: 12, volume: 1, amount: 200 },
    { date: 'd3', open: 12, high: 12, low: 8, close: 9, volume: 1, amount: null },
  ];
  assert.equal(metrics.summarizeBars(bars.slice(0, 1)), null);
  const summary = metrics.summarizeBars(bars);
  assert.ok(summary);
  close(summary.totalReturn, -0.1);
  close(summary.maxDrawdown, -0.25);
  assert.equal(summary.periodHigh, 12.5);
  assert.equal(summary.periodLow, 8);
  assert.equal(summary.lastClose, 9);
  assert.equal(summary.periodChange, -1);
  close(summary.periodChangePct, -10);
  assert.equal(summary.avgAmount, 150);
  const expectedVol = Math.sqrt(((0.2 + 0.025) ** 2 + (-0.25 + 0.025) ** 2) * 1) * Math.sqrt(252);
  close(summary.annualizedVol, expectedVol, 1e-9);
  assert.deepEqual(metrics.movingAverage([1, 2, 3, 4].map((close) => ({ close })), 2), [null, 1.5, 2.5, 3.5]);
  assert.deepEqual(metrics.normalizedSeries([10, 5, 20]), [1, 0.5, 2]);
  assert.deepEqual(metrics.normalizedSeries([]), []);
});

test('indicator parameter defaults and core formulas', () => {
  const params = indicators.defaultIndicatorParams();
  for (const key of Object.keys(indicators.INDICATOR_PARAM_DEFS)) {
    for (const def of indicators.INDICATOR_PARAM_DEFS[key]) {
      assert.equal(params[key][def.key], def.default, `${key}.${def.key}`);
      assert.ok(def.min <= def.default && def.default <= def.max);
    }
  }
  const ema = indicators.ema([1, 2, 3], 2);
  close(ema[0], 1);
  close(ema[1], 1 + (2 / 3) * (2 - 1));
  close(ema[2], ema[1] + (2 / 3) * (3 - ema[1]));

  const bollConst = indicators.boll([10, 10, 10, 10], 3, 2);
  assert.deepEqual(bollConst.mid.slice(0, 2), [null, null]);
  assert.equal(bollConst.mid[2], 10);
  assert.equal(bollConst.upper[2], 10);
  assert.equal(bollConst.lower[2], 10);

  const bars = makeBars(40);
  const boll = indicators.boll(bars.map((bar) => bar.close), 20, 2);
  assert.equal(boll.mid.length, 40);
  assert.equal(boll.mid[18], null);
  assert.ok(boll.mid[19] != null);
  assert.ok(boll.upper[19] >= boll.mid[19] && boll.mid[19] >= boll.lower[19]);

  const macd = indicators.macd(bars.map((bar) => bar.close), 5, 10, 3);
  assert.equal(macd.dif.length, 40);
  for (let i = 0; i < 40; i += 1) {
    close(macd.hist[i], (macd.dif[i] - macd.dea[i]) * 2, 1e-9);
  }

  const rising = indicators.rsi([1, 2, 3, 4, 5], 3);
  assert.deepEqual(rising.slice(0, 3), [null, null, null]);
  assert.equal(rising[3], 100);
  const flat = indicators.rsi([5, 5, 5, 5], 3);
  assert.equal(flat[3], 50);
  const rsiSet = indicators.rsiSet(bars.map((bar) => bar.close), [6, 12]);
  assert.equal(rsiSet.lines.length, 2);
  assert.equal(rsiSet.lines[0].length, 40);

  const flatBars = Array.from({ length: 12 }, () => ({ open: 10, high: 10, low: 10, close: 10, date: 'd', volume: 1, amount: 1 }));
  const kdjFlat = indicators.kdj(flatBars, 9, 3, 3);
  assert.equal(kdjFlat.k[11], 50);
  assert.equal(kdjFlat.d[11], 50);
  assert.equal(kdjFlat.j[11], 50);

  const wr = indicators.wr(bars, 10);
  assert.equal(wr[8], null);
  assert.ok(wr[9] != null && wr[9] <= 0 && wr[9] >= -100);
  const cci = indicators.cci(bars, 14);
  assert.equal(cci[12], null);
  assert.ok(Number.isFinite(cci[13]));
  assert.deepEqual(indicators.cci(flatBars, 5).slice(0, 4), [null, null, null, null]);
  assert.equal(indicators.cci(flatBars, 5)[4], 0);

  const dmi = indicators.dmi(bars, 14, 6);
  assert.equal(dmi.pdi[13], null);
  assert.ok(dmi.pdi[14] != null);
  assert.ok(dmi.adx[19] != null);
  for (let i = 14; i < 40; i += 1) {
    assert.ok(dmi.pdi[i] >= 0 && dmi.pdi[i] <= 100);
    assert.ok(dmi.mdi[i] >= 0 && dmi.mdi[i] <= 100);
  }
});

test('indicators are causal: appending future bars does not change earlier values', () => {
  const bars = makeBars(60);
  const prefix = bars.slice(0, 45);
  const closesFull = bars.map((bar) => bar.close);
  const closesPrefix = prefix.map((bar) => bar.close);
  const comparePrefix = (name, full, partial) => {
    for (let i = 0; i < prefix.length; i += 1) {
      if (full[i] == null || partial[i] == null) assert.equal(full[i], partial[i], `${name}[${i}] null mismatch`);
      else close(full[i], partial[i], 1e-9);
    }
  };
  comparePrefix('ema', indicators.ema(closesFull, 5), indicators.ema(closesPrefix, 5));
  comparePrefix('rsi', indicators.rsi(closesFull, 6), indicators.rsi(closesPrefix, 6));
  comparePrefix('wr', indicators.wr(bars, 10), indicators.wr(prefix, 10));
  comparePrefix('cci', indicators.cci(bars, 14), indicators.cci(prefix, 14));
  comparePrefix('boll.mid', indicators.boll(closesFull, 20).mid, indicators.boll(closesPrefix, 20).mid);
  comparePrefix('kdj.k', indicators.kdj(bars).k, indicators.kdj(prefix).k);
  comparePrefix('dmi.adx', indicators.dmi(bars).adx, indicators.dmi(prefix).adx);
  const macdFull = indicators.macd(closesFull, 5, 10, 3);
  const macdPrefix = indicators.macd(closesPrefix, 5, 10, 3);
  comparePrefix('macd.dif', macdFull.dif, macdPrefix.dif);
  comparePrefix('macd.hist', macdFull.hist, macdPrefix.hist);
});

test('accessibility preferences: defaults and normalization of invalid stored values', () => {
  assert.equal(a11y.A11Y_STORAGE_KEY, 'tg.a11y.v1');
  assert.deepEqual(a11y.DEFAULT_A11Y_PREFS, { density: 'comfortable', dirGlyphs: true, reduceMotion: false });
  assert.deepEqual(a11y.normalizeA11yPrefs(null), a11y.DEFAULT_A11Y_PREFS);
  assert.deepEqual(a11y.normalizeA11yPrefs('bad'), a11y.DEFAULT_A11Y_PREFS);
  assert.deepEqual(a11y.normalizeA11yPrefs({ density: 'compact', dirGlyphs: false, reduceMotion: true }), {
    density: 'compact',
    dirGlyphs: false,
    reduceMotion: true,
  });
  assert.deepEqual(a11y.normalizeA11yPrefs({ density: 'cosy', dirGlyphs: 'yes', reduceMotion: 1 }), a11y.DEFAULT_A11Y_PREFS);
  assert.deepEqual(a11y.normalizeA11yPrefs({ dirGlyphs: false }), {
    density: 'comfortable',
    dirGlyphs: false,
    reduceMotion: false,
  });
});

test('glossary and tutorial integrity (72 entries, 8 categories, 22 chapters, no broken doc/related links)', () => {
  assert.equal(glossary.GLOSSARY_ENTRIES.length, 72);
  assert.equal(glossary.GLOSSARY_CATEGORIES.length, 8);
  assert.ok(glossary.GLOSSARY_CATEGORIES.includes('经典金融理论'));
  const ids = new Set(glossary.GLOSSARY_ENTRIES.map((entry) => entry.id));
  assert.equal(ids.size, 72);
  const tutorialDir = path.join(root, 'docs', 'tutorial');
  const slugs = new Set(readdirSync(tutorialDir).filter((name) => name.endsWith('.md')).map((name) => name.slice(0, -3)));
  assert.equal(slugs.size, 22);
  let classicCount = 0;
  for (const entry of glossary.GLOSSARY_ENTRIES) {
    if (entry.category === '经典金融理论') classicCount += 1;
    if (entry.docSlug) assert.ok(slugs.has(entry.docSlug), `${entry.id} -> missing doc ${entry.docSlug}`);
    for (const related of entry.related || []) assert.ok(ids.has(related), `${entry.id} -> missing related ${related}`);
    if (entry.category === '经典金融理论') {
      assert.ok(entry.formula, `${entry.id} missing formula`);
      assert.ok(['10', '11', '12', '13', '14', '15', '16', '17', '18', '19', '20', '21'].some((prefix) => entry.docSlug.startsWith(`${prefix}-`)));
    }
  }
  assert.equal(classicCount, 14);
  const newSlugs = [
    '10-investment-science-cashflow',
    '11-investment-science-utility-portfolio',
    '12-investment-science-capm-apt',
    '13-investment-science-performance',
    '14-investment-science-derivatives',
    '15-investment-science-risk-capstone',
    '16-hull-futures-hedging',
    '17-hull-rates-swaps',
    '18-hull-options-binomial',
    '19-hull-bsm-greeks',
    '20-hull-volatility-strategies',
    '21-hull-credit-risk-var',
  ];
  for (const slug of newSlugs) {
    assert.ok(slugs.has(slug), `missing classic chapter ${slug}`);
    const text = readFileSync(path.join(tutorialDir, `${slug}.md`), 'utf-8');
    assert.match(text, /^---\ntitle: .+\norder: \d+\nsummary: .+\ncategory: .+\n---/m);
    for (const heading of ['## 学习目标', '## 核心概念', '## 在软件里动手', '## 常见误区', '## 自测题', '### 参考答案', '## 下一步']) {
      assert.ok(text.includes(heading), `${slug} missing ${heading}`);
    }
  }
  for (const slug of slugs) {
    const text = readFileSync(path.join(tutorialDir, `${slug}.md`), 'utf-8');
    assert.ok(text.includes('## 自测题') && text.includes('### 参考答案'), `${slug} missing quiz structure`);
    assert.ok(existsSync(path.join(tutorialDir, `${slug}.md`)));
  }
});


test('AI glossary index stays in sync with src/lib/glossary.ts', () => {
  const index = JSON.parse(
    readFileSync(path.join(root, 'backend', 'tradegame_backend', 'ai', 'glossary_index.json'), 'utf-8'),
  );
  const glossaryIds = glossary.GLOSSARY_ENTRIES.map((entry) => entry.id).sort();
  const indexIds = index.entries.map((entry) => entry.id).sort();
  assert.equal(index.count, glossary.GLOSSARY_ENTRIES.length);
  assert.deepEqual(indexIds, glossaryIds);
  assert.deepEqual(index.categories, [...glossary.GLOSSARY_CATEGORIES]);
  for (const entry of index.entries) {
    assert.ok(entry.term && entry.short && entry.category, `AI glossary ${entry.id} missing fields`);
  }
});
