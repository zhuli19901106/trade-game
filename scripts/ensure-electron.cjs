#!/usr/bin/env node
/**
 * Ensure the Electron runtime binary is present after `npm install`.
 *
 * Electron downloads its runtime lazily or from GitHub in some setups, which
 * can be extremely slow or hang on certain networks. We proactively install it
 * through npmmirror (override with ELECTRON_MIRROR if you prefer another source)
 * and never fail the whole install if the download is unavailable.
 */
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const electronDir = path.resolve(__dirname, '..', 'node_modules', 'electron');
const installScript = path.join(electronDir, 'install.js');

if (!fs.existsSync(installScript)) {
  console.log('[ensure-electron] electron package not found, skipping.');
  process.exit(0);
}

function isInstalled() {
  try {
    const pathTxt = path.join(electronDir, 'path.txt');
    if (!fs.existsSync(pathTxt)) return false;
    const binary = path.join(electronDir, 'dist', fs.readFileSync(pathTxt, 'utf8').trim());
    return fs.existsSync(binary);
  } catch {
    return false;
  }
}

if (isInstalled()) {
  console.log('[ensure-electron] Electron binary already installed.');
  process.exit(0);
}

const mirror =
  process.env.ELECTRON_MIRROR || 'https://npmmirror.com/mirrors/electron/';
console.log(`[ensure-electron] Downloading Electron binary via ${mirror} ...`);

const result = spawnSync(process.execPath, [installScript], {
  stdio: 'inherit',
  env: { ...process.env, ELECTRON_MIRROR: mirror },
});

if (result.status !== 0) {
  console.warn(
    '[ensure-electron] Download failed. Retry manually with:\n' +
      '  $env:ELECTRON_MIRROR="https://npmmirror.com/mirrors/electron/"; node node_modules/electron/install.js',
  );
}
// Never fail `npm install` because of an optional binary download.
process.exit(0);
