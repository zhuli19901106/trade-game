/**
 * Build the Windows NSIS installer for Trade Game (PLT-001/002).
 *
 * Pipeline:
 *   1. Compile the React frontend (Vite -> dist/)
 *   2. Freeze the Python backend (PyInstaller -> build/pack/backend)
 *   3. Stage ONLY compiled runtime files (dist/, electron glue, icons, docs data)
 *   4. Package with electron-builder into release/TradeGame-Setup-<version>.exe
 *
 * Red line: no raw application source (src/, backend/*.py, tests, scripts,
 * sourcemaps, tsconfig, etc.) is placed in the staged app directory or the
 * installed artifact. The source guard below fails the build if it happens.
 */
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const packDir = path.join(root, 'build', 'pack');
const stageApp = path.join(packDir, 'app');
const stageExtra = path.join(packDir, 'extra');
const releaseDir = path.join(root, 'release');

const FORBIDDEN_APP_ENTRIES = new Set([
  'src',
  'backend',
  'tests',
  'scripts',
  'docs',
  'data',
  'node_modules',
  '.git',
  '.venv',
  'tsconfig.json',
  'vite.config.ts',
  'package-lock.json',
]);
const FORBIDDEN_APP_SUFFIXES = new Set([
  '.ts',
  '.tsx',
  '.map',
  '.py',
  '.pyc',
  '.pyx',
  '.pxd',
  '.h',
  '.cc',
  '.cpp',
]);

function log(message) {
  process.stdout.write(`[build-installer] ${message}\n`);
}

function run(command, args, options = {}) {
  log(`$ ${command} ${args.join(' ')}`);
  const result = spawnSync(command, args, {
    cwd: options.cwd || root,
    stdio: 'inherit',
    env: { ...process.env, ...(options.env || {}) },
    shell: options.shell === true,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`${command} exited with code ${result.status}`);
  }
}

function copyDir(source, target) {
  fs.mkdirSync(target, { recursive: true });
  for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
    const from = path.join(source, entry.name);
    const to = path.join(target, entry.name);
    if (entry.isDirectory()) copyDir(from, to);
    else fs.copyFileSync(from, to);
  }
}

function readRootPackage() {
  return JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf-8'));
}

function stageApplication(pkg) {
  fs.rmSync(stageApp, { recursive: true, force: true });
  fs.rmSync(stageExtra, { recursive: true, force: true });
  fs.mkdirSync(path.join(stageApp, 'electron'), { recursive: true });
  fs.mkdirSync(path.join(stageApp, 'build'), { recursive: true });
  fs.mkdirSync(path.join(stageExtra, 'docs', 'tutorial'), { recursive: true });

  const distDir = path.join(root, 'dist');
  if (!fs.existsSync(path.join(distDir, 'index.html'))) {
    throw new Error('dist/index.html 不存在，请先执行前端构建');
  }
  copyDir(distDir, path.join(stageApp, 'dist'));

  for (const file of ['main.cjs', 'preload.cjs']) {
    const source = path.join(root, 'electron', file);
    if (!fs.existsSync(source)) throw new Error(`缺少 Electron 运行时文件：electron/${file}`);
    fs.copyFileSync(source, path.join(stageApp, 'electron', file));
  }
  for (const icon of ['icon.ico', 'icon.png']) {
    const source = path.join(root, 'build', icon);
    if (fs.existsSync(source)) {
      fs.copyFileSync(source, path.join(stageApp, 'build', icon));
    }
  }

  // Minimal runtime package.json: no dependencies/scripts/dev files. Vite has
  // already bundled all renderer dependencies into dist/assets.
  const runtimePackage = {
    name: pkg.name,
    productName: pkg.productName || 'Trade Game',
    version: pkg.version,
    description: pkg.description,
    author: pkg.author || { name: 'Trade Game' },
    private: true,
    main: 'electron/main.cjs',
  };
  fs.writeFileSync(
    path.join(stageApp, 'package.json'),
    JSON.stringify(runtimePackage, null, 2) + '\n',
    'utf-8',
  );

  // Tutorial markdown is runtime content served by /api/docs, not source code.
  copyDir(path.join(root, 'docs', 'tutorial'), path.join(stageExtra, 'docs', 'tutorial'));
}

function findForbiddenInStage(directory) {
  const found = [];
  const walk = (current, relativeBase) => {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      const rel = relativeBase ? path.join(relativeBase, entry.name) : entry.name;
      if (entry.isDirectory()) {
        if (!relativeBase && !['dist', 'electron', 'build'].includes(entry.name)) {
          found.push(rel);
          continue;
        }
        walk(full, rel);
      } else {
        if (!relativeBase && entry.name !== 'package.json') found.push(rel);
        if (FORBIDDEN_APP_SUFFIXES.has(path.extname(entry.name).toLowerCase())) {
          found.push(rel);
        }
      }
    }
  };
  walk(directory, '');
  return found;
}

function assertStagedAppClean() {
  const topLevel = fs.readdirSync(stageApp).sort();
  log(`staged app top-level: ${topLevel.join(', ')}`);
  const allowedTop = new Set(['build', 'dist', 'electron', 'package.json']);
  const unexpectedTop = topLevel.filter((name) => !allowedTop.has(name) || FORBIDDEN_APP_ENTRIES.has(name));
  if (unexpectedTop.length > 0) {
    throw new Error(`暂存目录出现未允许的顶层文件：${unexpectedTop.join(', ')}`);
  }
  const forbidden = findForbiddenInStage(stageApp);
  if (forbidden.length > 0) {
    throw new Error(`暂存目录包含裸源码/构建中间文件，已阻止打包：${forbidden.slice(0, 8).join(', ')}`);
  }
  const stagedElectron = fs.readFileSync(path.join(stageApp, 'electron', 'main.cjs'), 'utf-8');
  if (!stagedElectron.includes('snapshotBeforeUpgrade')) {
    throw new Error('Electron 入口尚未包含升级前备份逻辑');
  }
  log('staged app guard passed (compiled frontend + Electron runtime only)');
}

function firstExisting(paths) {
  return paths.find((candidate) => fs.existsSync(candidate));
}

function main() {
  const skipUi = process.argv.includes('--skip-ui');
  const skipBackend = process.argv.includes('--skip-backend');
  const skipInstaller = process.argv.includes('--stage-only');
  const pkg = readRootPackage();
  log(`Trade Game v${pkg.version} packaging`);

  if (!skipUi) {
    if (process.platform === 'win32') {
      run(process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', 'npm run build:ui']);
    } else {
      run('npm', ['run', 'build:ui']);
    }
  }

  // Keep the backend AI glossary index in sync with src/lib/glossary.ts.
  run(process.execPath, [path.join(root, 'scripts', 'build-ai-glossary.mjs')]);

  stageApplication(pkg);
  assertStagedAppClean();

  if (!skipBackend) {
    run(process.execPath, [path.join(root, 'scripts', 'build-backend.cjs')]);
  }
  const backendExe = path.join(packDir, 'backend', 'tradegame-backend', 'tradegame-backend.exe');
  if (!fs.existsSync(backendExe)) {
    throw new Error(`缺少已构建的后端：${backendExe}（请先运行 npm run build:backend）`);
  }

  if (skipInstaller) {
    log('stage-only completed');
    return;
  }

  fs.rmSync(releaseDir, { recursive: true, force: true });
  const cli = firstExisting([
    path.join(root, 'node_modules', 'electron-builder', 'cli.js'),
    path.join(root, 'node_modules', '.bin', 'electron-builder'),
  ]);
  if (!cli) throw new Error('未找到 electron-builder，请先运行 npm install');
  // electron-builder downloads NSIS/winCodeSign (and Electron on a cold cache)
  // from GitHub; use the npmmirror binary mirror by default when unreachable,
  // while still allowing explicit overrides from the environment.
  run(process.execPath, [cli, '--win', 'nsis', '--config', 'electron-builder.config.cjs'], {
    env: {
      ELECTRON_BUILDER_BINARIES_MIRROR:
        process.env.ELECTRON_BUILDER_BINARIES_MIRROR ||
        'https://npmmirror.com/mirrors/electron-builder-binaries/',
      ELECTRON_MIRROR:
        process.env.ELECTRON_MIRROR || 'https://npmmirror.com/mirrors/electron/',
    },
  });

  const artifact = path.join(releaseDir, `TradeGame-Setup-${pkg.version}.exe`);
  if (!fs.existsSync(artifact)) {
    throw new Error(`未生成预期安装包：${artifact}`);
  }
  const sizeMb = (fs.statSync(artifact).size / 1024 / 1024).toFixed(1);
  log(`installer ready: ${path.relative(root, artifact)} (${sizeMb} MB)`);
}

main();
