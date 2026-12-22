/**
 * electron-builder configuration for Trade Game (Windows NSIS installer).
 *
 * The app directory is the staging folder created by scripts/build-installer.cjs:
 * only compiled frontend output (dist/), Electron runtime glue and icons are
 * packaged into app.asar. Backend and tutorial docs are extraResources.
 *
 * Installer update behavior: electron-builder's NSIS assisted installer checks
 * the registry for an existing installation; when present it runs in update
 * mode (skips the directory page, reuses the install location) and keeps user
 * data because Trade Game stores its data under %APPDATA%/TradeGame (not in
 * the install directory) and deleteAppDataOnUninstall is false.
 */
module.exports = {
  appId: 'com.tradegame.lab',
  productName: 'Trade Game',
  copyright: 'Trade Game',
  directories: {
    app: 'build/pack/app',
    output: 'release',
    buildResources: 'build',
  },
  files: ['**/*'],
  asar: true,
  // All renderer dependencies are already bundled by Vite. Returning false from
  // beforeBuild marks node_modules as handled externally so electron-builder
  // does not copy the project's production node_modules into app.asar.
  beforeBuild: async () => false,
  compression: 'normal',
  extraResources: [
    {
      from: 'build/pack/backend/tradegame-backend',
      to: 'backend',
    },
    {
      from: 'build/pack/extra/docs/tutorial',
      to: 'docs/tutorial',
    },
  ],
  win: {
    target: [{ target: 'nsis', arch: ['x64'] }],
    icon: 'build/icon.ico',
    artifactName: 'TradeGame-Setup-${version}.${ext}',
    requestedExecutionLevel: 'asInvoker',
  },
  nsis: {
    oneClick: false,
    perMachine: false,
    allowElevation: true,
    allowToChangeInstallationDirectory: true,
    createDesktopShortcut: true,
    createStartMenuShortcut: true,
    shortcutName: 'Trade Game',
    uninstallDisplayName: 'Trade Game',
    deleteAppDataOnUninstall: false,
    runAfterFinish: true,
    installerIcon: 'build/icon.ico',
    uninstallerIcon: 'build/icon.ico',
    installerHeaderIcon: 'build/icon.ico',
  },
};
