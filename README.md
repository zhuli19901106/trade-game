# Trade Game · 个人金融实验室

一个**只读的桌面金融研究工具**：从股票、ETF、基金到衍生品，用真实数据（不可用时明确标注的演示数据）、图表、可复现实验和一套成体系的中文教程，帮助你在「边做边学」中建立对市场的系统认知。

> 当前版本：**v0.1.0 骨架版**。不连接券商/银行账户，不下单，不触碰资金；所有内容仅用于学习研究，不构成投资建议。

## 当前能做什么

| 模块 | 能力 | 数据状态 |
|---|---|---|
| **态势全景**（默认首页） | 指数分时三联（上证/深证/创业板，价/均价/量）；市场广度与温度；板块主线（行业/概念/地区）+ **板块详情页**（统计、领涨股、成分股表含市盈率/领涨徽标）；异动雷达（涨速/5 分钟/成交额）与**今日 / 3日 / 5日资金流排行**；**自选实时观察池**（实时行情 + 分组 / 标签 / 备注 / 分组筛选 / 拖拽与键盘 ↑↓ 排序 / 管理分组（重命名、删除并入默认分组）/ 勾选批量设组或移除 / 导入导出 JSON（合并或覆盖））；7×24 快讯与自选公告；**全市场代码 / 中文名 / 拼音首字母 / 完整拼音搜索**（`Ctrl+K`，如 gzmt/guizhoumaotai→贵州茅台、fszn/范式智能→范式智能 06682，支持 `茅台 gzmt` 混合检索） | 腾讯行情（快照/分时/港股日线/搜索联想）+ 东方财富（广度/涨停池/板块/异动/资金流/公告）+ 新浪财经（快讯 + 行业/概念/地区板块与排行备用源；板块备用源含全/前100成分股统计；无主力净流入显示 —）；失败回退缓存或明确标注的演示数据；**不做社区情绪/模拟舆情** |
| **行情** | 搜索指数/ETF/股票/基金与港股；**详情 tab：K 线与指标 / 分时盘口 / 资讯公告 / 资金流向（沪深 A 股股票）/ 基本面（沪深 A 股股票）**（支持深链 `#/market/代码?tab=tape|disclosures|fundflow|fundamentals`，面包屑返回）；日/周/月 K 与 **1/5/15/30/60 分钟 K**（A 股/ETF/指数；港股仅日 K）；**7 个技术指标**（BOLL / MACD / KDJ / RSI / WR / CCI / DMI）+ 无指标，**参数可自定义**并恢复默认；前复权/后复权/不复权；MA5/10/20/60；区间收益/回撤/波动统计；A 股/ETF 五档盘口 + 最近 40 笔分时成交；个股公告（A 股）、关键词匹配快讯、**研报观点**（机构/评级/预测 EPS·PE；可「加载更多」翻页）；资讯公告「只看重要」筛选（关键词/评级规则自动标注，非编辑判断）与公告/研报分页；**ETF 资料**（折溢价/IOPV、跟踪指数与 1y/3y 跟踪误差、管理/托管费、季报前十大股票/债券持仓；仅沪深 ETF，黄金 ETF 使用黄金 9999 现货日线；债券/QDII 无同口径序列时显示未计算原因）；个股资金流（今日 / 3 / 5 / 10 日窗口 + 分单拆分 + 近 10 日柱状图，估算口径）；**基本面摘要**（东财 F10：公司概况 / 估值快照 PE·PB·市值 / 最近 8 期报告期累计财务指标：营收、归母净利、扣非、ROE、毛利率、净利率、资产负债率、EPS、BPS、每股经营现金流，展示报告期与公告日）；榜单与搜索中未收录的标的（A 股 / 港股）可动态识别进入详情；港股标注港元计价 | A 股与指数日线：BaoStock 优先、AkShare 备用；港股日线、分时、五档盘口（A股）与分时成交（A股）来自腾讯行情；分钟 K（A股股票/ETF/指数）来自腾讯 `ifzq.gtimg.cn`（320 根、不复权）；公告/研报来自东方财富、快讯来自新浪财经（仅关键词匹配）；个股资金流来自东方财富 `fflow`（D-062：`push2his` 完整历史优先，失败回退 `push2` 最新 1 日；双失败回退演示并标注）；基本面来自东方财富 F10（公司概况 + `ZYZBAjaxNew` 财务指标）与腾讯行情估值快照；ETF 资料来自腾讯行情 IOPV/折溢价（字段 77/78）、东方财富基金档案/费率/前十大持仓与 push2his 指数/黄金现货日线（118.AU9999）；板块页「财务摘要对比」按需读取前 N 只成分股最新报告期 F10 并计算中位数（标明报告期、混合报告期与选择偏差）；技术指标在浏览器端按当前区间计算；失败回退缓存或演示并标注；指数/港股无盘口与逐笔时明确提示 |
| **基金** | 10 只场外基金样本、分类筛选/搜索、近 1/3/6 月与近 1 年收益、近 3 年年化/最大回撤/年化波动/夏普/卡玛对比、单位/累计净值月线、管理/托管/销售服务费、规模与日期、现任经理、教学星级（样本内夏普分位，非晨星官方）；支持按代码/名称/拼音搜索任意场外基金并加入本机「我的基金」（≤30 只、可移除、场内 ETF 拒绝并提示去行情页）；逐行标注「演示」「缓存」状态；下方「基金深度研究」面板提供风险调整收益（含索提诺/正收益日占比）、教学星级解释、简化风格箱（前十大持仓市值/PE/PB 代理，方法演示非晨星官方）、经理与规模历史（现任经理从业年限/在管规模/任期收益、基金经理变动一览、近 5 季度规模变动）与同类组经理/规模/费率/收益对比；支持勾选 2–4 只基金并排对比（风险调整收益/回撤/费率/经理/教学星级/风格箱），动态同类分位与「我的基金」联动；ETF 的折溢价/IOPV、跟踪误差、费率与持仓在行情页「ETF 资料」页签查看 | 真实模式：东方财富公开基金接口（`eastmoney_fund`：pingzhongdata 全量净值/累计净值/规模/经理 + api.fund lsjz 最新披露 + fundf10 费率/持仓页 + push2his 指数日线）+ 腾讯行情 IOPV；每只独立缓存，失败依次回退 stale 缓存或明确标注的演示数据；强制演示模式全演示 |
| **实验室** | 六页签：①「风险评估对比」多标的归一净值/回撤/风险收益指标/相关性热力图/自动读数；②「**收益归因（Beta / Alpha）**」CAPM 回归（β、年化 α、t 值与显著性、R²、跟踪误差、信息比率、上/下行捕获、索提诺）、60/120/250 日滚动 β/α/波动/夏普、Top3 回撤区间、分年度收益、月度热力表；③「**因子检验**」三模式：单因子检验（可选中性化：市值 / 行业 / 市值+行业，横截面 OLS 取残差）/ **多因子合成**（2–6 因子横截面 rank→z-score 加权合成，**自定义权重（自动归一化）**、**顺序正交化**、**IC 加权（滚动已实现 RankIC）**、缺失重归一，可选中性化，完整 IC/分组/多空/成本/样本外验证）/ **因子相关性矩阵**（2–10 因子横截面 Spearman 秩相关均值、红正绿负热力表、|ρ|≥0.7 高亮与因子对明细），股票池研究面板 + **PIT 财务面板（按公告日对齐）**、**10 个因子**（6 量价 + 4 价值/质量：EP、BP、年度 ROE、净利同比增速）、**样本内外切分 + 滚动前推 + 参数尝试台账与警告**；④「**策略回测**」因子高分组组合 / ETF 动量轮动 / 股债金定期再平衡 / **定期定额定投（DCA）** / **规则化网格交易**，净值 vs 基准、回撤、**成本敏感性网格（0–50 bps）**、换手与成本拖累、逐期/买入/成交明细，ETF 动量轮动附带 **策略级滚动前推**（回看 20/60/120 日 × 持有 1–3 只参数网格、3 折扩展训练窗选参、样本外串联净值、逐折表、全样本最佳参数后视对照与警告、**参数热力图（年化/夏普/最大回撤切换）**），定投提供投入回报率、资金加权 IRR、一次性买入（同总投入）对照与账户市值 vs 累计投入曲线，网格以首个开盘价为基准每格买卖、每日开盘执行、收盘盯市并对照买入持有；行情详情 / 自选行 / 板块领涨股可一键「**送入实验室**」带入收益归因页签并预填标的；⑤「**事件研究**」财报公告 / 涨停 / 跌停事件窗 CAR、−5~+10 日 AR/CAR 时间线、分年度与年报/季报分组、事件明细（涨跌停含事件日 0 窗口机械幅度警示）；⑥「**实验档案**」本地 JSON+Markdown 保存（因子/多因子合成/归因/策略/事件研究）、筛选、查看、导出与删除 | 数据来自 BaoStock 历史成分/后复权日线/PIT 财务与本地计算；抽样/演示数据明确警示；因子首次构建抽样池约 2–3 分钟、PIT 财务抽样约 3–5 分钟；所有实验均可一键保存为实验档案；策略按调仓期估值、历史模拟不构成建议 |
| **策略回测** | 自写双均线回测：次日开盘成交、佣金/印花税/滑点、整手与涨跌停约束、策略 vs 基准 vs 错误示范、交易明细 | 随所选标的真实/演示日线 |
| **日常** | **Phase 4 日常闭环 M1–M4**：①「每日复盘」（`#/daily`）：自动聚合固定章节（市场概览·指数快照/广度与温度、板块主线、主力净流入估算、自选与观察池、预警触发（读取本机规则/今日触发日志）、公告与快讯、最近实验档案与学习占位）；每节带来源/时间/演示/降级标记，某节不可用写原因不补 0；独立「我的记录 / 明日关注」刷新不覆盖；保存 `data/daily/reviews/YYYY-MM-DD.json|md`、历史载入、复制、导出、二次确认删除；②「预警中心」（`#/daily?tab=alerts`）：8 类规则、指定标的或自选/分组作用域、表单校验/启停/编辑/删除、立即评估（休市用最近快照并注明）、冷却持久化、触发日志（≤1000，筛选/已读/清空确认）、可选桌面通知默认关；应用内自动轮询仅页面可见且交易时段每 25 秒，命中弹 toast + 侧栏未读 badge；态势全景/自选面板预警徽标与行铃铛；③「条件选股」（`#/daily?tab=screener`）：在自选/分组/手动关注池（≤100）内按 1–8 个快照字段条件筛选（between、缺失字段进跳过明细、命中原因可复算），可保存方案（≤30）与送入实验室；④「决策日志」（`#/daily?tab=journal`）：本机 JSONL 手写笔记/交易复盘/决策记录（日期、类型、标题、正文、情绪 1–5 或留空、是否按计划、标签），时间线筛选、编辑/删除确认；5 条公开规则型可复盘提示（连续追涨标签、高情绪理由不足、未按计划偏多、未提及退出条件、反复修改同一记录；非评分/不排名/不评判）；导出 Markdown/JSON | 复盘复用腾讯/东财/新浪/BaoStock、自选、实验档案与本机预警/日志；预警基于自选快照逐条带来源/演示/数据时间；规则/日志保存 `data/daily/alerts.json`、`alert_log.json`，关注池/方案/日志保存 `data/daily/`；仅研究提醒/线索，不构成买卖建议、不自动下单；日志仅本机且不记录真实资金/持仓/账号 |
| **AI 助手** | `#/assistant` 独立入口：OpenAI 兼容模型配置（API Base/Key/model、多配置、`/models` 自动探测、DPAPI 本机密钥掩码）、流式对话与工具调用轨迹、来源/演示/缓存标注、会话本地保存、9 个内置 SKILL.md 技能 + zip 自定义技能（渐进披露/启停/删除）、49 个只读工具覆盖系统/词典/教程/行情/基金/实验室/日常、MCP 端点 `POST /api/mcp` 与 `/mcp`（tools + resources：22 教程/启用技能）；所有页面标题栏「问 AI」可带当前路由上下文进入助手 | 用自然语言查本机数据、解释指标口径、整理复盘草稿与待研究问题、把自然语言转成可复算条件选股 JSON（只展示不保存）；工具全部只读、不修改任何本机记录；模型输出需核对来源与口径，不构成投资建议；AI 配置/会话/自定义技能不进备份与诊断包 |
| **学习中心** | **一个独立完整的教学模块，两个页签**：①「课程与学习路径」— **10 章基础课程 + 12 讲经典专著研读**：基础课程（市场规则与交易制度、K 线与复权、基金/ETF、风险收益度量、资产配置与再平衡、回测七坑、期货期权（选读）、数据方法/AI 协作、实验记录模板）；**《投资科学》David G. Luenberger 6 讲**（确定性现金流与固定收益 → 期望效用与均值—方差组合 → CAPM/APT 与多因子 → 绩效评价与主动管理 → 远期/期货/期权定价基础 → 风险管理与实战综合）；**《期权、期货及其他衍生品》John C. Hull 6 讲**（期货/远期与套保 → 利率、FRA 与互换 → 期权性质与二叉树 → 随机过程/Black-Scholes-Merton/Greeks → 波动率微笑、策略与数值方法 → 信用衍生品、VaR 与风险管理）；全部为原创中文讲义，非原书翻译/摘录，衍生品仅理论推演；每讲含学习目标、公式/数值示例、软件或纸面动手、常见误区、自测题与参考答案；总览页提供 5 阶段基础学习路径、**经典专著研读书系卡片**、章节卡片、**我的学习进度**（章节已读 %、概念已读 %、第一周 6 个任务清单勾选、自测已作答/自评正确题数）与清空确认；阅读器含本章目录锚点、章末 **本章自测题**（写答案→提交→核对参考答案→自评答对/答错）与上一章/下一章；②「概念词典」— **72 个**指标/概念词条，8 大类（含「经典金融理论」：NPV/久期凸性/期望效用/有效前沿/CAPM-APT/绩效归因/远期期货定价/互换/二叉树/BSM/Greeks/波动率微笑/VaR/信用风险 CDS；以及基金净值口径 `fund-nav`、ETF 折溢价与跟踪误差 `etf-premium`、基金风格箱与教学星级 `fund-style-box`），支持搜索、分类、目录与**标记已读**；面板 `?` 与文中概念链接直达词条（旧 `#/glossary/:id` 自动兼容）；`Ctrl+K` 可同时搜课程与概念 | 课程文档位于 `docs/tutorial/`（`/api/docs` 动态读取）；词条与面板口径前端静态同步；进度保存在本机后端 `data/daily/learning_progress.json`（旧 `localStorage` 章节进度首次加载自动迁移合并），仅自我跟踪不代表掌握；自测为自评不评分排名；衍生品章节不提供交易建议，本软件不接入衍生品行情/交易/回测 |
| **设置** | 数据源状态与连接检测、缓存统计、运行模式、合规说明、路线图，以及**数据备份与恢复**：导出 JSON（自选/预警规则/关注池与方案/复盘/日志/学习进度，实验档案可选）并下载；选择备份文件后显示核对信息（分区计数、导出时间）、merge/replace 模式与二次确认，导入结果显示已处理分区/计数/警告/跳过明细；**日志与诊断包**：本机脱敏事件日志（API 校验错误/数据源失败/未处理异常/导出操作，最多 300 条，`data/logs/events.jsonl`）与一键导出诊断 JSON（11 个数据源健康、缓存与本机数据计数、目录体积、最近事件与性能采样，用户 home 路径脱敏为 `~`，不含自选备注/复盘与日志正文/账户信息）；**性能基线**：本机采样首个 API 响应/FCP/DOMContentLoaded/长任务/JS 堆与后端 API p50/p95/p99（仅路由模板与耗时，不记录参数/请求体，仅当前会话、不持久化）；**无障碍与显示**：涨跌方向符号 ▲▼（默认开）、舒适/紧凑密度、减少动效（localStorage `tg.a11y.v1`），全局跳到主要内容、键盘焦点环与可点击表格行 Enter/Space；**交易日历覆盖提醒**：覆盖截止前 31 天在页面顶部显示黄色提醒与更新命令。 | 排查数据问题、备份或迁移本机学习数据、导出诊断包排障、做版本前后性能回归对比、调整本机显示偏好；备份/诊断包/性能采样均仅本机、不上传 |

**应用图标**：自定义 K 线 + 金色趋势箭头图标（`build/icon.ico` / `build/icon.png` / `public/icon.png`，源脚本 `scripts/make_icon.py`），已接入 Electron 窗口与网页 favicon，不再使用 Electron 默认图标。

## 技术栈

- **桌面壳**：Electron（Windows 单平台，个人使用）
- **界面**：React 19 + TypeScript + Vite + ECharts + lucide-react + react-markdown
- **本地后端**：Python 3.12 + FastAPI + pandas / numpy + Parquet 缓存
- **数据源**：腾讯行情（实时快照/分时/港股日线/搜索联想，主）、东方财富（涨跌家数/涨停池/板块/异动/资金流/公告）、新浪财经（7×24 快讯 + 行业/概念/地区板块与排行备用源）、BaoStock（A 股日线主源）、AkShare（A 股日线备用 + 科创50 等指数）、内置确定性演示数据（兜底）
- **文档**：Markdown 教程由后端直接读取并提供给「学习中心」

```
┌────────────────────────── Electron 窗口 ──────────────────────────┐
│  React 界面（态势全景 / 行情 / 基金 / 实验室 / 策略回测 / 学习中心 / 设置）│
│        │ fetch（由 preload 注入本地后端地址）                      │
│        ▼                                                          │
│  FastAPI 本地服务 127.0.0.1:<随机端口>                             │
│    ├─ 态势全景：腾讯快照/分时 + 东财广度/板块/异动/资金流/公告      │
│    │            + 新浪快讯/备用源 → 缓存/演示兜底                  │
│    ├─ KlineService：A 股 BaoStock → AkShare / 港股腾讯 → Demo（逐级回退） │
│    ├─ FundService / LabService / BacktestService / Watchlist / Docs│
│    └─ Parquet 缓存、watchlist.json、build/icon.* 落在本机目录       │
└───────────────────────────────────────────────────────────────────┘
```

Electron 主进程启动时会自动拉起 Python 后端（随机空闲端口，只监听回环地址），退出时清理子进程。界面在开发模式加载 Vite 服务，生产模式加载 `dist/index.html`。

## 快速开始

### 前置条件

- Windows 10/11
- Node.js 20+（已验证 24）
- [uv](https://docs.astral.sh/uv/)（用于管理 Python 3.12 环境与依赖；uv 会自动查找已安装的 Python 3.12）

### 安装

```powershell
# 1) 安装前端与桌面依赖
npm install

# 2) 创建后端虚拟环境并安装 Python 依赖
npm run sync:backend
```

> Windows PowerShell 若提示禁止运行 `npm.ps1`（执行策略限制），请在 `cmd` 中执行，或把命令写成 `npm.cmd run xxx` / `cmd /c "npm run xxx"`。
>
> 若网络访问 GitHub 较慢，`npm install` 的 `postinstall` 脚本会自动通过 npmmirror 下载 Electron 二进制（可用环境变量 `ELECTRON_MIRROR` 覆盖镜像源）；若下载失败不会中断安装，可按脚本提示手动执行 `node node_modules/electron/install.js`。

### 启动

```powershell
# 开发模式：Vite 热更新 + Electron 桌面窗口（自动拉起后端）
npm run dev

# 或者构建界面后以桌面应用方式运行
npm run preview
```

首次打开时会在 `data/` 下创建缓存目录与默认自选列表；第一次拉取真实日线会稍慢（每只标的约 1 秒），之后命中缓存。

### 常用命令

| 命令 | 说明 |
|---|---|
| `npm run dev` | 并发启动 Vite（5173）与 Electron，Electron 自动启动本地后端 |
| `npm run dev:ui` | 只启动前端开发服务器（浏览器调试用，需要另外启动后端） |
| `npm run dev:backend` | 只启动后端：`127.0.0.1:8765`，热重载 |
| `npm run build:ui` | TypeScript 类型检查 + 构建 `dist/` |
| `npm run preview` | 构建界面并启动 Electron |
| `npm run typecheck` | 仅 TypeScript 类型检查 |
| `npm run sync:backend` | `uv sync` 安装/更新后端依赖 |
| `npm run test:backend` | 运行后端 pytest（全部离线、使用演示数据） |
| `npm run test:ui` | 运行前端纯函数/文档完整性单测（Node 内置 test + Vite SSR 加载，零新增依赖） |
| `npm run verify` | `typecheck` + `test:ui` + `build:ui` 一键验证（后端请另跑 `npm run test:backend`） |
| `npm run smoke:electron` | 连接已启动的 Electron（需 `--remote-debugging-port=9333`）做只读 21 路由/页签冒烟；输出 JSON，失败非零退出 |
| `npm run perf:baseline` | 连接已启动的 Electron（需 `--remote-debugging-port=9333`）读取当前会话前端性能指标与后端 `/api/system/performance`，输出基线 JSON（只读） |
| `npm run build:backend` | PyInstaller 冻结 Python 后端到 `build/pack/backend/`（无源码/头文件守卫） |
| `npm run build:ai-glossary` | 从 `src/lib/glossary.ts` 生成后端 AI 词典索引（72 条/8 类；打包时自动执行） |
| `npm run build:installer` | 完整打包 Windows NSIS 安装包 → `release/TradeGame-Setup-<version>.exe`（前端编译 + 后端冻结 + electron-builder） |
| `npm run build:installer:stage` | 只编译前端并生成/校验暂存目录 `build/pack/app/` |

### Windows 安装包（PLT-001 / PLT-002）

- 构建：`npm run build:installer`（首次需下载 Electron/NSIS，脚本默认使用 npmmirror 镜像，可用 `ELECTRON_MIRROR` / `ELECTRON_BUILDER_BINARIES_MIRROR` 覆盖）。产物 `release/TradeGame-Setup-<version>.exe`（约 174 MB，x64，未签名）与 `release/win-unpacked/`。
- 产物只含编译/冻结后的运行时：`app.asar`（Vite 编译的 `dist/` + Electron 入口 + 图标，13 条目 2.46 MB，无 `node_modules`/sourcemap）、`resources/backend`（PyInstaller 冻结 exe，含 AI 内置技能/词典数据，无 `.py`/头文件源码）、`resources/docs/tutorial`（22 章教程数据）；构建脚本与后端 spec 含裸源码守卫，命中即失败。
- 安装/升级：NSIS 辅助安装向导（默认当前用户、可选择目录、创建快捷方式）；**检测到已有安装时由安装器直接进入更新模式**（复用安装目录/跳过目录页，保留用户数据），无需服务器或在线更新器。
- 用户数据：安装版固定 `%APPDATA%\TradeGame\data`（安装/升级/卸载不删除）；`data/app_version.json` 记录版本与 `schema_version`；升级后首次启动自动把旧版本导出为 v2 备份到 `%APPDATA%\TradeGame\backups\pre-upgrade-<旧>-to-<新>-<时间戳>.json`。详见 `docs/product/packaging.md`。
- 局限：未代码签名（SmartScreen 可能提示未知发布者）；按约定不做服务器自动更新；`schema_version=1` 当前仅记录，未来结构变化需追加迁移；回滚需使用升级前备份。

### 环境变量（可选）

| 变量 | 作用 |
|---|---|
| `TRADEGAME_OFFLINE=1` | 强制使用内置演示数据（跳过所有真实数据源） |
| `TRADEGAME_DATA_DIR` | 自定义数据/缓存目录（默认仓库根目录 `data/`） |
| `TRADEGAME_DOCS_DIR` | 自定义教程目录（默认 `docs/tutorial/`） |
| `TRADEGAME_BACKEND_URL` | 复用已启动的后端（调试用），Electron 不再自动拉起后端 |

## 数据源与演示数据

- **优先级**：`BaoStock → AkShare → 演示数据`。
- 真实取数失败会记录到「设置 → 数据源状态」并冷却 90 秒，随后回退演示数据；演示数据在界面中始终带有**「演示数据」**标记，绝不伪装成真实行情。
- 首次取数成功后，日线会以 Parquet + JSON 元数据缓存在 `data/cache/klines/`，默认 6 小时有效；删除该目录即可强制重新拉取。
- 免费数据源一般仅限个人学习研究使用，请勿商用或对外分发。
- 当前**基金模块净值和指标为程序模拟的演示数据**；ETF 的真实 K 线可在「行情」和「实验室」查看。

## 目录结构

```
trade-game/
├─ electron/                # Electron 主进程与 preload（自动拉起后端、窗口管理）
├─ src/                     # React + TypeScript 前端
│  ├─ pages/                # 态势全景 / 板块 / 行情 / 基金 / 实验室 / 策略回测 / 学习中心 / 设置
│  ├─ components/situation/ # 指数条、分时三联、广度温度、板块主线、异动资金流、自选、快讯
│  ├─ components/           # EChart、命令面板、搜索、SourceBadge、状态组件等
│  ├─ hooks/                # useApi、hash 路由
│  ├─ lib/                  # 格式化与前端指标计算
│  ├─ api/client.ts         # 本地 API 客户端
│  └─ styles.css            # 深色终端主题样式
├─ backend/
│  ├─ tradegame_backend/
│  │  ├─ main.py            # FastAPI 应用工厂
│  │  ├─ api.py             # /api 路由
│  │  ├─ services.py        # K线 / 总览 / 基金 / 实验室 / 回测 / 自选 / 文档服务
│  │  ├─ realtime.py        # 腾讯快照/分时、东财广度/板块/异动/资金/公告、新浪快讯/备用源、演示
│  │  ├─ situation.py       # 态势全景聚合、缓存降级、市场温度、动态标的识别
│  │  ├─ providers.py       # Demo / BaoStock / AkShare 与状态注册表
│  │  ├─ cache.py           # Parquet 缓存
│  │  ├─ catalog.py         # 指数 / ETF / 股票 / 基金样本目录
│  │  ├─ config.py          # 设置（数据目录、离线模式等）
│  │  └─ schemas.py         # Pydantic 请求模型
├─ backend/tests/            # 后端离线 pytest
├─ tests/frontend/           # 前端纯函数/文档完整性单测（node:test + Vite SSR，零依赖）
├─ docs/
│  ├─ tutorial/             # 学习中心教程（22 章 Markdown：10 基础 + 12 经典专著研读）
│  ├─ experiments/          # 实验记录模板与你的实验档案
│  └─ decisions.md          # 关键决策记录（给 AI 的长期上下文）
├─ build/                   # 应用图标 icon.ico / icon.png / icon-1024.png
├─ public/                  # 静态资源（favicon icon.png）
├─ scripts/                 # make_icon.py、ensure-electron.cjs、smoke-electron.cjs（CDP 只读巡检）、perf-baseline.cjs（性能采样）、validate_market_sources.py（多源抽样校验）、probe_fund_flow_sources.py（资金流备用源探针）、build_cn_trade_calendar.py（年度更新交易日历）
├─ data/                    # 本机缓存与自选（gitignore）
├─ AGENTS.md                # AI 协作规范与回测审查清单
└─ README.md
```

## 产品路线与对标研究

- **总体路线**：`docs/product/route-design.md`（定位、设计原则、目标形态、数据/交互架构、Phase 1–6 路线、待讨论问题）
- **多阶段实施计划**：`docs/product/implementation-plan.md`（小批次拆分、体量与退出标准）
- **Phase 4 日常闭环设计基线**：`docs/product/daily-loop-plan.md`（选股 · 预警 · 复盘：范围边界、每日闭环目标、本地存储与 API 契约、前端信息架构、M1–M5 里程碑与验收、风险与测试）
- **Phase 1 技术设计**：`docs/product/technical-design.md`（数据源/Provider/缓存降级/API/前端/图标/测试）
- **工作项清单**：`docs/product/work-items.md`（ID、优先级、状态、验收标准；完成一项更新一项）
- **对标研究**：`docs/research/eastmoney-benchmark.md`（东方财富终端全景解剖、产品矩阵、资金流口径、设计模式、竞品对照）
- **数据源实测**：`docs/research/data-sources-phase1.md`（腾讯/东财/新浪接口实测、字段、限制）
- **已确定边界**：只接真实、免费可批量拉取的公开数据；**社区/股吧情绪与 AI 模拟舆情不做**；市场温度只由真实行情统计得出并公开公式。
- **当前阶段（2026-12-20）**：Phase 0–3 初版已交付（态势全景、标的详情 2.0、研究实验室 2.0）；用户决定衍生品（债券/互换/期权/期货）暂不作为方向，下一阶段聚焦 **Phase 4「日常闭环」**（选股 · 预警 · 复盘），设计基线见 `docs/product/daily-loop-plan.md`。**进展：M1 每日复盘草稿（D-046）、M2 观察池规则与预警中心（D-047）、M3 条件选股（候选池内 v1，D-048）、M4 决策/研究日志与规则型偏差提示（D-050）与 M5 学习任务/进度 + 数据导出备份（D-051）已上线**（侧边栏「日常」`#/daily`：复盘草稿、我的记录、本机保存/历史/复制/导出；`#/daily?tab=alerts`：规则、评估、冷却日志、应用内 toast/未读与可选桌面通知；`#/daily?tab=screener`：候选池内条件选股、命中原因、跳过明细、关注池与方案；`#/daily?tab=journal`：本机决策/研究日志、5 条规则型可复盘提示、导出 Markdown/JSON；学习中心：第一周 6 个任务清单、章节自测作答/自评、概念已读标记与后台进度保存；设置页：本机数据备份导出/导入 merge/replace、核对预览与跳过明细）。**Phase 4 非暂缓项 M1–M5 全部完成**；**2026-12-21 增补学习中心经典专著研读（S4-009，D-052）：Luenberger《投资科学》6 讲 + Hull《期权、期货及其他衍生品》6 讲，共 22 章，概念词典 72 条/8 大类**；**2026-12-21 用户确认继续基金方向 B（安装包不急）：S5-001 场外基金真实净值（D-063）、S5-002 ETF 折溢价/跟踪误差/费率/前十大持仓（D-064，行情页「ETF 资料」`?tab=etf`）与 S5-003 基金深度研究（D-065，风险调整收益/教学星级解释/简化风格箱/同类组经理·规模·费率对比）已完成，方向 B 阶段完成；**2026-12-22 起推进基金模块 2.0：S5-009 任意基金搜索与「我的基金」（D-066）与 S5-010 基金经理任职/规模历史（D-067）与 S5-011 基金对比/同类分位扩展（D-068）已完成（设计基线 `docs/product/fund-module-2-plan.md`），基金模块 2.0 计划内 S5-009~011 完成；**S5-012 ETF 跟踪误差覆盖部分完成（2026-12-22，D-069）：黄金 ETF 518880 已接入黄金 9999 现货日线，债券/QDII 保留未计算原因并记录探针报告；**2026-12-22 收尾：设置页备份升级为 v2 并纳入「我的基金」（兼容导入 v1，D-070）**；**2026-12-22 平台化交付：Windows NSIS 安装包与安装器内更新模式、升级前自动备份上线（PLT-001/PLT-002，D-071）**；**2026-12-22 AI 助手与智能可达性上线（PLT-006，D-072）：OpenAI 兼容模型配置/自动探测、49 个只读工具、9 个内置 SKILL.md + zip 自定义技能、MCP 端点、`#/assistant` 页面与全站「问 AI」上下文**；S4-004 本地模拟组合与衍生品（S5-004~S5-006 等）暂缓。2026-12-20 全系统巡检见 `docs/product/system-audit-2026-12-20.md`。

## 学习路径

打开软件左侧「学习中心」，按顺序阅读：

1. 使用指南：把软件当成你的金融实验室
2. 市场、品种与交易规则
3. 读懂 K 线与复权
4. 基金与 ETF 入门
5. 风险与收益的度量
6. 资产配置与再平衡
7. 回测的七个坑
8. 期货与期权入门
9. 数据源、实验方法与 AI 协作
10. 实验记录模板

教程源文件在 `docs/tutorial/`，直接修改 Markdown 后刷新界面即可看到更新。

## 路线图

- [x] 桌面应用骨架（Electron + React + FastAPI）
- [x] 真实日线数据管道（BaoStock/AkShare + Parquet 缓存 + 演示回退）
- [x] 行情 K 线（前/后/不复权、日/周/月、均线、区间统计）
- [x] 实验室：多标的归一净值 / 回撤 / 风险指标 / 相关性
- [x] 研究实验室收益归因（Phase 3 阶段 A）：CAPM β / 年化 α / t 显著性 / R² / 跟踪误差 / 信息比率 / 上下行捕获 / Sortino / 滚动窗口 / 回撤区间 / 分年度与月度收益（基准可选沪深300等）
- [x] Phase 3 数据源探针：BaoStock 历史 HS300/ZZ500 成分与带 `pubDate` 的季度财务可用（详见 `docs/product/research-loop-plan.md`）
- [x] Phase 1 初版：态势全景（指数分时三联 / 广度与温度 / 板块主线 / 异动与今日·3·5日资金流 / 自选实时化 / 7×24 快讯与自选公告 / Ctrl+K 全局搜索）
- [x] 数据源降级：东财 clist 限流时行业/概念/地区板块（含详情）与异动自动回退新浪真实备用源；资金流保留 stale 缓存/明确标注演示；全部失败回退缓存/标注演示数据
- [x] 自定义应用图标（K 线 + 趋势箭头，Electron 窗口 + favicon）
- [ ] Phase 1 收尾（部分）：资金流真实备用源（口径词典、快捷键帮助、板块三类备用源、资金流 3/5 日窗口、性能基线等已完成）
- [x] Phase 2 标的详情 2.0：统一详情壳五 tab（K 线与 7 指标/分钟 K、分时盘口/分时成交、资讯公告研报与重要性筛选、个股资金流（D-062 真实 30 日历史可用）、F10 基本面）、板块详情与同业/财务对比、自选分组/排序/标签/备注/导入导出（场外基金真实净值 S5-001 已完成，ETF 折溢价延后）
- [x] 自写轻量回测引擎：双均线、次日成交、手续费/印花税/滑点、整手与涨跌停约束、交易明细、「错误示范」对照
- [x] 学习中心 2.0（D-045）：课程与概念词典整合为单一独立教学模块（`#/learn` 总览 / `#/learn/:slug` 阅读器 / `#/learn/glossary/:id` 词条，旧 `#/glossary` 兼容）；10 章教程系统扩容至约 4.7k–11k 字/章（核心概念、公式示例、软件动手、常见误区、自测题+参考答案），新增 5 阶段学习路径、本章目录锚点、`localStorage` 已读进度、`Ctrl+K` 概念搜索、`G+1..7` 快捷键
- [x] S5-002 ETF 折溢价 / 跟踪误差 / 费率 / 前十大持仓（D-064，2026-12-21）：`etf_data.py` + `etf_service.py` + `GET /api/instruments/{symbol}/etf`；腾讯 ETF 报价 IOPV/折溢价（字段 77/78/81）；东财基金档案/费率、季报前十大股票/债券持仓、push2his 指数日线；6 只权益 ETF 1y/3y 跟踪误差（510300 1y 3.01%、3y 2.90%），债券/黄金/QDII 明确未计算原因；`MarketPage`「ETF 资料」tab（`?tab=etf`）+ `EtfPanel`（折溢价 4 卡、跟踪表、档案/费率、持仓表、口径局限）；词典 `etf-premium`（当时 71 条，现 72 条/8 类）；`test_etf_real.py` 3 项 + `test_etf_profile_endpoint`；pytest 102 passed、test:ui 6/6、build、smoke 20/20
- [x] S5-001 场外基金真实净值接入（D-063，2026-12-21）：`fund_data.py` 东财公开基金接口（全量净值/累计净值/规模/经理 + lsjz 最新披露 + fundf10 费率）、`FundService` 真实指标与逐只缓存/stale/演示回退、基金页真实/混合/演示/缓存逐行标注、教学星级（非晨星官方）、词典 `fund-nav`（现 72 条/8 类）、`test_funds_real.py` 3 项；真实模式 10/10 真实基金
- [x] S5-003 基金深度研究（D-065，2026-12-21）：`fund_research.py` + `FundService.research_series` + `GET /api/funds/{code}/research`；近 3 年风险调整收益（含索提诺/正收益日占比）、教学星级解释（全样本排名/分位 + 同类排名，明确非晨星官方及缺失要素）、简化风格箱（季报前十大持仓 + 腾讯行情加权中位总市值/PE/PB；≥1500 亿大盘/≥500 亿中盘；PE/PB 阈值价值/平衡/成长；债券/商品/QDII/ETF 联接/低权重给出不适用原因）、同类组（5 类粗分类、并列同名次）经理/规模/管理费率/收益/回撤表；基金页下方 `FundResearchPanel`（8 风险卡、星级解释、3×3 风格箱、前十持仓折叠、同类表、口径局限）；词典 `fund-style-box`（72 条/8 类）；`test_fund_research.py` 3 项 + `test_fund_research_endpoint`；真实 110022 3 年年化 -2.77%/夏普 -0.27/最大回撤 -34.04%/索提诺 -0.40/星级 2 星(8/10)/风格 大盘·平衡；pytest 106 passed、test:ui 6/6、build、smoke 20/20（`#/funds` 断言研究面板）
- [x] S5-009 任意基金搜索与「我的基金」（D-066，2026-12-22）：`fund_data.py`（FundSearchAPI 解析/过滤/`is_etf`、jbgk 元数据）、`FundService`（`data/funds/my_funds.json` ≤30 原子写/容错/去重、本地+远程搜索合并/缓存/失败回退、增删校验、overview 合并与动态样本 N）、API `GET /api/funds/search` + `POST/DELETE /api/funds/my`、`FundSearchBox` + `FundsPage` 搜索/我的基金徽标/二次确认移除/pendingSymbol、`test_fund_search_my.py` 4 项 + 端点测试；真实 009265 0.36s 搜索/0.47s 加入、overview 11 只、研究同类 5 只；510300 场内 ETF 拒绝；pytest 111 passed、test:ui 6/6、build、Electron 实测 009265/023456 搜索加入移除
- [x] S5-010 基金经理任职/规模变动历史（D-067，2026-12-22）：`parse_pingzhongdata` 经理详情/规模历史、jjjl 经理变动解析、研究三块（演示/缓存/失败标注）、`FundResearchPanel` 经理与规模历史区块、测试 112 passed、Electron 实测 110022 经理卡/5 季度规模/7 行经理变动
- [x] S5-011 基金对比与同类分位扩展（D-068，2026-12-22）：`FundResearchService.compare` + `POST /api/funds/compare`（2–4 只/保序/并行/精简项/caveats/演示不触网）、`FundComparePanel` 20 行并排对比、FundsPage 对比复选框/已选 chips/开始对比/上限 4/移除联动；测试 pytest 114 passed、test:ui 6/6、build、smoke 20/20；Electron 实测 110022 vs 519736 对比表
- [x] S5-012 ETF 跟踪误差扩展（部分完成，D-069，2026-12-22）：`etf_data.py` 新增 518880→118.AU9999 黄金现货日线映射与商品 caveats、`fetch_index_kline` 支持 push2his secid；`etf_service.py` 标注黄金现货来源与口径；探针报告；测试 5 项与全量 pytest 114 passed、smoke 20/20；Electron/真实模式 518880 跟踪误差 1y 0.06%/3y 0.14%
- [x] 收尾：备份 v2 纳入我的基金与文档对齐（D-070，2026-12-22）：`BACKUP_VERSION=2` 兼容 v1，`funds` 分区导出/导入/merge/replace 校验，`BackupPanel` 我的基金分区与 v1/v2 支持，`glossary` data-backup 更新；测试 114 passed、smoke 20/20；Electron 设置页核对预览实测
- [x] Windows 安装包与安装器更新模式（PLT-001/PLT-002，D-071，2026-12-22）：PyInstaller 冻结后端 + electron-builder NSIS；产物只含编译/冻结运行时（asar 13 条目 2.46 MB、后端 175 MB、无源码/头文件/node_modules/maps）；安装器检测已安装走更新模式、保留 `%APPDATA%\TradeGame\data`、升级前自动 v2 备份；静默安装/更新/卸载实测；pytest 114 passed、test:ui 6/6、build、smoke 20/20
- [x] AI 助手与智能可达性（PLT-006，D-072，2026-12-22）：OpenAI 兼容配置（多配置/DPAPI/探测）、流式 Agent 循环（≤12 步/会话/来源）、49 只读工具、9 内置技能+zip 技能、MCP `/api/mcp`+`/mcp`、`#/assistant` 与「问 AI」上下文；pytest 120 passed、test:ui 7/7、build、Electron Mock 流式+工具+来源+MCP 实测、smoke 21/21、安装包重建
- [x] S5-011 基金对比（2–4 只）与同类分位扩展（D-068，2026-12-22）：`POST /api/funds/compare`（2–4 只校验/去重保序/并行研究/精简项/4 条 caveats）；`FundComparePanel`（20 行并排指标表+演示/缓存徽标+词典链接）+ FundsPage 对比复选框/已选 chips/开始对比/清空/上限 4/移除联动；smoke 断言对比栏；`test_fund_research_compare_validation_and_payload` + `test_fund_compare_endpoint`；pytest 114 passed、test:ui 6/6、build、smoke 20/20；Electron 实测 110022 vs 519736
- [x] S5-012 ETF 跟踪误差覆盖扩展（部分完成，D-069，2026-12-22）：探测东财/新浪债券指数（000140）、黄金现货（118.AU9999）与 NDX/USDCNH；仅黄金 9999 同币种同标的口径可靠，接入 518880（1y 跟踪误差 0.06%、3y 0.14%，来源标注“东方财富（黄金现货 Au9999 日线）”）；债券指数无可用历史、QDII 基准为汇率调整总收益且时区/披露错位，保留未计算原因；探针报告 `docs/research/etf-tracking-source-probe-2026-12-22.md`；`test_etf_real.py` 更新 5 项通过、全量 pytest 114 passed、test:ui 6/6、build、smoke 20/20
- [x] 收尾：备份 v2 纳入「我的基金」（D-070，2026-12-22）：备份升级 `tradegame-backup` v2（兼容导入 v1），新增 `funds` 分区（`items` 我的基金代码/名称/分类/费率/经理等）与 `counts.my_funds`；`FundService.export_my_funds_data/import_my_funds_data` 本地校验（6 位码/拒绝场内 ETF/样本不重复/≤30、merge 冲突跳过、replace 全无效保留、原子写）；设置页核对预览与 v1/v2 校验同步；文档状态对齐；pytest 114 passed、test:ui 6/6、build、smoke 20/20
- [x] S5-010 基金经理任职/规模变动历史（D-067，2026-12-22）：`fund_data.py` 解析 `manager_details`（workTime/fundSize/任期收益三档）与 `scale_history`（近 5 季度）、`parse_manager_history_html`（jjjl 经理变动表）；`EastmoneyEtfProvider.fetch_manager_history`；研究响应新增 `manager_profiles/manager_history/scale_history`（缓存/失败降级/演示不触网）；`FundResearchPanel` 新增经理卡+规模条形+经理变动表（现任高亮）；测试 pytest 112 passed、test:ui 6/6、build、smoke 20/20；真实 110022（萧楠 14年又88天 / 175.06亿(7只基金) / +272.45%·+163.48%·+73.89%，7 段经理变更，规模 169.49→101.09 亿）
- [x] 研究数据集面板（S3-001 初版）：历史指数成分快照股票池、后复权日线、停牌/近似涨跌停、数据版本；`hs300` / `zz500` / 抽样 30 只 / 演示池
- [x] 量价因子检验 MVP（S3-002 初版）：6 因子（动量 / 20日反转 / 5日反转 / 低波 / 低换手 / 低成交额）+ RankIC / 分组 / 多空 / 换手 / 成本 + 合成数据测试 + 「因子检验」页签
- [x] 因子样本外验证与参数台账（S3-004 部分）：样本内外切分（固定 4 档调仓周期、样本内 ICIR 选参）、滚动前推 3 折、参数尝试次数与过拟合/转负警告
- [x] 实验档案（S3-006）：因子检验 / 收益归因一键保存为 `data/experiments/{id}.json` + `.md`；「实验档案」页签筛选/详情/导出 Markdown/删除
- [x] 多策略组合回测初版（S3-003）：因子高分组组合 / ETF 动量轮动 / 股债金定期再平衡（基准对照、换手、逐期明细、按调仓期估值）
- [x] 成本敏感性初版（S3-005 部分）：0–50 bps 单边成本网格、平均换手、累计成本拖累、柱状图/表格高亮，因子与策略实验档案同步记录
- [x] 策略级滚动前推（S3-004 策略部分 / S3-008，D-037）：ETF 动量轮动 9 组参数（回看 20/60/120 日 × 持有 1–3 只）共同起点对齐、3 折扩展训练窗选参、样本外收益串联与基准对照、OOS 净值图、全样本最佳参数后视对照、参数台账/警告、策略 Markdown 小节；其余策略返回不可用原因
- [x] 定期定额定投 DCA（S3-003 扩展，D-038）：单只 ETF 每周/每两周/每月/每季开盘价买入 1 单位、不卖出、期末收盘估值；投入回报率、资金加权 IRR（XIRR 二分法）、一次性买入（同总投入）对照、底层 ETF 区间表现/最大回撤、0–50 bps 每笔买入成本敏感性、账户市值 vs 累计投入曲线、买入明细与专门档案 Markdown
- [x] 规则化网格交易（S3-003 扩展，D-040）：单只 ETF 固定网格（步长 2–20%、上下 3–15 格、底仓 20–80%），每日开盘最多执行 1 格、跳空后续逐格补执行、收盘盯市，对照同一 ETF 买入持有；成本敏感性 0–50 bps、成交明细、越界天数与专门档案 Markdown；明确「网格不是稳赚、日线开盘假设偏保守、单边趋势可跑输/卖光」
- [x] Lab UI 收尾（S3-008，D-043）：策略级滚动前推参数热力图（回看 × 持有只数，年化收益/夏普/最大回撤切换、tooltip 年化/夏普/回撤/换手/全样本最佳）；「送入实验室」入口（行情详情按钮、自选行图标、板块领涨股按钮 → `#/lab?tab=attribution&symbols=…` 预填标的，LabPage 按 query 重挂载）
- [ ] 逐日盯市净值细化、涨跌停约束开关/容量估计、因子分组策略滚动前推（S3-003/S3-004/S3-005 剩余）
- [x] PIT 财务面板与价值/质量因子（S3-001/S3-002 扩展）：BaoStock profit/growth 按 pub_date 对齐、ep_ttm / bp / roe_annual / np_yoy（共 10 因子），因子检验页可构建 PIT 财务并带样本外验证
- [x] 事件研究初版（S3-007）：财报公告（按 PIT 公告日）/ 涨停 / 跌停，5 个事件窗 CAR、AR/CAR 时间线、分年度、年报 vs 季报分组、事件样本明细（含涨跌停机械窗口与事件日错位警示）
- [x] 事件研究接入实验档案（S3-007/S3-006，D-041）：`POST /api/lab/experiments/event`（kind=`event`），Markdown 含事件窗统计/逐日时间线/分年度/分组/事件样本明细/复现；档案页新增「事件研究」筛选、卡片摘要与详情（4 卡 + 5 行窗口表 + caveats + Markdown）；示例 `exp-20261220-091734-e0dc63`
- [ ] 事件研究待做：指数调样事件、市场模型/行业调整、盈利 surprise 分组、事件重叠稳健标准误
- [x] 多因子合成与因子相关性（S3-002 扩展，D-035）：因子相关性矩阵（横截面 Spearman 均值、|ρ|≥0.7 高亮、45 对明细）、2–6 因子 rank→z-score 等权合成（缺失重归一、完整 IC/分组/多空/成本/样本外验证）、合成实验档案
- [x] 多因子合成自定义权重与顺序正交化（S3-002 扩展，D-039）：成分权重输入（自动归一化，全 1 等权）、顺序正交化（按选择顺序对前序已正交成分做横截面 OLS 取残差）、合成盒显示权重与正交化顺序、档案保存原始权重 raw_weights 保证回放可复现
- [x] 多因子合成 IC 加权（S3-002 扩展，D-042）：每个信号日只用 exit_date ≤ T 的已实现成分 RankIC，近 N 期（3/6/12）均值、负值截断为 0 后归一，提前 3 期前预热/全 ≤0 退回等权；记录权重历史与每期 IC 计数，验证 4 个调仓周期各自重建滚动权重；前端加权方式三段 + IC 回看期数 + 权重历史折叠表
- [ ] 因子待做：权重优化求解（风险平价/最大 ICIR 等）、TTM 拼接与财务全量构建加速
- [x] 因子中性化（S3-002 扩展，D-036）：市值（log 20 日均流通市值 ≈ 成交额÷换手率）与行业（BaoStock 证监会行业大类查询快照，少于 2 只并入其他）中性化；每日横截面 rank→z 后 OLS 取残差，单因子/多因子合成均可选，至少 10 只股票才回归；行业数据按 universe 缓存于 `data/research/industry_{universe}.json`
- [ ] （暂缓）期货基差与展期、期权隐含波动率微笑；可转债专题（2026-12-20 决定：衍生品相对个人投资者使用较少，暂不作为方向）
- [x] Phase 4 日常闭环规划基线（D-044）：`docs/product/daily-loop-plan.md`（范围边界、每日闭环、本地存储 `data/daily/`、API `/api/daily/*`、`#/daily` 信息架构、M1–M5 里程碑与验收、风险与测试）；同步 route-design / work-items / implementation-plan / technical-design 3.41 / decisions / AGENTS
- [x] Phase 4 M1 每日复盘草稿（S4-005，D-046）：`#/daily`「日常」一级入口（导航 8 项、`G+1..8`）；后端 `daily/store.py` + `daily/review.py`（`DailyReviewService`）与 `/api/daily/review/draft|save|list|{date}`；固定 8 章节草稿 + 各节来源/降级/演示标记 + 「我的记录 / 明日关注」分离保存 + `data/daily/reviews/*.json|md` + 历史载入/复制/导出/删除；态势全景「今日复盘」入口与 `daily-review` 词条
- [x] Phase 4 M2 观察池规则与预警中心（S4-003 + S4-002，D-047）：`daily/alerts.py` 8 类规则（价格上下 / 涨跌幅上下 / 振幅 / 量比 / 新公告 / 快讯关键词）、校验/启停/编辑/删除、评估（缺失字段跳过不伪造、公告/快讯首次基线去重）、冷却持久化、日志上限 1000、已读/清空；`#/daily?tab=alerts` 预警中心；`useAlertMonitor` 页面可见+交易时段 25 秒自动评估、应用内 toast、侧栏未读 badge、可选桌面通知默认关；态势全景/自选面板预警徽标与行铃铛预填；复盘草稿预警章节联动；`alert-rule` 词条（当时 51 条，现 72 条）
- [x] Phase 4 M3 条件选股（S4-001，D-048）：`#/daily?tab=screener`；`daily/screener.py`（7 快照字段、> >= < <= between、1–8 AND 条件、全部自选/自选分组/手动关注池 ≤100、字段/筛选方案 API、缺失字段进入 skipped 不默认命中、结构化命中原因与原始值可复算、板块池 P1 禁用）；手动关注池与筛选方案（≤30）本机保存；结果可加入自选/关注池/送入实验室；词典 `screener`（当时 52 条，现 72 条）
- [x] 全系统巡检（D-049，`docs/product/system-audit-2026-12-20.md`）：修复 glossary 2 处 docSlug 坏链、设置页/基金页/文档过期状态、预警表单 stepMismatch、自选行预警预填竞态、复盘旧日期 404 噪声、条件选股排序行布局；主线对齐确认（只读/数据诚信/无社区情绪/Phase 4 顺序）
- [x] Phase 4 M4 决策/研究日志与规则型偏差提示（S4-006，D-050）：`#/daily?tab=journal`；`daily/journal.py` 本地 `data/daily/journal.jsonl` CRUD（笔记/交易复盘/决策记录、情绪 1–5 或留空、是否按计划、标签、仅实际变化累计修改次数、损坏行容忍）；5 条公开规则型可复盘提示（连续追涨标签、高情绪理由不足、未按计划偏多、未提及退出条件、反复修改；附规则依据与命中条目，无评分/排名/评判）；Markdown/JSON 导出；词典 `decision-journal`（当时 53 条，现 72 条）
- [x] Phase 4 M5 学习任务与进度 + 数据导出与备份（S4-007 + S4-008，D-051）：`daily/learning.py` 本地 `data/daily/learning_progress.json` + `GET/PATCH /api/daily/learning/progress`（第一周 6 个任务、章节已读、概念已读、章节自测作答/自评；局部更新与校验，旧 `localStorage` 章节已读首次加载自动迁移）；学习中心总览「我的学习进度」与清空确认、章节底部可作答并自评的「本章自测题」、概念词典词条标记已读；`daily/backup.py` + `GET /api/daily/backup/export?include_experiments=` / `POST /api/daily/backup/import`（`tradegame-backup` v1 JSON，merge/replace，非法条目进 skipped、失败不破坏旧数据，实验档案可选）；设置页「数据备份与恢复」核对预览/模式/二次确认/导入结果；词典 `learning-progress`、`data-backup`（当时 55 条，现 72 条）
- [x] 学习中心经典专著研读（S4-009，D-052）：新增 12 讲原创中文讲义——《投资科学》Luenberger 6 讲（现金流与固定收益/期望效用与均值方差组合/CAPM-APT 与多因子/绩效评价/远期期货期权定价/风险管理与综合）+《期权、期货及其他衍生品》Hull 6 讲（期货远期与套保/利率 FRA 与互换/期权性质与二叉树/随机过程 BSM 与 Greeks/波动率微笑策略与数值方法/信用衍生品 VaR 与风险管理）；`LearnPage` 新增「经典专著研读」书系卡片与进度；概念词典新增「经典金融理论」分类 14 词条（当时 69 条，现 72 条）、8 大类；教程 10 章 + 经典 12 讲共 22 章，章节自测题/概念已读/进度自动纳入现有学习进度体系；衍生品章节声明仅理论、不接入交易/回测
- [x] PLT-003 日志与诊断包（D-053，2026-12-21）：`data/logs/events.jsonl` 脱敏事件日志（≤300 环形 + JSONL 压缩）；API 校验错误/未处理异常/provider 失败/诊断导出事件；`GET /api/system/diagnostics` + `/export`（版本/环境/11 个 provider/缓存与本机数据计数/目录体积/最近事件，home 路径脱敏为 `~`）；设置页「日志与诊断包」面板导出 JSON；`ProviderRegistry.snapshot()` 补齐 3 个东财子源；pytest 76 passed（`test_diagnostics.py` 2 项）
- [x] PLT-007 自动化回归（D-054，2026-12-21）：`tests/frontend/core.test.mjs`（6 项：格式/指标与无前视/无障碍偏好/词典 72 条 8 类 22 章文档完整性，Node test + Vite SSR 零依赖）；`scripts/smoke-electron.cjs`（Node 内置 WebSocket 直连 CDP 只读巡检 20 路由/页签，0 console/exception/≥400，JSON 报告）；`npm run test:ui` / `smoke:electron` / `verify`
- [x] S1-024 内置 A 股法定节假日交易日历（D-055，2026-12-21）：`scripts/build_cn_trade_calendar.py` → `backend/tradegame_backend/data/cn_trade_dates.json`（2018–2027，2427 交易日，AkShare/Sina；2027 暂定按国务院放假通知推导，D-074）；`trading_calendar.py` + `realtime.get_market_status/latest_trade_date`（节假日休市、上一交易日、超范围标 `covered=false`）；`/api/market/status`/`/api/system/status` 暴露日历信息；设置页显示日历范围；词典 `market-status`/教程 01 同步；`test_trading_calendar.py` 3 项；pytest 79 passed；**D-061 追加覆盖到期提醒**：`calendar_freshness`（ok/ending_soon/expired/unavailable、days_remaining、refresh_needed、warning、refresh_command）+ Settings 顶部黄色提醒（覆盖截止前 31 天）；**D-074 暂定扩展 2027**：AkShare 仍止于 2026-12-31，按国务院办公厅 2027 年放假通知推导 2027 暂定交易日（243 天，JSON 记录 `provisional_years`/`provisional_source`），`calendar_meta` 暴露暂定字段，Settings 运行环境显示“2027 年为暂定，待交易所公告”；用户提示不再包含命令路径
- [x] PLT-004 性能基线本地采样（D-058，2026-12-21）：`performance.py` `RequestMetrics`（1000 环形、nearest-rank p50/p95/p99、`/api/*` 路由模板聚合）+ middleware + `/api/system/performance?routes=` + Electron `TRADEGAME_PROCESS_STARTED_AT` 启动计时；诊断包增 `performance`；前端 `lib/perf.ts` + 设置页「性能基线」面板（首个 API 响应/FCP/长任务/JS 堆/后端路由 p50/p95/p99、刷新采样）；`scripts/perf-baseline.cjs` / `npm run perf:baseline`；`test_performance.py` 2 项；pytest 86 passed；冷启动与运行期基线见 D-058/技术设计 3.54
- [x] PLT-005 无障碍与色觉友好（D-059，2026-12-21）：`lib/a11y.ts`（`tg.a11y.v1` 方向符号/密度/减少动效）+ 设置页「无障碍与显示」；CSS ▲▼ 方向符号、`--text-faint` 对比度提升（关键色 ≥4.5:1）、全局焦点环、skip-link、紧凑密度、reduced-motion；App main/aside 语义与可点击表格行 Enter/Space 键盘激活；`core.test.mjs` 第 6 项；Electron CDP 实测 + `smoke:electron` 19/19；pytest 86 passed
- [x] S1-020 多源行情抽样交叉校验（D-060，2026-12-21）：`source_validation.py` + `scripts/validate_market_sources.py`（腾讯/新浪/东财抽样对比、显式容差、新浪解析、广度 7 项内部一致性、Markdown/JSON 报告）；2026-12-21 实跑报告 `docs/research/source-validation-2026-12-21.md|json`：腾讯/新浪 12/12 可用、price/pct 全一致、创业板指成交额差 63%（不用新浪简版指数成交额校验两市成交额）、东财限流记不可用；`test_source_validation.py` 4 项；pytest 91 passed
- [x] 资金流备用源探测与个股资金流真实历史（D-062，2026-12-21）：`fund_flow_probe.py` + `scripts/probe_fund_flow_sources.py` + `docs/research/fund-flow-probe-2026-12-21.json|md`；东财 clist/ulist 仍限流、push2 fflow 仅 1 行、**push2his fflow 返回完整 30/60 行**；`get_fund_flow` 改 push2his 优先/push2 最新 1 行兜底 → S2-004 个股资金流真实数据恢复（`sh.600519`/`sz.300750` 实测 30 行、3/5/10 日窗口）；新浪板块净流入/新浪个股缺分档/同花顺 401 不强行替代大盘排行；`test_fund_flow_probe.py` 2 项；pytest 93 passed
- [x] S5-001 场外基金真实净值（D-063，2026-12-21）：`fund_data.py`（`EastmoneyFundProvider`：pingzhongdata 全量净值/累计净值/规模/经理 + api.fund lsjz 最新披露 + fundf10 管理/托管/销售服务费）；`FundService` 真实模式（近 3 年累计净值计算阶段收益/年化/回撤/波动/夏普/卡玛，逐只缓存，失败回退 stale 或明确标注演示，混合模式汇总只用真实行）；`ProviderRegistry` 新增 `eastmoney_fund`（11 个 provider）；`/api/funds/overview` 与 `FundsPage` 支持真实/混合/演示/缓存逐行标注、净值/费率/规模/经理/教学星级（样本内夏普分位，非晨星官方）、`GlossaryLink`→`fund-nav`（词典 72 条/8 类）；`test_funds_real.py` 3 项；真实模式 10/10 真实基金约 1.9s；pytest 102 passed、test:ui 6/6、build、smoke 20/20
- [x] S5-002 ETF 折溢价/跟踪误差/费率/前十大持仓（D-064，2026-12-21）：`etf_data.py`（jbgk 档案/费率容错解析、jjcc/zqcc 季报前十大股票/债券、指数日线 `push2his`）+ `etf_service.py`（`EtfService` 档案/行情/指数缓存，失败回退 stale/演示，force_demo 不触网；折溢价优先 IOPV，否则最新披露净值并注明滞后）+ `GET /api/instruments/{symbol}/etf`；`MarketPage` 第 6 个 tab「ETF 资料」（`?tab=etf`）与 `EtfPanel`；词典 `etf-premium`（当时 71 条，现 72 条/8 类）；`test_etf_real.py` 3 项与 `test_etf_profile_endpoint`；真实模式实测 510300 折溢价 +0.02%/1y 跟踪误差 3.01%/3y 2.90%、511010 债券持仓 5 只无跟踪、518880 无持仓、513100 折溢价 +19.26% 无跟踪；pytest 102 passed、test:ui 6/6、build、smoke 20/20
- [x] S5-009 任意基金搜索与「我的基金」（D-066，2026-12-22）：`fund_data.py` FundSearchAPI 解析/过滤（ETF 保留标 `is_etf`）/jbgk 元数据；`FundService` 本机 `data/funds/my_funds.json`（≤30 原子写/容错/去重）、搜索（本地+远程合并/缓存/失败仅本地/force_demo 不触网）、增删（6 位校验/幂等/ETF 拒绝）、overview 合并与 `my_fund_codes`/`is_custom`/动态样本 N；API `/api/funds/search`、`/api/funds/my`；`FundSearchBox` + FundsPage 搜索/徽标/二次确认移除/自动选中；`test_fund_search_my.py` 4 项 + 端点测试；真实 009265/023456/510300 实测；pytest 111 passed、test:ui 6/6、build、Electron 实测
- [x] S5-003 基金深度研究（D-065，2026-12-21）：`fund_research.py`（`FundResearchService`：近 3 年风险调整收益含 Sortino/正收益日占比；同类 5 类粗分类排名并支持并列同值同名次；教学星级解释含全样本排名/分位、同类排名、非晨星官方与缺失官方要素；简化风格箱基于季报前十大持仓与腾讯行情加权中位总市值/PE/PB；债券/商品/QDII/ETF 联接/低权重给不适用原因）+ `FundService.research_series` + `GET /api/funds/{code}/research`；`FundsPage` 下方 `FundResearchPanel`（8 风险卡、星级解释、3×3 风格箱、前十持仓折叠、同类经理/规模/费率表）；词典 `fund-style-box`（72 条/8 类）；`test_fund_research.py` 3 项 + `test_fund_research_endpoint`；真实 110022 3 年年化 -2.77%/夏普 -0.27/最大回撤 -34.04%/索提诺 -0.40/星级 2 星(8/10)/风格 大盘·平衡、同类 4 只管理费均 1.20% 并列 1/4；pytest 106 passed、test:ui 6/6、build、smoke 20/20
- [ ] （暂缓）S4-004 本地模拟组合 / 纸面交易（如后续确认，仅本地只读记账、不接券商）
- [x] PLT-001 / PLT-002 Windows 安装包与安装器内更新模式（D-071，2026-12-22）：`scripts/build-backend.cjs` + `backend/packaging/tradegame_backend.spec` PyInstaller 冻结后端（无 .py/头文件源码，`--collect-all` 过滤源码）；`scripts/build-installer.cjs` 暂存守卫（仅 `dist/`、Electron 入口、图标、最小 package.json）+ electron-builder NSIS 辅助安装；`app.asar` 13 条目 2.46 MB（无 node_modules/sourcemap）；`resources/backend` 175.3 MB + 22 章教程 extraResources；`release/TradeGame-Setup-0.1.0.exe` 174.0 MB；安装器检测已有安装走更新模式，用户数据固定 `%APPDATA%\TradeGame\data`，升级前自动备份 v2 到 `backups/pre-upgrade-*.json`；静默安装/更新/卸载保留数据实测；`docs/product/packaging.md`、技术设计 3.67、决策 D-071、README/AGENTS/教程同步
- [x] PLT-006 AI 助手与智能可达性（D-072，2026-12-22）：`backend/tradegame_backend/ai/`（`AiConfigStore` 多配置 + Windows DPAPI 密钥掩码 + `/models` 探测；`OpenAIModelClient` OpenAI 兼容流式 chat/tool_calls；`SkillLibrary` 9 内置 SKILL.md + zip 导入/校验/启停/删除；`ToolRegistry` 49 个只读工具 + 统一 meta/裁剪；`SessionStore` 会话持久化；`AiService` agent 循环/SSE/sources/MCP）；`glossary_index.json` 由 `build:ai-glossary` 同步 72 词条；API `/api/ai/*` + `/api/mcp` + `/mcp`（initialize/tools/resources）；`#/assistant` 页面（会话/流式/工具轨迹/来源/上下文/模型/技能/MCP 面板）与全站标题栏「问 AI」、`NAV_ITEMS` 9 项（G+1..9）；`test_ai.py` 6 项、core 第 7 项、pytest 120 passed、test:ui 7/7、Electron Mock 实测、安装包重建含 AI 资源

## 免责声明

本项目仅用于个人学习与研究，不构成任何投资建议。市场有风险，历史数据与回测结果不代表未来表现，演示数据不得用于任何真实投资决策。
