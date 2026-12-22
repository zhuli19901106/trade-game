# 日常闭环规划：从「验证观点」到「日常纪律」（Phase 4 设计基线）

> 状态：规划基线（2026-12-20，用户确认方向，按 M1 → M5 依次实施）；**进展：M1 每日复盘草稿、M2 观察池规则与预警中心、M3 条件选股（候选池内 v1）、M4 决策/研究日志与规则型偏差提示、M5 学习任务与进度 + 数据导出与备份已于 2026-12-20 全部上线（D-046 / D-047 / D-048 / D-050 / D-051）；Phase 4 非暂缓项全部完成，S4-004 本地模拟组合暂缓；后续基金方向 B 与基金模块 2.0 已于 2026-12-21/22 完成，备份于 2026-12-22 升级为 v2 加入「我的基金」（D-070）**
> 关联：`docs/product/route-design.md`（§5 路线图 Phase 4）、`docs/product/work-items.md`（S4-001 ~ S4-008）、`docs/product/implementation-plan.md`、`docs/product/technical-design.md`、`docs/decisions.md`（D-044）
> 定位：这是 Phase 4 的**唯一主设计依据**。后续每个批次开始前先对照本文件的范围、接口契约与验收标准；实现细节如与本文件有出入，先在 `decisions.md` 记录变更并同步本文件。

---

## 1. 方向决定与范围边界

用户结论（2026-12-20）：

- 债券（bond）、互换（swap）、期权（option）、期货（future）等金融衍生品相对个人投资者使用较少，**不作为下一阶段方向**（Phase 5 的衍生品/可转债部分整体暂缓；基金真实净值/ETF 折溢价保留为 Phase 5 可选后续，不阻塞本阶段）。
- 下一阶段聚焦 **Phase 4：日常闭环（选股 · 预警 · 复盘）**，目标是把已经建好的「态势全景 / 行情详情 / 自选 / 实验室 / 策略回测」真正用成**每天 5 分钟的固定流程**。
- 继续遵守项目硬约束：**只读**（不接券商/银行、不下单、不撤单、不划转资金、不请求实盘交易权限）、**不预测股价/不给目标价/不荐股**、**数据诚信**（真实/备用/估算/演示/缓存全部标注）、**教学优先**。

**本阶段明确不做（Out of Scope）**：

1. 衍生品（债券/互换/期权/期货/可转债）专题——暂缓；
2. 真实基金净值 / ETF IOPV / 折溢价 / 跟踪误差——留待 Phase 5，不进入 Phase 4；
3. 券商连接、下单/撤单、自动交易、任何“跟单/信号”；
4. 社区情绪 / AI 生成的市场情绪；
5. 后台常驻系统服务（应用关闭后不运行预警；桌面通知仅在应用运行时可用）；
6. 全市场实时扫描（v1 条件选股先限定在候选池，全市场扫描需先做独立数据探针，不提前承诺）。

**待确认 / 预设暂缓项**：

- **S4-004 本地模拟组合（纸面交易）**：本轮规划**暂缓**，不放入 M1–M3 主线；若后续要做，只能做“本地只读记账”（手记买卖价/份额/费用/理由，不撮合、不伪装成券商成交），并须单独确认后再登记为独立批次。
- **S4-006 决策日志**：先做“只读研究日志/复盘记录”（手写买卖理由、情绪、是否遵守纪律），不涉及真实资金或组合净值。

---

## 2. 每日闭环目标

```
盘前 / 开盘前（2 分钟）
  态势全景（指数/广度/板块/快讯）
    → 预警中心：看昨日触发的规则与今日待关注
    → 今日关注清单（观察池备注 / 自选分组）
        ↓
盘中（按需，应用运行时）
  自选实时观察池 + 已设置的观察池规则
    → 规则命中 → 应用内提示（可选桌面通知）→ 写入触发日志（冷却防轰炸）
    → 只提示“值得研究”，不产生下单指令、不提示买卖
        ↓
盘后（3 分钟）
  点击「生成今日复盘草稿」→ 自动聚合：指数/广度/主线板块/资金流（标估算与源）/自选与预警/公告快讯
    → 人工编辑「我的记录 / 明日关注」
    → 保存到本地（JSON + Markdown），可复制/导出
        ↓
按需（周末 / 研究时）
  条件选股（在候选池内按条件筛选线索，展示命中原因与覆盖范围）
    → 命中标的加入观察池 / 送入实验室 / 写入复盘
    → 实验档案、学习进度、备份导出
```

### 2.1 阶段总退出标准（与路线图一致并量化）

1. 用户可在 **早上 5 分钟内**完成：看「市场概览 → 自选/预警 → 今日复盘草稿」；
2. 预警规则可保存、可启停、触发有日志与冷却、能说明数据来源与时间；应用未运行时明确提示“不会后台监控”；
3. 条件选股每次运行都展示：候选池范围与覆盖数量、数据时间、来源/演示标记、每条命中原因；文案明确“筛选线索，不构成建议”；
4. 每日复盘草稿包含固定章节、数据来源与降级情况、可编辑并保存为本地文件，可导出 Markdown；
5. 演示模式（`force_demo=True`）可完整走通上述全部流程，所有演示/备用/估算部分均有醒目标记；
6. 所有新增 API 有离线 pytest；`npm run build:ui` 通过；Electron 真实数据与演示模式实测无控制台错误；
7. 设计/技术/工作项/决策/教程/词典文档同步更新。

---

## 3. 设计原则（不可违背）

1. **只读、不指令**：任何文案不得出现“买入/卖出/加仓/减仓/目标价/稳赚/必涨”等指令性表述；预警只描述“触发了你设置的规则，值得看一眼”；选股只描述“命中你设定的条件，是线索不是推荐”。
2. **规则透明可复现**：每条预警/选股结果必须能回放到规则与数据字段（显示规则名、条件、阈值、触发时快照值、数据来源与时间）；不得用黑箱打分或 AI 情绪制造“神秘信号”。
3. **数据来源与降级显式化**：复用既有 `source / source_label / is_demo / stale / as_of` 体系；备用源改来源名（如“新浪财经（备用源）”），估算类字段必须写明“估算”，演示数据必须显示徽章与黄色警示；某节数据不可用时明确写“本节数据暂不可用（原因）”，**不得悄悄省略或补 0**。
4. **应用内本地优先**：规则、日志、候选池、复盘草稿、日志、学习进度全部保存在本机 `data/daily/`，不依赖云；原子写入（tmp → replace），可导出/备份。
5. **节流与礼貌抓取**：预警评估只在页面可见/应用前台时轮询（交易时段 15–30 秒，休市不轮询或低频）；复用现有服务缓存与批量快照（腾讯批量行情每批 ≤ 60 个代码）；东财 `clist/fflow` 限流时沿用既有备用源/缓存/演示降级，不新增强依赖。
6. **不做“纸面成交”承诺**：复盘草稿中的“明日关注”由用户手动填写，不自动生成交易计划；不记录虚假成交，不暗示未来收益。
7. **小步垂直交付**：每个 M 批次包含 后端 + 离线测试 + 前端 + Electron 实测 + 文档更新，完成后启动程序给用户看。

---

## 4. 现有能力盘点（可直接复用）

| 能力 | 现有实现 | Phase 4 复用方式 |
|---|---|---|
| 态势全景数据 | `SituationService`：指数条、指数分时、广度与温度、板块主线、异动雷达、今日资金流、快讯、公告 | 复盘草稿聚合来源；预警规则可用快讯/公告 |
| 自选与分组 | `WatchlistService` + `data/watchlist.json`（`meta: group/note/tags`）、`SituationService.watchlist_payload` 实时快照 | 预警规则作用域（全部/分组/单只）；复盘「自选与观察池」；选股默认候选池 |
| 行情详情/K 线 | `KlineService`、`MarketPage`、`MarketService` | 条件选股后续可选技术字段（K 线派生，P1 可选）；命中结果下钻 |
| 全局搜索/目录 | `GET /api/instruments?q=`（名称/代码/拼音/港股）、`list_instruments` | 选股/关注池/预警规则中添加标的 |
| 研究实验室/实验档案 | `LabService`、`FactorLabService`、`StrategyLabService`、`EventStudyService`、`ExperimentService`、`data/experiments/` | 复盘草稿可引用最近实验档案（可选）；选股命中可“送入实验室” |
| 轮询/来源组件 | `useLiveApi`、`DataMeta`、`SourceBadge`、`PanelShell`、`GlossaryLink` | 预警中心/每日页复用视觉与口径组件 |
| 缓存/降级 | `providers.py`、`SituationService` 缓存 + 冷却 + 备用源 + 演示回退 | 预警评估与复盘聚合统一走服务层，避免页面直连外部接口 |
| 本地存储模式 | `data/watchlist.json`、`data/experiments/`、`data/research/`、`data/cache/` | `data/daily/` 新目录沿用原子写与 JSON/Markdown 约定 |
| 导航/路由 | `App.tsx`（轻量 hash 路由 + `NAV_ITEMS` 8 项、快捷键 `G+1..8`） | 新增一级入口「日常」`#/daily`（放在「策略回测」之后），同步快捷键与命令面板 `PAGE_ITEMS` |

**主要缺口**：规则模型与评估引擎、持久化日志、每日复盘聚合与编辑保存、条件筛选字段与候选池、通知通道、学习进度记录、备份导入导出。

---

## 5. 总体架构设计

### 5.1 模块划分（后端）

新增子包 `backend/tradegame_backend/daily/`（挂到 `AppServices`，与现有服务平级）：

| 模块 | 服务 | 职责 | 对应工作项 |
|---|---|---|---|
| `daily/review.py` | `DailyReviewService(situation, watchlist, experiments=None)` | 聚合当日复盘草稿、保存/读取/列出草稿 | S4-005 |
| `daily/alerts.py` | `AlertService(settings, situation/kline?)` | 规则 CRUD、评估、冷却、触发日志 | S4-002 / S4-003 |
| `daily/screener.py` | `ScreenerService(settings, situation, watchlist)` | 候选池、字段目录、运行筛选、预设保存 | S4-001 |
| `daily/journal.py` | `JournalService(settings)` | 决策/研究日志条目 CRUD、偏差检查规则提示 | S4-006 |
| `daily/learning.py` | `LearningProgressService(settings)` | 学习任务/自测/概念卡进度 | S4-007 |
| `daily/backup.py` | `BackupService(settings)` | 导出/导入自选、规则、复盘、日志、进度、实验档案索引 | S4-008 |

> 实现时可把共享路径/原子写工具放 `daily/store.py`；演示模式统一由既有 provider/situation 服务返回带 `is_demo` 的数据，不再另造演示分支。

### 5.2 本地存储（初版约定）

```
data/daily/
  alerts.json              # {"version":1,"updated_at":"...","rules":[...],"settings":{"desktop_notify":false,"poll_seconds":25}}（规则内部 _cooldown/_seen_* 状态一并持久化）
  alert_log.json           # {"version":1,"updated_at":"...","items":[...]} 最多 1000 条，最新在前
  screener_pool.json       # {"symbols": [...], "updated_at": ...} 手动关注池（≤100）
  screener_presets.json    # {"presets": [...]}
  reviews/
    2026-12-20.json        # 结构化复盘：date/title/saved_at/markdown/auto_markdown/my_notes/sections/data_meta/caveats/is_demo/stale/trade_date/source/source_label
    2026-12-20.md          # 最终导出/保存的 Markdown
  journal.jsonl            # 每行一条 JSON 日志（新增追加，修改/删除原子重写；读取容忍损坏行）
  learning_progress.json   # 本地进度
data/backup/               # 可选：导出备份文件（用户主动触发）
```

约定：所有 JSON 用 UTF-8；写入走 `tmp` 文件 + `replace`；读取时容忍缺字段/旧版本；不上传任何数据。

### 5.3 API 契约（初版，实施时以 `technical-design.md` 为准）

统一错误：校验失败 400（`ServiceError`），不存在 404（`NotFoundError`），未知字段给出明确 `detail`；所有响应带来源/时间字段或 `data_meta`（`source/source_label/is_demo/stale/as_of`）。

**复盘（S4-005）**（已实现，详见 `technical-design.md` 3.43 / D-046）

- `GET /api/daily/review/draft?date=YYYY-MM-DD` → `{date, generated_at, trade_date, snapshot_trade_date, market_status, sections: {indices, breadth, sectors, moneyflow, watchlist, alerts, news, experiments}, markdown, auto_markdown, data_meta, caveats, is_demo, stale, as_of, source, source_label}`；缺省日期=最近交易日；日期格式非法 400；未来日期按当日处理；所选日期与最新交易日不同在 caveats 明示不回溯历史。
- `POST /api/daily/review/save` `{date, markdown, my_notes?, auto_markdown?, sections?, data_meta?, caveats?, is_demo?, stale?, trade_date?, source?, source_label?}` → 保存 JSON + MD，返回 `{ok, date, path, json_path, saved_at, is_demo, source_label, bytes}`；空白/超长 markdown、非法/未来日期 400；最小 `{date, markdown}` 可用（`auto_markdown` 回退 markdown）。自动章节与手写 `my_notes` 分离，刷新不覆盖手写。
- `GET /api/daily/review/list?limit=30` → 已保存复盘列表（date/title/saved_at/is_demo/source_label/has_notes/bytes + total/root）。
- `GET /api/daily/review/{date}` → 读取已保存复盘（JSON 含 markdown / auto_markdown / my_notes / sections / data_meta / caveats 等；不存在 404，非法日期 400）。
- `DELETE /api/daily/review/{date}` → 删除当日 JSON 与 MD（不存在 404）。

**预警（S4-002 / S4-003）**（已实现，详见 `technical-design.md` 3.44 / D-047）

- `GET /api/daily/alerts/rules` → `{rules, settings:{desktop_notify, poll_seconds}, rule_types, updated_at, note}`；
- `POST /api/daily/alerts/rules`（创建）、`PUT /api/daily/alerts/rules/{rule_id}`（局部更新/启停）、`DELETE /api/daily/alerts/rules/{rule_id}`；规则不存在/非法 ID 404，非法输入 400；
- `POST /api/daily/alerts/evaluate` → 对启用规则按当前快照评估，写冷却与日志，返回 `{evaluated_at, market_status, trade_date, rules_total, rules_enabled, evaluated_rules, triggers, suppressed_cooldown, skipped, notes, data_meta, unread_count, today_trigger_count, log_total, source, source_label, is_demo, stale, as_of}`；同一规则同一标的冷却期内不重复写日志；缺失字段写 skipped 不伪造；休市手动评估使用最近交易日快照并在 notes 说明；
- `GET /api/daily/alerts/log?limit=100&rule_id=` → 触发日志（新的在前，最多展示/保留 1000 条；含 total/all_total/unread_count/today_trigger_count）；
- `POST /api/daily/alerts/log/read`（全部标为已读）、`POST /api/daily/alerts/log/clear`（清空，前端二次确认）、`PATCH /api/daily/alerts/settings`（桌面通知开关，默认关）、`GET /api/daily/alerts/status`（轻量未读/今日触发/规则计数/桌面通知/市场状态）。

规则模型（初版）：

```json
{
  "id": "rule_xxx",
  "name": "茅台跌破 1400",
  "enabled": true,
  "scope": {"type": "watchlist", "symbols": [], "groups": []},
  "type": "price_below",
  "params": {"value": 1400},
  "cooldown_minutes": 60,
  "note": "估值进入关注区，只提醒不加仓",
  "created_at": "...",
  "updated_at": "...",
  "last_triggered_at": null,
  "last_triggered_day": null
}
```

- `scope.type`：`symbol`（指定 `symbols`，1–20 个可解析标的）/ `watchlist`（全部自选可选分组过滤 `groups`，所选分组必须存在且解析后非空）；只允许可解析的 A 股/ETF/指数/港股（港股价格按港元标注）。
- v1 规则类型（已实现 8 种，字段缺失时评估跳过并写明原因，不伪造触发）：
  1. `price_above` / `price_below`：最新价 ≥/≤ 阈值（`params.value`，元/港元）。
  2. `pct_change_up` / `pct_change_down`：当日涨跌幅 ≥ 阈值 / 跌幅达到阈值（`pct_chg ≤ −阈值`，单位百分点）。
  3. `volume_ratio_above`：量比 ≥ 阈值（快照字段不可用时该规则在 skipped 中说明“字段暂不可用”）。
  4. `amplitude_above`：当日振幅 ≥ 阈值（同上）。
  5. `new_announcement`：作用域内 A 股出现新公告（与上次评估已见公告 ID 去重；首次评估建立基线；冷却至少 60 分钟）。
  6. `news_keyword`：7×24 快讯标题/摘要/标签命中作用域内标的名称/代码（仅关键词匹配、可能不完整；首次评估建立基线；冷却至少 5 分钟）。
- 触发日志条目：`{id, rule_id, rule_name, rule_type, symbol, name, triggered_at, reason, snapshot:{price, pct_chg, amplitude, volume_ratio, threshold, field, value_used, ...}, source, source_label, is_demo, stale, data_time, trade_date, read}`。
- 冷却：同一规则同一标的在 `cooldown_minutes` 内只记一次；应用重启不重置冷却（`_cooldown`、`last_triggered_at/last_triggered_day` 持久化）。
- 自动评估仅应用运行、页面可见且交易时段每 25 秒一次；休市不自动评估，可手动评估最新快照（notes 明示）；日志上限 1000 条。

**条件选股（S4-001）**（已实现 v1，详见 `technical-design.md` 3.45 / D-048）

- `GET /api/daily/screener/fields` → `{fields:[{key,label,unit,precision,needs_extra,available,note}], ops, pools:[{type,label,available,note}], limits:{max_pool:100,max_conditions:8,default_limit:50,max_limit:100,max_presets:30}, note}`；7 字段 `price/pct_chg/amplitude/volume_ratio/turnover/amount/pe`；`sector` 池 `available=false`（P1 未启用）。
- `GET /api/daily/screener/pool` → `{symbols, items, updated_at, max, note}`；`POST /api/daily/screener/pool` `{action:add|remove|clear, symbols?}` → 同结构 + `{ok, skipped:[{symbol,reason}]}`（≤100；add 忽略重复与不可识别标的）。
- `POST /api/daily/screener/run`：`{pool: {type: "watchlist"|"watchlist_group"|"custom", group?}, conditions: [{field, op, value, value2?}], sort?: {field, order}, limit?: 1..100}` → `{generated_at, pool, pool_label, conditions, sort, limit, candidate_count, evaluated_count, matched_count, skipped:[{symbol,name?,field?,reason}], items:[{symbol,code,name,type,exchange,asset_class,currency,group,note,tags,price,pct_chg,fields,hit_reasons:[{field,label,op,value,value2,actual,text}],trade_date,source,source_label,is_demo,stale}], coverage_note, caveats, data_meta, source, source_label, is_demo, stale, as_of, trade_date}`。条件 1–8 个 AND；`sector`/其他池 400；缺失字段/无行情只进 skipped 不默认命中；排序字段缺失不跳过仅置底。
- `GET /api/daily/screener/presets` → `{presets, total, updated_at, max}`；`POST /api/daily/screener/presets` `{name, note?, pool, conditions, sort?, limit?}` → `{ok, preset:{id:"preset_…", name, note, pool, conditions, sort, limit, created_at, updated_at}, total}`；`DELETE /api/daily/screener/presets/{preset_id}`（不存在/非法 ID 404）。
- 条件运算符：`>`, `>=`, `<`, `<=`, `between`（`value`~`value2`）；条件之间默认 **AND**；单条件数为 1–8。字段缺失的标的进入 `skipped`，不默认命中；默认按 `|pct_chg|` 或用户选择字段排序。
- v1 候选池：`watchlist`、`watchlist_group`、`custom`（手动关注池）；`sector` 作为 P1（依赖行业/概念成分接口可用性，若仅新浪行业备用源则展示上限与来源）。**v1 不提供全市场池**；若未来要做，必须先在 `data-sources-*` 记录探针与限频结论，并保持覆盖范围/跳过数量透明。
- v1 字段（来自腾讯行情批量快照 + 本地目录元数据，按实际可得性显示）：`price`、`pct_chg`、`amount`（成交额）、`turnover`（换手率）、`volume_ratio`（量比，可能缺）、`amplitude`（振幅）、`volume`、`high`、`low`、`type`（股票/ETF/指数）、`currency`（CNY/HKD）、`limit_status`（涨停/跌停/未涨停附近，按价格与涨跌停价近似）。技术/基本面字段（如 20 日涨幅、站上 MA20、PE、ROE）列为 P1 扩展：若做，必须说明逐只 K 线/财务的额外耗时与缓存，或只基于已有 F10 快照（并标注非实时、报告期）。

**日志/复盘偏差检查（S4-006，已实现，D-050）**

- `GET /api/daily/journal/entries?kind=&limit=` → `{items, total, all_total, limit, kind, tips, tip_rules, counts:{note,trade_review,decision}, updated_at, note}`；条目 `{id:"jrn_…", date, kind:"note"|"trade_review"|"decision", title, body, emotion:1–5|null, followed_plan:bool|null, tags[], edit_count, created_at, updated_at}`；本地 `data/daily/journal.jsonl`（每行一条 JSON；新增追加，修改/删除原子重写；读取容忍损坏行）；不接券商、不记录真实资金/持仓/账号。
- `POST /api/daily/journal/entries`（date 留空取今天、不得晚于今天；kind；title 1–80；body ≤10000 可空；emotion 1–5 整数或 null；followed_plan bool 或 null；tags ≤12 个每个 ≤20 字去重）；`PUT /api/daily/journal/entries/{entry_id}`（局部合并；仅内容实际变化时 `edit_count+1`）；`DELETE /api/daily/journal/entries/{entry_id}`；非法输入 400、不存在/非法 ID 404。
- `GET /api/daily/journal/export?format=markdown|md|json` → `{ok, format, filename, content_type, content, count, exported_at}`（Markdown 含日志全文、规则提示与“不构成投资建议”；JSON 含 entries/tips/tip_rules/免责声明；非法格式 400）。
- 偏差检查为规则型提示（`compute_journal_tips`，不评判用户、不评分排名）：`chasing_streak`（连续 ≥3 条标签含「追涨」）、`high_emotion_no_reason`（决策/交易复盘情绪=5 且正文去空白 <10 字）、`plan_not_followed`（标注按计划的记录中「否」≥2）、`missing_exit_plan`（决策/交易复盘标题+正文+标签未出现 止损/止盈/退出条件/卖出条件/离场条件）、`frequent_edits`（单条修改次数 ≥3）。每条输出 `{rule,title,message,basis,hit_count,entries[≤8]}`，仅“可复盘提示”；`TIP_RULES` 公开规则依据。

**学习进度（S4-007，已实现，D-051）**

- `GET /api/daily/learning/progress` → `{version, updated_at, tasks:[{id, done_at}], quizzes:[{id, answer?, correct?, attempts, last_at}], concepts_read:[glossary_id], chapters_read:[slug], task_ids, counts:{tasks_done, tasks_total, quizzes_recorded, quizzes_correct, concepts_read, chapters_read}, note}`。
- `PATCH /api/daily/learning/progress`（`tasks/quizzes/concepts_read/chapters_read` 均可选、数组整体替换；未提供字段保持）：任务 ID 仅 `week1-day1`~`week1-day6`，题目 ID 形如 `章节slug#qN`，answer ≤2000、attempts 0–10000、ID `[a-z0-9-]{1,80}` 去重，非法输入 400；本地 `data/daily/learning_progress.json`；`LearningService.export_data/import_data` 供备份使用。前端首次加载合并旧 `localStorage` `tg.learn.progress.v1` 章节已读并移除旧键；与 `#/learn/00-start-here` 第一周 6 个任务、章节底部自测题、概念词典词条互链。

**备份/导出（S4-008，已实现，D-051；2026-12-22 升级 v2 纳入「我的基金」，D-070）**

- `GET /api/daily/backup/export?include_experiments=false` → `{ok, filename:"tradegame-backup-YYYYMMDD-HHMMSS.json", format:"json", content_type, exported_at, includes, counts, size_bytes, content, note}`；`content` 为 JSON `{format:"tradegame-backup", version:2, app, app_version, exported_at, disclaimer, sections}`，`sections` 覆盖 `watchlist`（symbols/meta）、`alerts`（settings/rules）、`screener`（pool.symbols/presets）、`reviews`（records）、`journal`（entries）、`learning`（四数组），`funds`（`items`：我的基金）；`include_experiments=true` 时额外包含 `experiments`（records）；导入兼容 version=1 或 2。
- `POST /api/daily/backup/import` `{mode:"merge"|"replace", backup:{...}}`：校验 format/version/sections（无效 400 不改文件）；按 watchlist→alerts→screener→reviews→journal→learning→funds→experiments 顺序写入；非法条目进 `skipped:[{section,item,reason}]`，有效条目照常导入；replace 某分区来件非空但全部无效时保留原分区；merge 对同日期复盘/同 ID 日志/方案/实验档案跳过冲突不覆盖；复盘写 JSON+MD；实验档案写 JSON 并重生成/降级写 MD；返回 `{ok, mode, imported_at, backup_exported_at, applied_sections, sections, skipped, warnings, counts, note}`。不包含行情缓存、券商或真实资金信息；不上传。

### 5.4 前端信息架构

- **一级导航新增「日常」**：路由 `#/daily`，位于「策略回测」之后；`NAV_ITEMS` 与 `G` + 数字快捷键、命令面板 `PAGE_ITEMS` 同步更新；侧边栏图标建议 `ListChecks` 或 `Sun`。
- `DailyPage` 页签（随里程碑逐步上线，不显示无内容的假占位）：
  - **每日复盘**（M1，已完成）：日期选择（默认最近交易日）、「生成/刷新草稿」按钮（保留手写记录）、自动章节预览（来源/时间/演示标记与说明）、独立「我的记录 / 明日关注」编辑区、完整 Markdown 折叠预览、保存/已保存标记、复制 Markdown、导出 `.md` 下载、历史复盘列表点击载入、删除（二次确认）。
  - **预警中心**（M2，已完成）：规则列表（启用开关、作用域、阈值、冷却、最近触发时间）、新建/编辑表单（指定标的搜索多选 / 自选与分组多选；规则类型下拉动态阈值与单位；冷却；备注）、立即评估（手动，休市用最新快照并注明）与结果/跳过明细、触发日志（按规则筛选、全部标为已读、清空二次确认、来源与演示标记）、桌面通知开关（可选、默认关）、醒目提示“应用关闭后不会监控；仅规则提示，不是买卖建议”。全局 25 秒交易时段自动评估 + 应用内 toast + 侧栏未读 badge + 可选系统通知。
  - **条件选股**（M3，已完成）：候选池切换（全部自选/自选分组/手动关注池，板块成分池 P1 禁用）、条件构建行（字段+运算符+阈值，between 上限；增删；AND；最多 8 条）、排序字段/方向/条数、运行按钮、结果摘要与结果表（代码/名称/最新价/涨跌幅/命中原因 chips/原始字段值；点击名称→行情详情；按钮：加入自选/加入关注池/送入实验室）、覆盖度与跳过明细、口径折叠、保存/载入/删除方案、手动关注池管理（搜索添加/移除/清空）与固定免责声明“筛选线索，不构成建议；未做历史收益外推；不覆盖全市场”。
  - **决策日志**（M4，已完成）：顶部只读声明（仅本机 JSONL、不记录真实资金/持仓/账号、不接券商、提示非评分/排名）；工具条写一条记录/刷新/计数；新建/编辑表单（noValidate + 客户端校验：日期≤今天、类型、标题、正文、情绪 1–5 或留空、是否按计划、标签分隔输入）；时间线按类型筛选 chips，条目显示日期/类型/标题/情绪/按计划徽标/修改次数/标签/正文/时间与编辑、删除二次确认；侧栏可复盘提示（命中数、消息、规则依据、命中日志、折叠全部 5 条规则）、导出 Markdown/JSON Blob 下载、口径与词典链接；`#/daily?tab=journal`。
- **自选观察池（M2）**：行操作新增「设置预警」图标（预填 symbol）与行内规则小标记；面板标题旁显示“预警 N 条 / 今日触发 M 次”入口跳 `#/daily`（或内嵌 trigger）。
- **态势全景**：顶部或快讯区附近增加「今日复盘」快捷入口；若预警中心在 M2 上线可显示“今日触发 N 条”。
- **学习中心（M5，已完成）**：总览 Hero 下方「我的学习进度」面板（章节已读/概念已读/第一周任务百分比与自测已作答/自评正确计数、6 项任务勾选与跳转、清空需确认）；章节阅读器正文后「本章自测题」（写答案→提交记录 attempts→显示参考答案→自评答对/答错；支持只查看不记录）；概念词典词条「标记已读/已读」与顶部已读 N/72（现 72 条）；进度保存在本机后端 `data/daily/learning_progress.json`（旧 localStorage 自动迁移）。
- **设置（M5，已完成）**：数据源/运行环境卡后「数据备份与恢复」面板：可选实验档案的「下载备份 JSON」、选择文件后的核对预览（文件名/大小/导出时间/分区计数）、merge/replace 模式说明、replace 警示与二次确认、导入结果（已处理分区/导入后本机计数/警告/跳过明细）、错误提示；全部本机处理。
- **通知（M2）**：优先用应用内 toast/banner + 预警中心未读计数；可选系统通知通过 Electron `Notification`（优先主进程 IPC `show-notification` 或渲染进程 Notification API，按实际权限测试）；不再运行时不提醒。

---

## 6. 里程碑与工作项映射

> 顺序即默认实施顺序；每批结束都需：更新 `work-items.md` 状态、`technical-design.md`、必要时 `decisions.md`、教程/词典、pytest、`npm run build:ui`、Electron 实测并启动给用户看。

### M1 · 每日复盘草稿（S4-005）— P0，第一个批次，体量 M

**范围**：后端 `daily/review.py` + `GET /api/daily/review/draft`、`save/list/{date}/delete`、本地 `data/daily/reviews/`；前端 `#/daily` 页面壳 +「每日复盘」页签（生成草稿、编辑、保存、历史载入、复制/导出、来源与降级标记）；态势全景加「今日复盘」快捷入口。

**草稿固定章节**：

1. 市场概览（指数快照、涨跌家数/涨停跌停/炸板等广度与温度；来源/时间/演示标记）；
2. 板块主线（行业/概念涨幅居前 + 领涨股 + 主力净流入标注估算/备用/演示）；
3. 资金流（今日行业/概念资金流排行，标注估算口径与源；不可用则明示原因）；
4. 自选与观察池（自选快照表：价/涨跌幅/成交额/换手；分组与备注；今日触发预警规则列表——M2 前显示“预警未设置”）；
5. 快讯与公告（自选相关公告 + 快讯摘要；标注仅关键词匹配/可能不完整、来源与时间）；
6. 实验与学习（可选：最近实验档案摘要；M5 前显示学习进度占位或不显示）；
7. 我的记录（“今日观察 / 做了什么 / 明日关注”由用户编辑，不自动生成建议）。

**验收标准**：

- 真实模式点击生成：6+ 个章节均有内容或明确的“暂无/降级/不可用”说明；各处带来源、时间、演示/估算/备用标记；生成不依赖东财必须可用（限流时相应章节提示降级，不阻塞其他章节）；
- 编辑并保存后，JSON（结构化）与 MD 写入 `data/daily/reviews/YYYY-MM-DD.*`；刷新/重启可从历史列表重新载入且编辑内容保留；导出下载可用；
- 演示模式（`force_demo`）完整可用且有明显演示标记；
- 离线 pytest 覆盖：草稿结构与降级、日期校验、保存/读取/列表/删除、空内容 400；Electron 实测无控制台错误/4xx；`npm run build:ui` 通过。

### M2 · 观察池规则与预警中心（S4-003 + S4-002）— P0/P1，体量 L（可拆 M2a/M2b）

- **M2a**：`daily/alerts.py` 存储 + 规则 CRUD + 评估（价格/涨跌幅/振幅/量比可得时/公告/快讯关键词）+ 冷却 + 日志；`#/daily`「预警中心」页签（规则列表、新建/编辑、启停、手动评估、触发日志、清空）；自选行「设置预警」入口；pytest。
- **M2b**：交易时段自动轮询（页面可见时 20–30s，休市不评估或低频）、应用内 toast/未读计数、可选桌面通知（默认关）、态势全景/自选面板预警徽标、冷却与重启保持、通知权限与“应用关闭不监控”提示。
- **验收标准**：
  - 规则输入校验（阈值范围、作用域非空、冷却 1–1440 分钟；未知规则类型 400；非自选标的按 scope 校验）；
  - 构造演示/离线程数据验证：达到阈值触发一次并写日志；冷却期内不重复；冷却后再次触发；关闭规则不触发；日志截断上限；`last_triggered_at` 持久化；公告/快讯规则按去重键防重复；
  - 页面显示每个触发的快照值、来源、演示/备用/延迟标记；所有文案无买卖指令；
  - 演示模式完整可测；Electron 实测（手动 + 一轮轮询）；`npm run build:ui`；文档/词典（新增 `alert-rule` 等词条）。

### M3 · 条件选股（S4-001）— P1，体量 M–L（可拆 M3a/M3b）

- **M3a**：`daily/screener.py` 字段目录、候选池（自选/分组/手动关注池）、条件运行与命中原因、结果排序/限制/跳过统计、预设保存；`#/daily`「条件选股」页签；结果行下钻行情详情、加入自选/观察池、送入实验室；pytest。
- **M3b**（可选/需确认）：`sector` 候选池（依板块成分接口可用性与上限）；技术/基本面字段（逐只 K 线/已有 F10，标明耗时与非实时）；**全市场扫描另立数据探针**（不包含在 M3 默认交付）。
- **验收标准**：
  - 条件组合（AND，1–8 条）、运算符与 between 校验；缺失字段股票进入 `skipped` 且说明原因；结果 `hit_reasons` 可逐条对照快照值复算；
  - 响应明确 `pool_label`、`evaluated_count`、`coverage_note` 与“筛选线索，不构成建议；未做历史收益外推”；数据带来源/时间/演示标记；
  - 预设保存/载入/删除；演示模式流程完整；Electron 实测；文档/词典（`screener` 等）。

### M4 · 决策 / 研究日志与偏差提示（S4-006）— P1，体量 M（✅ 已完成 2026-12-20，D-050）

- `daily/journal.py` `JournalService`（`AppServices.journal`）：JSONL CRUD + 5 类规则型偏差提示 + Markdown/JSON 导出；`#/daily?tab=journal`「决策日志」页签（新建/编辑/删除、按类型筛选时间线、情绪 1–5、是否按计划、标签、可复盘提示卡片、导出）；词典 `decision-journal`（当时 53 条，现 69 条）。
- **不含**真实资金记录、不接券商、不撮合；**S4-004 纸面组合暂缓**（若用户后续同意，作为独立后续批次再立设计）。
- **验收结果**：条目保存/编辑/删除通过（`test_daily_journal.py` 3 项）；规则提示可测试且修正后自动消失；导出 Markdown/JSON 通过；日志不依赖行情，演示/真实无差异；全量 pytest 71 passed、`build:ui` 通过、Electron 实测通过（详见 `technical-design.md` 3.46）。

### M5 · 学习任务与进度（S4-007）+ 数据导出与备份（S4-008）— P1/P2，体量 S–M（✅ 已完成 2026-12-20，D-051）

- 学习中心接入后端进度：`daily/learning.py`（`data/daily/learning_progress.json`、`GET/PATCH /api/daily/learning/progress`），第一周 6 个任务勾选、章节自测作答/自评记录（解析教程自测题与参考答案）、概念词条与章节已读；旧 localStorage 章节进度自动合并迁移；学习中心总览显示四项进度/计数且不伪造完成，清空需确认。
- 设置页「数据备份与恢复」：`daily/backup.py`（`GET /api/daily/backup/export` / `POST /api/daily/backup/import`）导出/导入本机 `tradegame-backup` v2 JSON：自选/预警规则与设置/关注池与选股方案/复盘/日志/学习进度/我的基金，实验档案可选；兼容导入旧版 v1；merge/replace 校验、核对预览、非法项进入 `skipped`、replace 某分区全无效保留原数据、畸形备份 400 不改旧数据；Electron 实测导入导出往返（原备份恢复后计数一致）。
- **验收结果**：进度刷新/重启保留（后端 JSON；Electron 与 pytest 验证）；学习中心百分比基于真实分母不伪造；备份导出→修改→replace 恢复逐项一致；merge 保留现有且跳过冲突；pytest **74 passed**、`build:ui` 通过、Electron 0 console error / 0 ≥400（详见 `technical-design.md` 3.47）。

---

## 7. 数据源、降级与风险

| 风险 | 应对 |
|---|---|
| 东财 `clist/fflow` 限流（已知） | 复盘板块/资金流沿用既有主力源+新浪行业备用+缓存+演示降级；响应标明来源/是否估算/是否演示；某节失败只影响该节并在草稿中写降级说明 |
| 腾讯批量快照频率/字段变化 | 批量 ≤60 代码/批、复用 `SituationService` 缓存（秒级 TTL）；缺失字段（如量比）在字段目录标 `available=false`，规则/条件不伪装可用 |
| 轮询/性能 | 预警评估页面不可见时暂停，交易时段 20–30s，休市不评估；后端复用快照缓存；单次评估只针对启用的规则和自选标的，合并快照请求 |
| 误报/重复通知 | 冷却默认 60 分钟（1–1440 可配）、日志去重键（公告 id / 快讯关键词时间窗 / 规则+标的+冷却）、可启停规则、清空日志、仅应用运行时通知 |
| 数据延迟/休市 | 每条触发带 `data_time` 与 `stale`；休市/非交易日不评估行情类规则（或只评估公告类并标注）；复盘以最近交易日数据生成并注明日期 |
| 本地文件损坏/误删 | 原子写 tmp→replace；读取异常给友好错误不崩溃；删除复盘/清空日志/导入覆盖二次确认；备份导出 |
| 只读合规/误导文案 | 统一免责声明与词汇（“线索/关注/规则触发/观察，不是推荐/指令”）；评审新页面文案；不出现目标价/收益承诺/买卖指令 |
| 演示模式完整性 | 所有 API 在 `force_demo=True` 下可运行并标注 `is_demo`；演示数据只用于流程教学 |

---

## 8. 测试与验收策略

- **后端 pytest（force_demo=True，离线）**：每个服务需覆盖正常流、校验错误（400/404）、持久化读写/删除、并发/重复调用幂等（冷却/去重）、降级与演示标记、备份导入校验。
- **前端构建**：`npm run build:ui`（tsc + vite）；`src/types.ts` 同步所有新响应类型。
- **Electron 实测（CDP 9333）**：每个批次真实模式 + 演示模式各走一遍；监听 console error 与 ≥400 请求；保存关键截图/摘要到交付说明。
- **回归**：既有 58 项 pytest 全部保持通过；`AGENTS.md` 约定（provenance/词典/教程/文档同步）逐项检查。
- **口径与词典**：新增词条至少覆盖：`daily-review`（每日复盘草稿）、`alert-rule`（预警规则与冷却）、`screener`（条件选股与命中原因）、`decision-journal`（决策日志与偏差提示）等；界面相关位置放 `GlossaryLink`；教程 04/06/新章节增补“日常纪律与复盘”说明（实施时定具体章节）。

---

## 9. 交付节奏与首批任务（建议）

1. **先落文档（本文件 + work-items/route-design/implementation-plan/AGENTS/README/decisions/技术设计索引）** — 即本文件所在批次；
2. **M1 每日复盘草稿（S4-005）**：后端 `daily/review.py` + 4 个复盘 API + 离线测试 → 前端 `#/daily` 壳与复盘页签 → Electron 实测 → 文档/词典 → 启动给用户看；
3. **M2 预警（S4-003 / S4-002）** → **M3 条件选股（S4-001）** → **M4 决策日志（S4-006）** → **M5 学习进度/备份（S4-007 / S4-008）**。

每批交付说明中包含：实现内容、真实/演示实测数据（若涉及行情/草稿）、已知局限、下一步。

---

## 10. 待用户确认（附默认建议，不阻塞 M1 文档落地）

| 问题 | 默认建议 |
|---|---|
| 本地纸面组合（S4-004）是否做？ | **暂缓**；先做只读日志（S4-006）。若以后做，只记手工模拟账、不接券商、不伪装成交，并单独立项 |
| 预警是否需要桌面系统通知？ | 应用内提示 + 可选系统通知（默认关，需权限）；应用未运行不监控 |
| 条件选股 v1 候选池范围？ | 自选/分组/手动关注池（≤100）；不做全市场，除非单独做数据探针并确认 |
| 复盘草稿保存位置？ | `data/daily/reviews/YYYY-MM-DD.json|md`，可导出；不自动写仓库 docs |
| 真实基金净值/ETF 折溢价（Phase 5）？ | 延后，不阻塞 Phase 4；衍生品/可转债暂缓 |
