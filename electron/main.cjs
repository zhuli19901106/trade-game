const { app, BrowserWindow, dialog, shell } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');

const repoRoot = path.resolve(__dirname, '..');
const appRoot = app.isPackaged ? app.getAppPath() : repoRoot;
const isDev = !app.isPackaged && Boolean(process.env.VITE_DEV_SERVER_URL);

// Packaged builds keep learner data/config in a stable, version-independent
// AppData directory so NSIS upgrades never wipe or relocate user data.
if (app.isPackaged) {
  app.setPath('userData', path.join(app.getPath('appData'), 'TradeGame'));
}

const WINDOW_BG = '#0a0f17';

let mainWindow = null;
let backendProcess = null;
let backendUrl = '';
let backendLogs = [];
let stopping = false;

function rememberLog(chunk, prefix) {
  const text = String(chunk || '');
  if (!text.trim()) return;
  process.stdout.write(`[${prefix}] ${text}`);
  backendLogs.push(text);
  if (backendLogs.length > 60) backendLogs = backendLogs.slice(-60);
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      const port = typeof address === 'object' && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

async function waitForHealth(url, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let lastError = 'timeout';
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${url}/api/health`, {
        signal: AbortSignal.timeout(1500),
      });
      if (response.ok) return true;
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error(`Backend did not become ready: ${lastError}`);
}

function resolveDataDir() {
  if (app.isPackaged) {
    return path.join(app.getPath('userData'), 'data');
  }
  return path.join(repoRoot, 'data');
}

function resolveDocsDir() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'docs', 'tutorial');
  }
  return path.join(repoRoot, 'docs', 'tutorial');
}

function safeVersionLabel(value) {
  return String(value || 'unknown').replace(/[^0-9A-Za-z._-]/g, '_');
}

async function snapshotBeforeUpgrade(backendUrl) {
  if (!app.isPackaged) return;
  const dataDir = resolveDataDir();
  const metaPath = path.join(dataDir, 'app_version.json');
  const currentVersion = app.getVersion();
  let previous = null;
  try {
    if (fs.existsSync(metaPath)) {
      previous = JSON.parse(fs.readFileSync(metaPath, 'utf-8'));
    }
  } catch {
    previous = null;
  }
  const previousVersion = previous && previous.version ? String(previous.version) : null;
  if (previousVersion === currentVersion) return;

  const hasExistingData =
    fs.existsSync(path.join(dataDir, 'watchlist.json')) ||
    fs.existsSync(path.join(dataDir, 'daily')) ||
    fs.existsSync(path.join(dataDir, 'funds')) ||
    fs.existsSync(path.join(dataDir, 'research'));
  if (previousVersion || hasExistingData) {
    try {
      const response = await fetch(`${backendUrl}/api/daily/backup/export`, {
        signal: AbortSignal.timeout(10000),
      });
      if (response.ok) {
        const payload = await response.json();
        const backupDir = path.join(app.getPath('userData'), 'backups');
        fs.mkdirSync(backupDir, { recursive: true });
        const stamp = new Date()
          .toISOString()
          .replace(/[-:]/g, '')
          .replace('T', '-')
          .slice(0, 15);
        const filename = `pre-upgrade-${safeVersionLabel(previousVersion)}-to-${safeVersionLabel(
          currentVersion,
        )}-${stamp}.json`;
        const target = path.join(backupDir, filename);
        const temp = `${target}.tmp`;
        fs.writeFileSync(temp, String(payload.content || ''), 'utf-8');
        fs.renameSync(temp, target);
        rememberLog(`Pre-upgrade backup saved: ${target}
`, 'app');
      } else {
        rememberLog(`Pre-upgrade backup skipped: HTTP ${response.status}
`, 'app');
      }
    } catch (error) {
      // Backup is best-effort and must never block app startup.
      rememberLog(
        `Pre-upgrade backup failed: ${error instanceof Error ? error.message : String(error)}
`,
        'app',
      );
    }
  }

  try {
    fs.mkdirSync(dataDir, { recursive: true });
    fs.writeFileSync(
      metaPath,
      JSON.stringify(
        {
          version: currentVersion,
          schema_version: 1,
          updated_at: new Date().toISOString(),
        },
        null,
        2,
      ),
      'utf-8',
    );
  } catch (error) {
    rememberLog(
      `Could not write app_version.json: ${error instanceof Error ? error.message : String(error)}
`,
      'app',
    );
  }
}

async function startBackend() {
  if (process.env.TRADEGAME_BACKEND_URL) {
    backendUrl = process.env.TRADEGAME_BACKEND_URL.replace(/\/$/, '');
    rememberLog(`Reusing external backend at ${backendUrl}\n`, 'backend');
    return backendUrl;
  }

  const port = await getFreePort();
  const dataDir = resolveDataDir();
  fs.mkdirSync(dataDir, { recursive: true });

  const backendDir = app.isPackaged
    ? path.join(process.resourcesPath, 'backend')
    : path.join(repoRoot, 'backend');
  const venvPython = path.join(
    backendDir,
    '.venv',
    process.platform === 'win32' ? 'Scripts\\python.exe' : 'bin/python',
  );
  const packagedBackend = path.join(
    backendDir,
    process.platform === 'win32' ? 'tradegame-backend.exe' : 'tradegame-backend',
  );

  const env = {
    ...process.env,
    TRADEGAME_DATA_DIR: dataDir,
    TRADEGAME_DOCS_DIR: resolveDocsDir(),
    TRADEGAME_APP_VERSION: app.getVersion(),
    TRADEGAME_PROCESS_STARTED_AT: String(Date.now() / 1000),
    TRADEGAME_BACKEND_PORT: String(port),
    PYTHONUNBUFFERED: '1',
    PYTHONIOENCODING: 'utf-8',
  };

  const uvicornArgs = [
    '-m',
    'uvicorn',
    'tradegame_backend.main:app',
    '--host',
    '127.0.0.1',
    '--port',
    String(port),
  ];

  let command;
  let args;
  let cwd;

  if (app.isPackaged) {
    if (!fs.existsSync(packagedBackend)) {
      throw new Error('安装目录缺少后端组件（resources/backend），请重新安装 Trade Game。');
    }
    command = packagedBackend;
    args = [];
    cwd = path.dirname(packagedBackend);
  } else if (fs.existsSync(venvPython)) {
    command = venvPython;
    args = uvicornArgs;
    cwd = backendDir;
  } else {
    // First run before `npm run sync:backend`: let uv create/use the environment.
    command = process.platform === 'win32' ? 'uv.exe' : 'uv';
    args = ['run', '--directory', backendDir, ...uvicornArgs];
    cwd = repoRoot;
  }

  backendUrl = `http://127.0.0.1:${port}`;
  rememberLog(
    `Starting backend: ${command}${args.length ? ` ${args.join(' ')}` : ''}\n`,
    'backend',
  );

  backendProcess = spawn(command, args, {
    cwd,
    env,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  backendProcess.stdout?.on('data', (chunk) => rememberLog(chunk, 'backend'));
  backendProcess.stderr?.on('data', (chunk) => rememberLog(chunk, 'backend'));

  backendProcess.on('error', (error) => {
    rememberLog(`Failed to spawn backend: ${error.message}\n`, 'backend');
  });

  backendProcess.on('exit', (code, signal) => {
    if (!stopping && code !== 0 && code !== null) {
      rememberLog(`Backend exited unexpectedly (code=${code}, signal=${signal})\n`, 'backend');
    }
  });

  try {
    await waitForHealth(backendUrl, 60000);
    await snapshotBeforeUpgrade(backendUrl);
  } catch (error) {
    const details = backendLogs.join('').slice(-4000);
    const message = [
      '后端服务启动失败。',
      '',
      error instanceof Error ? error.message : String(error),
      '',
      app.isPackaged
        ? '请重新安装 Trade Game，或导出诊断日志后反馈问题。'
        : '请先在项目目录执行 `npm run sync:backend` 安装 Python 依赖，然后重试。',
      '',
      details ? `最近日志：\n${details}` : '',
    ].join('\n');
    throw new Error(message);
  }

  return backendUrl;
}

function stopBackend() {
  if (!backendProcess) return;
  const child = backendProcess;
  backendProcess = null;
  if (child.exitCode !== null) return;
  if (process.platform === 'win32' && child.pid) {
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    try {
      child.kill('SIGTERM');
    } catch {
      // ignore
    }
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1160,
    minHeight: 720,
    show: false,
    backgroundColor: WINDOW_BG,
    title: 'Trade Game · 金融实验室',
    icon: path.join(appRoot, 'build', process.platform === 'win32' ? 'icon.ico' : 'icon.png'),
    autoHideMenuBar: true,
    titleBarStyle: 'hidden',
    titleBarOverlay:
      process.platform === 'win32'
        ? { color: '#0b111b', symbolColor: '#94a3b8', height: 36 }
        : undefined,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      additionalArguments: [`--tradegame-api=${backendUrl}`],
    },
  });

  mainWindow.once('ready-to-show', () => {
    mainWindow?.show();
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) {
      void shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, url) => {
    const allowed = isDev
      ? url.startsWith(process.env.VITE_DEV_SERVER_URL || '')
      : url.startsWith('file://');
    if (!allowed) {
      event.preventDefault();
      if (/^https?:\/\//i.test(url)) {
        void shell.openExternal(url);
      }
    }
  });

  if (isDev) {
    void mainWindow.loadURL(process.env.VITE_DEV_SERVER_URL);
  } else {
    void mainWindow.loadFile(path.join(appRoot, 'dist', 'index.html'));
  }
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    app.setAppUserModelId('com.tradegame.lab');
    try {
      await startBackend();
      createWindow();
    } catch (error) {
      dialog.showErrorBox('Trade Game 启动失败', error instanceof Error ? error.message : String(error));
      app.quit();
    }
  });

  app.on('before-quit', () => {
    stopping = true;
    stopBackend();
  });

  app.on('window-all-closed', () => {
    stopping = true;
    stopBackend();
    if (process.platform !== 'darwin') app.quit();
  });

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0 && backendUrl) createWindow();
  });
}
