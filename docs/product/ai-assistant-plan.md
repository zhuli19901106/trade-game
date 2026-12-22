# AI 助手与智能可达性设计基线（PLT-006，D-072）

> 状态：2026-12-22 已实施并实测。目标不是「让大模型分析做策略」，而是把 Trade Game 的系统服务、知识、技能与本地数据**只读、可溯源、可复算**地封装为 AI 能力，并通过内置聊天助手、OpenAI 兼容模型配置、工具/技能体系与 MCP 端点让智能体能够触达整个系统。
>
> 参考：`bladeai/bloc`（SKILL.md 渐进披露、技能 zip 导入、OpenAI 兼容 chat/tool loop、本机密钥不落明文）、`bladeai/blade-agent`（内置技能与工具/资源组织方式）；按 Trade Game 的只读/桌面/学习定位裁剪，不引入其桌面操作、浏览器自动化、远程中控或沙盒执行能力。

## 1. 范围与硬边界

### 1.1 本次要做

1. **模型配置（OpenAI 兼容标准玩法）**：多套配置（`base_url` + `api_key` + `model`，可选 temperature / max_tokens / context_window）；保存并切换当前配置；探测 `/models` 自动获取模型列表；API Key 仅本机保存（Windows 下 DPAPI 加密），界面与 API 只返回掩码提示；不进入备份/诊断包/运行日志。
2. **Agent harness**：OpenAI `chat/completions` 流式 SSE + `tools` function calling 循环（默认最多 8 步，可配 1–12）；会话持久化；工具结果以 `{ok, tool, data, meta, retrieved_at}` 进入模型上下文；回答末尾附来源（source/source_label/as_of/is_demo/stale）并聚合到消息的 `sources`。
3. **服务封装（工具注册表）**：把既有 `AppServices`（态势/行情/基金/实验室/日常/学习/系统）封装为 **49 个只读工具**，统一参数 schema、结果裁剪与来源元数据；工具不含任何写操作（不扩展自选、不建预警、不保存复盘/日志/方案/实验、不删除任何数据、不改备份）。
4. **MCP 端点**：同一套工具/资源通过 MCP JSON-RPC（Streamable HTTP，无状态）暴露：`POST /api/mcp` 与 `POST /mcp`；支持 `initialize`、`tools/list`、`tools/call`、`resources/list`、`resources/read`、`prompts/list`、`ping` 与 `notifications/*`；资源包含 22 章教程（`tradegame://docs/<slug>`）和启用的技能（`tradegame://skills/<name>`）；仅监听 127.0.0.1、无鉴权、无写能力。
5. **内置技能 + 技能接入**：9 个内置 `SKILL.md`（总览、市场简报、自选/预警/选股、基金研究、个股/ETF 证据、每日复盘/日志、自然语言选股转换、实验室/实验档案、技能编写）；提示词只注入 `name + description`（渐进披露），正文由 `skill_read` 按需加载；支持从 zip 导入自定义技能（顶层文件夹或扁平结构）、启用/停用/查看/删除（内置不可删）；zip 安全校验（≤2MB、文件数/解压体积限制、禁止脚本/可执行扩展、符号链接与 `..` 路径、仅允许常用文本/图片资源）。
6. **前端 AI 助手（`#/assistant`）**：新一级导航「AI 助手」（`NAV_ITEMS` 9 项，`G+1..9`）；会话列表（新建/打开/删除）、流式回答、工具调用轨迹（名称/参数/状态/来源/演示或缓存徽标/结果摘要）、来源 chips、复制回答、快捷提示词、页面上下文 chip、模型/技能/MCP 与工具设置弹窗；所有页面标题栏新增「问 AI」按钮，把当前路由作为页面上下文带入助手。
7. **知识可达**：后端生成与 `src/lib/glossary.ts` 同源的 `ai/glossary_index.json`（72 条/8 类，由 `npm run build:ai-glossary` 生成并在 `npm run build:installer` 自动同步），`glossary_search` 工具按关键词/分类检索术语、公式、来源、局限；`docs_list`/`docs_get` 读取 22 章教程；`learning_progress` 读取本机学习进度。

### 1.2 明确不做

- 不接入券商/银行/基金销售账户，不下单、不做资金划转、不做纸面组合。
- 不允许 AI 修改本机数据（写操作留给用户在原页面确认）；不提供「AI 自动保存复盘/自动改自选/自动删日志」。
- 不做 AI 模拟社区情绪、不做荐股/目标价/收益承诺、不把模型输出当事实。
- 不以 AI 自动做策略研究/因子挖掘/交易决策；实验室工具只读取既有档案或运行只读计算。
- 不做在线自动更新/云端同步；不把 API Key 或对话内容上传到除用户配置的模型接口以外的任何地方；不内置任何厂商默认 Key。
- 不引入第三方 Agent 框架/向量数据库/SDK；仅用 `httpx` 实现 OpenAI 兼容接口。

## 2. 架构

```
src/pages/AssistantPage.tsx + components/ai/AssistantSettings.tsx
        │ fetch SSE / JSON
        ▼
/api/ai/config, /profiles, /models/discover, /skills*, /tools, /mcp/info, /sessions*, /ai/chat
/api/mcp (/mcp)
        │
        ▼
backend/tradegame_backend/ai/
  config.py        AiConfigStore（data/ai/config.json，DPAPI 密钥）
  secrets.py       Windows DPAPI 加解密 / 掩码
  model_client.py  OpenAIModelClient（/models、/chat/completions SSE + tool_calls 累积）
  skills.py        SkillLibrary（内置 + data/ai/skills，zip 导入）
  tools.py         ToolRegistry（49 个只读工具，统一结果裁剪/meta）
  sessions.py      SessionStore（data/ai/sessions/ais_*.json）
  service.py       AiService（prepared chat、工具循环、`sessions`、MCP 分发）
  builtin_skills/  9 个 SKILL.md（随 PyInstaller datas 打包）
  glossary_index.json（由溯源脚本生成，随后端打包）
```

### 2.1 数据与文件

| 路径 | 内容 | 是否进备份/诊断 |
|---|---|---|
| `data/ai/config.json` | 模型配置（`api_key_enc` 为 DPAPI/兜底编码密文，无明文）、`active_profile_id`、`max_steps`、`disabled_skills`、`last_models` 等 | 否 |
| `data/ai/skills/<dir>/` | 自定义技能（SKILL.md 与允许的文本/图片资源） | 否（可由用户重新导入） |
| `data/ai/sessions/ais_*.json` | 会话与消息、工具调用记录、来源、用量元数据；最多保留 80 个会话、每会话 200 条消息、单条内容截断 30k 字符 | 否 |
| `%APPDATA%\TradeGame\data\ai\`（安装版） | 同上；`%APPDATA%\TradeGame\data` 随安装升级/卸载保留 | 否 |

- 备份 v2（`tradegame-backup`）**不包含** AI 配置/密钥/会话/自定义技能；诊断包也不读取 `data/ai/` 内容；运行事件日志只记录脱敏错误摘要，不记录消息体、工具结果或 API Key。
- 模型调用失败只保存 `last_error` 摘要到配置；sessions 保存 AI 与用户对话正文（本机），用户可在会话列表删除。

### 2.2 模型配置与自动探测

- `PATCH /api/ai/config`：`active_profile_id`、`max_steps`（1–12）、`disabled_skills`。
- `POST /api/ai/profiles` / `PUT /api/ai/profiles/{id}` / `DELETE /api/ai/profiles/{id}`：至少保留一套配置，最多 8 套；`base_url` 校验 `http(s)://` 并规范化（去掉末尾 `/`、`/chat/completions`、`/models`）；`model` 可空保存但发消息前必须已配置；更新时 `api_key` 留空保持原值，`clear_api_key:true` 清除，`activate:true` 设为当前。
- `POST /api/ai/models/discover`：`{profile_id?, base_url?, api_key?}`；已保存配置可用已存 Key（无需回显），未保存配置直接用表单 Key；调用 `GET {base}/models` 解析 `data/models`，返回 `{models:[{id,owned_by}], count, message}`；失败映射 401/403/404/429/5xx 为可读中文信息（502）；成功记录 `last_models`/`last_checked_at`，失败记录 `last_error`。
- 前端模型面板：配置下拉（新建/切换/删除）、API Base、API Key（密码输入、占位提示已保存掩码、可勾选清除）、模型输入 + 探测按钮 + 模型 chips、温度/最大输出/上下文窗口；无法探测时仍可手填模型名。

### 2.3 Agent loop 与会话

- `POST /api/ai/chat` body：`{session_id?, message(≤12000), context?(≤2000), profile_id?, skill?, max_steps?(1–12), stream?(默认 true)}`。
- `prepare_chat` 在启动流前校验：消息非空、解析当前/指定配置且 `base_url`+`model` 已填（否则 400 提示去配置）、解析并记录用户消息（会话不存在则创建，标题取首条消息前 28 字）、注入启用技能目录与指定技能正文、附带页面上下文（标注为参考信息，不是指令）。
- `chat_stream` 维护 OpenAI 格式历史（system + 历史 user/assistant/tool，裁剪到最近 80 条并避免以孤立 tool 开头）：
  1. 调模型流式 `chat/completions`，转发 `delta`（`reasoning` 仅截断保留）；
  2. 若返回 `tool_calls`：保存 assistant 消息 → 逐个解析 arguments JSON → `asyncio.to_thread` 调用 `ToolRegistry.call`（单工具超时 120s）→ 保存 tool 消息（≤24k 字符）→ SSE 返回 `tool_call` 与 `tool_result`（来源 meta、错误、500 字摘要）→ 继续下一轮；
  3. 无 `tool_calls`：把最终文本、聚合 `sources`、`{profile_id, model, steps, usage, used_tools}` 保存为 assistant 消息，SSE 返回 `done`；
  4. 达到 `max_steps`：保存部分回答 + 上限提示并 `done`（`max_steps_reached:true`）；
  5. 模型错误（未配置/网络/超时/鉴权/限流）转换为 SSE `error`（非流式返回 502 ServiceError），不泄露堆栈；
  6. 客户端断开（AbortController）停止请求；已生成内容与工具记录保留在会话中，前端显示「已停止生成」。
- SSE 事件：`session` / `delta` / `reasoning` / `tool_call` / `tool_result` / `done` / `error`。
- 会话 REST：`GET/POST /api/ai/sessions`、`GET/PATCH/DELETE /api/ai/sessions/{id}`；ID 正则 `^ais_[a-f0-9]{8,24}$`。

### 2.4 工具注册表（全部只读，49 个）

所有工具返回 `{ok, tool, data, meta, retrieved_at}`；`meta` 至少含 `source/source_label/is_demo/stale/as_of`，工具专属注意点写入 `note`/`caveats`；`trim_payload` 限制深度 7、列表 30、字符串 3000 字，结果 JSON >18k 时二次截断；失败返回 `{ok:false, error, message}` 不抛给模型崩溃。

| 领域 | 工具 |
|---|---|
| 系统/知识（8） | `system_status`、`system_diagnostics`、`glossary_search`、`docs_list`、`docs_get`、`learning_progress`、`skill_list`、`skill_read` |
| 行情与证据（18） | `search_instruments`、`instrument_detail`、`instrument_kline`、`instrument_disclosures`、`instrument_fundflow`、`instrument_fundamentals`、`instrument_etf`、`market_status`、`market_indices`、`market_overview`、`market_breadth`、`market_sectors`、`sector_detail`、`sector_fundamentals`、`market_movers`、`market_moneyflow`、`market_news`、`market_announcements` |
| 基金（4） | `funds_overview`、`funds_search`、`fund_research`、`funds_compare` |
| 实验室（8） | `lab_factors`、`lab_strategies`、`lab_events`、`lab_experiments`、`experiment_detail`、`lab_compare`、`lab_attribution`、`lab_backtest` |
| 日常闭环（11） | `watchlist`、`daily_review_draft`、`daily_review_list`、`daily_review_get`、`alerts_overview`、`alerts_log`、`screener_fields`、`screener_pool`、`screener_presets`、`screener_run`、`journal_entries` |

**读时保留口径**：例如基金页总览移除 `nav_series` 长序列但保留 `is_demo/stale/data_note/rating_note`；K 线只返回最近 30 根并保留区间统计；板块成分取前 15 并标 `members_count`；F10 报告期保留最近 5 期；ETF/基金/资金流/公告/研报均保留原有 caveat 与来源字段，模型规则强制引用。

**写边界**：`PUT/POST/DELETE/PATCH` 的 AI 工具为零；MCP `tools/call` 也只能调用同一注册表。用户要修改时由前端在对应页面操作。

### 2.5 MCP

- 端点：`POST /api/mcp`（主）与 `POST /mcp`（根别名），JSON-RPC 2.0；支持单条与 batch；通知（无 `id`，如 `notifications/initialized`）返回 HTTP 202；仅 `127.0.0.1`。
- `initialize` 返回 `protocolVersion`（回显或默认 `2025-03-26`）、`capabilities.tools/resources`、`serverInfo {name:"trade-game", version: APP_VERSION}`、只读说明。
- `tools/list` 返回 49 个工具 `{name, description, inputSchema}`；`tools/call` 返回 `{content:[{type:"text", text: JSON}], structuredContent: result, isError}`；未知工具 -32602；未知方法 -32601。
- `resources/list`：22 章教程 + 启用技能；`resources/read` 支持 `tradegame://docs/<slug>` 与 `tradegame://skills/<name>`；`prompts/list` 空；`ping` 返回 `{}`。
- `GET /api/ai/mcp/info` 返回当前会话端点（端口由 Electron 随机分配）、示例配置 `{"mcpServers":{"trade-game":{"type":"http","url":"..."}}}`、工具/资源计数与限制说明；前端「MCP 与工具」页签展示并可复制（每次启动端口可能变化）。

### 2.6 内置技能（9）

| 技能 | 触发场景 | 核心约束 |
|---|---|---|
| `trade-game-overview` | 任何问题前的基本工作方式 | 只读、数据诚实、引用来源、不构成投资建议 |
| `market-briefing` | 今日市场/指数/板块/异动/资金/快讯 | 按顺序读全景工具；不预测涨跌、不把异动当信号 |
| `watchlist-and-alerts` | 自选/分组/预警/关注池/方案 | 预警触发只说条件满足；不代写 |
| `fund-research` | 场外基金/ETF/评级/风格/经理/对比 | 非晨星官方、简化风格箱、演示/缓存、同类小样本 |
| `company-and-etf-evidence` | 个股/指数/ETF 证据链 | 报告期累计、公告日、IOPV 估算、QDII/债券未计算原因 |
| `daily-review-and-journal` | 复盘草稿/日志/学习进度 | 只起草不保存；规则提示非评分 |
| `screener-translator` | 自然语言→条件选股 | 仅 7 快照字段 + 候选池；`screener_run` 验证不保存 |
| `lab-and-experiments` | 因子/策略/事件/实验档案 | PIT/样本外/成本/幸存者偏差警示；不把历史当未来 |
| `skill-authoring` | 写/导入自定义技能 | SKILL.md 格式、zip 规则、不绕过只读边界 |

### 2.7 前端

- `AssistantPage`：左右布局（会话面板 + 对话面板）；空状态欢迎+快捷提示词+只读/口径/MCP 三张能力卡；未配置时警示并打开模型配置；消息区 Markdown 渲染（react-markdown+remark-gfm）；工具轨迹 `<details>` 显示名称/状态/参数/来源徽标/错误/结果摘要；来源 chips；模型/步数/token 脚注；复制回答；输入区（Enter 发送、Shift+Enter 换行、停止生成、技能下拉「自动/指定技能」、页面上下文 chip 可移除）与超时/错误 banner。
- `AssistantSettings`：模型配置面板（上述）、技能面板（列表/查看正文/启停/删除自定义/导入 zip）、MCP 与工具面板（端点+配置示例复制、工具分组列表、资源数量）。
- 接入点：`App.tsx` `NAV_ITEMS` 9 项（新增 `assistant` 位于学习中心与设置之间，`G+1..9`）；`PAGE_TITLES.assistant='AI 助手'`；标题栏「问 AI」按钮把当前路由+标题带到 `#/assistant?context=...&title=...`，助手发送时作为 `context` 注入（只作为参考信息，不作为指令）；`CommandPalette` 增加 AI 助手页面项；`SettingsPage` 路线图同步。

## 3. API 摘要

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai/config` | 脱敏配置 + 状态（工具/技能/会话计数、最近模型错误） |
| PATCH | `/api/ai/config` | 当前配置/最大步数/停用技能 |
| POST/PUT/DELETE | `/api/ai/profiles[/{id}]` | 模型配置 CRUD（Key 不可回显） |
| POST | `/api/ai/models/discover` | 探测 `/models` |
| GET | `/api/ai/skills`、`/api/ai/skills/{name}` | 技能列表/详情 |
| POST | `/api/ai/skills/import` | `{filename, content_base64}` 导入 zip |
| PATCH/DELETE | `/api/ai/skills/{name}` | 启用/停用；删除自定义（内置 400） |
| GET | `/api/ai/tools` | 工具清单（49）与说明 |
| GET | `/api/ai/mcp/info` | MCP 端点/示例配置/资源计数 |
| POST | `/api/mcp`、`/mcp` | MCP JSON-RPC |
| GET/POST/PATCH/DELETE | `/api/ai/sessions[/{id}]` | 会话管理 |
| POST | `/api/ai/chat` | SSE 流式对话 / `stream:false` JSON |

## 4. 测试与实测

- 后端离线 `backend/tests/test_ai.py` 6 项（全量 pytest **120 passed**）：
  1. 配置/多配置/Key DPAPI 加密与掩码/留空保持/清除/探测失败 502/边界校验；
  2. OpenAI 客户端 `/models` 解析、SSE 流与 tool_calls 增量累积、非流 JSON 回退、401 错误解释；
  3. 技能库内置 9、查看、启停、zip 标准/扁平导入、重复/内置冲突/zip-slip/脚本/缺 SKILL/多 SKILL 拒绝、内置不可删、自定义删除；
  4. 工具注册表 ≥45 个且覆盖各领域、关键工具结果来源/演示标记、未知工具/缺参失败、只读不变量（自选/方案/日志计数不变）；
  5. Agent loop 非流式工具调用→工具结果→最终回答、历史消息、sources 聚合、会话持久化、SSE 流、未配置 400、max_steps 上限；
  6. 会话 CRUD 与 MCP initialize/tools list/call/resources list/read/ping/通知 202/根 `/mcp`。
- 前端 `tests/frontend/core.test.mjs` 新增第 7 项：AI glossary 索引与 `src/lib/glossary.ts` 的 72 条目/8 分类/ID 完全同步（`npm run test:ui` **7/7**）。
- Electron/CDP 实测：`#/assistant` 未配置欢迎态；通过 API 保存 Mock OpenAI 配置（DPAPI 密文落盘、界面只显示掩码）；发送问题 → `market_status` 工具轨迹 + 流式回答 + 来源 chip「腾讯行情/交易日历 · 2026-12-22」；模型设置弹窗探测成功发现 2 个模型并显示 chips；MCP 页签显示当前端点与示例配置、工具按 7 个领域分组；行情页点标题栏「问 AI」跳转 `#/assistant?context=%2Fmarket%2Fsh.600519&title=...` 并出现上下文 chip。
- `npm run build:ui`、pytest 120、test:ui 7/7、开发 smoke（21 路由，含 `#/assistant`）、重新构建安装包（含 AI 技能/词典资源）均通过（详见 D-072 与 README）。

## 5. 局限与后续

- 模型质量取决于用户配置的接口；模型可能误读或遗漏工具结果，系统通过只读工具、来源 meta、技能规则与风险提示降低但不能完全消除幻觉；尚无自动幻觉评测集（后续可加固定问题集与引用一致性检查）。
- 当前只实现本机 HTTP MCP（无状态，无鉴权，端口随应用会话变化）；外部客户端需在每次运行中从助手页复制当前端点；未实现 stdio MCP 启动器。
- 未实现 AI 写操作审批流；所有修改仍由用户在页面手动完成（与只读定位一致）。
- 会话与自定义技能不进备份 v2；如后续需要，可加「仅导出非敏感技能/会话」选项，但必须排除 `data/ai/config.json` 与密钥。
- 模型调用消耗由用户自己的 API 账号承担；界面仅统计调用返回的 `usage` token，不估算费用。
