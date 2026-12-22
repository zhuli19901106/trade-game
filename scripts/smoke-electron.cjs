#!/usr/bin/env node
/**
 * Read-only Electron smoke test over the Chrome DevTools Protocol.
 *
 * Prerequisites:
 *   1. Start the desktop app with a debugging port:
 *        npx electron --remote-debugging-port=9333 .
 *   2. In another terminal:
 *        npm run smoke:electron
 *      or: node scripts/smoke-electron.cjs --port 9333
 *
 * No npm packages are required (uses Node 22+ built-in fetch/WebSocket).
 * The script only navigates between hash routes and reads the DOM; it does not
 * click write actions or modify local data. Exits non-zero on route failures,
 * console/page errors or HTTP >= 400 responses.
 */

const port = (() => {
  const index = process.argv.indexOf('--port');
  return index >= 0 && process.argv[index + 1] ? process.argv[index + 1] : '9333';
})();
const base = `http://127.0.0.1:${port}`;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const ROUTES = [
  {
    hash: '#/',
    expect: '态势全景 page + active nav 全景',
    wait: 1700,
    check: `(() => {
      const active = document.querySelector('.sidebar-nav .nav-item.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: !!document.querySelector('.situation-page') && active.includes('全景'), active };
    })()`,
  },
  {
    hash: '#/market/sh.600519',
    expect: 'K line detail tab for sh.600519',
    wait: 2000,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab.includes('K 线') && !!document.querySelector('.chart-panel'), tab, hash: location.hash };
    })()`,
  },
  {
    hash: '#/market/sh.600519?tab=tape',
    expect: 'tape panel (分时盘口)',
    wait: 1700,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '分时盘口' && !!document.querySelector('.tape-intraday'), tab };
    })()`,
  },
  {
    hash: '#/market/sh.600519?tab=disclosures',
    expect: 'disclosures panel (资讯公告)',
    wait: 1700,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '资讯公告' && !!document.querySelector('.disclosure-main'), tab };
    })()`,
  },
  {
    hash: '#/market/sh.600519?tab=fundflow',
    expect: 'fund flow panel (资金流向)',
    wait: 1700,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '资金流向' && document.body.innerText.includes('主力净流入'), tab };
    })()`,
  },
  {
    hash: '#/market/sh.600519?tab=fundamentals',
    expect: 'fundamentals panel (基本面)',
    wait: 1800,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '基本面' && document.body.innerText.includes('主要财务指标'), tab };
    })()`,
  },
  {
    hash: '#/funds',
    expect: 'funds comparison page + deep research panel (风格箱/经理与规模历史/同类对比/星级解释)',
    wait: 6500,
    check: `(() => {
      const active = document.querySelector('.sidebar-nav .nav-item.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      const text = document.body.innerText;
      const research = !!document.querySelector('.fund-research-panel');
      const searchBox = !!document.querySelector('.fund-search-input input');
      const compareInputs = document.querySelectorAll('.fund-table .compare-check-cell input[type=checkbox]').length;
      const compareBar = !!document.querySelector('.fund-compare-bar');
      return {
        ok: active.includes('基金') && text.includes('基金对比表') && research && searchBox && compareBar && compareInputs >= 10 && text.includes('简化风格箱') && text.includes('经理与规模历史') && text.includes('基金经理变动一览') && text.includes('同类对比') && text.includes('教学星级解释'),
        active, research, searchBox, compareInputs,
      };
    })()`,
  },
  {
    hash: '#/market/sh.510300?tab=etf',
    expect: 'ETF profile panel (折溢价 / 跟踪误差 / 费率 / 前十大持仓)',
    wait: 4500,
    check: `(() => {
      const tab = document.querySelector('.detail-tab.active')?.textContent.replace(/\s+/g, ' ').trim() || '';
      const panel = document.querySelector('.etf-panel');
      const text = document.body.innerText;
      return {
        ok: tab === 'ETF 资料' && !!panel && text.includes('折溢价与净值') && text.includes('跟踪指数与跟踪误差') && text.includes('前十大持仓') && document.querySelectorAll('.detail-tab').length >= 4,
        tab,
      };
    })()`,
  },
  {
    hash: '#/lab',
    expect: 'research lab default page',
    wait: 2200,
    check: `(() => {
      const active = document.querySelector('.sidebar-nav .nav-item.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: active.includes('实验室') && !!document.querySelector('.lab-config'), active };
    })()`,
  },
  {
    hash: '#/backtest',
    expect: 'dual moving-average backtest page',
    wait: 1600,
    check: `(() => {
      const active = document.querySelector('.sidebar-nav .nav-item.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: active.includes('策略回测') && document.body.innerText.includes('双均线'), active };
    })()`,
  },
  {
    hash: '#/daily',
    expect: 'daily review tab',
    wait: 2200,
    check: `(() => {
      const tab = document.querySelector('.daily-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: !!document.querySelector('.daily-page') && tab === '每日复盘', tab };
    })()`,
  },
  {
    hash: '#/daily?tab=alerts',
    expect: 'daily alerts center tab',
    wait: 2000,
    check: `(() => {
      const tab = document.querySelector('.daily-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '预警中心' && !!document.querySelector('.alerts-center'), tab };
    })()`,
  },
  {
    hash: '#/daily?tab=screener',
    expect: 'daily screener tab',
    wait: 1800,
    check: `(() => {
      const tab = document.querySelector('.daily-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '条件选股' && !!document.querySelector('.screener-center'), tab };
    })()`,
  },
  {
    hash: '#/daily?tab=journal',
    expect: 'daily decision journal tab',
    wait: 1800,
    check: `(() => {
      const tab = document.querySelector('.daily-tab.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      return { ok: tab === '决策日志' && !!document.querySelector('.journal-center'), tab };
    })()`,
  },
  {
    hash: '#/learn',
    expect: 'learning center: 22 chapters, 2 classic book tracks, 72 glossary entries',
    wait: 2200,
    check: `(() => {
      const stats = [...document.querySelectorAll('.learn-stat')].map((x) => x.textContent.replace(/\\s+/g, ' ').trim());
      const tracks = document.querySelectorAll('.learn-book-track').length;
      const cards = document.querySelectorAll('.learn-chapter-card').length;
      return {
        ok: tracks === 2 && cards === 22 && stats.some((s) => s.includes('22')) && stats.some((s) => s.includes('72')),
        tracks, cards, stats,
      };
    })()`,
  },
  {
    hash: '#/learn/10-investment-science-cashflow',
    expect: 'Investment Science 01 chapter with self-test',
    wait: 1800,
    check: `(() => {
      const items = document.querySelectorAll('.learn-quiz-item').length;
      return {
        ok: items === 5 && document.body.innerText.includes('久期') && document.body.innerText.includes('到期收益率'),
        items,
      };
    })()`,
  },
  {
    hash: '#/learn/19-hull-bsm-greeks',
    expect: 'Hull 04 BSM / Greeks chapter with self-test',
    wait: 1800,
    check: `(() => {
      const items = document.querySelectorAll('.learn-quiz-item').length;
      const text = document.body.innerText;
      return { ok: items === 5 && text.includes('Black-Scholes-Merton') && text.includes('Delta'), items };
    })()`,
  },
  {
    hash: '#/learn/glossary',
    expect: 'glossary: 72 entries and 8 category chips incl 经典金融理论',
    wait: 1800,
    check: `(() => {
      const cards = document.querySelectorAll('.glossary-card').length;
      const chips = [...document.querySelectorAll('.glossary-toolbar .chip-row .chip')].map((x) => x.textContent.trim());
      return { ok: cards === 72 && chips.includes('经典金融理论') && chips.length === 9, cards, chips };
    })()`,
  },
  {
    hash: '#/learn/glossary/black-scholes-merton',
    expect: 'glossary entry with link to Hull chapter',
    wait: 1600,
    check: `(() => {
      const focus = document.querySelector('.glossary-card.is-focus');
      return {
        ok: !!focus && focus.textContent.includes('Black-Scholes-Merton') && focus.textContent.includes('延伸阅读'),
        term: focus?.querySelector('h2')?.textContent.trim() || '',
      };
    })()`,
  },
  {
    hash: '#/assistant',
    expect: 'AI assistant page (sessions, welcome/composer, tools & skills entry)',
    wait: 2200,
    check: `(() => {
      const active = document.querySelector('.sidebar-nav .nav-item.active')?.textContent.replace(/\\s+/g, ' ').trim() || '';
      const text = document.body.innerText;
      return {
        ok: active.includes('AI 助手') && !!document.querySelector('.assistant-page') && !!document.querySelector('.ai-session-panel') && !!document.querySelector('.ai-composer textarea') && text.includes('AI 助手') && text.includes('模型与技能'),
        active,
      };
    })()`,
  },
  {
    hash: '#/settings',
    expect: 'settings: backup panel, diagnostics panel, performance panel, a11y panel, 11 provider rows',
    wait: 2200,
    check: `(() => {
      const rows = document.querySelectorAll('.provider-row').length;
      return {
        ok: !!document.querySelector('.backup-panel') && !!document.querySelector('.diagnostics-panel') && !!document.querySelector('.performance-panel') && !!document.querySelector('.a11y-panel') && rows === 11,
        rows,
        diagnostics: !!document.querySelector('.diagnostics-panel'),
        performance: !!document.querySelector('.performance-panel'),
        a11y: !!document.querySelector('.a11y-panel'),
      };
    })()`,
  },
];

async function getTarget() {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      const response = await fetch(`${base}/json/list`);
      if (response.ok) {
        const tabs = await response.json();
        const page = tabs.find((item) => item.type === 'page' && String(item.url || '').startsWith('file:'));
        if (page && page.webSocketDebuggerUrl) return page;
      }
    } catch {
      /* Electron may still be starting */
    }
    await sleep(700);
  }
  return null;
}

async function main() {
  const target = await getTarget();
  if (!target) {
    console.error(`Could not find an Electron page on port ${port}. Start it with: npx electron --remote-debugging-port=${port} .`);
    process.exitCode = 2;
    return;
  }

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('WebSocket open timeout')), 10000);
    ws.addEventListener('open', () => {
      clearTimeout(timer);
      resolve();
    });
    ws.addEventListener('error', () => {
      clearTimeout(timer);
      reject(new Error('WebSocket connection failed'));
    });
  });

  let sequence = 0;
  const pending = new Map();
  const runtimeErrors = [];
  const networkErrors = [];
  const consoleErrors = [];

  ws.addEventListener('message', (event) => {
    let message;
    try {
      message = JSON.parse(String(event.data));
    } catch {
      return;
    }
    if (message.id && pending.has(message.id)) {
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) reject(new Error(message.error.message || 'CDP error'));
      else resolve(message.result);
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      const detail = message.params?.exceptionDetails;
      runtimeErrors.push(`${detail?.text || 'exception'}: ${detail?.exception?.description || ''}`.slice(0, 240));
    } else if (message.method === 'Runtime.consoleAPICalled' && message.params?.type === 'error') {
      const text = (message.params.args || []).map((arg) => arg.value ?? arg.description ?? '').join(' ');
      consoleErrors.push(text.slice(0, 240));
    } else if (message.method === 'Log.entryAdded' && message.params?.entry?.level === 'error') {
      consoleErrors.push(String(message.params.entry.text || '').slice(0, 240));
    } else if (message.method === 'Network.responseReceived') {
      const response = message.params?.response;
      if (response && response.status >= 400) {
        networkErrors.push(`${response.status} ${String(response.url || '').slice(0, 160)}`);
      }
    }
  });

  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      sequence += 1;
      const id = sequence;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });

  const evaluate = async (expression) => {
    const result = await send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (result.exceptionDetails) {
      throw new Error(result.exceptionDetails.text || 'evaluate failed');
    }
    return result.result?.value;
  };

  await send('Runtime.enable');
  await send('Page.enable');
  await send('Network.enable');
  await send('Log.enable');

  const results = [];
  const failures = [];

  for (const route of ROUTES) {
    try {
      await evaluate(`(() => {
        const target = ${JSON.stringify(route.hash)};
        if (location.hash === target) window.dispatchEvent(new HashChangeEvent('hashchange'));
        else location.hash = target;
        return location.hash;
      })()`);
      await sleep(route.wait || 1500);
      const actual = await evaluate(route.check);
      const ok = Boolean(actual && actual.ok);
      results.push({ hash: route.hash, ok, expect: route.expect, actual });
      if (!ok) failures.push({ hash: route.hash, expect: route.expect, actual });
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      failures.push({ hash: route.hash, expect: route.expect, error: message });
      results.push({ hash: route.hash, ok: false, error: message });
    }
  }

  await sleep(500);
  const unique = (items) => [...new Set(items)];
  const report = {
    ok: failures.length === 0 && runtimeErrors.length === 0 && consoleErrors.length === 0 && networkErrors.length === 0,
    port,
    checkedAt: new Date().toISOString(),
    routeCount: ROUTES.length,
    passed: results.filter((item) => item.ok).length,
    failed: failures,
    runtimeErrors: unique(runtimeErrors),
    consoleErrors: unique(consoleErrors),
    networkErrors: unique(networkErrors),
    routes: results,
  };
  console.log(JSON.stringify(report, null, 2));
  ws.close();
  if (!report.ok) process.exitCode = 1;
}

main().catch((error) => {
  console.error(error instanceof Error ? error.stack || error.message : String(error));
  process.exitCode = 1;
});
