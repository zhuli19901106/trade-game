<p align="center">
  <img src="build/icon.png" width="180" alt="Trade Game" />
</p>

<h1 align="center">Trade Game</h1>

<p align="center">
  <strong>把市场、研究、复盘与学习放进同一个桌面实验室。</strong><br />
  为 Windows 打造的只读个人金融研究工具
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%2F11%20x64-2BD483?style=flat-square" alt="Windows" />
  <img src="https://img.shields.io/badge/Electron-45-47848F?style=flat-square&logo=electron&logoColor=white" alt="Electron" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=111111" alt="React" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/version-0.1.0-151A18?style=flat-square" alt="Version" />
</p>

---

Trade Game 是一款运行在 Windows 桌面的只读个人金融实验室。它把市场全景、标的详情、基金研究、可复现实验、日常复盘、系统课程与只读 AI 助手整合在同一个本地应用里，帮助使用者在观察真实市场、动手分析与记录复盘的过程中，建立对金融概念和方法的系统理解。

应用不连接券商或银行账户，不提供下单、撤单或资金划转，所有内容仅用于学习研究，不构成投资建议。

## 为什么选择 Trade Game

- 🧭 **一个窗口看清市场**  
  指数分时、市场广度与温度、板块主线与详情、异动雷达、资金流排行、自选观察池、7×24 快讯与公告集中呈现，支持 `Ctrl+K` 全市场代码、名称与拼音搜索。

- 📈 **从行情到基本面与 ETF 的完整详情**  
  K 线、分钟 K、7 个技术指标、盘口与分时成交、公告与研报、个股资金流、F10 基本面、ETF 折溢价与跟踪误差、费率及前十大持仓，按品种展示可用的信息与口径。

- 💼 **可对比、可追溯的基金研究**  
  支持任意场外基金搜索与「我的基金」管理，展示净值、阶段收益、风险指标、经理与规模历史、同类对比、教学星级解释和简化风格箱，并可并排比较 2–4 只基金。

- 🧪 **强调可复现的研究实验室**  
  风险评估、收益归因、因子检验、多因子合成、因子相关性、中性化、样本外与滚动前推、事件研究、策略回测和实验档案形成完整闭环；结果附带数据版本、参数与局限提示。

- 🗓️ **每天都能用上的复盘闭环**  
  每日复盘草稿、条件预警、候选池选股、决策日志与学习进度保存在本机。预警只在应用运行时评估，触发仅代表规则条件满足，用于提示进一步研究。

- 📚 **成体系的中文学习中心**  
  内置基础课程 10 章与经典专著研读 12 讲，共 22 章原创讲义；搭配 72 条概念词典、章节自测、自评记录与学习进度，衍生品章节仅作理论推演。

- 🤖 **只读且可溯源的 AI 助手**  
  支持 OpenAI 兼容模型配置、流式对话、只读工具调用、内置与自定义技能以及本机 MCP 接口。回答附带数据来源、时间与演示/缓存标注，不提供任何修改本机记录的写操作。

- 🔒 **本地优先与数据透明**  
  自选、复盘、日志、学习进度、我的基金与实验档案均保存在本机；真实数据不可用时回退缓存或明确标注的演示数据。内置备份、诊断、性能采样、无障碍与显示偏好，以及覆盖至 2027 年的 A 股交易日历。

## 主要模块

| 模块 | 能力 |
| --- | --- |
| **态势全景** | 指数分时三联、市场广度与温度、板块主线与详情、异动雷达、资金流排行、自选实时观察池、快讯与公告、全市场搜索 |
| **行情** | K 线与分钟 K、技术指标、复权、盘口与成交、公告研报、个股资金流、F10 基本面、ETF 资料、港股基础行情 |
| **基金** | 场外基金真实净值、搜索与我的基金、风险调整收益、深度研究、经理与规模历史、同类对比、2–4 只基金并排比较 |
| **实验室** | 风险评估对比、收益归因、因子检验与合成、策略回测（含定投与网格）、事件研究、实验档案 |
| **策略回测** | 双均线回测、次日开盘成交、佣金/印花税/滑点、整手与涨跌停约束、错误示范对照 |
| **日常** | 每日复盘、预警中心、条件选股、决策日志、学习进度 |
| **学习中心** | 22 章课程、5 阶段学习路径、经典专著研读、自测题与参考答案、概念词典、已读与作答记录 |
| **AI 助手** | OpenAI 兼容模型、流式对话、只读工具与来源标注、技能、MCP、会话保存 |
| **设置** | 数据源状态、数据备份与恢复、日志与诊断包、性能基线、无障碍与显示、交易日历提醒 |

## 安装

当前版本：**0.1.0**

| 平台 | 安装包 | 说明 |
| --- | --- | --- |
| Windows 10/11 x64 | `TradeGame-Setup-0.1.0.exe` | 运行安装向导；检测到已有安装时进入更新模式，保留用户数据并在升级前自动备份 |

安装包生成位置：`release\`

安装版数据目录：`%APPDATA%\TradeGame\data`，升级与卸载不会删除。更新前备份位于 `%APPDATA%\TradeGame\backups\pre-upgrade-*.json`。

> 当前安装包未做代码签名，Windows SmartScreen 可能提示未知发布者。应用不依赖在线更新服务器，新版本通过运行新版安装包覆盖更新。

## 平台支持

| 平台 | 版本 | 亮点 |
| --- | --- | --- |
| Windows | 10 / 11 x64 | Electron 桌面窗口、本地 FastAPI 服务、NSIS 安装包、安装器内更新、本地数据与升级前自动备份 |

当前仅支持 Windows 桌面端。应用内的本地服务只监听回环地址，不提供远程访问，也不会上传用户的复盘、日志或备份。

## 数据与边界

- **数据来源**：腾讯行情、东方财富、新浪财经、BaoStock、AkShare 等公开接口，结合本地计算与可选的模型接口。
- **降级与标注**：真实数据获取失败时，依次尝试缓存或明确标注的演示数据；界面逐项显示来源、时间、演示与缓存状态。
- **数据诚信**：不使用社区、股吧或 AI 模拟情绪数据；市场温度仅由真实行情统计得出；缺失字段不以 0 代替。
- **只读边界**：不接入券商或银行账户，不下单、不撤单、不做资金划转，也不提供模拟撮合或纸面交易。
- **AI 边界**：AI 助手仅调用只读工具，不修改自选、预警、复盘、日志、我的基金等任何本机数据；模型输出可能出错，需核对来源与口径。
- **交易日历**：内置 A 股交易日历覆盖 2018–2027 年；2027 年目前为依据国务院放假通知推导的暂定安排，待交易所公告确认后更新。

## 文档

- [用户教程与学习路径](docs/tutorial/00-start-here.md)
- [产品定位与设计原则](docs/product/route-design.md)
- [技术设计](docs/product/technical-design.md)
- [安装、打包与更新](docs/product/packaging.md)
- [决策记录](docs/decisions.md)

## 技术栈

Electron · React · TypeScript · Vite · ECharts · FastAPI · Python 3.12 · pandas / NumPy · Apache Parquet · PyInstaller · NSIS

<details>
<summary><b>从源码构建</b></summary>

### 环境要求

- Windows 10 / 11 x64
- Node.js 20+（已验证 Node.js 24）
- [uv](https://docs.astral.sh/uv/)（用于管理 Python 3.12 环境与依赖）

### 安装依赖与本地运行

```powershell
npm install
npm run sync:backend
npm run dev
```

开发模式会同时启动 Vite 开发服务器与 Electron 桌面窗口，Electron 自动拉起本地 Python 后端。也可以先构建界面再以桌面方式运行：

```powershell
npm run preview
```

> Windows PowerShell 若提示禁止运行 `npm.ps1`，可改用 `cmd /c "npm run dev"`，或执行 `npm.cmd run dev`。

### 测试与校验

```powershell
npm run verify          # TypeScript 类型检查 + 前端单测 + 构建界面
npm run test:backend    # 离线 pytest（使用演示数据，不访问网络）
```

### 生成 Windows 安装包

```powershell
npm run build:installer
```

脚本会编译前端、冻结 Python 后端并调用 electron-builder 生成 NSIS 安装包，产物位于 `release\TradeGame-Setup-<version>.exe`。安装包仅包含编译/冻结后的运行时，不包含应用源码。

首次构建可能需要下载 Electron 与 NSIS 二进制，默认使用 npmmirror 镜像，可通过环境变量覆盖。

### 环境变量（可选）

| 变量 | 作用 |
| --- | --- |
| `TRADEGAME_OFFLINE=1` | 强制使用内置演示数据，跳过真实数据源 |
| `TRADEGAME_DATA_DIR` | 自定义数据与缓存目录（默认仓库根目录 `data/`） |
| `TRADEGAME_DOCS_DIR` | 自定义教程目录（默认 `docs/tutorial/`） |
| `TRADEGAME_BACKEND_URL` | 复用已启动的后端，Electron 不再自动拉起本地服务 |

### 项目结构

```text
electron/           Electron 主进程与 preload
src/                React 界面、组件、样式与前端计算
backend/
  tradegame_backend/  FastAPI 服务、数据源、研究/回测、日常与 AI 助手
  tests/              离线 pytest 测试
docs/
  tutorial/           学习中心课程
  product/            产品、技术、打包与设计文档
  research/           数据源与对标研究记录
scripts/            构建、回归、数据校验与打包脚本
tests/frontend/     前端纯函数与文档完整性单测
build/              应用图标与打包暂存
public/             静态资源
release/            安装包输出目录
```

</details>

## 免责声明

本项目仅用于个人学习与研究，不构成任何投资建议。市场有风险，历史数据、模拟结果与回测结果不代表未来表现；演示数据不得用于任何真实投资决策。
