/**
 * Build the frozen Python backend for the packaged desktop app (PLT-001).
 *
 * Output: build/pack/backend/tradegame-backend/tradegame-backend.exe (+ _internal)
 * The artifact contains compiled Python bytecode and native libraries only;
 * raw .py/C/Cython source files are rejected as a packaging guardrail.
 */
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const packDir = path.join(root, 'build', 'pack');
const backendOut = path.join(packDir, 'backend', 'tradegame-backend');
const workDir = path.join(packDir, 'pyinstaller-work');

const FORBIDDEN_SUFFIXES = new Set([
  '.py',
  '.pyw',
  '.pyx',
  '.pxd',
  '.pxi',
  '.c',
  '.cc',
  '.cpp',
  '.h',
  '.hpp',
]);

function log(message) {
  process.stdout.write(`[build-backend] ${message}\n`);
}

function run(command, args, options = {}) {
  log(`$ ${command} ${args.join(' ')}`);
  const result = spawnSync(command, args, {
    cwd: options.cwd || root,
    stdio: 'inherit',
    env: process.env,
    shell: options.shell === true,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`${command} exited with code ${result.status}`);
  }
}

function findForbiddenFiles(directory) {
  const found = [];
  const stack = [directory];
  while (stack.length > 0) {
    const current = stack.pop();
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        stack.push(full);
      } else if (FORBIDDEN_SUFFIXES.has(path.extname(entry.name).toLowerCase())) {
        found.push(path.relative(root, full));
      }
    }
  }
  return found;
}

function main() {
  fs.rmSync(path.join(packDir, 'backend'), { recursive: true, force: true });
  fs.rmSync(workDir, { recursive: true, force: true });
  fs.mkdirSync(path.join(packDir, 'backend'), { recursive: true });

  run(
    process.platform === 'win32' ? 'uv.exe' : 'uv',
    [
      'run',
      '--directory',
      'backend',
      '--group',
      'packaging',
      'pyinstaller',
      '--noconfirm',
      '--clean',
      '--distpath',
      '../build/pack/backend',
      '--workpath',
      '../build/pack/pyinstaller-work',
      'packaging/tradegame_backend.spec',
    ],
  );

  const exeName = process.platform === 'win32' ? 'tradegame-backend.exe' : 'tradegame-backend';
  const exePath = path.join(backendOut, exeName);
  if (!fs.existsSync(exePath)) {
    throw new Error(`PyInstaller output missing: ${exePath}`);
  }

  const forbidden = findForbiddenFiles(backendOut);
  if (forbidden.length > 0) {
    throw new Error(
      `打包产物包含疑似裸源码文件，已阻止继续：${forbidden.slice(0, 8).join(', ')}${
        forbidden.length > 8 ? ` 等 ${forbidden.length} 个` : ''
      }`,
    );
  }

  let fileCount = 0;
  let totalBytes = 0;
  const stack = [backendOut];
  while (stack.length > 0) {
    const current = stack.pop();
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) stack.push(full);
      else {
        fileCount += 1;
        totalBytes += fs.statSync(full).size;
      }
    }
  }
  log(
    `backend ready: ${path.relative(root, exePath)} (${fileCount} files, ${(
      totalBytes /
      1024 /
      1024
    ).toFixed(1)} MB, no raw source files)`,
  );
}

main();
