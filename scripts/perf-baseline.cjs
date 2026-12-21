#!/usr/bin/env node
/**
 * Local performance baseline capture (PLT-004).
 *
 * Zero-dependency: connects to an already-running Electron started with
 * --remote-debugging-port=9333 (same prerequisite as smoke-electron.cjs),
 * reads window.__tradegamePerf.snapshot() and GET /api/system/performance,
 * and prints a JSON report. Read-only; does not click or persist anything.
 *
 * Usage:
 *   npx electron --remote-debugging-port=9333 .
 *   npm run perf:baseline
 *   node scripts/perf-baseline.cjs --port 9333 --routes 20
 */

const DEFAULT_PORT = 9333;

function parseArgs(argv) {
  const options = { port: DEFAULT_PORT, routes: 20 };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--port' && argv[i + 1]) {
      options.port = Number(argv[i + 1]);
      i += 1;
    } else if (arg === '--routes' && argv[i + 1]) {
      options.routes = Number(argv[i + 1]);
      i += 1;
    }
  }
  return options;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function getTarget(port) {
  const base = `http://127.0.0.1:${port}`;
  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      const response = await fetch(`${base}/json/list`);
      if (response.ok) {
        const tabs = await response.json();
        const page = tabs.find((item) => item.type === 'page' && String(item.url || '').startsWith('file:'));
        if (page && page.webSocketDebuggerUrl) return page;
      }
    } catch {
      // retry
    }
    await sleep(500);
  }
  throw new Error(`无法连接 Electron CDP（http://127.0.0.1:${port}）；请先以 --remote-debugging-port=${port} 启动应用。`);
}

function evaluateOverCdp(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(wsUrl);
    let nextId = 1;
    const pending = new Map();
    const timer = setTimeout(() => {
      try {
        socket.close();
      } catch {
        // ignore
      }
      reject(new Error('CDP 评估超时（20s）'));
    }, 20000);
    const finish = (fn, value) => {
      clearTimeout(timer);
      try {
        socket.close();
      } catch {
        // ignore
      }
      fn(value);
    };
    socket.addEventListener('open', () => {
      const id = nextId;
      nextId += 1;
      pending.set(id, { resolve, reject });
      socket.send(
        JSON.stringify({
          id,
          method: 'Runtime.evaluate',
          params: { expression, awaitPromise: true, returnByValue: true },
        }),
      );
    });
    socket.addEventListener('message', (event) => {
      let message;
      try {
        message = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (!message.id || !pending.has(message.id)) return;
      const entry = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) {
        finish(entry.reject, new Error(String(message.error.message || 'CDP error')));
        return;
      }
      const result = message.result && message.result.result;
      if (message.result && message.result.exceptionDetails) {
        finish(entry.reject, new Error(`页面脚本异常：${JSON.stringify(message.result.exceptionDetails).slice(0, 200)}`));
        return;
      }
      finish(entry.resolve, result ? result.value : undefined);
    });
    socket.addEventListener('error', () => {
      finish(reject, new Error('CDP WebSocket 连接失败'));
    });
  });
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const target = await getTarget(options.port);
  const routes = Number.isFinite(options.routes) && options.routes > 0 ? Math.trunc(options.routes) : 20;
  const expression = `(async () => {
    const base = window.tradegame && window.tradegame.apiBaseUrl;
    const frontend = window.__tradegamePerf && typeof window.__tradegamePerf.snapshot === 'function'
      ? window.__tradegamePerf.snapshot()
      : null;
    let backend = null;
    let error = null;
    if (base) {
      try {
        const response = await fetch(base + '/api/system/performance?routes=${routes}');
        if (!response.ok) throw new Error('HTTP ' + response.status);
        backend = await response.json();
      } catch (err) {
        error = String(err);
      }
    } else {
      error = 'apiBaseUrl unavailable';
    }
    return { captured_at: new Date().toISOString(), api_base: base || null, frontend, backend, error };
  })()`;
  const result = await evaluateOverCdp(target.webSocketDebuggerUrl, expression);
  const frontend = result.frontend;
  const backend = result.backend;
  const report = {
    ok: Boolean(frontend && backend && !result.error),
    captured_at: result.captured_at,
    cold_or_session: {
      note: '以下为当前已启动会话的采样；冷启动（进程→首个 API 响应）需在重启 Electron 后重新计时。',
      first_api_response_ms: frontend ? frontend.marks.first_api_response_ms : null,
      app_mounted_ms: frontend ? frontend.marks.app_mounted_ms : null,
      first_contentful_paint_ms: frontend ? frontend.paint.first_contentful_paint_ms : null,
      dom_content_loaded_ms: frontend ? (frontend.navigation ? frontend.navigation.dom_content_loaded_ms : null) : null,
      load_ms: frontend ? (frontend.navigation ? frontend.navigation.load_ms : null) : null,
      boot_seconds: backend ? backend.runtime.boot_seconds : null,
    },
    frontend,
    backend: backend
      ? {
          format: backend.format,
          version: backend.version,
          generated_at: backend.generated_at,
          runtime: backend.runtime,
          requests: backend.requests,
          notes: backend.notes,
        }
      : null,
    error: result.error,
  };
  console.log(JSON.stringify(report, null, 2));
  if (!report.ok) process.exitCode = 1;
}

main().catch((err) => {
  console.error(String(err && err.message ? err.message : err));
  process.exitCode = 1;
});
