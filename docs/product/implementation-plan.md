# 多阶段实施计划（Iteration / 交付批次）

> 日期：2026-12-19  
> 配套：`docs/product/route-design.md`（路线与原则）、`docs/product/work-items.md`（工作项编号与验收）、`docs/product/technical-design.md`（技术设计）  
> 说明：下面的“体量”用相对等级（S ≈ 0.5 天内、M ≈ 1–2 天、L ≈ 2–3 天，专注开发估算，不含等待用户确认时间）。**不追求一步到位**：每个迭代都是可运行、可演示、可验收的小闭环；每完成一个值得看的批次就启动程序给用户看。

## 0. 执行规则

1. **垂直切片**：每个迭代尽量包含「数据/接口 → 测试 → UI → Electron 启动验收 → 更新文档」，避免先做半个月底层再见不到界面。
2. **先真实、后增强**：优先接入免费、可批量、真实的数据源；没有真实来源的东西不编造（尤其社区情绪/AI 舆情）。
3. **降级优先**：任何真实数据接口都必须有缓存/演示兜底和错误状态；演示数据必须显式标注。
4. **每批体量可控**：单批 ≤ 2–3 天；大阶段拆成 3–5 个批次；每批完成后更新 `work-items.md` 状态。
5. **用户可见**：阶段/批次完成 → 构建 → 启动 Electron 给用户看 → 根据反馈再迭代。
6. **先文档后编码**：路线、技术方案、工作项、口径在编码前落盘；代码与文档同批更新。

---

## 1. 总览

| 阶段 | 批次 | 主题 | 体量 | 主要产出 | 状态 |
|---|---|---|---|---|---|
| **Phase 0** | — | 基础骨架 | 已完成 | 桌面壳、日线数据、行情、基金演示、实验室、回测、教程、设置 | ✅ |
| **Phase 1** | 1.0 | 数据摸底与口径验证 | S–M | `docs/research/data-sources-phase1.md`（初版 + clist 限流/备用源记录） | ✅/持续 |
|  | 1.1 | 后端数据底座 + API | M | 快照/分时/广度/板块/异动/资金/快讯/公告 + 缓存/降级 + 测试 | ✅ 初版完成 |
|  | 1.2 | 态势全景骨架（前两排） | M | 替换总览：资产条 + 指数分时三联 + 市场广度与温度 + 数据溯源/五态 | ✅ 完成 |
|  | 1.3 | 板块 + 异动/资金 + 快讯 + 自选实时化 | L | 六区完整 + 板块详情简页 + 快讯/公告 + 自选实时快照 | 🟡 初版完成（行业/概念/地区新浪备用源 D-056、资金流 3/5 日窗口 D-057 已接入；资金流真实备用源与个股资金流备用源待补） |
|  | 1.4 | 联动/搜索/性能/验收 | M | Ctrl+K 全局搜索、下钻联动、快捷键基础、性能与 5 问验收、更新文档 | 🟡 初版完成（Ctrl+K/下钻/快捷键/性能基线已补；待用户验收） |
|  | 1.5 | 缓冲与打磨 | S–M | 口径词典/概念卡、密度微调、真实源连续采样修正 | 🔜 待用户反馈后进入 |
| **Phase 2** | 2.1 | 标的详情统一壳 + 分时/盘口 | M–L | 统一详情页框架、分时升级、五档盘口、分时成交 | ⏳ |
|  | 2.2 | K 线增强 + 资金流面板 | M | 分钟 K/指标、个股资金流、板块联动 | ⏳ |
|  | 2.3 | 基本面/资讯/板块题材 | L | 基本面摘要、公告/研报/新闻时间线、板块与题材页、同业对比 | ⏳ |
|  | 2.4 | ETF/基金专属 + 学习嵌入 | M | 折溢价/成分/跟踪误差、概念卡与教程入口 | ⏳ |
| **Phase 3** | 3.1 | 因子数据层（PIT） | M–L | 截面行情/估值/财务、数据版本（Parquet） | ✅ 初版 |
|  | 3.2 | 因子分组/IC/换手 | M | 10 因子、相关性、合成（等权/自定义/IC/正交化）、中性化 | ✅ 初版 |
|  | 3.3 | 多策略回测 + 滚动验证 | L | 5 策略（含定投/网格）、ETF 动量 walk-forward、成本敏感性、热力图 | ✅ 初版 |
|  | 3.4 | 事件研究与实验档案 | M | 财报/涨停/跌停事件研究；四类实验自动落盘 | ✅ 初版 |
| **Phase 4** | 4.1（M1） | 每日复盘草稿 | M | `#/daily` + 固定章节草稿聚合/我的记录/保存/历史/导出（S4-005） | ✅ 完成（2026-12-20，D-046） |
|  | 4.2（M2） | 观察池规则 + 预警中心 | L | `daily/alerts.py` + `/api/daily/alerts/*` + `#/daily?tab=alerts` 规则/评估/冷却/日志 + 全局监控 toast + 自选徽标（S4-003 + S4-002） | ✅ 完成（2026-12-20，D-047） |
|  | 4.3（M3） | 条件选股（候选池内） | M–L | 字段目录、条件运行、命中原因、跳过统计、预设、关注池（S4-001） | ✅ 完成（2026-12-20，D-048） |
|  | 4.4（M4） | 决策/研究日志与偏差提示 | M | 本地 JSONL 日志、规则型提示、导出（S4-006） | ✅ 完成（2026-12-20，D-050） |
|  | 4.5（M5） | 学习任务/进度 + 导出备份 | S–M | 学习中心进度、备份导入导出（S4-007 + S4-008） | ✅ 完成（2026-12-20，D-051） |
| **Phase 5** | 5.1 | 基金真实净值 + ETF 分析 | M–L | 替换演示净值（S5-001 ✅ D-063）、折溢价/跟踪误差/成份/费率（S5-002 ✅ D-064）+ 基金深度研究（S5-003 ✅ D-065） | ✅ 完成（2026-12-21，方向 B） |
|  | 5.2 | 可转债 / 期货基差 | M–L | 双低与条款、基差/展期/主力拼接（⏸ 衍生品暂缓） | ⏸ 暂缓 |
|  | 5.3 | 期权 T 型报价/IV/Greeks | M–L | 期权链、BS 定价、波动率微笑（⏸ 衍生品暂缓） | ⏸ 暂缓 |
|  | 5.4 | 多市场与宏观日历 | M–L | 港股/美股指数与行情、财经日历 | ⏳ |
| **Phase 6** | 6.1 | 打包/更新/诊断 | M–L | Windows 安装包、数据迁移、诊断包 | ✅ 打包/更新/数据升级备份已完成（D-071） |
|  | 6.2 | 可溯源 AI 助手 | L | 复盘草稿、自然语言选股→可复现条件、引用来源 | ✅ AI 助手/工具/技能/MCP（D-072） |

---

## 2. Phase 1 详细拆分（已完成参考）

### 1.0 数据摸底与口径验证（S–M，已完成初版）

- 实测数据源：腾讯快照/分时、东财 ulist 涨跌家数、涨停/跌停/炸板池、板块列表/成分、异动/资金流排行、新浪 7×24、东财公告。
- 产出：`docs/research/data-sources-phase1.md`；锁定 Phase 1 接口与降级策略。
- 待办：连续 3 个交易日采样、限频验证；属于持续事项，不阻塞 1.1。

### 1.1 后端数据底座 + API（M）

- 新增/扩展 provider：`TencentProvider`（快照、分时）、`EastmoneyRealtimeProvider`（ulist、榜单、板块、涨停池、公告）、`SinaNewsProvider`（7×24）；注册到状态表（含 source/is_demo/as_of/stale）。
- 新增服务：`SituationService`（或拆 `QuoteService/IntradayService/BreadthService/SectorService/FlowService/NewsService`），带内存 TTL 缓存与 stale 回退；演示 provider 覆盖所有新接口。
- 新增 API（详见 `technical-design.md`）：
  - `GET /api/market/index-strip`
  - `GET /api/market/intraday/{symbol}`
  - `GET /api/market/breadth`
  - `GET /api/market/sectors?kind=industry|concept|region&limit=`
  - `GET /api/market/sector/{code}`
  - `GET /api/market/movers?metric=speed|change_5m|amount&limit=`
  - `GET /api/market/moneyflow?period=today&limit=`
  - `GET /api/market/news?limit=`
  - `GET /api/market/announcements?symbols=...`
  - 升级 `GET/POST/DELETE /api/watchlist`（实时快照 + 迷你走势）
- 测试：全部新接口在 `force_demo` 下 pytest；真实数据的冒烟脚本可单独运行，不进 CI 网络依赖。
- 验收：接口返回 schema 稳定；每个响应有 `source/source_label/is_demo/as_of/stale`；真实源失败自动回退缓存/演示；`pytest` 通过。

### 1.2 态势全景骨架（前两排）（M）

- 用 `SituationPage` 替换原 `DashboardPage`（导航“总览”改为“全景”或保留“总览”；默认首页）。
- 布局：顶部资产条；第一排三幅指数分时（上证/深证/创业板）并排 + 右侧/下方广度与温度面板。
- 组件：`IndexStrip`、`IntradayChart`（复用 EChart，白线价/黄线均价/量柱、午休压缩、hover 十字线）、`BreadthPanel`、`ProvenanceMeta`、统一面板状态（loading/empty/error/stale/demo）。
- 数据：`useLiveApi` hook 支持轮询（交易时段 5–10s；休市 60s/手动）、页面不可见暂停；失败保留旧数据并显示 stale。
- 验收：启动 Electron，能看到真实的指数分时、涨跌家数、涨跌停、温度；离线演示模式也完整可见；无控制台错误。**此批次完成即启动给用户看。**

### 1.3 板块 + 异动/资金 + 快讯 + 自选实时化（L）

- 板块主线面板：行业/概念/地区 tabs，涨幅/主力净流入/领涨股，点击领涨股→详情，点击板块→板块简页（`#/sector/:code`）。
- 异动雷达：涨速 / 5 分钟涨跌 / 成交额 Top 列表（按 metric 切换），行内显示涨跌幅、成交额、换手、涨速；口径 tooltip。
- 资金流排行：今日主力净流入 Top 与净流出 Top（多日 3/5 日暂不纳入本批，后续验证后再加）。
- 快讯面板：7×24 快讯（截断标题 + 时间 + 来源链接），可切换“只看自选相关”（按自选名称/代码过滤）；公告：自选相关公告列表/切换。
- 自选观察池：实时价格/涨跌幅/成交额/换手/PE + 迷你分时/走势；保留旧接口兼容；操作增删。
- 验收：首屏六区齐全，30 秒内回答五问；真实源数据与演示标识、刷新频率、下钻均可用。**完成后启动给用户看。**

### 1.4 联动 / 搜索 / 性能 / 验收（M）

- `Ctrl+K` 全局搜索弹窗：标的（本地目录 + 腾讯 smartbox 全市场：A 股/港股/指数/ETF/LOF，支持代码/名称/拼音首字母/全拼）、页面、教程章节；`Esc` 关闭、回车选择；快捷键帮助。
- 下钻联动：自选/榜单/板块/快讯 → 详情/板块页/相关列表；返回保留上下文；顶部资产条点击切换到行情页（指数分时大图）。
- 性能：首屏接口并行、面板级错误边界、骨架屏、避免无意义重渲染；记录启动与接口耗时。
- 口径词典 1.0：至少覆盖 Phase 1 指标，面板标题旁 `?` 弹出定义/公式/来源/局限。
- 验收：5 问脚本走查、Electron 启动演示、截图存档、更新 README/教程/work-items/decisions。

### 1.5 缓冲与打磨（S–M）

- 根据实测结果调轮询周期、字段异常处理（停牌、无涨跌幅、新股）。
- 密度/排版微调（1440×900 与 1920×1080）；空态/错误态文案。
- 真实源失败演练（断网/封接口），确认降级与演示模式无违和。

---

## 3. Phase 2–6 粗略拆分（后续细化）

### Phase 2 标的详情 2.0（约 4 批，M–L）

- **2.1** 统一详情壳 + 分时/五档盘口/分时成交（复用腾讯/东财 L1 数据；L2 不做）。验收：从全景点击任意标的，3 秒内看到分时 + 五档 + 成交。
- **2.2** K 线增强（分钟 K、指标、区间统计）+ 个股资金流面板 + 所属板块联动。
- **2.3** 基本面摘要（F10 精简）+ 资讯/公告/研报时间线（事实/观点分开）+ 板块与题材页 + 同业对比。
- **2.4** ETF/基金专属（折溢价/成分/跟踪误差/费率）+ 学习嵌入（概念卡、教程、实验提示）。

### Phase 3 研究实验室 2.0（约 4 批，M–L）

- **3.1** 因子数据层：行情/估值/财务 PIT，DuckDB 落地，数据版本。
- **3.2** 因子分组 / IC / 换手实验 UI（动量/价值/质量/低波）。
- **3.3** 多策略回测（ETF 轮动、再平衡、定投）+ 滚动前推 + 成本/涨跌停敏感性。
- **3.4** 事件研究（财报/涨停/指数调样）+ 实验档案自动落盘。

### Phase 4 选股 · 预警 · 复盘（设计基线：`docs/product/daily-loop-plan.md`，D-044）

> 2026-12-20 用户确认：衍生品（bond/swap/option/future）对个人投资者使用较少，暂不作为方向；下一阶段聚焦**日常闭环**。S4-004 本地模拟组合/纸面交易暂缓；全市场扫描不默认承诺（需另做数据探针）。
> 进展：**M1（4.1，S4-005）每日复盘草稿**、**M2（4.2，S4-003 + S4-002）观察池规则与预警中心**、**M3（4.3，S4-001）条件选股（候选池内 v1）**、**M4（4.4，S4-006）决策/研究日志与规则型偏差提示**、**M5（4.5，S4-007 + S4-008）学习任务与进度 + 数据导出与备份** 已于 2026-12-20 全部上线（D-046 / D-047 / D-048 / D-050 / D-051）；Phase 4 非暂缓项完成。

- **M1（4.1，S4-005）每日复盘草稿**（M，首批）：`daily/review.py` + `GET /api/daily/review/draft?date=`、`POST /api/daily/review/save`、`GET /api/daily/review/list`、`GET/DELETE /api/daily/review/{date}`；固定章节（市场概览 / 板块主线 / 资金流 / 自选与观察池 / 预警触发占位 / 公告快讯 / 实验与学习 / 我的记录）；本地 `data/daily/reviews/YYYY-MM-DD.json|md`；`#/daily` 页面壳 + 「每日复盘」页签（生成/编辑/保存/历史/复制/导出）；各节来源/时间/演示/降级显式标注；态势全景「今日复盘」快捷入口。
- **M2（4.2，S4-003 + S4-002）观察池规则与预警中心**（L，可拆 M2a 存储/CRUD/评估/冷却/日志 + M2b 轮询/应用内提示/可选桌面通知/徽标）：规则作用域单只/自选/分组；类型价格上下、涨跌幅上下、振幅、量比（可得时）、新公告、快讯关键词；`POST /api/daily/alerts/evaluate` 幂等评估；日志上限 1000；冷却持久化；仅应用运行时评估；自选行「设置预警」。
- **M3（4.3，S4-001）条件选股**（M–L，可拆 M3a 候选池/字段/条件/预设 + M3b 可选板块池与 K 线派生字段）：v1 候选池 watchlist / watchlist_group / custom（≤100）；批量快照字段 + 缺失进 `skipped`；`hit_reasons` 可复算；结果可下钻/加入自选/关注池/送入实验室；明确“筛选线索，不构成建议”。
- **M4（4.4，S4-006）决策/研究日志与偏差提示**（M）：`data/daily/journal.jsonl`；不涉及真实资金；规则型提示（追涨标签、计划缺失、情绪极端且理由为空等）；导出。
- **M5（4.5，S4-007 + S4-008）学习任务与进度 + 数据导出与备份**（S–M）：第一周任务清单/自测记录/概念卡已读；`settings` 页「数据备份与恢复」导出/导入（merge/replace，非法条目 `skipped`）。
- **后续增补（4.6，S4-009，D-052，2026-12-21）学习中心经典专著研读**：Luenberger《投资科学》6 讲 + Hull《期权、期货及其他衍生品》6 讲（原创中文讲义，22 章）；经典研读书系卡片；「经典金融理论」词典分类 14 词条（现 72 条/8 类，含 `fund-nav`、`etf-premium`、`fund-style-box`）。

### Phase 5 深水区（基金方向 B 与基金模块 2.0 S5-009~011 已完成；S5-012 部分完成（黄金）；⏸ 衍生品仍暂缓）

> 2026-12-20 用户决定：债券/互换/期权/期货等衍生品暂缓；真实基金净值/ETF 折溢价不阻塞 Phase 4。
> 2026-12-21 用户确认继续 **B（真实基金净值深水区，安装包不急）**：S5-001 场外基金真实净值（D-063）、S5-002 ETF 折溢价/跟踪误差/费率/前十大持仓（D-064）与 S5-003 基金深度研究（D-065）均已完成；衍生品仍暂缓，后续增强待用户确认。

- **5.1（✅ 完成）** 基金真实净值替换演示（S5-001，D-063）+ ETF 折溢价/跟踪误差/费率/前十大持仓（S5-002，D-064）+ 基金深度研究（S5-003，D-065）。
- **5.2（✅ 2026-12-22 完成，设计基线 `docs/product/fund-module-2-plan.md`）** 基金模块 2.0：任意基金搜索与「我的基金」（S5-009，D-066）、基金经理任职/规模变动历史（S5-010，D-067）、基金对比（2–4 只）与同类分位扩展（S5-011，D-068）均已完成；可选 ETF 跟踪误差覆盖扩展（S5-012）部分完成（D-069）：黄金 518880 已接入黄金9999 现货日线；债券 000140 无可用历史、QDII 非同口径保留未计算原因，探针报告已落盘。
- **5.2** 可转债专题、期货基差/展期。
- **5.3** 期权 T 型报价/IV/Greeks。
- **5.4** 港股美股与宏观日历。

### Phase 6 平台与 AI（约 2–3 批，M–L）

- 打包安装包、数据迁移、诊断包、性能基线、无障碍。
- 可溯源 AI 助手（引用本地数据、自然语言选股转可复现条件、复盘草稿）。

---

## 5. 交付进展记录

### 2026-12-22 · AI 助手、模型配置、只读工具/技能与 MCP（PLT-006，D-072）

- **后端**：新增 `backend/tradegame_backend/ai/`：`AiConfigStore`（多配置/DPAPI 密钥/探测记录）、`OpenAIModelClient`（`/models` + 流式 `/chat/completions` + tool_calls 累积）、`SkillLibrary`（9 内置 SKILL.md + zip 导入/校验/启停/删除）、`ToolRegistry`（49 个只读工具、统一 meta/裁剪/错误信封）、`SessionStore`（`data/ai/sessions/ais_*.json`）、`AiService`（历史裁剪、系统提示+技能目录+页面上下文、工具循环≤12 步、SSE 事件、sources、MCP 分发）；`AiService` 挂 `AppServices.ai`；schema/API 新增 `/api/ai/config|profiles|models/discover|skills*|tools|mcp/info|sessions*|chat`、`/api/mcp` 与 `/mcp`；`scripts/build-ai-glossary.mjs` 生成 72 条词典索引。
- **前端**：`AssistantPage.tsx`（会话列表/新建/删除、SSE 流式、工具轨迹、来源 chips、快捷提示、上下文 chip、技能下拉、停止生成、设置弹窗）+ `AssistantSettings.tsx`（模型多配置/探测/掩码/清除密钥、技能查看/启停/删除/zip 导入、MCP 端点/配置示例/工具分组）+ `types.ts`/`styles.css`；`App.tsx` 导航 9 项（G+1..9）、`#/assistant` 路由、标题栏「问 AI」带当前页面上下文；`CommandPalette` 加 AI 页面项；`SettingsPage` 路线图/本地存储更新。
- **打包/安全**：`pyproject.toml` 加 `httpx>=0.28`；PyInstaller spec datas 增 `ai/builtin_skills` 与 `ai/glossary_index.json`；`build-installer.cjs` 自动同步 AI 词典；`data/ai/**` 不进备份 v2/诊断包/日志；工具全部只读。
- **测试/实测**：`backend/tests/test_ai.py` 6 项（配置/探测/DPAPI、OpenAI 流式解析、技能安全、工具覆盖与只读、Agent SSE/sources/max_steps/未配置、会话与 MCP）；`test:ui` 加第 7 项（AI 词典与 glossary.ts 同步）；全量 pytest **120 passed**、test:ui **7/7**、build 通过；Electron + 本地 Mock OpenAI 服务实测未配置欢迎态→保存 Mock 配置（DPAPI 密文/界面掩码）→工具调用轨迹+流式回答+来源→模型探测 2 个模型→MCP 分组/端点→标题栏「问 AI」上下文；smoke 21 路由；重新构建安装包（含 AI 资源）并验证（详见 `docs/product/ai-assistant-plan.md`）。
- **文档**：`docs/product/ai-assistant-plan.md`、decisions D-072、technical-design 3.68、work-items PLT-006、README/AGENTS/教程 00/08/SettingsPage/packaging 说明同步。
- **局限**：依赖用户配置模型质量，存在误读/幻觉风险（已用只读工具+来源 meta+技能规则降低，尚无自动幻觉评测集）；MCP 仅本机 HTTP 无鉴权/无 stdio 启动器/端口随会话变化；无 AI 写操作（设计如此）；AI 配置/会话/技能不进备份；不内置模型或 API Key。

### 2026-12-22 · Windows NSIS 安装包与安装器更新模式（PLT-001 / PLT-002，D-071）

- **构建链**：`npm run build:backend`（PyInstaller onedir，`backend/packaging/entrypoint.py` + spec，过滤 `.py/.pyx/.pxd/.h/...` 源码/头文件）；`npm run build:installer`（Vite 编译 → 暂存守卫 → 后端冻结 → electron-builder NSIS）；`electron-builder.config.cjs` 使用 `beforeBuild => false` 排除 node_modules，asar 13 条目 2.46 MB；`extraResources` 为冻结后端与教程；输出 `release/TradeGame-Setup-0.1.0.exe`（174 MB）。
- **安装器/数据**：辅助式 NSIS（per-user、可选目录、快捷方式）；检测已有安装自动进入更新模式；打包版 `userData=%APPDATA%\TradeGame`、数据目录 `%APPDATA%\TradeGame\data`；`TRADEGAME_DOCS_DIR/TRADEGAME_APP_VERSION/TRADEGAME_BACKEND_PORT` 传入冻结后端；`snapshotBeforeUpgrade` 在版本变化时自动导出 v2 备份到 `backups/pre-upgrade-*.json` 并写 `app_version.json`；`deleteAppDataOnUninstall=false`。
- **验证**：后端冻结 exe 独立健康/真实基金/22 教程正常；静默安装 35.2s/536.1 MB/源码类 0；已安装程序 CDP 实测；模拟 0.0.9→0.1.0 覆盖安装 46.3s 数据保留、生成升级前备份；卸载移除程序/注册表但保留用户数据（测试数据已清理）；全量 pytest **114 passed**、test:ui 6/6、build 通过、开发 smoke 20/20。
- **文档**：`docs/product/packaging.md`、decisions D-071、technical-design 3.67、work-items PLT-001/002、README/AGENTS/教程 00/SettingsPage 同步。
- **局限**：未代码签名（SmartScreen 提示）；无在线自动更新（无服务器，按约定）；`schema_version=1` 仅记录；首次构建依赖网络镜像；安装包约 174 MB。

### 2026-12-22 · 收尾：备份 v2 纳入「我的基金」与文档状态对齐（D-070）

- **后端**：`daily/backup.py` 升至 v2（兼容导入 v1），新增 `funds` 分区、`includes`/`counts.my_funds`，按 watchlist→alerts→screener→reviews→journal→learning→funds→experiments 顺序导入；`FundService.export_my_funds_data/import_my_funds_data` 本地校验（6 位码/名称/拒绝场内 ETF/样本不重复/≤30；merge 冲突跳过；replace 全无效保留；原子写）并接入 `AppServices.backup`。
- **前端**：`BackupPanel` 分区标签/计数/摘要加入「我的基金」，本地文件校验接受 v1/v2，replace 二次确认与提示更新；`SettingsPage` 路线图说明备份 v2。
- **文档**：decisions D-070、technical-design 3.47/3.66、work-items S4-008/S5-009、README/AGENTS/教程 00/03/`daily-loop-plan`/`fund-module-2-plan`/`route-design` 状态对齐（基金模块 2.0 完成、备份 v2、下一步主线待确认）、glossary `data-backup`。
- **测试/实测**：`test_daily_learning_backup.py` 3 项（v2 导出/清空后 replace 恢复/merge 冲突与非法 ETF 跳过/replace 全无效保留/v1 兼容）通过；全量 pytest **114 passed**、`test:ui` 6/6、`build:ui` 通过、`smoke:electron` 20/20；Electron 设置页核对预览含「我的基金」、v1/v2 提示与导入结果正常。
- **局限**：备份不含行情缓存，实验档案仍需勾选；我的基金仅备份本机元数据；replace 覆盖不可撤销；不构成投资建议。

### 2026-12-22 · ETF 跟踪误差覆盖扩展探针（S5-012 部分完成，D-069）

- **探针**：`docs/research/etf-tracking-source-probe-2026-12-22.md`：东财 `118.AU9999` 黄金9999 现货日线可用（lmt=800 至 2023-09-04）；债券 000140 东财 `1.000140` 空、新浪 `sh000140` null；NDX/USDCNH 可得但 513100 合同基准为汇率调整后总收益指数且 QDII 净值时区/披露错位，非同口径不接入。
- **后端**：`etf_data.py` `INDEX_MAP` 增 `518880→("118.AU9999","黄金9999","118.AU9999")`、`fetch_index_kline` 接受 `\d+\.[A-Za-z0-9]+` secid、新增 `TRACKING_CAVEATS_COMMODITY`、`TRACKING_SKIP_REASONS` 更新；`etf_service.py` 黄金现货来源标签与商品 caveats、demo 黄金模拟跟踪标演示。
- **测试/实测**：`test_etf_real.py` 5 项通过；真实模式 518880：1y（241 日）TE 0.0006 / 偏离 -0.0051（基金 -20.98% vs 现货 -20.47%），3y（729 日）TE 0.0014 / 偏离 -0.0309（+63.49% vs +66.58%）；债券/QDII 仍显示未计算原因。全量 pytest 114 passed、test:ui 6/6、build、smoke 20/20；Electron 518880 ETF 资料页实测。
- **文档**：decisions D-069、technical-design 3.65、work-items S5-012、README、AGENTS、教程 03、glossary `etf-premium`、探针报告。
- **局限**：仅黄金 518880；现货无持有成本/税费与基金现金拖累/估值时点差异；债券/QDII 未覆盖；不构成投资建议。

### 2026-12-22 · 基金对比（2–4 只）与同类分位扩展（S5-011，D-068）

- **后端**：`FundResearchService.compare(codes)`（规范化 `fund.` 前缀/去重保序；2–4 只与未知基金校验；`ThreadPoolExecutor` 并行调用 `research` 保持顺序；精简对比项不含 peers；响应 codes/items/generated_at/is_demo/stale/4 条 caveats/disclaimer）；API `POST /api/funds/compare`（`FundCompareRequest`）；`force_demo` 演示且不触网。
- **前端**：新增 `src/components/fund/FundComparePanel.tsx`（POST 差异加载/刷新/收起/错误态；列=基金、20 行指标：类别/经理+从业年限/规模/费率/教学星级/阶段收益/年化波动/夏普/索提诺/回撤/卡玛/正收益日占比/全样本与同类夏普排名/简化风格箱或原因/数据状态；caveats+disclaimer+词典链接）；`FundsPage` 增加复选框列（≤4、stopPropagation、aria-label）、已选 chips/开始对比/清空/上限提示、`pending` 清理与删除我的基金联动关闭对比；`types.ts`/`styles.css` 同步；smoke `#/funds` 断言对比栏与复选框 ≥10。
- **测试/实测**：`test_fund_research_compare_validation_and_payload` + `test_api.py::test_fund_compare_endpoint`；顺带修复 `test_daily_alerts` 交易时段依赖断言；全量 pytest **114 passed**；test:ui 6/6；build 通过；`smoke:electron` **20/20**。Electron 实测 `#/funds`：勾选 110022 与 519736 → 对比栏 chips → 开始对比 → 2 列 20 行对比表（经理 萧楠/王崇、星级 2/3、近3年年化 -2.77%/+4.53%、夏普 -0.27/0.18、最大回撤 -34.04%/-20.14%、风格箱 大盘·成长/大盘·价值）与 caveats 正常。
- **局限**：首次最多 4 只并行请求可能耗时数秒（缓存后较快）；对比表不含 peers/持仓明细；风格箱随行情/报告期变化，债券/商品/QDII/ETF 联接不生成；教学星级/同类排名随我的基金增删变化且非晨星官方；演示/缓存逐项标注；不构成投资建议。

### 2026-12-22 · 基金经理任职/规模变动历史（S5-010，D-067）

- **后端**：`fund_data.py` `parse_pingzhongdata` 增 `manager_details`（workTime/fundSize/profit 三档）与 `scale_history`（近 5 季度）；新增 `parse_manager_history_html` 解析 jjjl「基金经理变动一览」；`fetch_fund`/`research_series` 透传字段；`EastmoneyEtfProvider.fetch_manager_history`；`FundResearchService` 新增 `_manager_cache`（6h/24h，可回退 stale）、`_manager_profiles_block/_manager_history_block/_scale_history_block` 与演示确定性生成，研究响应新增 `manager_profiles/manager_history/scale_history`（available/reason/source/is_demo/stale/note/caveats）。
- **前端/词典**：`types.ts` 新增经理/规模块类型；`FundResearchPanel` 在风格箱与同类对比之间新增「经理与规模历史」：现任经理卡（从业年限/在管规模/任期收益·同类平均·沪深300，源站口径提示）、近 5 季度规模条形与环比、基金经理变动表（现任高亮、来源与 caveats 折叠）；`styles.css` 同步；smoke `#/funds` 断言补充；词典保持 72 条/8 类（更新说明）。
- **测试/实测**：新增 `test_parse_manager_history_and_pingzhong_history_fields` 并扩展 research 真实/demo/失败与端点测试；全量 pytest **112 passed**；test:ui 6/6；build 通过。真实 110022：萧楠 14年又88天 / 175.06亿(7只基金) / 任期收益 +272.45%、同类平均 +163.48%、沪深300 +73.89%（2026-12-21）；经理变动 7 行（2025-04-12 至今现任 1年又254天 -12.54% 等）；规模 169.49→101.09 亿（5 季度）；Electron 实测区块文案/条形/7 行表/当前行高亮正常，`smoke:electron` 20/20。
- **局限**：规模仅 5 季度；经理源站展示文本/百分比非官方认证，在管规模可能含共管基金；jjjl 页面失败仅该块不可用；经理变动为单基金层面且共管重叠；历史回报不代表未来；不构成投资建议。

### 2026-12-22 · 任意基金搜索与「我的基金」（S5-009，D-066）

- **后端**：`fund_data.py` 新增 `is_etf_fund_name`/`parse_fund_search_payload`（过滤非基金/空 FundBaseInfo、保留 ETF 标 is_etf、去重）与 `EastmoneyFundProvider.search_funds/fetch_basic_meta`；`services.py` 新增 `map_fund_category/map_fund_risk/_default_demo_params`、`FUND_CATEGORY_ORDER` 增「其他」、`fee_rate` 可空（不补 0）；`FundService` 增加 `data/funds/my_funds.json` 存储（≤30、原子写、容错、去重）、`search_funds`（本地+远程合并/缓存/远程失败仅本地）、`add_my_fund`（6 位校验/幂等/30 上限/ETF 拒绝/force_demo 禁非样本/真实取价与档案）、`remove_my_fund`、`find_raw_fund`、`my_fund_codes`；overview 合并样本+我的基金并输出 `my_fund_codes`/`is_custom`，星级/免责声明动态 N 提示；`FundResearchService`/`research_series` 改用 `find_raw_fund`；API `GET /api/funds/search`、`POST /api/funds/my`、`DELETE /api/funds/my/{code}`（`schemas.FundMyRequest`）。
- **前端**：新增 `src/components/fund/FundSearchBox.tsx`（防抖搜索/结果徽标/场内 ETF 提示/查看/加入/6 位代码回车加入/来源演示提示）；`FundsPage` 接入搜索框、`pendingSymbol` 等重载后选中新基金、表格与详情「我的基金」徽标、二次确认移除、统计卡含我的基金 N 只；`types.ts`/`styles.css` 同步。
- **测试/实测**：新增 `backend/tests/test_fund_search_my.py` 4 项 + `test_api.py::test_funds_search_and_my_endpoints`；全量 pytest **111 passed**；test:ui 6/6；build 通过。真实探针与 Electron：搜索 009265 0.36s → 加入约 0.47s → overview 11 只（自定义项 主动权益/管理费 1.20%/萧楠）→ research 正常（同类组 5 只、样本 11、风格 大盘·平衡）；023456 债券型加入/自动选中/移除；510300 ETF 被拒绝并提示；移除后回 10 只。
- **局限**：搜索源可能限流/改版（失败仅本地）；远程最新净值滞后以详情为准；场内 ETF 不加入；我的基金已纳入备份 v2（D-070）；jbgk 失败时分类可能「其他」、费率 null；样本分位/教学星级随增删变化，非晨星评级。

### 2026-12-21 · 基金深度研究：风险调整收益 / 风格箱代理 / 教学星级解释 / 同类对比（S5-003，D-065）

- **后端**：新增 `backend/tradegame_backend/fund_research.py`（`FundResearchService(settings, registry, funds, provider, tencent)`：近 3 年累计净值风险指标含 Sortino（MAR=2%）/正收益日占比/最好最差单日；同类对比（本地目录 5 类粗分类、真实/演示分组、近1年/近3年/夏普/最大回撤/管理费率组内排名，并列同值同名次）；教学星级解释（本页真实基金夏普排名/分位 + 同类组排名，明确非晨星官方及缺失官方要素）；简化风格箱代理（季报前十大持仓 + 腾讯行情加权中位总市值/PE/PB，≥1500 亿大盘/≥500 亿中盘，PE/PB 阈值价值/平衡/成长；债券/商品/QDII/ETF 联接/前十大权重<15%/档案失败给出不适用原因）；`FundService.research_series` 日频累计净值；`GET /api/funds/{code}/research`；档案/持仓行情缓存、stale 与 force_demo 回退且不触网）。
- **前端/词典**：`src/components/fund/FundResearchPanel.tsx` 挂在 `FundsPage` 选中基金详情下方（`key` 随基金切换）：8 张风险调整收益卡（含阶段收益）、教学星级解释（当前星级 + 全样本排名/分位/同类排名 + 缺失官方要素折叠）、3×3 简化风格箱（高亮代理格、加权中位市值/PE/PB、匹配权重、前十持仓折叠表、方法/局限）、同类对比表（经理/规模/管理费率/近1年/近3年/夏普/回撤/星级与排名）、口径与局限、`GlossaryLink`（`fund-style-box`/`fund-nav`/`sharpe-calmar`）；`types.ts` 新增研究类型；`styles.css` `.fund-research-*`/`.style-matrix`；权重按百分点显示；`glossary.ts` 新增 `fund-style-box`（72 条/8 类）；smoke `#/funds` 断言研究面板。
- **测试与实测**：新增 `backend/tests/test_fund_research.py` 3 项（加权中位数/持仓代码映射/恒涨零回撤风险手算；真实研究风格箱 大盘·成长、星级解释、同类排名与并列名次、缓存；000961 低权重不生成、000171 债券不适用、档案失败仅禁用风格箱、force_demo 不触网）+ `test_api.py::test_fund_research_endpoint`；全量 pytest **106 passed**；`npm run test:ui` 6/6；`npm run build:ui` 通过。真实 2026-12-21：110022 3 年年化 -2.77%/波动 17.85%/夏普 -0.27/索提诺 -0.40/最大回撤 -34.04%/卡玛 -0.08/正收益日 45.6%/731 交易日；教学星级 2 星（10 只真实基金夏普 8/10、80%；同类组 3/4）；风格箱 大盘·平衡（加权中位市值 1809.21 亿、PE 21.67、PB 3.95、匹配 10 只 72.45%、报告期 2026-09-30）；同类 4 只（经理王崇/葛兰·赵磊/萧楠/张坤等；管理费均 1.20% 并列 1/4；近 3 年年化 +4.53%/-0.63%/-2.77%/-6.55%）。005827 大盘·平衡、003096 中盘·成长、519736 大盘·价值、161725 大盘·平衡；000961 前十权重 0.71% 不生成、000171 债券不适用、000216/270042 不适用。Electron 实测 `#/funds`：风险卡/星级解释/风格矩阵高亮「大盘·平衡」/权重 72.45%/同类高亮与并列 1/4 显示正常；`smoke:electron` **20/20**（0 runtime error / 0 ≥400）。
- **局限**：风格箱是季报前十大持仓的加权中位数代理（非完整组合、披露滞后、阈值教学设定、港股 PB 常缺失、非 A/H 股不参与）；同类组 1–4 只不具统计代表性；教学星级非晨星官方评级；风险指标仅近 3 年、无风险利率/索提诺 MAR 固定 2%；经理仅现任名单；演示/缓存/失败逐项标注；不构成投资建议。

### 2026-12-21 · ETF 折溢价 / 跟踪误差 / 费率 / 前十大持仓（S5-002，D-064）

- **数据源探针**：东财 `push2` f402/f441 对 ETF 返回 `-`/异常负值不可用；腾讯 `qt.gtimg.cn` ETF 报价字段 77=折溢价率(%)、78=IOPV、81=最新披露单位净值，实测交叉验证：510300 4.065/4.0643→+0.02%、518880 7.493/7.4962→-0.04%、511010 141.922/141.8379→+0.06%、513100 2.216/1.8581→+19.26%（QDII 高溢价）；`jbgk` 档案/费率、`FundArchivesDatas.aspx?type=jjcc|zqcc` 前十大持仓（股票/QDII 9 列、债券 5 列；518880 黄金 ETF 无股票/债券持仓）可用，上游 HTML 省略部分 `</td>`；`push2his` 指数日线对 6 个权益指数（沪深300/中证500/创业板指/科创50/中证1000/上证红利）可用，债券/黄金/纳指未覆盖。
- **后端**：新增 `backend/tradegame_backend/etf_data.py`（`parse_jbgk_html` 容错省略闭合标签、`parse_holdings_js`、`parse_etf_index_kline`、`compute_tracking_window` 日收益差 std×√252 与跟踪偏离；`EastmoneyEtfProvider` 复用 `pingzhongdata` 净值、抓 `jbgk`/`jjfl` 费率、`jjcc→zqcc` 持仓、`push2his` 指数日线，`INDEX_MAP` 覆盖 6 只权益 ETF，3 只给出未计算原因）；新增 `etf_service.py`（`EtfService`：仅沪深 ETF，档案缓存 6h/休市 24h、行情 30s/1800s、指数 12h；失败回退 stale 缓存或演示；`force_demo` 不触网；折溢价优先 IOPV，无则最新披露净值并注明滞后）；`realtime.TencentProvider.get_quotes` 仅对 ETF 附加 `iopv/premium_rate/latest_nav`；`api.py` 新增 `GET /api/instruments/{symbol}/etf`；`AppServices.etfs`；provider 仍 11 个（复用 `eastmoney_fund`，NOTES 更新）。
- **前端/词典**：`MarketPage` 新增 `etf` tab（仅沪深 ETF 显示，`?tab=etf` 深链，第 6 个 tab）；`EtfPanel.tsx`（折溢价 4 卡、跟踪误差 1y/3y 表或未计算原因、基金档案与费率双列、前十大股票/债券持仓表、口径局限、演示/缓存徽标与 `GlossaryLink`）；`types.ts` 新增 `EtfProfileResponse` 等；`styles.css` `.etf-*`；`glossary.ts` 新增 `etf-premium`（现 72 条/8 类）；`core.test.mjs` 与 `smoke-electron.cjs` 更新 72 词条并新增 `#/market/sh.510300?tab=etf`（20 路由）。
- **测试与实测**：新增 `backend/tests/test_etf_real.py` 3 项（解析/持仓/指数 K 线、跟踪误差手算、真实服务缓存/回退/force_demo）+ `test_api.py::test_etf_profile_endpoint`（demo 200/400/404）；全量 pytest **102 passed**；`npm run test:ui` 6/6；`npm run build:ui` 通过。真实网络实测：`sh.510300`（约 1.75s）折溢价 +0.02%、IOPV 4.0643、最新净值 4.0694（12-18）、1y 跟踪误差 3.01%/偏离 +3.53%（242 交易日；基金 -8.82% vs 指数 -12.35%）、3y 2.90%/+4.44%（731 交易日；基金 +20.89% vs 指数 +16.46%）、前十大 10 只（中际旭创 3.56%/贵州茅台 3.09%/宁德时代 3.03%，合计 22.51%）、管理费 0.15%/托管费 0.05%、规模 1068.79 亿/241.1959 亿份（2026-09-30）、经理柳军；`sh.511010` 债券持仓 5 只（26国债08 26.72%）、跟踪未计算（债券指数）；`sh.518880` 折溢价 -0.04%、无股票/债券持仓说明；`sh.513100` 折溢价 +19.26%、NVDA 7.55%、跟踪未计算（美元指数需汇率）。Electron 实测 `#/market/sh.510300?tab=etf`、`#/market/sh.511010?tab=etf`、`#/market/sh.513100?tab=etf`：ETF 资料 tab、4 卡、跟踪表/未计算原因、档案/费率、持仓表与口径局限均正常；`smoke:electron` **20/20**（0 runtime error / 0 ≥400）。
- **局限**：IOPV 为腾讯行情估算而非基金公司官方净值/PCF，高溢价尤其 QDII 不代表套利机会；累计净值非红利再投资复利、指数价格不含股息，跟踪偏离混入分红/费率差异；债券/黄金/QDII 未覆盖指数日线；持仓来自季报前十大、披露滞后；`jbgk`/`jjfl` 偶发 HTTP 514（缺失显示 —）；仅学习研究，不构成投资建议。

### 2026-12-21 · 场外基金真实净值接入（S5-001，D-063）

- **背景**：用户选择方向 B「真实基金净值深水区」；先完成 S5-001，把基金页 10 只场外基金从演示净值替换为真实公开净值并保留诚实的回退与标注。
- **后端**：新增 `backend/tradegame_backend/fund_data.py`（`EastmoneyFundProvider`：pingzhongdata 全量净值/累计净值/规模/经理、api.fund lsjz 最新披露补全、fundf10 管理/托管/销售服务费；`parse_pingzhongdata`/`parse_lsjz_payload`/`parse_fee_html`/`merge_nav_series`）；`FundService` 重写为真实模式（逐只独立缓存 30 分钟/休市 2 小时、4 线程并发、失败依次 stale 缓存 → 明确标注演示；强制演示不触网；混合模式汇总只统计真实行）；真实指标按近 3 年日频累计净值计算近1/3/6月、1年、3年年化、最大回撤、年化波动、夏普、卡玛；教学星级为本页真实基金近 3 年夏普分位（非晨星官方）；`ProviderRegistry` 新增 `eastmoney_fund`（共 11 个 provider）；API `/api/funds/overview` 扩展 `mixed/real_count/demo_count/stale_count/data_as_of/rating_note/nav_date/nav_basis/managers/fees` 等。
- **前端/词典**：`FundsPage.tsx` + `types.ts` 支持真实/混合/演示/缓存四态（横幅、逐行徽标、null `—`、键盘行选中）；详情展示累计净值月线、8 指标卡、单位/累计净值、费率明细、规模日期、经理、教学星级口径；新增词典 `fund-nav`（现 72 条/8 类）；路线图改为 S5-001/S5-002 已完成 / S5-003 后续。
- **测试与实测**：新增 `backend/tests/test_funds_real.py` 3 项（解析/合并/费率 HTML、真实模式指标+星级+缓存+stale、部分失败 mixed + registry + force_demo 不触网）；诊断测试与 smoke 更新 11 providers、70 词条、基金页等待 4.5s；全量 pytest **96 passed**；`npm run test:ui` 6/6；`npm run build:ui` 通过。2026-12-21 真实网络实测（`force_demo=False`）：10/10 真实基金、约 1.88s、`source=eastmoney_fund`、`is_demo=false`、`as_of=2026-12-21`（部分基金 12-18、部分 lsjz 到 12-21）；如 110022 近1年 -12.30%/近3年年化 -4.01%/最大回撤 -34.04%/夏普 -0.34，000216 黄金联接近3年年化 +18.56%/夏普 0.77。Electron 真实模式 `#/funds`：蓝色「真实净值数据说明」、来源徽标「东方财富（基金）」、10 行真实数据无演示徽标、平均近1年 -6.91%、平均管理费 0.82%、平均教学星级 3.00、详情 110022 单位净值 3.0730/托管费 0.20%/规模 101.09 亿（2026-09-30）/经理 萧楠/37 点累计净值曲线；`smoke:electron` 19/19（0 runtime error / 0 ≥400）。
- **局限**：净值披露滞后且各基金日期不同步；累计净值未按红利再投资复利、阶段收益按自然日窗口近似；费率页偶发 514 时回退目录参考值；星级为小样本教学口径而非晨星官方评级；数据源为公开非官方接口，失败时回退 stale/演示并如实标注。

### 2026-12-21 · S1-021 视觉与密度基础核查（部分完成，等待用户反馈）

- **已有基础（D-059）**：舒适/紧凑密度、▲▼ 方向符号、对比度提升（关键色 ≥4.5:1）、全局焦点环与减少动效，设置页「无障碍与显示」可调。
- **本次布局核查（Electron CDP）**：在 1440×900 与 1920×1080 下检查 `#/`、`#/settings`、`#/market/sh.600519?tab=fundflow`、`#/daily`、`#/learn`：`bodyScrollW == window.innerWidth`、`.content` 无横向溢出、无元素越界（最大 right ≤ innerWidth）；设置页多面板与真实资金流页面正常。
- **待用户反馈**：首屏信息层级、字号/配色主观观感、板块备用源列展示、是否统一其余面板骨架屏；未做主观大改，避免无反馈时引入回归。

### 2026-12-21 · 资金流备用源探测与个股资金流历史端点修正（S1-018 / S1-010 / S2-004，D-062）

- **探针**：新增 `backend/tradegame_backend/fund_flow_probe.py` + `scripts/probe_fund_flow_sources.py`（手动只读 `--out`）+ `backend/tests/test_fund_flow_probe.py` 2 项；生成 `docs/research/fund-flow-probe-2026-12-21.json|md`：东财 clist/ulist 仍 `RemoteDisconnected`；东财 `push2.eastmoney.com` fflow 返回 1 行、`push2his.eastmoney.com` fflow lmt=30/60 返回完整 30/60 行；新浪板块资金流 `ssl_bkzj_bk` 可用但为板块净流入（全部单口径，不接个股排行）；新浪个股历史缺 r1–r3 分档、当日接口仅日内分档；同花顺 `ggzjl` 返回 401。
- **修正**：`EastmoneyRealtimeProvider.get_fund_flow` 改为 `push2his` 优先、异常/空回退 `push2` 最新 1 行、双失败抛错走 `_cached` stale/演示；解析/窗口/接口契约不变；S2-004 标 ✅（真实历史可用），S1-010/S1-018 仍部分完成（大盘 clist 排行无同口径备用源）。
- **实测**：真实 API（临时数据目录、`force_demo=False`）：`sh.600519` `fundflow?days=30` → 200、`source=eastmoney_flow`、`is_demo=false`、30 行（2026-11-10~2026-12-21）、1/3/5/10 日窗口 -3.31/-6.37/-10.67/-17.56 亿；`sz.300750` 30 行、今日 +1.47 亿；`sh.510300` 仍 400 不支持；`/api/market/moneyflow` 仍 `source=demo`（预期，东财 clist 限流）。
- **验证**：全量 pytest **93 passed**；`npm run test:ui` 6/6；`npm run build:ui` 通过；Electron 详情页 `#/market/sh.600519?tab=fundflow` 实测：来源徽标「东方财富（资金流）」、4 个窗口卡（今日 -3.31 亿 / 3日 -6.37 亿 / 5日 -10.67 亿 / 10日 -17.56 亿，交易日数 1/3/5/10）、超大单净流入 -4.62 亿 / 大单 +1.31 亿、ECharts 柱状图、无演示警示、0 控制台错误；`smoke:electron` 19/19。
- **待办**：东财 clist 恢复后复核大盘资金流 3/5 日字段；如找到同口径稳定第三源再补备用源并同步词典/测试。

### 2026-12-21 · 多源行情抽样交叉校验（S1-020，D-060）+ 交易日历覆盖提醒（D-061）

- **后端**：新增 `backend/tradegame_backend/source_validation.py`（腾讯/新浪/东财抽样对比、显式容差、广度 7 项内部一致性、Markdown/JSON 报告）；新增手动只读脚本 `scripts/validate_market_sources.py`（`--out`/`--md-out`）；新增 `backend/tests/test_source_validation.py` 4 项；`trading_calendar.py` 增 `calendar_freshness` 并入 `calendar_meta`，`/api/system/status` 增 `status/days_remaining/refresh_needed/warning/refresh_command`。
- **前端**：`SettingsPage` 顶部显示 `.calendar-warning` 黄色提醒（`role="status"`）；`types.ts` 扩展 `trading_calendar` 类型。
- **实测/报告**：`scripts/validate_market_sources.py` 生成 `docs/research/source-validation-2026-12-21.json|md`：腾讯/新浪 12/12 可用；东财 `ulist` 与广度 `RemoteDisconnected` 记录不可用未填充演示；Tencent vs Sina price 12/12、pct_chg 12/12、amount 11/12 一致，**创业板指成交额差异 63%**（腾讯 3426.70 亿 vs 新浪简版 1267.84 亿）已记录，禁用新浪简版指数成交额做两市成交额校验；个股/ETF 差异在容差内。2027 日历探测 AkShare 最后仍为 2026-12-31，当前 Settings 提醒剩余 10 天并给更新命令。
- **验证**：全量 pytest **91 passed**；`npm run build:ui` 通过；`npm run test:ui` 6/6；Electron 实测设置页日历警告正常显示、`smoke:electron` 19/19（0 错误）。
- **下一步**：资金流/个股资金流真实备用源探针（S1-018/S1-010/S2-004 收尾）→ 2027 日历发布后重跑 `build_cn_trade_calendar.py --end 2027-12-31` 并更新测试。

### 2026-12-21 · 无障碍与色觉友好（PLT-005，D-059）

- **背景**：全系统巡检遗留 PLT-005（涨跌仅靠红绿、弱化文字对比度偏低、键盘焦点/可点击行激活不统一、缺少显示偏好）。
- **前端**：新增 `src/lib/a11y.ts`（localStorage `tg.a11y.v1`，默认 comfortable/方向符号开/不强制减少动效，容错 normalize，`initA11yPrefs` 启动应用 `<html data-*>`，`saveA11yPrefs` 保存并派发事件，`activateOnKey`）；`src/components/settings/AccessibilityPanel.tsx` 挂设置页（方向符号/密度/减少动效/恢复默认）；`main.tsx` 初始化；`App.tsx` skip-link、`main#main-content`、「跳到主要内容」、`aside aria-label`；`SectorPanel`/`MoversFlowPanel`/`SectorPage`/`SectorFinancialCompare` 可点击行 `tabIndex=0`/`aria-label`/Enter·Space；`FactorLabPanel` 高相关颜色语义改 `.text-warn`；`styles.css` `--text-faint:#7b8da4`、▲▼ glyph、skip-link、`:focus-visible`、紧凑密度、reduced-motion、`.a11y-panel`。
- **测试/实测**：`tests/frontend/core.test.mjs` 新增第 6 项（a11y 偏好默认与非法值归一）；`smoke-electron.cjs` 设置页断言 `.a11y-panel`；`npm run test:ui` **6/6**；`npm run build:ui` 通过；Electron CDP 实测：默认 dataset、首页涨跌 `::after` 为 ▲/▼ 且 index 点 none、skip-link 聚焦 top 8px 并点击聚焦 main-content、nav aria-current、设置切换紧凑后 `.page` padding 22/26/44→14/18/28 与 `.data-table td` 9px→5px、关闭符号后 `::after:none`、减少动效 transition 0.15s→1e-05s、恢复默认、板块首行 Enter 跳转 `#/sector/new_fjzz`；对比度 text 14.83 / muted 6.17 / faint 5.15（panel2 4.77）/ up 4.92（panel2 4.55）/ down 7.94 / accent 8.16；0 控制台错误/0 ≥400；`smoke:electron` 19/19；pytest 86 passed（后端未改）。
- **局限**：未做读屏软件人工逐页测试与 axe 自动化；自选观察池等复杂行未逐行加键盘激活；密度仅舒适/紧凑两档；▲▼ 为 CSS 视觉增强（复制文本不含符号）；图表色板/第三方组件未全面审计；显示偏好不进入备份。

### 2026-12-21 · 性能基线本地采样与展示（PLT-004，D-058）

- **后端**：新增 `backend/tradegame_backend/performance.py`：`RequestMetrics`（1000 条环形、线程安全、nearest-rank p50/p95/p99、overall + 路由模板聚合、boot_seconds/basis）；`main.py` HTTP middleware 仅记录 `/api/*` 路由/状态/耗时；`electron/main.cjs` 注入 `TRADEGAME_PROCESS_STARTED_AT` 使 Electron 启动时可计全程启动到服务就绪；`AppServices.performance` 与 `GET /api/system/performance?routes=50`；`diagnostics.build_bundle` 增 `performance`（top 20）并在 privacy_note 说明不含查询参数/请求体/响应体。
- **前端/工具**：`src/lib/perf.ts`（navigation/paint/marks/API 调用/长任务/JS 堆/资源，`window.__tradegamePerf.snapshot`，不持久化不上传）；`api/client.ts` 记录请求耗时与首个成功响应 mark；`App.tsx`/`main.tsx` 初始化与挂载 mark；`PerformancePanel.tsx` 挂设置页（4 摘要卡、后端路由表、前端明细、3 条说明、刷新采样）；`types.ts`/`styles.css` 同步；`smoke-electron.cjs` 设置页断言性能面板；新增 `scripts/perf-baseline.cjs` 与 `npm run perf:baseline`。
- **测试与实测**：新增 `backend/tests/test_performance.py` 2 项；全量 pytest **86 passed**；`npm run test:ui` 5/5；`npm run build:ui` 通过。Electron 冷启动基线（2026-12-21，Windows 11 / Python 3.12.12 / Electron 45.8.2 / 1440×900 / 真实模式）：boot 0.839s（electron_spawn），进程派生 → app mounted 3.33s / FCP 3.36s / 首个 API 响应 3.50s；页内 DOMContentLoaded/load 171.7ms、FCP 296ms、首个 API 响应 436ms、长任务 2 个（129ms/最大 77ms）、JS 堆 12.78MB；启动 18 个 API 请求 p50 161.75ms / p95 534.18ms / 0 错误。运行期设置页：首个 API 响应 534ms、页面挂载 328ms、FCP 368ms、后端 p95 679–793ms、刷新采样 19→21、0 控制台错误/0 ≥400；`npm run perf:baseline` ok=true；`smoke:electron` 19/19。
- **说明/局限**：采样仅内存保留最近 1000 条、重启清零，非持久化 APM；冷启动受本机缓存/网络/数据源影响；未采集 Electron 主进程/后端 RSS；无自动阈值门禁。

### 2026-12-21 · 资金流排行 3日 / 5日窗口（S1-010 部分，D-057）

- **背景**：S1-010/R-003 的“3/5 日窗口”待办；东财 `clist` 对当前 IP 仍限流，无法现场复核真实返回，但字段表来自 AkShare `stock_fund_flow_individual_rank_em`；本轮完成字段映射、API、demo、前端与测试，限制如实记录。
- **后端**：`realtime.py` 新增 `MONEYFLOW_PERIODS` 与 `EastmoneyRealtimeProvider.get_moneyflow_top(period, po, limit)`：today（fid=f62；f3/f62/f184）、3d（fid=f267；f127/f267/f268）、5d（fid=f164；f109/f164/f165），额外取 f13 拼 symbol；多日窗口非盘中字段为 null，`pct_chg` 为窗口涨跌幅；`DemoRealtimeProvider.moneyflow(limit, trade_date, period)` 确定性生成 3/5 日演示；`SituationService.get_moneyflow(limit, period)` 校验三值、返回 `period_label/pct_label`、缓存键含 period；`api.py` `/market/moneyflow` 增 `period` 参数（默认 today）。
- **前端/词典**：`MoversFlowPanel.tsx` 资金流 tab 增今日/3日/5日 chips（`aria-pressed`）、动态 `pct_label` 表头、动态脚注与更新后的口径说明（多日窗口为东财按周期汇总，不是把今日值外推/复合收益；限流回退缓存或演示）；`types.ts` `MoneyFlowResponse` 增 `period_label?/pct_label?`；`glossary.ts` `main-inflow` 更新全景字段、个股窗口与 caveats。
- **测试与实测**：新增 `backend/tests/test_moneyflow_periods.py` 2 项（demo 三周期端点与字段/排序/确定性/默认/非法 period 400；假 `_clist` 校验 fid/fields/po/pz、f13、f3 哨兵、周期字段、null 字段、非法周期 ProviderError）；全量 pytest **84 passed**；`npm run test:ui` 5/5；`npm run build:ui` 通过。Electron 真实模式（东财限流→演示）：切换 今日/3日/5日 后表头 `涨跌幅`/`3日涨跌幅`/`5日涨跌幅`、脚注与数据正确变化，净流入/净流出切换正常，`/api/market/moneyflow?limit=8&period=3d|5d` 200，0 控制台错误/0 ≥400；`smoke:electron` 19/19。
- **待补/限制**：东财 3/5 日真实返回未现场复核；资金流真实备用源仍未接入；S1-010/S1-018 保持部分完成。

### 2026-12-21 · 东财板块限流：概念 / 地区 / 行业接入新浪真实备用源（S1-018 部分，D-056）

- **背景**：东财 `clist/get` 仍对当前 IP 限流；此前仅行业板块有新浪备用源，概念/地区板块及详情回退演示数据。用户说“继续”后补齐三类板块真实备用源（资金流继续 stale 缓存/标注演示，3/5 日与新口径备用源未做，S1-018 记部分完成）。
- **后端（`realtime.py`）**：`SinaAltProvider` 新增 `SINA_CLASS_URL=https://money.finance.sina.com.cn/q/view/newFLJK.php`、30s 线程安全原始缓存 `_fetch_raw`、`_class_raw(kind)`（`concept→class`、`region→area`、`industry2→industry`）、`_boards_from_raw`、`get_concept_boards/get_region_boards/get_alt_boards`；`_raw_for_code`/`_parts_for_code`/`get_sector_info` 支持 `gn_`/`diyu_`/`hangye_`；混合大小写概念（如 `gn_CXOgn`）按不区分大小写查找并返回源内规范 `code`；成分/总数继续走 `Market_Center.getHQNodeData/getHQNodeStockCountSimple`。
- **后端（`situation.py`）**：`get_sectors` 三类 kind 在东财失败或冷却时都用 `sina_alt.get_alt_boards`，`_cached(..., always_try=True)`，标 `source=sina`/`source_label=新浪财经（备用源）`/对应 `（新浪备用源）` label，携带 `_primary_error/_primary_latency_ms` 记账冷却；`get_sector` 支持 `new_|gn_|diyu_|hangye_` 代码，取规范化 code 后调用成分与总数接口（≤100，总数更少截断），返回 `members/lead_stock/members_total/members_partial/stats`，失效回退缓存/演示；非法代码 400 文案更新。
- **前端/词典/复盘**：`SectorPage.tsx` 口径说明、`SectorPanel.tsx` 看什么/口径/脚注更新为三类均有新浪备用源（无主力净流入显示 —，成分最多 100）；`glossary.ts` `sectors` 更新；`daily/review.py` 复盘 `sectors` 说明同步，不再写“概念/地区无备用源”。
- **测试与实测**：新增 `backend/tests/test_sector_fallback.py` 3 项（分类解析/排序/领涨股/混合大小写/规范 code；HTTP 三类回退、label、`eastmoney_list` 记 error、概念/地区详情 200 与 partial 口径、非法代码 400；冷却期不调用东财）；全量 pytest **82 passed**；`npm run test:ui` 5/5；`npm run build:ui` 通过；真实网络探针（2026-12-21 盘后）：行业/概念/地区列表均 `source=sina`（飞机制造 +5.17%、信息安全 +8.19%、安徽省 +2.69%），`gn_CXOgn` 与 `gn_cxogn` 归一为 `gn_CXOgn`（24/24）、`gn_xxaq` 15/15、`diyu_310000` 100/446 partial、`new_zzhy` 24/24；Electron 实测概念/地区 tab 显示新浪备用源徽标与真实板块，点击信息安全 `gn_xxaq` 显示 15 行/统计口径/无演示警示，`gn_CXOgn` 与 `gn_cxogn` 均为 CXO概念 24 行，0 控制台错误/0 ≥400；`smoke:electron` 19/19（详见 D-056/技术设计 3.52）。
- **待补**：资金流（今日排行/个股）真实备用源与 3/5 日窗口、成分股翻页、风格板块仍无接口。

### 2026-12-21 · A 股法定节假日交易日历上线（S1-024，D-055）

- **数据/脚本**：新增 `scripts/build_cn_trade_calendar.py`（AkShare/Sina 交易日历）→ `backend/tradegame_backend/data/cn_trade_dates.json`（2018-01-01~2027-12-31，2427 个交易日，含 2026/2027 春节、国庆等休市；2027 为按国务院放假通知推导的暂定安排，D-074；随包打包、运行时零网络）。
- **后端**：新增 `trading_calendar.py`（`is_trade_day`/`previous_trade_day`/`describe_calendar`/`calendar_meta`，超范围工作日近似并标 `covered=false/note`）；`realtime.latest_trade_date/get_market_status` 改用日历（节假日 `closed/休市/is_trading=false`、`trade_date` 落上一交易日；09:15 前后逻辑保持）；`/api/market/status` 增 `is_trade_day`/`calendar`，`/api/system/status` 增 `trading_calendar`；预警轮询、复盘草稿、缓存 TTL 自动使用新状态。
- **前端/词典**：`types.ts` 扩展 `MarketStatus/SystemStatus`；`SettingsPage` 运行环境显示内置日历范围并更新路线图；`glossary.ts` `market-status` 更新（日期范围/来源/港股说明/超范围）；教程 `01-market-and-rules` 更新；巡检报告遗留项注明已修复。
- **测试与验证**：新增 `backend/tests/test_trading_calendar.py` 3 项（节假日/节后/周末/超范围回退/API 与 system 状态）；全量 `pytest` **79 passed**；`npm run verify` 通过；Electron 实测 `/api/market/status` 返回 `is_trade_day:true` + `calendar.covered:true`，设置页显示日历范围，`smoke:electron` 19/19 通过（0 错误）。
- **说明**：AkShare/Sina 目前无 2027 交易日数据，2027 起需重跑脚本更新（否则工作日近似并标注）；港股/海外节假日不在本日历。

### 2026-12-21 · 自动化回归建设（PLT-007，D-054）

- **前端单测**：新增 `tests/frontend/core.test.mjs`（Node 24 `node:test` + `assert/strict` + Vite `createServer().ssrLoadModule`，零新增依赖）：5 项——`format.ts` 格式；`metrics.ts` K 线摘要/均线/归一化；`indicators.ts` 参数默认/指标公式与边界；**无前视校验**（60 根截 45 根，EMA/RSI/WR/CCI/BOLL/KDJ/DMI/MACD 前缀一致）；`glossary.ts` + `docs/tutorial` 完整性（69 词条/8 类/14 条经典金融理论/22 章/frontmatter/标准章节/`docSlug`与`related`有效/12 讲经典研读存在）。
- **Electron 冒烟**：新增 `scripts/smoke-electron.cjs`（零依赖，Node 24 内置 fetch/WebSocket 直连 CDP）：连接 `--remote-debugging-port=9333`，只读巡检 19 路由/页签（态势全景；行情 5 tab：K线/盘口/资讯/资金流/基本面；基金；实验室；策略回测；日常 4 页签；学习中心 22 章/2 书系/69 词条；投资科学 01 与 Hull BSM 04 自测题各 5 题；概念词典 69 卡 8 类；BSM 词条延伸阅读；设置备份/诊断/10 providers）；记录 Runtime exception/console error/Log error/HTTP≥400；JSON 报告，失败非零退出；不点击写操作。
- **脚本**：`package.json` 新增 `test:ui`、`smoke:electron`、`verify`（typecheck + test:ui + build:ui）。
- **验证**：`npm run test:ui` 5/5 passed；`node scripts/smoke-electron.cjs --port 9333` 对真实 Electron 19/19 ok（0 错误）；`pytest` 76 passed；`build:ui` 通过。

### 2026-12-21 · 日志与诊断包上线（PLT-003，D-053）

- **后端**：新增 `backend/tradegame_backend/diagnostics.py`（`EventLog` 环形 300 + JSONL `data/logs/events.jsonl`，消息清洗截断 ≤300，>512KB 压缩，读取容忍损坏行；`build_bundle`/`export_diagnostics`）。`AppServices.events` 注入 `ProviderRegistry.event_sink`，provider 失败记录 warning；`main.py` 的 `ServiceError` 记录 api 事件（4xx info/5xx warning），新增未处理 `Exception` 统一 JSON 500 并记录 error；`ProviderRegistry.snapshot()` 补全 10 个 provider（新增 `eastmoney_flow/report/f10`）；`Settings.logs_dir`。
- **诊断 API/隐私**：`GET /api/system/diagnostics?limit=`（默认 100，clamp 1..300）返回版本/环境/10 providers/缓存与本机数据计数/目录体积/最近事件/隐私说明；`GET /api/system/diagnostics/export` 返回下载 JSON（filename/content/size/summary/privacy_note）；不包含自选备注、复盘/日志正文、API Key 或账户信息，所有当前用户 home 路径替换为 `~`。
- **前端**：新增 `src/components/settings/DiagnosticsPanel.tsx`（摘要、导出诊断包 JSON、刷新最近事件、最近事件列表、错误/信息 banner）接入 `SettingsPage`；`types.ts` 增诊断类型；`.diagnostics-*`/`.diag-*` CSS；设置页本地存储说明补 `data/logs/events.jsonl`；教程 00 设置行补诊断包。
- **测试与实测**：新增 `backend/tests/test_diagnostics.py` 2 项（EventLog 环形/落盘/重读/截断；bundle/export/10 providers/隐私不含私密日志内容/400 与 provider 事件/持久化/limit）；全量 pytest **76 passed**；`npm run build:ui` 通过。Electron 实测 `#/settings`：诊断面板数据源 10 个/本机数据 2.28MB/事件；触发合法 400（空标题）后事件列表出现对应 api 记录；导出 `tradegame-diagnostics-20261221-155403.json`（7.3 KB）成功并记录导出事件；除故意触发的 400 外无 4xx/5xx，无异常报错。
- **说明**：事件日志为应用层脱敏摘要，不是完整访问日志/性能追踪；不上传；诊断包不含行情缓存内容；测试事件保留在 `data/logs/events.jsonl` 作为样例。

### 2026-12-21 · 学习中心经典专著研读上线（S4-009，D-052）

- **需求**：用户要求将 Luenberger《Investment Science》（《投资科学》）与 Hull《Options, Futures, and Other Derivatives》（《期权、期货及其他衍生品》）的成体系知识按原书脉络纳入学习中心，不逐字照抄原书。
- **新增 12 讲原创中文讲义**（`docs/tutorial/`，22 章总计）：
  - 投资科学（category 投资科学，order 11–16）：`10-investment-science-cashflow`、`11-investment-science-utility-portfolio`、`12-investment-science-capm-apt`、`13-investment-science-performance`、`14-investment-science-derivatives`、`15-investment-science-risk-capstone`。
  - Hull 衍生品（category Hull 衍生品，order 17–22）：`16-hull-futures-hedging`、`17-hull-rates-swaps`、`18-hull-options-binomial`、`19-hull-bsm-greeks`、`20-hull-volatility-strategies`、`21-hull-credit-risk-var`。
  - 每讲含 frontmatter、学习目标、核心概念/公式/数值示例、在软件里动手/纸面推演、常见误区、`## 自测题` + `### 参考答案`、下一步；非原书翻译/摘录；衍生品章节明确 Trade Game 暂不接入期货/期权/信用衍生品行情、交易或回测，仅理论推演、不构成投资建议。
- **前端/词典**：`LearnPage.tsx` 新增 `BOOK_TRACKS` 与「经典专著研读」区域（两书书系卡片、简介、进度 x/6、讲义卡片），`stagedSlugs` 覆盖全部 22 章，Hero/统计/PageHeader/Guide 更新；`CommandPalette` 学习关键词扩展；`styles.css` `.learn-book-*`；`glossary.ts` 新增第 8 类「经典金融理论」与 14 词条（共 69 条），docSlug 指向新讲义；`SettingsPage` 计数更新；`docs/tutorial/00-start-here.md` 更新学习中心说明、两书阅读路径与页面地图。
- **测试与验证**：文档审计 22 章、69 词条、8 大类、无坏链/重复；`npm run build:ui` 通过；`pytest` **74 passed**；Electron 实测 `#/learn` 22 章/2 书系卡、进入各新章节与自测题解析、`#/learn/glossary` 8 类 69 词条与「经典金融理论」分类，0 控制台错误 / 0 ≥400；`docs/tutorial/00-start-here.md` 新阅读路径可见。
- **文档同步**：`decisions.md` D-052、`technical-design.md` 3.48、`work-items.md` S4-009、`AGENTS.md`、`README.md`、`docs/product/README.md`、`daily-loop-plan.md`、`research-loop-plan.md`、`route-design.md`。

### 2026-12-20 · Phase 4 M5 学习任务与进度 + 数据导出与备份上线（S4-007 + S4-008，D-051）

- **后端学习进度**：新增 `backend/tradegame_backend/daily/learning.py`（`LearningService(settings)`，挂 `AppServices.learning`）：本地 `data/daily/learning_progress.json`；`GET/PATCH /api/daily/learning/progress`（`LearningProgressUpdateRequest` 四数组均可选；`model_fields_set` 局部更新、数组整体替换；任务 `week1-day1..6`、题目 `slug#qN`、answer ≤2000、attempts 0–10000、ID 正则与去重、非法 `ServiceError` 400；容忍损坏文件）；返回 `task_ids/counts/note`；`export_data/import_data` 供备份。
- **后端备份**：新增 `backend/tradegame_backend/daily/backup.py`（`BackupService`，挂 `AppServices.backup`，注入总部各服务与 `ExperimentService`）：`GET /api/daily/backup/export?include_experiments=false` 生成 `tradegame-backup` v1 JSON（watchlist/alerts/screener/reviews/journal/learning + 可选 experiments）并返回下载内容/计数/大小；`POST /api/daily/backup/import`（`BackupImportRequest`）先校验结构（400 不改数据），按自选→预警→筛选→复盘→日志→学习→实验顺序 merge/replace 导入，非法项进 `skipped`，replace 某分区全部无效时保留原分区，merge 冲突跳过，复盘写 JSON+MD，实验档案重写 JSON 并渲染/降级写 MD；各服务新增 `export_data/import_data`（Alert/Screener/Review/Journal/Learning/Experiment 辅助）。
- **前端学习中心**：`LearningProgressPanel.tsx`（章节/概念/任务百分比+自测自评计数、第一周 6 任务清单勾选与页面跳转、清空确认）；`ChapterQuiz.tsx`（解析 `## 自测题`/`### 参考答案`、写答案提交→参考答案→自评答对/答错、只查看不记录、行内 Markdown 渲染）；`LearnPage.tsx` 加载后端进度、旧 `tg.learn.progress.v1` 一次性合并迁移并移除、局部 PATCH、错误重试/回退；`GlossaryView.tsx` 词条「标记已读/已读」与已读 N/55；`types.ts` 增 `Learning*`。
- **前端设置备份**：新增 `src/components/settings/BackupPanel.tsx` 接入 `SettingsPage.tsx`：导出（可选实验档案）显示文件名/大小/包含分区；选文件本地校验（≤20MB、format/version/sections）→核对预览（文件名/大小/导出时间/分区计数）；merge/replace 分段说明、replace 警示与二次确认；导入结果显示已处理分区/导入后计数/警告/跳过明细；错误与信息 banner；路线图更新为 M1–M5 完成、后续需确认项；本地存储说明补 `journal.jsonl`、`learning_progress.json`。
- **词典/教程/文档**：`glossary.ts` 新增 `learning-progress`（日常与复盘）与 `data-backup`（数据与合规），共 **55 条**；更新 daily-review/decision-journal 过期说明；教程 00 首页/学习中心/设置行、第一周六个任务表、进度与自测说明同步；新建/更新 D-051、`technical-design.md` 3.47、`work-items.md` S4-007/S4-008、`daily-loop-plan.md`、`route-design.md`、`AGENTS.md`、README 与产品文档计数。
- **验证与实测**：新增 `backend/tests/test_daily_learning_backup.py` 3 项（学习进度 13 组非法 400 + 局部更新/去重/排序/空数组/落盘重启；备份含实验档案导出/清空后 replace 恢复/11 项计数与 MD 恢复；merge 合并/冲突跳过/非法项 skipped/畸形备份 400 不改旧数据）；全量 pytest **74 passed**；`npm run build:ui` 通过。Electron 真实数据实测：学习中心进度面板/6 任务/勾选落盘；`00-start-here` 4 道自测题提交→参考答案→自评答对（attempts=1、correct=true）、第 2 题只查看不记录、章节已读；概念词典 55 条标记 1 条已读；旧 localStorage 注入后刷新迁移为 2 章已读且旧键移除；设置页导出 `tradegame-backup-20261220-114730.json`（123.5 KB），无效文件本地拦截；合并导入 learning-only 备份后任务变 day1+day2；通过 UI 以 replace 恢复原备份（二次确认）后全部计数与原备份一致（自选 5/预警 1/关注池 0/方案 0/复盘 1/日志 0/学习 0/实验档案 11，11 个 JSON+MD 均在）；全程 0 控制台错误 / 0 ≥400 请求；测试后状态已恢复原样（Electron 停在 `#/learn` 空进度状态）。

### 2026-12-20 · Phase 4 M4 决策/研究日志与规则型偏差提示上线（S4-006，D-050）+ 文档/路线图文案刷新

- **后端**：新增 `backend/tradegame_backend/daily/journal.py`（`JournalService(settings)`，挂 `AppServices.journal`；`compute_journal_tips`、`TIP_RULES`）：本地 `data/daily/journal.jsonl`（每行一条 JSON；新增追加，修改/删除原子重写；读取跳过损坏行并容忍缺字段）；3 类条目 `note/trade_review/decision`；校验日期（≤今天，创建留空取今天）、标题 1–80、正文 ≤10000、情绪 1–5 整数或空、是否按计划 bool 或空、标签 ≤12 个每个 ≤20 字去重，非法 `ServiceError` 400、不存在/非法 ID 404；更新局部合并，仅实际变化累计 `edit_count`；**不记录真实资金/持仓/账号，不接券商**。
- **规则型提示（5 条公开规则，无评分/排名/评判）**：`chasing_streak`（连续 ≥3 条标签含「追涨」）、`high_emotion_no_reason`（决策/交易复盘情绪=5 且正文去空白 <10 字）、`plan_not_followed`（标注按计划中「否」≥2）、`missing_exit_plan`（决策/交易复盘标题+正文+标签未含 止损/止盈/退出条件/卖出条件/离场条件）、`frequent_edits`（单条修改 ≥3 次）；每条输出 `{rule,title,message,basis,hit_count,entries[≤8]}` 并公开规则依据；列表 `note` 明示非评分/非评判/不排名/不构成投资建议。
- **API**：`GET/POST /api/daily/journal/entries`、`PUT/DELETE /api/daily/journal/entries/{entry_id}`、`GET /api/daily/journal/export?format=markdown|md|json`（Markdown 含日志全文与规则提示及免责声明，JSON 含 entries/tips/tip_rules；非法格式 400）；`schemas.py` 新增 `JournalEntryRequest/JournalEntryUpdateRequest`。
- **前端**：新增 `src/components/daily/JournalCenter.tsx`，挂 `DailyPage` 第四页签「决策日志」（`#/daily?tab=journal`；`App.tsx` 解析 `review|alerts|screener|journal`）：只读声明、工具条（写一条记录/刷新/计数）、新建/编辑表单（`noValidate` + 客户端校验；日期/类型/标题/正文/情绪/是否按计划/标签）、类型筛选时间线（编辑/删除二次确认、修改次数、按计划徽标）、侧栏可复盘提示（命中数/消息/规则依据/命中日志/折叠全部 5 条规则）、导出 Markdown/JSON Blob 下载、词典链接；`types.ts` 增 `Journal*`；词典新增 `decision-journal`（共 53 条，`09-experiment-template`）；样式 `.journal-*`；`CommandPalette` 日常项副标题/关键词与 `DailyPage` 副标题/口径按钮同步。
- **测试与实测**：新增 `backend/tests/test_daily_journal.py` 3 项；全量 pytest **71 passed**；`npm run build:ui` 通过。Electron CDP（9333，真实模式）实测：`#/daily?tab=journal` 四页签与空状态；空标题提交被客户端校验拦截；新建追涨笔记后经 API 补充连续追涨/高情绪空正文/未按计划/无退出条件记录 → 刷新后 5 条时间线、4 条规则提示（连续追涨、高情绪理由不足、未按计划偏多、未提及退出条件）与 5 条规则清单；类型筛选决策记录 1 条；编辑正文后提示「日志已更新」且显示修改 1 次；导出 `journal-20261220-113016.md` 成功；新建并删除临时记录（确认框）成功；侧栏词典按钮跳转 `#/learn/glossary/decision-journal`；刷新后 5 条与 4 条提示持久化；清理测试日志后回到空列表；全程 **0 控制台错误 / 0 ≥400 请求**。
- **顺带修正过期文案**：`SettingsPage.tsx` 路线图更新为 M1–M4 已完成、M5 下一批，概念词典 51→53 条；`FundsPage.tsx` 标题改为“基金模块后续方向（已按 2026-12-20 规划暂缓）”；`LabPage.tsx` 底部路线图将已上线的「因子分组检验」标为已上线并可跳转因子检验、期权波动率标为暂缓（衍生品暂缓）；同步修复 docs/README/AGENTS/教程/词典计数。
- **下一步**：M5 学习任务与进度（S4-007）+ 数据导出与备份（S4-008）。

### 2026-12-20 · 全系统巡检（D-049）+ Phase 4 M3 条件选股上线（S4-001，D-048）

- **全系统巡检**（详见 `docs/product/system-audit-2026-12-20.md`）：68 项 pytest、`build:ui`、93 处前端 API 调用与 86 条后端路由静态匹配、词条/教程链接校验、离线 36 个 GET 端点冒烟、Electron 全站页面/页签/全局搜索/快捷键巡检；修复 2 处 glossary docSlug 坏链、设置页过期路线图与基金暂缓文案、预警表单 HTML5 stepMismatch、自选行预警预填竞态、复盘旧日期 404 噪声、文档过期状态；主线对齐确认，无偏离。
- **M3 后端**：新增 `backend/tradegame_backend/daily/screener.py`（`ScreenerService`，挂 `AppServices.screener`）：`FIELDS` 7 快照字段、`OPS` 5 运算符（> >= < <= between）、`POOLS` 全部自选/自选分组/手动关注池（板块成分 P1 禁用）；`GET /api/daily/screener/fields`、`GET/POST /api/daily/screener/pool`（≤100、add/remove/clear + skipped）、`POST /api/daily/screener/run`（1–8 AND 条件、缺失字段/无快照进 skipped、排序缺失置底、limit 1–100、结构化 hit_reasons 与 fields 可复算、coverage_note/caveats/data_meta）、`GET/POST /api/daily/screener/presets`、`DELETE /api/daily/screener/presets/{preset_id}`（≤30）；本地 `data/daily/screener_pool.json`、`screener_presets.json`。`SituationService.watchlist_payload` 演示报价补确定性换手率/股票 PE；新增 `backend/tests/test_daily_screener.py` 3 项。
- **M3 前端**：`DailyPage` 新增第三页签「条件选股」（`#/daily?tab=screener`）；`ScreenerCenter.tsx` 含免责声明、候选池（P1 禁用说明）、1–8 条件构建、排序/条数、结果摘要/来源/演示警示/结果表（命中原因 chips + fields 原始值 + 加入自选/关注池/送入实验室/名称跳详情）、跳过明细、口径折叠；侧栏手动关注池管理、筛选方案保存载入删除、字段口径与词典链接；`App.tsx` 解析 tab=screener；`types.ts` 增 `Screener*`；词典新增 `screener`（52 条）；`CommandPalette` 日常关键词；CSS `.screener-*`（修正排序行/条件行布局）。
- **验证**：`pytest` **68 passed**；`npm run build:ui` 通过；Electron 真实数据实测（2026-12-20 休市）：默认涨跌幅≥0 命中 2/5、PE>0 命中 2 股票且 3 ETF 进跳过明细、between 校验拦截、自选分组池 5/5、手动关注池搜索添加 600519 后 1/1、加入自选/关注池/送入实验室/名称跳详情、方案保存载入删除、清空关注池后运行前端拦截；全站巡检 0 控制台错误 / 0 ≥400 请求。
- **下一步**：M4 决策/研究日志与规则型偏差提示（S4-006）→ M5 学习任务与进度（S4-007）+ 数据导出与备份（S4-008）。

### 2026-12-20 · Phase 4 M2 观察池规则与预警中心上线（S4-003 + S4-002，D-047）

- **后端**：新增 `backend/tradegame_backend/daily/alerts.py`（`AlertService`，挂 `AppServices.alerts`）：8 类规则（价格上下 / 涨跌幅上下 / 振幅 / 量比 / 新公告 / 快讯关键词）、完整校验、局部更新、启停/删除、评估（批量快照、缺失字段跳过不伪造、公告/快讯首次基线+新条目去重、同规则同标的冷却持久化、日志上限 1000）、日志筛选/已读/清空、桌面通知设置、轻量 status；数据落 `data/daily/alerts.json` 与 `data/daily/alert_log.json`。`TencentProvider` A 股报价新增量比字段；`SituationService.watchlist_payload` 增补 prev_close/open/high/low/amplitude/volume_ratio/limit_up/limit_down（演示模式确定性生成）。`DailyReviewService._build_alerts` 改读本机规则与今日触发日志（不再占位）；新增 9 个 `/api/daily/alerts/*` 端点与对应 schema；`test_daily_review.py` 同步更新。
- **前端**：`DailyPage` 支持 `?tab=review|alerts` 与 `?symbol=`，新增「预警中心」页签 `src/components/daily/AlertsCenter.tsx`（规则表单/列表/启停/编辑/删除、立即评估与跳过明细、日志筛选/已读/清空、桌面通知开关默认关、说明与词典链接）；`src/hooks/useAlertMonitor.ts` 在 `App.tsx` 挂载：仅页面可见且交易时段每 25 秒自动评估，应用内 `.alert-toast` + 侧栏「日常」未读 badge + 可选系统通知；态势全景标题「预警中心」按钮与 `SituationPage`/`WatchlistLivePanel` 预警计数、行内规则标记与行铃铛预填；`api/client.ts` 增 `put`；`types.ts` 增预警类型；词典新增 `alert-rule`（51 条）；`styles.css` 追加 `.alerts-*`/`.alert-toast`/`.nav-badge` 等样式。
- **测试与实测**：新增 `backend/tests/test_daily_alerts.py` 4 项（规则校验/CRUD/设置、触发与冷却/日志/状态、缺失字段跳过/公告快讯基线去重、日志截断与重启持久化）；`npm run build:ui` 通过；全量 pytest **65 passed**。Electron 真实数据实测：自选行铃铛预填「贵州茅台 sh.600519」；创建价格≥0.001 测试规则→评估触发 1 条（最新价 4.078、涨跌幅 +0.22%、振幅 1.16%、量比 3.30、腾讯行情、2026-12-18，休市说明）；再次评估冷却抑制 1 条；停用后启用 0 条；编辑/删除、自选分组规则、桌面通知开/关、清空日志均正常；留下示例规则「贵州茅台价格关注（示例）」（≤500 元）并在全景显示「预警 1 条」/茅台行「预警 1」；词典 `alert-rule` 51 条；复盘草稿预警章节显示启用规则数；拦截 status 模拟交易中验证 25 秒自动轮询 + toast + 跳转预警中心（测试后删除临时规则并清空日志），无控制台错误/无 4xx/5xx。
- **下一步**：M3 条件选股（S4-001）→ M4 决策/研究日志（S4-006）→ M5 学习进度与备份（S4-007/S4-008）。

### 2026-12-20 · Phase 4 M1 每日复盘草稿上线（S4-005，D-046）

- **后端**：新增 `backend/tradegame_backend/daily/store.py`（原子写）与 `daily/review.py`（`DailyReviewService`，挂 `AppServices.daily_review`）；`Settings.daily_dir` / `daily_reviews_dir`；API `GET /api/daily/review/draft?date=`、`POST /api/daily/review/save`、`GET /api/daily/review/list?limit=`、`GET|DELETE /api/daily/review/{date}`；固定 8 章节（指数快照 / 广度与温度 / 板块主线 / 资金流估算 / 自选与观察池 / 预警触发占位 / 公告与快讯 / 实验档案与学习占位），每节独立异常隔离并带来源/时间/演示/状态；自动章节与手写 `my_notes` 分离，保存写入 `data/daily/reviews/YYYY-MM-DD.json|md`。
- **前端**：新增 `src/pages/DailyPage.tsx` 与 `#/daily` 一级入口「日常」（导航 8 项，`G+1..8`）；态势全景顶部「今日复盘」按钮与底部链接；`CommandPalette` 新增日常页；`types.ts` 同步类型；`styles.css` 新增 `.daily-*` 样式；词典新增分类「日常与复盘」与 `daily-review`（共 50 条）；页面支持日期选择、生成/刷新（保留手写）、保存、复制 Markdown、导出 `.md`、历史载入、二次确认删除、折叠局限与完整预览、逐节来源/降级/演示徽标。
- **测试与实测**：新增 `backend/tests/test_daily_review.py` 3 项（demo 草稿、保存/列表/读取/删除/校验、故障降级），全量 pytest **61 passed**；`npm run build:ui` 通过。Electron 真实数据（2026-12-20 休市，数据交易日 2026-12-18）：8 节渲染，指数/广度/自选/公告快讯为真实源，板块部分降级（行业→新浪备用源，概念/地区→演示数据），资金流因东财限流回退演示并标注；手写记录刷新保留、保存落盘、刷新自动载入、旧日期 2025-01-02 草稿提示不回溯并保存/删除、复制成功、`daily-review` 词典链接与 `Ctrl+K`「每日复盘」命中、`?` 显示 G+1–8，无控制台错误/无 4xx/5xx。
- **下一步**：M2 观察池规则与预警中心（S4-003 + S4-002）→ M3 条件选股（S4-001）→ M4 决策/研究日志（S4-006）→ M5 学习进度与备份（S4-007/S4-008）。

### 2026-12-20 · 学习中心 2.0：课程与概念词典整合 + 10 章教程系统扩容（D-045）

- **问题**：学习中心（教程）与口径词典分成两个教学入口，教程偏短（多数 1.4k–3k 字），词典反而更丰富，缺乏体系化。
- **改动**：侧边栏合并为唯一「学习中心」（7 项导航，`G+1..7`）；`LearnPage` 重构为课程总览（Hero 统计 / 5 阶段学习路径 / 章节卡片 / 进度 / 速查）+ 章节阅读器（课程侧栏、本章目录锚点、正文、已读标记、上一章/下一章）+ 概念词典页签（`GlossaryView`，49 词条搜索/分类/目录/焦点/延伸阅读，旧 `#/glossary/:id` 兼容）；`localStorage` 本机已读进度；`Ctrl+K` 增加「概念」结果组；`ShortcutHelp`/`GlossaryLink` 同步新路由。10 章教程扩容至约 4.7k–11k 字/章（约 75k 字、147 分钟），统一含学习目标/核心概念/软件动手/常见误区/自测题+参考答案/下一步；修正第 5 章练习排版并补答案。
- **验证**：`npm run build:ui` 通过；pytest 58 passed；Electron 实测总览/阅读器/目录滚动/已读标记持久化与清空/词典搜索与焦点/旧路由兼容/命令面板概念搜索/帮助弹窗/行情 `GlossaryLink` 跳转，无控制台错误/无 4xx/5xx。
- **局限**：进度仅本机 `localStorage`（M5 S4-007 接入后端再迁移合并）；自测题为静态参考答案非交互作答；教程需随规则/功能更新人工维护。

### 2026-12-20 · Phase 4 日常闭环规划基线落盘（D-044，无代码改动）

- **方向**：用户决定衍生品（bond/swap/option/future）暂不做，下一阶段从日常闭环（选股 · 预警 · 复盘）做起。
- **产出**：新增 `docs/product/daily-loop-plan.md` 作为 Phase 4 唯一主设计依据（范围边界/明确不做/每日闭环/原则/现有能力盘点/架构与本地存储/API 契约/前端信息架构/ M1–M5 里程碑与验收/风险/测试/待确认默认建议）；同步 `decisions.md` D-044、`route-design.md` Phase 4 与待讨论问题、`work-items.md`（S4-001~S4-008 状态/验收、S4-004 暂缓、Phase 5 暂缓、Next 5）、`implementation-plan.md`（Phase 3 标记已完成、Phase 4 拆为 M1–M5）、`technical-design.md` 3.41、`AGENTS.md`、`README.md`、`docs/product/README.md`。
- **待确认默认项**：S4-004 纸面组合暂缓；桌面通知可选默认关、应用关闭不监控；选股 v1 限候选池不做全市场；复盘保存 `data/daily/reviews/`；真实基金净值/ETF 折溢价延后。
- **下一步**：M1 每日复盘草稿（S4-005）→ M2 预警（S4-003/S4-002）→ M3 条件选股（S4-001）→ M4 日志（S4-006）→ M5 学习进度/备份（S4-007/S4-008）。

### 2026-12-19 · Phase 1 初版（1.0–1.3 核心 + 1.4 部分）

- **已完成**：SituationPage「态势全景」替换旧总览；8 指数顶部资产条；上证/深证/创业板分时三联（均价线、量柱、hover 联动）；市场广度与温度（真实行情统计，仓位温度公式公开）；行业/概念/地区板块主线（东财 clist，限流时行业回退新浪行业源）+ 板块详情简页；异动雷达（涨速/5分钟涨跌/成交额）+ 资金流今日排行（限流时回退演示并标注）；自选实时快照/迷你走势/增删；7×24 快讯 + 自选公告；全局 `Ctrl+K` 搜索；`?` 口径说明；数据溯源组件；市场状态/交易时段轮询；演示兜底；自定义 K 线趋势应用图标（Electron + favicon）。
- **实测结果**：Electron 启动后六区全部为真实数据（行业/异动走了新浪备用源），无控制台错误；板块行→`#/sector/new_zzhy`（造纸行业，20 只成分）；异动行→动态标的详情（`#/market/bj.920097` N泓毅）；Ctrl+K 搜“茅台”回车进入贵州茅台；自选新增/移除正常；`pytest` 14 项通过。
- **追加（2026-12-19 晚些）**：全市场**代码 / 中文名 / 拼音首字母搜索**上线（键盘宝式）：后端 `/api/instruments?q=` 合并本地拼音表与腾讯 smartbox（gzmt→贵州茅台、wly→五粮液、zsyh→招商银行、pfyh→浦发银行、hs300→沪深300/300ETF、600519/茅台均命中）；前端 Ctrl+K 命令面板、侧边栏搜索、全景页“搜索股票”按钮、行情搜索、自选添加搜索全部可用；结果展示 `代码 · 拼音`，动态标的详情可正常解析名称；中证1000 指数补入本地目录（指数条与目录 8 个）。
- **再追加（用户反馈“搜不到范式智能”）**：范式智能为港股 06682.HK（A 股仅处拟回 A 辅导备案阶段），此前被 HK 过滤；S1-022 落地**港股主板检索与基础行情**：`范式智能/fszn/06682 → hk.06682`、`腾讯控股/txkg`、`阿里巴巴-W/albbw`、`盈富基金 → hk.02800（ETF · 港股基金）`；快照/分时/日线（qfq/hfq/不复权，历史自 2018 或上市日）走腾讯行情，详情页标注港元计价，自选显示港元成交额；回测与 Lab 对比对港股显式拒绝；美股/窝轮/人民币柜台仍不支持。pytest 15 项通过，Electron 实测通过。
- **2026-12-19 晚（用户建议“中文加上对应的拼音搜索”）**：S1-023 本地目录完整拼音（`_PINYIN_FULL` 覆盖 38 个本地标的，`guizhoumaotai`、`hushen300`、`yifangdaxiaofei`、`tianhonghushen300`、`yifangdaxiaofei` 等）与空格分词混合检索（`茅台 gzmt`）；离线/演示模式与在线一致；`test_catalog_pinyin_coverage` 保证覆盖，pytest 16 项通过。
- **同日续：Phase 1 收尾完成 S1-017 / S1-015，并启动 Phase 2 首项 S2-003（部分）**：新增 `#/glossary` 口径词典页（29 词条，搜索/分类/目录/`#/glossary/:id` 高亮）与 6 面板 `?` + 行情页直达链接；`?` 快捷键帮助弹窗、`G`+数字（1–8）页面切换、侧边栏帮助按钮；行情页新增浏览器端技术指标 BOLL(20,2) 主图叠加与 MACD(12,26,9)/KDJ(9,3,3)/RSI(6/12/24) 副图、指标切换、tooltip 读数、公式说明条与词典词条；Electron 实测通过且无控制台错误。S1-018 因东财 `clist/get` 仍限流（实测 industry/concept/region/资金流/3日/5日均 RemoteDisconnected）暂缓，待网络恢复后评估备用源。
- **继续 Phase 2：S2-001 详情 tab 壳 + S2-002 盘口/分时成交初版**：`MarketPage` 新增 `K 线与指标` / `分时盘口` tab；新增 `GET /api/market/tape/{symbol}`（`SituationService.get_tape`、腾讯快照 5 档 + 腾讯分时成交明细分页解析）；`TapePanel` 展示分时大图、A 股股票/ETF 五档盘口（卖五→买五、挂单量条形、买卖盘合计）、最近 40 笔分时成交（时间/价/量/额/方向，过滤 15:00 后盘后交易）；指数/港股显示“不提供盘口/逐笔”的说明并保留分时；交易中轮询 6s/15s、休市不轮询；词典新增 `order-book`/`trades`（共 29 条）；pytest 18 项通过，Electron 实测贵州茅台盘口+成交明细正常、无控制台错误。东财 `push2` 的 `details/clist` 实测仍限流，未采用；腾讯分钟 K 接口 `web3.ifzq.gtimg.cn` 本轮连接失败，分钟 K 留待后续。
- **分钟 K 接入（S2-003 剩余之一）**：改用 `https://ifzq.gtimg.cn/appstock/app/kline/mkline`（`web.ifzq` 会 301 到不可达的 `web3`）；`TencentProvider.get_minute_kline` + `KlineService._get_minute_kline` + `DemoProvider.get_minute_kline`；`MarketPage` 周期新增 1/5/15/30/60 分钟（A 股股票/ETF/指数各 320 根、不复权、隐藏区间/复权、x 轴 MM-DD HH:MM、指标可叠加）；港股禁用分钟按钮并在切换时自动回日 K（后端对 `hk.` 分钟 K 返回 400 明确说明）；pytest 19 项通过；Electron 实测各分钟周期与港股切换无控制台错误。东财 `fflow/daykline` 本轮仅首次探测成功、随后多次 `RemoteDisconnected`，暂不作为 S2-004 依赖。
- **资讯公告 tab（S2-006 部分）**：新增 `GET /api/instruments/{symbol}/disclosures?limit=15`（`SituationService.get_disclosures`：复用东财公告缓存 + 新浪 7×24 缓存，`filter_news_items` 按名称/代码关键词匹配最近 50 条快讯并明示扫描/匹配数）；`MarketPage` 第三个 tab「资讯公告」由 `DisclosurePanel` 渲染两栏（公告与披露 = 事实；相关快讯 = 媒体线索），分栏来源徽标/演示/缓存标记，指数/ETF/港股无公告说明、快讯 0 条提示；`news` 词条补充说明；pytest 21 项通过；Electron 实测贵州茅台公告 15 条、宁德时代公告 15 条、沪深300/范式智能空态说明正常、无控制台错误。研报分区与全量资讯检索待后续；东财 `push2` 类接口仍限流，未采用。
- **S2-003 完成：WR / CCI / DMI + 指标参数自定义（D-019）**：`src/lib/indicators.ts` 增补 `wr(10)`、`cci(14)`、`dmi(14,6)`，`rsiSet` 支持自定义三条周期；新增 `INDICATOR_PARAM_DEFS`/`defaultIndicatorParams()`/`indicatorNote(indicator, params)`，`MarketPage` 指标栏可编辑全部 7 个指标参数（钳制、取整、MACD 强制 slow>fast、恢复默认），说明条按实际参数动态生成；词典新增 `wr`/`cci`/`dmi`（共 32 条）；Electron 实测 7 指标切换、MACD 6/26/9 与 30/31/9 自动修正、BOLL 倍数 2.5、恢复默认、DMI tooltip 显示 `+DI/-DI/ADX`，无控制台错误；S2-003 标记 ✅ 已完成。
- **S2-007 部分：板块详情页统计升级（D-020）**：新浪行业备用源 `get_sector` 改拉取最多 100 只成分股（总数已知时截断到总数），新增 `get_industry_count`、`lead_stock`、`members_total/members_partial`、`SituationService.sector_stats`（上涨/下跌/平盘、平均涨跌幅、合计成交额、basis/partial）；`SectorPage` 6 格统计 + 统计口径说明行 + 市盈率列 + 领涨徽标 + 领涨股点击 + 词典链接；来源标「新浪财经（备用源）」；实测造纸行业 24/24 只、涨 11/跌 7/平 6、平均 +0.56%、合计成交额 65.53 亿、领涨顺灏股份，点击进入 `#/market/sz.002565`；pytest 23 项通过；概念/题材真实源仍待东财 `clist` 恢复，关联 ETF 等留后续。
- **S2-008 部分：观察池分组 / 标签 / 备注 / 导入导出（D-021）**：`data/watchlist.json` 兼容扩展 `meta`；`PATCH /api/watchlist/{symbol}`、`GET /api/watchlist/export`、`POST /api/watchlist/import`（merge/replace）上线；自选面板新增分组筛选 chips、行内编辑（分组/标签/备注）、导入（JSON 文件）导出按钮；`SituationService.watchlist_payload` 在行情缓存后叠加元数据并返回 `groups`；pytest 24 项通过；Electron 实测编辑→筛选→导出→导入→清理全流程正常、无控制台错误。未做：拖拽排序、分组管理、批量多选、关联公告/异动聚合。
- **S2-009 部分 + S2-001 面包屑（D-022）**：板块页新增“同业对比（展示成分股）”（PE 中位数剔除 ≤0/缺失并标注有效样本数、换手率中位数、成交额中位数、展示中领涨/最弱可点击、partial 选择偏差提示）与列头排序（最新价/涨跌幅/成交额/换手率/市盈率，升降切换、缺失值置底、领涨徽标跟随真实领涨股）；新增板块页面包屑；词典 `pe-turnover` 同步；Electron 实测造纸行业 PE 中位数 30.40（16/24）、涨跌幅/PE 排序与徽标正常、无控制台错误；财务摘要与同指数对比组待 S2-005 数据源。
- **S2-001 完成：详情 tab 深链 + 行情页面包屑（D-023）**：`MarketPage` 接收 `tab` prop 并与 hash query 双向同步（`?tab=tape|disclosures`，K 线清除 query），刷新/直达保持 tab；行情页加面包屑 `态势全景 / 行情 / 名称`；自选行新增「查看分时盘口」快捷按钮直达 `?tab=tape`；Electron 实测深链、切换、刷新保持、自选直达、面包屑返回全部正常，无控制台错误；S2-001 标记 ✅ 已完成（基金保留独立页，期货待 Phase 5）。
- **Phase 3 Lab UI 收尾：参数热力图与送入实验室（S3-008，D-043）**：`App.tsx` lab 路由解析 `tab`/`symbols` 并以 key 传入 `LabPage initialTab/initialSymbols`；`AttributionPanel` 支持 `initialSymbols` 预填（截断 6 个）。入口：`MarketPage` 按钮「送入实验室」、`WatchlistLivePanel` 行图标按钮、`SectorPage`「领涨股送入实验室」→ `/lab?tab=attribution&symbols=…`。`StrategyLabPanel` 增 `heatmapMetric` 与 `validationHeatmapOption`（`validation.grid_results` 构建回看×持有热力图，绿→灰→红，tooltip 年化/夏普/回撤/换手/期数/全样本最佳，label 显示指标），插入 OOS 净值与逐折表之间，含指标 seg 与全样本警示 footnote。验证：`npm run build:ui` 通过、pytest 58 项通过；Electron 实测行情详情 sh.600519→归因页签/贵州茅台 chip、自选行 5 个图标（首行 sh.510300→沪深300ETF chip）、`#/lab?tab=strategies` 重挂载、ETF 动量轮动验证面板热力图三分节切换（年化/夏普/最大回撤）canvas 正常，无控制台错误/4xx。修复：LabPage 原先不随 query prop 更新页签，增加路由 key 重挂载。

- **Phase 3 多因子合成 IC 加权（S3-002 扩展，D-042）**：`factors.py` 新增 `build_ic_weighted_composite` 与 `_component_ic_periods`（共同 lookback 覆盖取各成分逐期 IC；按 as-of 仅用 exit_date ≤ 日期 的已实现 IC，近 N 期均值、负值截断、≥3 期，预热/全≤0 等权回退；`weights_history`）；`run_composite_analysis(..., weight_mode, ic_lookback_periods)` 支持 equal/custom/ic，ic 模式主帧与验证各调仓周期分别重建并（如有）中性化；`composite` 增 `weights_history/ic_lookback_periods/min_ic_periods/weight_note`，名称「多因子合成（n 因子 IC 加权）」；API/`save_composite`/Markdown 透传（各期平均权重行）。前端 `FactorLabPanel` 加权方式三段（等权/自定义权重/IC 加权）+ IC 回看期数（近 3/6/12 期）+ 合成盒 IC 口径/权重历史 `<details>` 表；`types.ts` 同步；词典 `factor-composite` 更新。pytest 58 项通过（`test_ic_weighted_composite_unit` 预热/截断/未来 exit 忽略/全负回退/窗口截断；`test_factor_composite_and_correlation_demo` 扩展 IC 端点/组合/档案/校验）。真实 `hs300_sample`：`vol+turn` IC 权重 0.0464（t 0.57）多空净 −9.20%（等权 0.0353/−13.71%）、OOS 0.3372/+70.25%、滚动 0.0565/+5.27%、11 期预热、平均权重 65%/35%；`ep+bp+roe` IC 权重 0.0171（0.43）−9.28%、OOS 0.0731/+4.60%、滚动 0.0268/−6.65%；`mom+rev5+ep` IC −0.0547（−0.87）−12.58%、滚动 +0.044/+36.13%；`ep+bp+roe` IC+正交化 0.0128（0.27）−9.53%；IC+正交化+中性化 0.0307（0.76）+13.83% 但 holdout OOS −14.02%、滚动 −5.88%（6 警告）；全部 |t|<1.96，单次 5–8.6 秒。Electron 实测 IC 加权模式（权重历史 22 行、chips 71.6%/28.4%、IC −0.035/多空 −10.64%）、保存 `exp-20261220-092600-3d80f4`，无控制台错误/4xx。

- **Phase 3 事件研究接入实验档案（S3-007 / S3-006 补全，D-041）**：`ExperimentService` 增 `event_study` 依赖与 `save_event(universe, event_type, title, note)`（kind=`event`、request `{universe, event_type}`、summary 含事件/有效事件/候选/边界跳过/5 窗 label·mean·t·win_rate/PIT 财务版本）；`POST /api/lab/experiments/event`（`ExperimentEventRequest`）；`list kind` 增 `event`；`_render_event_markdown`（事件窗统计、逐日 AR 时间线、分年度、分组对照、事件样本明细前 15、局限、复现）；前端 `EventStudyPanel` 保存面板与 `saveEventExperiment()`、`ExperimentArchivePanel`「事件研究（N）」筛选/卡片摘要/详情（4 卡 + 5 行窗口表 + caveats + Markdown，`plainPct` 胜率）；`types.ts` kind 联合增 `event`。pytest 57 项通过（`test_event_experiment_archive_demo` 缺财务 400、保存/摘要/5 窗/财务版本、列表计数、Markdown 各节与 `POST /api/lab/events/study`、涨停事件、未知事件 400、非法 kind 400、删除）。真实 `hs300_sample` 保存 `exp-20261220-091734-e0dc63`（213 事件，[0,+1] +0.21%/t 1.00/胜率 52%，MD 六节）；Electron 实测事件研究保存、档案筛选（全部 10 / 因子 4 / 归因 1 / 策略 4 / 事件 1）、卡片摘要、详情 4 卡与 5 行表、胜率 52%、Markdown 折叠，无控制台错误/4xx。

- **Phase 3 规则化网格交易（S3-003 扩展，D-040）**：`strategies.py` 新增 `grid` 策略、`grid_band`、`_run_grid`；参考价=首日开盘价、`base` 底仓 + 现金、`buy_lot_cash=(1−base)/levels`、`sell_lot_units=base_units/levels`；只用日线开盘价、每日最多 1 格、跳空跨格后续逐日补执行、每日收盘盯市；`grid` 摘要 + `grid_trades` + 0–50 bps 成本敏感性行（含成交笔数、期末净值）+ 不可用滚动前推说明；`StrategyRunRequest` 增 `grid_symbol/grid_step_pct/grid_levels/base_fraction` 经 API/`save_strategy` 写 request；`_strategy_summary.grid`、`_render_grid_markdown`。前端 `StrategyLabPanel` 第 5 策略卡、grid 侧栏（标的/步长/格数/底仓/年限）、`GridResultView`（6 卡、日盯市净值 vs 基准 ECharts、成本敏感性表、`<details>` 成交明细、不可用说明、保存面板、词典 `grid-trading` 共 49 条）；`types.ts` 增 `StrategyGridSummary/StrategyGridTrade`。pytest 56 项通过（`test_grid_engine_synthetic` 假 60 日行情精确 8 笔成交/跳空补卖/份额与现金手算/成本单调；`test_strategy_grid_demo` 端点/校验/档案/删除；5 策略断言更新）。真实 ETF 实测：沪深300ETF 2y 5%/8/50%：89 笔、年化 +4.73%、波动 5.32%、夏普 0.89、回撤 −5.57%，基准年化 +3.45%、回撤 −22.24%，超额 +1.28%；3%/10 134 笔 3.56%、10%/6 56 笔 5.09%、5%/8/30% 76 笔 4.05%（回撤 −20.77%）；黄金ETF 5%/8/50%：40 笔 +5.30% vs 基准 +13.52%（超额 −8.22%，越上界 263 天、期末仓位 16%）；1y 沪深300 −3.88% vs 基准 −9.89%。Electron 实测网格侧栏默认 5%/8/50%/2y、结果 6 卡（+4.73%/+1.28%/波动 5.32%/回撤 −5.57%/89 笔/仓位 22%）、净值图、6 行成本表、89 行成交明细、8 条说明、5 个词典链接，保存 `exp-20261220-033916-cb042e`，无控制台错误/4xx。

- **Phase 3 多因子合成自定义权重与顺序正交化（S3-002 扩展，D-039）**：`factors.py` 新增 `orthogonalize_factor_frames`；`run_composite_analysis(..., weights=None, orthogonalize=False)` 先按序正交化再加权合成；`composite` 增 `raw_weights/orthogonalize/orthogonalize_order`；`FactorCompositeRequest` 增 `weights/orthogonalize`，API/`save_composite`/`_factor_summary`/Markdown 透传（参数行显示正交化顺序）；前端 `FactorLabPanel` 合成模式权重输入行（默认 1、实时归一化百分比、恢复等权）与「正交化」两段、清空/保存/标题/副标题展示；`types.ts` 与词典 `factor-composite` 更新。pytest 54 项通过（`test_composite_orthogonalize_unit` 正交性手算/缺失/全空基/最少股票；`test_factor_composite_and_correlation_demo` 扩展自定义权重 raw_weights、正交化标签/顺序/公式/caveats、档案 summary ic/ls 与运行一致、权重校验）。真实 hs300_sample：`vol_20+turn_20` 等权 IC 0.0353（t 0.42）−13.71% → 正交化 0.0338（t 0.41）−3.65%；1:2 0.0330（t 0.40）−11.46%；1:2+正交化 0.0133（t 0.18）−16.50%（OOS +0.022/+23.97%，滚动 −0.009/−12.18%）；2:1 0.0549（t 0.66）−6.64%（OOS +0.360/+89.66%）；`ep+bp+roe` 等权 0.0388（t 0.92）+1.80% → 正交化 0.0196（t 0.47）−1.23%；正交化+中性化 0.0567（t 1.40）+29.79% 但 holdout OOS −0.114/−10.54%。Electron 实测权重 1:2/顺序正交化/结果/保存 `exp-20261220-033141-3c27ab`，无控制台错误/4xx。

- **Phase 3 定期定额定投 DCA（S3-003 扩展，D-038）**：`strategies.py` 新增 `dca` 策略、`_run_dca`、`money_weighted_annualized`（XIRR 二分法）；每周/每两周/每月/每季首个有效交易日起以开盘价买入 1 单位、扣单边成本、不卖出、期末收盘估值；`dca` 指标（投入回报率、IRR、一次性买入对照、零成本、底层收益/回撤、span）+ `dca_points` + 买入明细 + 成本敏感性行（0–50 bps）；`StrategyRunRequest.dca_symbol` 透传 API/档案；`_strategy_summary.dca`、`_render_dca_markdown`。前端 `StrategyLabPanel` 第 4 策略卡、dca 侧栏、`DcaResultView`（6 卡、市值 vs 累计投入 ECharts、DCA 成本表、买入明细、不可用滚动前推说明、保存面板、词典），`types.ts` 增 `StrategyDcaMetrics/StrategyDcaPoint`。实测：沪深300ETF 2y 月度 25 期 期末 23.8126 / ROI −4.75% / IRR −4.56% / 一次性 +6.93%（年化 +3.34%）/ 底层 +7.04% mdd −22.24%；黄金ETF 2y 月度 期末 23.4654 / ROI −6.14% / IRR −5.90% / 一次性 +28.47%（年化 +13.05%）/ 底层 +28.60% mdd −39.78%；沪深300 频率 weekly 100 期 IRR −4.71% / biweekly −4.68% / monthly −4.56% / quarterly 9 期 −3.88%。pytest 53 项通过（`test_dca_money_weighted_unit`、`test_strategy_dca_demo`、4 策略断言）；Electron 实测两标的定投结果与保存 `exp-20261220-032121-bee909`，无控制台错误/4xx。

- **Phase 3 策略级滚动前推（S3-004 策略部分 / S3-008，D-037）**：`strategies.py` `_etf_momentum_walk_forward`（回看 20/60/120 日 × 持有 1–3 只网格、共同起点 120 对齐、初始训练 `max(3, n//(folds+1))` + `np.array_split` folds 折、扩展训练窗按成本后年化选参、样本外串联与基准对照、全样本最佳参数后视对照、6 类警告 5 条 notes）；`run`/`_run_etf_momentum` 增 `include_validation`、`walk_forward_folds`、`min_start_idx`，`periods[].benchmark_return`；factor_top/rebalance 返回 unavailable 原因；API `POST /api/lab/strategies/run`、`/experiments/strategy` 透传；`ExperimentService` 档案 summary.validation 与 Markdown「策略级滚动前推（参数选择）」逐折表/警告；前端 `StrategyLabPanel` 自动读数 + `.strategy-validation-panel`（警告、3 张 OOS 卡、逐折表、9 行网格高亮最佳、OOS 净值图、词典链接），`types.ts` 增 `StrategyValidation`。pytest 51 项通过（`test_strategy_walk_forward_selection_unit` 受控 12 期无前视选参（前两折 20/1 → 第三折 60/2、手算 OOS `1.02³×0.95³×1.03³`）；`test_strategy_walk_forward_endpoint_demo` 端点/校验/档案/删除）。真实 4 ETF 2y：基准 +8.03%，OOS 15 期年化 +18.48%（基准 −8.70%），三折均选 20/1，全样本最佳 20/1 +27.89% vs 同批 OOS +18.48%；1y：OOS −24.78% vs 基准 −35.37%。Electron 实测再平衡不可用提示 + ETF 验证面板（OOS −19.49% vs 基准 −8.70%、全样本最佳 20/2 +20.38% vs 同批 OOS −3.21%、9 行网格、警告、净值图、保存 `exp-20261220-031221-0d7d95`），无控制台错误/4xx。

- **Phase 3 因子中性化（S3-002 扩展，D-036）**：`ResearchDatasetService.ensure_industry(universe)` 按需调用 BaoStock `query_stock_industry` 并缓存 `data/research/industry_{universe}.json`（证监会行业大类、查询日快照；演示 6 个合成行业）；`factors.py` 新增 `normalize_neutralize_dims`、`build_size_exposure`（流通市值 ≈ 成交额×100/换手率 → ffill → log → 20 日尾随均值）、`neutralize_factor_frame`（每日横截面 rank→z 后对截距 + log size + 行业哑变量 OLS 取残差再 z-score；<2 只类别并入“其他”，最大类为基准，≥10 只才回归）、`decorate_factor_for_neutralization`；`run_factor_analysis/run_factor_validation/run_composite_analysis` 接受 `neutralize`/`industry_map`，结果 `params.neutralize` 与 `factor.neutralize{,_label}`；合成先合成再中性化；API `POST /api/lab/factors/test|composite`、`/api/lab/experiments/factor|composite` 透传 `neutralize`（未知 400、>2 项 422）；档案 request/summary/Markdown 记录中性化。前端 `FactorLabPanel` 侧栏新增「中性化（可选）」四段（不中性化/市值/行业/市值+行业；相关性模式隐藏），结果标题/定义框显示中性化标签，词典新增 `neutralize`（48 条）。pytest 49 项通过（`test_factor_neutralization_unit` 手算正交/行业残差和/最少股票/暴露尾随均值；`test_factor_composite_and_correlation_demo` 增中性化端点、行业缓存、合成中性化、档案与错误校验）。真实 hs300_sample：行业 30/30（16 行业大类）；`rev_5` 双中性 IC 0.118→0.053（t 1.75→1.19）、多空 +26.15%→+12.22%、holdout OOS −0.125/−25.12%；`vol_20` 双中性 0.066→0.071（t 1.42）+25.52%、OOS +0.264/+80.77%；`ep_ttm` 双中性 0.057（t 1.35）+14.11% 但 holdout OOS −0.047/−16.91%；合成 `ep+bp+roe` 双中性 0.066（t 1.50）+28.98% 但 holdout OOS −0.012/−21.98%。Electron 实测四选项、合成/单因子中性化结果与 caveats、保存 `exp-20261220-030144-24481c`，无控制台错误/4xx。

- **Phase 3 多因子合成与因子相关性（S3-002 扩展，D-035）**：`research/factors.py` 新增 `normalize_factor_frame`（每日横截面 rank→z-score，ddof=0）、`combine_factor_frames`（权重归一/缺失重归一/最少有效因子）、`run_composite_analysis`（2–6 因子合成 + 完整检验与样本外验证，附 `composite` 成分权重/口径）、`compute_factor_correlation`（横截面 Spearman 秩相关均值、矩阵/因子对/`max_abs_corr`/`high_corr_pairs`(|ρ|≥0.7)）；API `POST /api/lab/factors/composite`、`POST /api/lab/factors/correlation`、`POST /api/lab/experiments/composite`（`ExperimentService.save_composite`，kind=factor，Markdown 列成分权重与 composite 复现请求）。前端 `FactorLabPanel` 顶部「研究模式」三段（单因子检验 / 多因子合成 2–6 因子多选 / 因子相关性 2–10 因子多选）：相关性显示摘要卡 + `.corr-matrix` 红正绿负热力表（≥0.7 高亮）+ 45 对明细表（按 |ρ| 降序、解读徽标）与 caveats；合成显示等权权重 chips 盒并复用验证/保存面板；词典新增 `factor-composite`（47 条）。pytest 48 项通过（`test_composite_factor_helpers` 手算 rank-z/抵消/缺失/min_periods；`test_factor_composite_and_correlation_demo` 财务缺失 400、矩阵对称/对角 1/高相关/caveats、合成端点/验证/财务版本/错误校验、合成档案保存/Markdown/删除）；真实 hs300_sample：10 因子相关性 495 日 max|ρ| 0.719（`vol_20 × turn_20` 唯一高相关对），`ep_ttm × bp` 0.560；合成 `mom_60_5+rev_5` IC −0.030（t −0.60）/多空净 −10.33%/holdout 60 日 OOS −0.037、−28.25%；`mom_60_5+rev_5+ep_ttm` IC −0.016 / −5.08%；`ep_ttm+bp+roe_annual` IC 0.039（t 0.92 不显著）/多空 +1.80%/holdout 60 日 OOS +0.031、+13.08%/滚动 +0.021、+2.37% 并提示内外差异；Electron 实测三模式、相关性矩阵（11 列头/10 行/10 对角/45 对/9 条说明）、3 因子合成（33.3% chips/财务版本/3 条验证警告）与保存档案 `exp-20261220-024730-c6471a`，无控制台错误/4xx。

- **Phase 3 事件研究（S3-007，D-034）**：新增 `research/events.py`（`EventStudyService`）与 `compute_event_study`：事件类型 `earnings`（PIT 财务 pub_date 之后第一个交易日，去重）/ `limit_up` / `limit_down`（面板近似标记）；AR = 后复权日收益 − 股票池等权平均；窗口 `[-1,0]/[0,+1]/[-2,+2]/[0,+5]/[+1,+5]`；事件前后需 5/10 交易日边界；输出事件数/候选/边界跳过、窗口均值/中位数/t/胜率、−5~+10 日 AR/CAR 时间线、分年度、年报 vs 季报·中报分组、最近 30 个事件明细与动态 caveats（含涨跌停含事件日 0 窗口机械包含当日幅度、判断后势看 [+1,+5]、公告日无时刻可能错位、同日多事件相关、“不构成投资建议”）。API `GET /api/lab/events`、`POST /api/lab/events/study`；前端 `#/lab` 第 5 页签「事件研究」（`EventStudyPanel`：股票池与数据集/财务状态盒、3 类事件卡片、5 张 CAR 卡、AR 柱+CAR 线时间线、分年度/分组表、事件明细、词典 `event-study`（46 条））。pytest 46 项通过（`test_event_study_synthetic` 合成 2 股精确验证 AR/CAR、涨停同口径、无事件空结构、缺财报错）；真实 hs300_sample：财报 213 个有效事件（[0,+1] +0.21%，t=1.00 不显著；年报 37 vs 季报中报 176）、涨停 75 个（含 0 窗口 +10.66%，[+1,+5] -0.55% t=-0.48）、跌停 30 个（[+1,+5] -0.62% t=-0.40）；Electron 实测 6 页签、财报/涨停事件结果、说明与词典正常，无控制台错误/4xx。

- **Phase 3 PIT 财务面板与价值/质量因子（S3-001/S3-002 扩展，D-033）**：`research/dataset.py` 新增 `start_financial_build/financial_status/load_financials` 与 API `POST /api/lab/research/financials/build`、`GET /api/lab/research/financials/status?universe=`；BaoStock `query_profit_data/query_growth_data` 按股票缓存 `financials/{symbol}.json`，生成 `financials_{universe}.parquet`（pub_date/stat_date/eps_ttm/net_profit/roe_avg/total_share/…/yoy_ni/is_annual）与 meta；演示模式合成；真实 `hs300_sample` 30 只 × 13 季 356 行、0 跳过、约 246 秒。`research/factors.py` 新增 4 个财务因子 `ep_ttm/bp/roe_annual/np_yoy`（`requires_financials=True`，`_financial_asof_matrix` 严格按 pub_date 前向填充、公告日前 NaN）；`run_factor_analysis/run_factor_validation/FactorLabService.run` 透传财务面板、缺失时 400 提示先构建、结果附 `financials` 版本与 caveats；因子高分组策略同步支持财务因子。前端 `FactorLabPanel` 10 因子卡片（财务因子「需财务」徽标）+ PIT 财务数据盒（idle 构建 / building 进度轮询 / ready 覆盖股票/季度/行数/构建时间/演示警示 / error 重试）、未就绪禁用运行、结果展示财务数据版本；`StrategyLabPanel` 对财务因子提示先构建。pytest 44 项通过（`test_pit_financial_asof_unit`、`test_pit_financial_factors_demo`、更新因子列表断言）；真实抽样 24 期实测 4 财务因子全部不显著（ep_ttm IC 0.037/t=0.91/多空 -7.66%；bp IC -0.011/多空 +10.49%；roe_annual IC 0.043/t=1.32/OOS 多空 +14.22%；np_yoy IC -0.010/多空 -1.71%），Electron 实测财务数据盒与 ep_ttm/roe_annual 运行正常，无控制台错误。待做：行业/市值中性化、因子相关性/多因子、TTM 拼接与全量财务构建加速。

- **Phase 3 多策略回测与成本敏感性（S3-003 初版 / S3-005 部分，D-032）**：新增 `research/strategies.py`（`StrategyLabService`）：`factor_top`（复用因子引擎 G5 净值，基准股票池等权成本前；因子引擎新增 `benchmark` 输出与逐期 `benchmark_return`）、`etf_momentum`（8 只 ETF 池、20/60/120 日回看、持最强 1–3 只、无正动量空仓、T+1 开盘、等权重合换手、成本 2×换手×bps、基准 ETF 买入持有）、`rebalance`（60/20/20、50/50、global 预设，权重漂移换手 0.5×Σ|Δw|，首期单边成本、此后双边）；统一成本敏感性（0/5/10/20/30/50 bps 重算 + 平均换手 + 累计成本拖累）、自动读数、逐期明细、caveats；API `GET /api/lab/strategies`、`POST /api/lab/strategies/run`；`#/lab` 第 4 页签「策略回测」（`StrategyLabPanel`）含策略卡片、按策略参数面板、6 统计卡、4 自动读数、净值/回撤/成本柱状图、成本表、明细、保存档案；`ExperimentService` 扩展 `kind="strategy"`（`POST /api/lab/experiments/strategy`、Markdown 含策略 vs 基准/成本表/逐期明细）与实验档案策略筛选/详情；词典新增 `walk-forward`/`turnover-cost`（45 条）。pytest 42 项通过（`test_strategy_lab_demo`、`test_strategy_experiment_archive_demo`）；真实实测：股债金 60/20/20（2y）年化 5.98% vs 沪深300ETF 3.49%、回撤 -16.61% vs -19.06%；ETF 动量（4 只 1y）年化 -22.31% vs -15.01%；因子高分组（hs300_sample 抽样警示）+15.88%（成本前 17.42%、基准 1.53%、50bps 时 9.91%）；策略档案 `exp-20261220-021447-270d04` 已保存，Electron 三策略运行与档案查看正常，无 4xx/控制台错误。待做：定投/网格、策略级滚动样本外、涨跌停约束开关与容量估计。

- **Phase 3 样本外验证与实验档案（S3-004 部分 / S3-006，D-031）**：`research/factors.py` 新增 `_subset_summary`/`_selection_score`/`build_validation`/`run_factor_validation`；`POST /api/lab/factors/test` 默认返回 `validation`（holdout：按日期切分、固定网格 5/10/20/60 日、样本内 ICIR 选最佳参数后看样本外；walk-forward：初始训练 + 3 折每折只用之前数据选参；参数尝试次数 4×3=12 与 5 类警告）；`FactorLabPanel` 新增「样本外验证与参数台账」面板（警告、样本内/外对照卡、4 行 trials 表高亮最佳、3 行折表、策略不可用提示）与自动读数两条；新增 `research/experiments.py`（`ExperimentService`）与 API `POST /api/lab/experiments/factor|attribution`、`GET /api/lab/experiments`、`GET /api/lab/experiments/{id}`、`GET .../{id}/markdown`、`DELETE .../{id}`（JSON + Markdown 草稿写 `data/experiments/`，原子写、ID 正则校验、服务端重算）；因子检验与归因页签新增「保存到实验档案」面板；新增 `#/lab` 第四页签「实验档案」（`ExperimentArchivePanel`：筛选、列表卡、详情、导出 Markdown、两步删除）；pytest 40 项通过（`test_build_validation_holdout_and_walk_forward`、`test_experiment_archive_demo`、因子端点 validation 断言）；真实抽样实测 `rev_5` 样本内最佳 60 日参数样本外 IC -0.286、滚动汇总多空 -34.6%（5 条警告），`mom_60_5` 样本内外多空 31%→9.2%；Electron 实测验证面板、保存因子/归因、档案列表与详情（Markdown 68 行）正常，两条真实示例档案已写入 `data/experiments/`；无控制台错误与 4xx/5xx。

- **Phase 3 阶段 B 初版：研究数据面板（S3-001）+ 因子检验 MVP（S3-002）（D-030）**：新增 `research/dataset.py`（股票池 `hs300/zz500/hs300_sample/demo`；每约 60 交易日历史指数成分快照；BaoStock 后复权日线 + 换手/成交额/交易状态 + 停牌补齐 + 近似涨跌停；Parquet+meta 落 `data/research/`；后台线程构建 + 状态轮询）；新增 `BaostockProvider._run_query/query_index_constituents/query_all_stocks/query_trade_dates/get_research_daily`；`research/factors.py`（6 个量价因子 `mom_60_5/rev_20/rev_5/vol_20/turn_20/amt_20`；T→T+1 开盘→调仓日开盘；T+1 涨停/停牌剔除、卖出跌停/停牌顺延 10 日；MAD 去极值、等权 3–10 组、RankIC/ICIR/t、分组/多空 gross+net/换手/分年度/逐期明细/caveats）；API `GET /api/lab/factors`、`POST /api/lab/research/dataset/build`、`GET /api/lab/research/dataset/status`、`POST /api/lab/factors/test`；`#/lab` 第三页签「因子检验」（`FactorLabPanel`：数据集状态盒/构建进度/重建、6 因子卡片、参数、6 统计卡、4 条自动读数、分组/多空/IC 三图、分组表、分年度表、调仓明细、局限）；词典新增 `factor/rank-ic/lookahead-bias/survivorship-bias`（43 条）；教程 04 增补横截面因子章节。pytest 38 项通过（合成完美信号 IC=1/分组单调/噪声 IC≈0/涨跌停剔除/无前视/演示端点与 6 因子）；真实 `hs300_sample` 2 年（495 交易日/30 只/385 只并集抽样/10 快照）首次构建 153 秒，实测 `mom_60_5` RankIC 0.016（t=0.25 不显著）、`rev_5` 0.117（t=1.75 不显著、成本后多空年化 +26.2%、换手 82%），界面如实显示抽样警示与不显著；Electron 实测页签、切换因子重跑正常，无控制台错误。待做：PIT 财务入库与价值/质量因子、中性化、S3-004/005/006。

- **Phase 3 阶段 A 收益归因上线（D-029）+ 数据源探针**：`POST /api/lab/attribution`（`LabService.attribution`，纯函数 `_capm_stats/_sortino_ratio/_drawdown_episodes/_compound_by_key`）输出 CAPM β、年化 α、t 值/显著性近似、R²、残差波动、TE、IR、上/下行捕获、Sortino、60/120/250 日滚动 β/α/波动/夏普、Top3 回撤区间、分年度与月度收益；`#/lab` 顶部页签拆为「风险评估对比」与「收益归因（Beta / Alpha）」（`AttributionPanel`），基准可选沪深300/中证500/中证1000/上证50/沪深300ETF，词典新增 6 条（共 39 条）、教程 04 增补 CAPM 章节；pytest 35 项通过；Electron 实测真实数据贵州茅台 β 0.536 / 年化 α -1.37%（t=-0.11 不显著）/ R² 0.179 / TE 22.83%，沪深300ETF β 1.005 / α +2.47% / R² 0.977 / TE 2.85%，切换基准与 3 标的多图/热力表/回撤区间正常，无控制台错误。B1 探针：BaoStock 历史 HS300/ZZ500 成分与带 `pubDate` 的季度财务可用，无 `query_zz1000_stocks`；详见 `docs/product/research-loop-plan.md` 与 decisions D-029。

- **S2-006 补全：重要性规则标注、只看重要与公告/研报翻页（D-028）**：① 在 `SituationService` 新增透明规则分类器 `classify_announcement`（标题关键词→风险与监管/定期报告/业绩预告快报/利润分配回购/股东与股本/资本运作重组/重大合同经营/再融资）、`classify_news_item`（公司重大事项/宏观政策/市场风险）、`classify_report`（偏积极评级→评级偏积极），返回 `importance/importance_reason/importance_rule`，各分区带 `high_count/importance_note`；② 公告与研报接入真实分页：`get_announcements(symbols, page, page_size)` 缓存键含页码、东财 `np-anotice` 透传 `page_index/page_size`；`get_research_reports(code, limit, page)` 透传 `pageNo/p`；演示公告升级为 18 条模板（覆盖重要/一般公告）并支持分页；③ 新接口 `GET /api/instruments/{symbol}/disclosures/more?section=announcements|reports&offset=&limit=`（offset 必须为 limit 整数倍，limit 1–20，非支持品类空列表+说明，快讯不支持翻页），`disclosures` 各分区新增 `has_more/next_offset/page_size/high_count/importance_note`；④ `DisclosurePanel` 增加顶部「只看重要」复选框（规则说明 + 已加载重要/总数）、条目“重要 · 原因”徽标、三栏 `重要 n / 已加载 N`、公告/研报「加载更多…（已加载 N 条）」与「已加载全部」、刷新/切标的重置、筛选空态说明；词典 `news` 同步。pytest 33 项通过（`test_disclosure_importance_rules`、`test_disclosures_more_pagination_demo`、公告/研报页码参数解析与演示端点字段扩展）。Electron 实测贵州茅台：公告 15→30 条（重要 5→8）、研报 15→59 条（重要 55/59）并显示已全部加载，只看重要后公告 8 / 快讯 0 / 研报 55 且可见条目均有徽标，刷新恢复初始分页；无控制台错误、无 4xx/5xx。

- **S2-008 排序/分组管理/批量操作补全（D-027）**：后端新增 `POST /api/watchlist/reorder`（未知代码 400、去重、省略项按原顺序追加、写入 `symbols` 数组）、`POST /api/watchlist/groups/rename`（默认分组不可改名/不可改成默认分组，目标已有分组自然合并）、`POST /api/watchlist/groups/delete`（默认分组不可删，成员并入默认并保留标签备注）、`POST /api/watchlist/batch`（`remove`/`set_group`，一次原子写入并返回 `affected/missing`）；前端自选面板新增拖拽手柄（仅「全部」视图可拖，聚焦后 ↑/↓ 键盘换位）与 HTML5 拖拽落点高亮、分组复选框列 + 全选当前筛选 + 已选计数 + 目标分组输入「设为分组」+「移除所选」二次确认 + 「取消选择」、工具栏「管理分组」面板（行内重命名、两步确认删除）与「覆盖导入」开关；词典 `watchlist` 与教程 00 同步。pytest 31 项通过（新增 `test_watchlist_reorder_groups_batch`）；Electron 实测键盘换位、拖拽“国债ETF 移至 沪深300ETF 之前”、批量设组/批量移除、分组重命名/删除并入默认全部正常，无 4xx 与控制台错误，`data/watchlist.json` 已恢复默认 5 只 + `meta: {}`。

- **S2-009 财务摘要对比（D-026）**：S2-005 F10 数据源落地后补齐板块页的财务对比——新增 `GET /api/market/sector/{code}/fundamentals?limit=10`（`SituationService.get_sector_fundamentals`：按板块展示顺序取前 limit≤20 只，逐只复用 `get_fundamentals` 缓存并 4 线程并发；非 A 股成分股列入 `skipped`；输出每只最新报告期与公告日、营收/归母/扣非及同比、ROE、毛利率/净利率、资产负债率、速动比率、EPS、BPS、每股经营现金流；`financial_medians()` 对非空样本求 ROE/营收同比/归母净利同比/毛利率/净利率/资产负债率中位数并记录样本数；`report_periods/period_mixed` 明示是否混合报告期；`real_count/demo_count` 处理全演示/部分演示/全真实）；前端 `SectorFinancialCompare` 按需加载、样本数 5/10/15/20、4 个中位数卡、可排序财务明细（缺失值置底、行点击进详情）、混合报告期黄色提醒、演示警示、未纳入清单与口径提示。Electron 实测造纸行业真实 F10 前 10 只 2.5s 加载完成、排序正常、无控制台错误；pytest 30 项通过（中位数纯函数、演示端点、limit 钳制与非法板块 400）。待做：日线区间对比、同指数/跨板块对比组、对比导出。

- **S2-005 基本面摘要 / F10（D-025，大部分完成）**：探测确认东财 F10 网页接口（`CompanySurvey/PageAjax`、`NewFinanceAnalysis/ZYZBAjaxNew`）稳定可用；后端新增 `GET /api/instruments/{symbol}/fundamentals`（`eastmoney_f10` 独立 provider，TTL 交易 1h/休市 6h；贵州茅台/五粮液真实数据，指数/ETF/港股/北交所/场外基金 400，失败回退缓存→演示），返回公司概况、最近 8 期报告期累计财务指标（营收及同比、归母净利及同比、扣非、ROE、毛利率、净利率、资产负债率、流动/速动比率、EPS、BPS、每股经营现金流，每期带报告期与公告日）与腾讯行情估值快照（价格/PE/PB/市值）；前端 `FundamentalsPanel` + `MarketPage` 第 5 个 tab「基本面」（`?tab=fundamentals` 深链，`stockExtrasSupported` 复用），4 高亮卡 + 概况表 + 估值 4 卡 + 14 列财务表 + 演示警示，新增词典词条 `fundamentals`；pytest 28 项通过（演示端点、伪造 F10 响应解析与拒绝非 A 股），Electron 实测茅台 2026三季报（营收 1332.84 亿 / 归母 644.67 亿 / ROE 24.47% / 毛利率 89.58%）与 ETF 深链无错误。待做：估值分位、股东与分红、主营构成、ETF/基金基本面、Lab 财务时点快照。

- **S2-006 研报 + S2-004 个股资金流（D-024）**：① 东财 `reportapi` 研报列表接入（独立缓存 provider `eastmoney_report`），`disclosures` 返回新增 `reports`，`DisclosurePanel` 增加全宽「研报观点」分区（机构/评级/行业/研究员/今年与明年 EPS·PE 预测/原文链接）；实测贵州茅台 15 条（中邮证券 买入 / EPS 66.87 / PE 21.57）、五粮液 15 条（国信证券 增持），指数/ETF/港股不查询并说明；日期 00:00 只显示日期。② 新增 `GET /api/instruments/{symbol}/fundflow?days=30`（`eastmoney_flow` 独立健康，东财 `fflow/daykline` 解析 + `flow_windows` 聚合今日/3/5/10 日；非沪深 A 股 400）与 `FundFlowPanel` + `MarketPage` 「资金流向」tab（`?tab=fundflow` 深链，仅沪深 A 股股票显示）；东财 `fflow` 对开发 IP 仍限流，实测回退演示数据并显示黄色警示 + 「演示数据」徽标；从股票页跳 ETF 深链曾因旧 `inst` 触发 400，已用 `inst.symbol === symbol` 修复。pytest 26 项通过（新增 fflow/研报解析、演示端点、窗口聚合测试），Electron 实测研报、资金流演示态、ETF 限制均无控制台错误。
- **未完成/已知问题**：东财 `clist/get` 被限流期间资金流 tab 回退演示数据（标注明确）；概念/地区板块限流时回退演示；资金流 3/5 日与竞品级备用源待补；全局搜索仅本地目录；`G`+数字/`?` 快捷键帮助未做；统一口径词典页未做；离线演示模式可用但本轮未单独截图走查；UI 视觉密度待用户反馈微调。
- **下一步**：等用户实际体验反馈 → S1-021 视觉/信息层级微调；补 S1-018 备用源与 S1-017 口径词典；随后进入 Phase 2 标的详情 2.0（2.1 分时/盘口/分时成交）。

---

## 6. 每批次交付检查表

- [ ] 本批工作项从 `待办` → `开发中` → `待验收` → `已完成` 更新；
- [ ] `npm run build:ui`、`npm run test:backend` 通过；
- [ ] Electron 启动并实际点一遍关键路径；无控制台错误；
- [ ] 真实数据与演示数据都能看到，且标注清晰；数据来源/口径/时间在界面上；
- [ ] 更新教程/口径词典（若新增指标或概念）；关键取舍写入 `decisions.md`；
- [ ] 启动程序给用户看并记录反馈，形成下一批输入。
