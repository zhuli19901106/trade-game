# Trade Game Windows 安装包与升级（PLT-001 / PLT-002，D-071）

> 目标：交付 Windows NSIS 安装向导 exe；安装产物只包含**编译/冻结后的运行时**，不安装裸源码；安装器负责检测已有安装并进入更新模式；用户数据与程序目录分离，升级/卸载不删除。

## 1. 构建命令

前置：Windows x64、Node.js 24+（`npm install` 已执行）、`uv` 可用、能访问 npm 与二进制镜像（脚本默认 `ELECTRON_BUILDER_BINARIES_MIRROR` / `ELECTRON_MIRROR` 指向 npmmirror，可用环境变量覆盖）。

```powershell
# 0) 可选：修改 src/lib/glossary.ts 后同步 AI 词典索引（build:installer 也会自动执行）
npm run build:ai-glossary

# 1) 只构建冻结后端（PyInstaller onedir）
npm run build:backend

# 2) 完整构建：前端编译 -> 后端冻结 -> 暂存校验 -> electron-builder NSIS
npm run build:installer

# 3) 只做前端编译 + 暂存目录校验（调试打包内容）
npm run build:installer:stage
```

输出（均在 `.gitignore` 中忽略）：

| 路径 | 说明 |
|---|---|
| `release/TradeGame-Setup-0.1.0.exe` | 交付的 NSIS 安装向导（约 174 MB，x64，未签名） |
| `release/TradeGame-Setup-0.1.0.exe.blockmap` | electron-builder 生成的块地图（当前不做自动更新，仅随构建产物附带） |
| `release/win-unpacked/` | 免安装解包目录（约 536 MB，用于本地冒烟/排查） |
| `build/pack/app/` | 暂存的应用（仅 `dist/`、`electron/main.cjs`、`electron/preload.cjs`、图标、最小 `package.json`） |
| `build/pack/backend/` | PyInstaller 冻结后端（`.exe` + `_internal/`） |
| `build/pack/extra/docs/tutorial/` | 教程 Markdown 内容资源（另 PyInstaller datas 内含 `tradegame_backend/ai/builtin_skills` 与 `ai/glossary_index.json`） |
| `release/builder-debug.yml` / `latest.yml` | electron-builder 中间元数据 |

版本号只需修改根 `package.json` 的 `version`：暂存 `package.json` 会同步该版本；Electron 通过 `TRADEGAME_APP_VERSION` 环境变量传给后端，`/api/health`、`/api/system/status` 与设置页「应用版本」保持一致。

## 2. 安装产物内容（红线：不含裸源码）

安装目录默认 `%LOCALAPPDATA%\Programs\Trade Game`。`resources/` 下只有：

1. **`app.asar`（约 2.46 MB，13 个条目）**
   - `dist/index.html`、`dist/assets/index-*.js`、`dist/assets/index-*.css`、`dist/icon.png`（Vite 编译压缩，无 sourcemap）
   - `electron/main.cjs`、`electron/preload.cjs`（Electron 运行时入口）
   - `build/icon.ico`、`build/icon.png`、最小 `package.json`（无 `dependencies` / `scripts` / dev 文件）
2. **`backend/`（PyInstaller onedir）**
   - `tradegame-backend.exe` + `_internal/`（Python 字节码 PYZ、`.pyd`、`.dll`、Akshare 运行所需数据文件，以及 AI 助手的 9 个内置 SKILL.md 与 72 条词典索引 `ai/glossary_index.json`）
   - **无 `.py` / `.pyx` / `.pxd` / `.h` / `.cc` 等源码或 C/Cython 头文件**
3. **`docs/tutorial/`**：22 章教程 Markdown（`/api/docs` 运行时内容，不是代码）
4. Electron 运行时（`Trade Game.exe`、`locales/`、`*.pak`、`*.dll` 等）

构建脚本内置两道守卫，失败会直接阻止打包：

- `scripts/build-installer.cjs`：暂存目录顶层只允许 `build/`、`dist/`、`electron/`、`package.json`；扫描 `.ts/.tsx/.map/.py/.pyc/...` 即报错。
- `scripts/build-backend.cjs`：PyInstaller 输出中扫描 `.py/.pyw/.pyx/.pxd/.pxi/.c/.cc/.cpp/.h/.hpp`，出现即报错；`backend/packaging/tradegame_backend.spec` 在建包阶段过滤 `collect_all` 带入的源码/头文件数据。

`electron-builder.config.cjs` 通过 `beforeBuild: async () => false` 告知 electron-builder 已外部处理 `node_modules`，避免把项目生产依赖（React/ECharts 源码与 `.d.ts`/`.map`）复制进 `app.asar`；前端依赖已由 Vite 打进 `dist/assets`。

## 3. 安装器更新逻辑与用户数据

- **安装向导**：electron-builder NSIS，辅助安装（非 one-click），`perMachine: false`（默认当前用户，无需管理员），允许选择安装目录，创建桌面与开始菜单快捷方式，安装完成可勾选启动。
- **检测已安装 → 更新模式**：NSIS 依据注册表卸载键（`HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\<appId GUID>`）判断是否已安装；已安装时跳过目录页、复用原安装目录与安装模式，执行更新安装（安装器文案显示“即将重新安装/升级”）。逻辑全部内置在安装程序中，不依赖服务器或后台服务。
- **用户数据与程序分离**：打包版在 `electron/main.cjs` 启动最早阶段固定 `app.setPath('userData', %APPDATA%\TradeGame)`，后端数据目录为 **`%APPDATA%\TradeGame\data`**。安装、覆盖升级、卸载都不会删除该目录（`deleteAppDataOnUninstall: false`）。设置页显示当前数据目录与版本。
- **升级前自动备份**：打包版启动时读取 `data/app_version.json`（`{version, schema_version:1, updated_at}`）。当检测到旧版本（或存在既有数据但无版本标记）时，后端就绪后调用 `/api/daily/backup/export`，把 v2 备份写入 `%APPDATA%\TradeGame\backups\pre-upgrade-<旧版本>-to-<新版本>-<时间戳>.json`，再写入新版本标记。备份失败只记日志，不阻塞启动。首次启动（无旧版本、无应用数据）不生成备份。
- **单实例**：保留 `app.requestSingleInstanceLock()`，避免更新前后同时运行两个实例；退出时 `taskkill` 清理后端进程树。
- **不做服务器自动更新**：没有自建更新服务器，不启用 electron-updater 在线检查/下载；后续升级方式就是把新 `TradeGame-Setup-x.y.z.exe` 交给用户运行，安装器自动走更新模式。

## 4. 打包后运行路径

- 前端：`file:///<安装目录>/resources/app.asar/dist/index.html`
- 预加载：`resources/app.asar/electron/preload.cjs`
- 后端：Electron 以 `TRADEGAME_BACKEND_PORT=<随机空闲端口>`、`TRADEGAME_DATA_DIR=%APPDATA%\TradeGame\data`、`TRADEGAME_DOCS_DIR=<安装目录>\resources\docs\tutorial`、`TRADEGAME_APP_VERSION=<version>` 启动 `resources/backend/tradegame-backend.exe`；等待 `/api/health` 后创建窗口。
- 开发模式保持不变：`electron/main.cjs` 继续使用仓库 `backend/.venv`（或 `uv run`）与仓库 `data/`。

## 5. 验证记录（2026-12-22）

1. `backend/packaging/tradegame_backend.spec` + `npm run build:backend`：冻结后端启动成功；`/api/health` 200（version 0.1.0）、`/api/system/status` 正常、`/api/funds/overview` 返回 10 只真实基金、`/api/docs` 返回 22 章；产物扫描无 `.py/.pyx/.h` 等源码文件（910 文件 / 175.8 MB，含 AI 助手 9 个内置 SKILL.md、49 工具与 72 条词典索引）。
2. `npm run build:installer`：生成 `release/TradeGame-Setup-0.1.0.exe`（174.5 MB）；`app.asar` 仅 13 个条目（2.46 MB），无 `node_modules`、无 `.ts/.tsx/.map/.py`。
3. 静默安装 `TradeGame-Setup-0.1.0.exe /S`：退出码 0，约 35 s；注册表 `DisplayName=Trade Game`、`DisplayVersion=0.1.0`，安装目录 `%LOCALAPPDATA%\Programs\Trade Game`（536.1 MB / 998 文件）；扫描安装目录源码类扩展名 **0 个**；`resources/backend/tradegame-backend.exe` 与 22 章教程存在。
4. 启动已安装程序（CDP 9336）：窗口加载 `.../Programs/Trade%20Game/resources/app.asar/dist/index.html`；后端 `/api/system/status` 显示 `data_dir=%APPDATA%\TradeGame\data`、`docs_count=22`；设置页备份面板正常；`app_version.json` 写入 `0.1.0`。
5. 更新模式验证：将 `app_version.json` 模拟为 `0.0.9`，再次运行安装包 `/S`（退出码 0，约 46 s）：用户数据文件与自选保持原样；启动更新后的程序后 `app_version.json` 回到 `0.1.0`，`%APPDATA%\TradeGame\backups\pre-upgrade-0.0.9-to-0.1.0-*.json` 生成（format `tradegame-backup` v2，含原自选列表）。
6. 卸载验证：运行 `Uninstall Trade Game.exe /S /currentuser` 后安装目录与卸载注册表键移除，`%APPDATA%\TradeGame\data` 仍保留；测试数据随后已清理。
7. 回归：`pytest` 120 passed、`npm run test:ui` 7/7、`npm run build:ui` 通过、开发模式 `smoke:electron` 21/21（新增 `#/assistant`）。
8. AI 打包验证（2026-12-22）：冻结后端单独启动 `/api/ai/config` 显示 49 tools/9 skills，`/api/ai/skills` 内置 9 个，`/api/mcp` `glossary_search` 返回 4 条；`win-unpacked` 启动 `#/assistant` 后经 Mock OpenAI 完成工具调用+流式回答+来源展示，`data/ai/config.json` 仅含 DPAPI 密文；`app.asar` 仍 13 条目 2.46 MB，安装目录后端 910 文件 175.8 MB、源码类 0 个、内置技能 9 个与词典索引存在。

9. 文案清理与 2027 暂定日历重建（2026-12-22，D-073/D-074）：`npm run build:installer` 重新生成 `release/TradeGame-Setup-0.1.0.exe`（174.5 MB）；静默安装 `/S` 退出码 0；安装版设置页交易日历显示 2018-01-01 ~ 2027-12-31（2027 年为暂定，待交易所公告）；安装版 CDP smoke 21/21；`%APPDATA%\TradeGame\data\app_version.json` 写入 0.1.0。

## 6. 已知限制

- **未做代码签名**：安装包与可执行文件未签名，Windows SmartScreen 可能提示“未知发布者”；如需对外分发需配置代码签名证书（electron-builder `win.certificateFile`/`CSC_*`），当前不包含。
- **无在线自动更新**：按约定不做服务器/在线更新检查；更新依赖用户运行新安装包（安装器内完成检测与覆盖升级）。
- **数据仅向前迁移**：当前仅记录 `schema_version=1` 并在升级前导出备份；未来数据结构变化需在 `snapshotBeforeUpgrade`/启动流程中追加迁移；旧版程序直接读取新版数据不保证兼容（回滚需用升级前备份）。
- **构建依赖网络**：首次构建需下载 Electron 与 NSIS/7zip 二进制；脚本默认镜像为 npmmirror，离线环境需预热缓存或设置 `ELECTRON_MIRROR` / `ELECTRON_BUILDER_BINARIES_MIRROR`。
- **安装包体积**：约 174.5 MB（解包约 536 MB），主要来自 Electron 运行时与 Python 科学计算/Akshare 依赖；后续可在不破坏真实数据源的前提下评估精简可选依赖。
