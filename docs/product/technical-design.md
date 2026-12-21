# 技术设计：Phase 1 态势全景与总体架构演进

> 日期：2026-12-19（2026-12-20 增补 3.40 Lab 收尾与 3.41 Phase 4 日常闭环设计基线）  
> 配套：`docs/product/route-design.md`、`docs/product/implementation-plan.md`、`docs/product/work-items.md`、`docs/research/data-sources-phase1.md`；Phase 4 细化以 `docs/product/daily-loop-plan.md` 为准  
> 状态：Phase 1 设计基线；Phase 2/3/4 新增契约随实施同步更新于第 3 节；实现以代码与本文同步更新为准

---

## 1. 现有架构回顾

```
Electron main (electron/main.cjs)
  ├─ 选择随机端口，启动 backend/.venv/Scripts/python.exe -m uvicorn tradegame_backend.main:app
  ├─ 通过 additionalArguments 注入 --tradegame-api=http://127.0.0.1:<port> 给 preload
  └─ BrowserWindow 加载 dist/index.html（dev 时加载 Vite 5173）

Backend (FastAPI, backend/tradegame_backend/)
  ├─ config.py / catalog.py / providers.py / cache.py / services.py / api.py / main.py / schemas.py
  ├─ KlineService：BaoStock → AkShare → Demo；Parquet 缓存；日线/复权/周月重采样
  ├─ MarketService / FundService / LabService / BacktestService / WatchlistService / DocsService
  └─ data/ 保存 Parquet 缓存、watchlist.json

Frontend (React 19 + TS + Vite + ECharts 6, src/)
  ├─ App.tsx：左侧一级导航 + 标题栏 + hash 路由
  ├─ pages/: Dashboard / Market / Funds / Lab / Backtest / Learn / Settings
  ├─ components/: EChart / Sparkline / SourceBadge / InstrumentSearch / StateViews / PageHeader
  └─ hooks/: useApi / useHashRoute
```

**Phase 0 的不足**：只有日线；首页是“指数卡片 + 简表”；没有分时、市场广度、板块、异动、资金、资讯；没有轮询/新鲜度；搜索仅在行情页；页面间缺少上下文联动。

---

## 2. Phase 1 数据源与 Provider 设计

### 2.1 数据源矩阵（实测见 `docs/research/data-sources-phase1.md`）

| 数据 | 主源 | 备用/回退 | 缓存 TTL | 备注 |
|---|---|---|---|---|
| 指数/股票/ETF 快照 | 腾讯 `https://qt.gtimg.cn/q=sh000001,sz399001,...`（GBK，`~` 分隔） | 演示；单只失败用缓存 | 交易中 5s；非交易 5–10 分钟 | 批量一次请求；**名称用本地 catalog**；字段见 2.2 |
| 分时 | 腾讯 `https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=sh510300` | 演示 | 交易中 20s；非交易 30 分钟 | 只保留 09:30–11:30 / 13:00–15:00；计算均价线 |
| 涨跌家数 | 东财 `ulist.np/get?secids=1.000001,0.399001,0.899050&fields=...f104,f105,f106` | 演示 | 交易中 15s；非交易 5 分钟 | 沪+深+北证；**不要用 stock/get 的 f104** |
| 涨停/跌停/炸板池 | 东财 `push2ex.eastmoney.com/getTopicZTPool / getTopicDTPool / getTopicZBPool` | 演示 | 交易中 20s；非交易 10 分钟 | 需 `date=YYYYMMDD`；`tc` 总数；`pool[].lbc` 连板数 |
| 板块列表 | 东财 `clist/get`：行业 `m:90+t:2+f:!50`；概念 `m:90+t:3+f:!50`；地区 `m:90+t:1+f:!50`，`pz=30` | 演示 | 30s / 5 分钟 | **风格板块无接口，Phase 1 不做** |
| 板块成分 | 东财 `clist/get` `fs=b:BKxxxx+f:!50`，`fid=f3` | 演示 | 30s / 5 分钟 | 简版板块页 Top 20 |
| 异动雷达 | 东财 `clist/get`，`fid=f22`（涨速）/`fid=f11`（5分钟涨跌）/`fid=f6`（成交额），`pz=20` | 演示 | 交易中 15s；非交易 5 分钟 | 只取 Top N，**不要分页拉全市场** |
| 资金流排行（今日/3日/5日） | 东财 `clist/get`，`fid=f62`（今日）、`f267`（3日）、`f164`（5日），`po=1` / `po=0`，`pz=10` | 演示 | 交易中 20s；非交易 10 分钟 | 今日 f62/f184；3日 f127/f267/f268；5日 f109/f164/f165；额外 f13 拼 symbol（映射参考 AkShare；东财限流中，真实返回待复核） |
| 7×24 快讯 | 新浪 `https://zhibo.sina.com.cn/api/zhibo/feed?zhibo_id=152&page=1&page_size=30` | 演示 | 30–60s | `rich_text/create_time/docurl`；标题提取【】内容 |
| 自选公告 | 东财 `np-anotice-stock.eastmoney.com/api/security/ann?...&stock_list=600519,300750` | 演示 | 5 分钟 | `stock_list` 用 6 位代码；仅真实股票代码参与查询 |

> 所有第三方接口均为公开页面接口、非官方 SLA；仅限个人学习、低频访问、不转售数据。接口失败时用 stale 缓存，仍无则演示，并标记 `stale` / `is_demo`。

### 2.2 字段解析约定

**腾讯快照**（`v_sh000001="..."`；按 `~` 切分）：

| 下标 | 含义 | 单位/说明 |
|---|---|---|
| 1 | 名称 | 可能被截断，**不用于展示** |
| 3 / 4 / 5 | 最新价 / 昨收 / 今开 | 元或指数点 |
| 6 | 成交量 | 手（指数为手/股口径不固定，仅作展示） |
| 30 | 时间戳 | `YYYYMMDDHHMMSS` |
| 31 / 32 | 涨跌额 / 涨跌幅 | 元或点 / % |
| 33 / 34 | 最高 / 最低 | — |
| 37 | 成交额 | **万元**，统一转元 ×10000 |
| 38 | 换手率 | % |
| 39 | 市盈率 | 可能为空（ETF/指数） |
| 43 | 振幅 | % |
| 44 / 45 | 流通市值 / 总市值 | 亿元 |
| 46 | 市净率 | — |
| 47 / 48 | 涨停价 / 跌停价 | 指数为 -1 |

- 市场代码：`sh.` / `sz.` 内部符号 → 腾讯代码去掉点（`sh510300`）；东财 `secid` 前缀：沪 `1.`、深 `0.`、北 `0.`（920xxx 等按东财 f13 返回，统一用 `f13` 判断：1→sh，0→sz；北交所 `8/4/920` 暂以 `bj.` 表示或按 f13=0 处理；Phase 1 榜单点击北交所股票可降级为提示或显示代码）。
- 快照解析后统一为 `Quote` 结构（见第 4 节）。

**腾讯分时**：`data.data.data` 每项 `"HHMM price cum_volume cum_amount"`：
1. 过滤时间：`0930 ≤ t ≤ 1130` 或 `1300 ≤ t ≤ 1500`；
2. 逐分钟 `minute_vol = cum_vol - prev_cum_vol`，`minute_amt = cum_amt - prev_cum_amt`（负值/0 截断为 0）；
3. 均价线：
   - 指数（`type == "index"`）：`avg = Σ(price_i × minute_vol_i) / Σ(minute_vol_i)`（累计；无成交量时沿用前值）；
   - 股票/ETF：`avg = cum_amount / (cum_volume × 100)`（腾讯成交量单位为手；累计量为 0 时沿用前值/价格）；
4. 输出 `points: [{time:"09:30", price, avg_price, volume, amount}]`，另返回 `prev_close`、`date`。
   - 标注：均价线为基于分钟数据的近似口径，与商业终端可能存在小数差。

**东财 ulist（涨跌家数）**：`f104` 上涨家数、`f105` 下跌家数、`f106` 平盘家数。汇总 `1.000001`（上证）+ `0.399001`（深证）+ `0.899050`（北证50 对应北交所）得到全市场涨跌家数；上证/深证/北证单独明细可保留。

**东财涨停池**：`data.tc` 为总数；`pool[]` 字段：`c` 代码、`m` 市场（1 沪/0 深）、`n` 名称、`p` 价格 ×1000、`zdp` 涨跌幅、`lbc` 连板数、`fbt/lbt` 首/最后封板时间（HHMMSS）、`fund` 封单资金（元）、`zbc` 炸板次数、`hybk` 行业。  
跌停池 `getTopicDTPool` 同结构（`tc`）；炸板池 `getTopicZBPool` 同结构（`tc`）。

**东财 clist（榜单/板块）**：`data.diff[]`。字段映射：
- `f2` 最新价、`f3` 涨跌幅%、`f5` 成交量、`f6` 成交额(元)、`f8` 换手%、`f9` PE、`f10` 量比、`f11` 5分钟涨跌%、`f12` 代码、`f13` 市场（1 沪/0 深）、`f14` 名称、`f20` 总市值、`f21` 流通市值、`f22` 涨速%、`f62` 主力净流入(元)、`f128` 领涨股名称、`f136` 领涨股涨跌幅、`f140` 领涨股代码、`f141` 领涨股市场（1 沪/0 深）、`f184` 主力净占比%。
- 板块的 `f12` 是板块代码（`BKxxxx`）；板块的 `f3` 是板块涨幅，`f62` 板块主力净流入。
- 数值可能是 `"-"`，统一转 `None`。

**新浪快讯**：`result.data.feed.list[]`：`rich_text`（含 `【标题】正文`）、`create_time`（`YYYY-MM-DD HH:MM:SS`）、`docurl`、`tag`。标题优先取 `【...】` 内文本，正文去掉标题部分并截断（例如 160 字）。

**东财公告**：`data.list[]`：`art_code`、`title`、`notice_date`、`display_time`、`codes[{stock_code, short_name, market_code}]`、`columns[{column_name}]`；链接可拼 `https://data.eastmoney.com/notices/detail/{stock_code}/{art_code}.html`（以实际可访问为准；若无链接则只展示文本）。

### 2.3 Provider 分层与文件规划

新增 `backend/tradegame_backend/realtime.py`（或拆 `realtime_providers.py`）：

```
ProviderRegistry（扩展）
  ├─ baostock / akshare / demo（已有）
  └─ tencent（快照/分时）、eastmoney_rt（ulist/clist/池/公告）、sina_news

TencentProvider
  ├─ get_quotes(symbols: list[str]) -> dict[symbol, QuoteRaw]   # 批量
  └─ get_intraday(symbol: str) -> IntradayRaw

EastmoneyRealtimeProvider
  ├─ get_breadth_raw() -> {indices: [...], up/down/flat ...}
  ├─ get_pools(trade_date) -> {zt: Pool, dt: Pool, zb: Pool}
  ├─ get_boards(kind, limit) -> list[BoardRaw]
  ├─ get_board_members(code, limit) -> list[StockRaw]
  ├─ get_movers(metric, limit) -> list[StockRaw]
  ├─ get_moneyflow(limit) -> {inflow:[...], outflow:[...]}
  └─ get_announcements(stock_codes) -> list[AnnouncementRaw]

SinaNewsProvider
  └─ get_flash(limit) -> list[NewsRaw]

DemoRealtimeProvider（或扩展 DemoProvider）
  ├─ 由确定性种子生成：指数快照/分时、广度、板块、异动、资金流、快讯、公告
  └─ 所有字段带 is_demo = True；内容标注"演示数据"
```

服务层：`SituationService`（可拆小服务，但先集中在一个模块，便于缓存共享与测试）：

- `get_index_strip()`：`INDEX_STRIP` 常量（sh.000001、sz.399001、sz.399006、sh.000300、sh.000905、sh.000688、sh.000016、sh.000852 中取 6–8 个）；调用 `TencentProvider.get_quotes`；返回快照 + `market_status` + `as_of`。
- `get_intraday(symbol)`：白名单指数或任意支持标的（指数/ETF/股票）；调用 `TencentProvider.get_intraday`；失败→演示。
- `get_breadth()`：并行/顺序获取 ulist 涨跌家数、涨停/跌停/炸板池、Tencent 指数成交额；计算 `temperature`；缓存 15–20s；失败降级演示。`trade_date` 取腾讯报价时间戳日期（`20261218`→`2026-12-18`），避免周末日期错位。
- `get_sectors(kind, limit)`：调用东财 boards；`limit` 20–30；每行含领涨股 symbol 供前端跳转；失败→演示。
- `get_sector(code)`：名称/涨幅等可从列表缓存或单独请求；成分股 clist；失败→演示。
- `get_movers(metric, limit)`：metric ∈ speed / change_5m / amount；映射 fid f22 / f11 / f6；排序 po=1；返回 Top 20。
- `get_moneyflow(limit)`：inflow/outflow 各 Top 10（fid=f62 po=1/0）。
- `get_news(limit)`：新浪快讯；缓存 30–60s；失败→演示。
- `get_announcements(symbols)`：过滤真实股票 6 位代码（最多 10 个，去重）；调用东财公告接口 `page_size=20&stock_list=...`；无股票代码时返回空 + note；失败→演示。
- `get_watchlist_live()`（升级 WatchlistService）：读取自选；用 Tencent 批量快照 + 分时迷你走势（可选/缓存）；返回逐项 `price/change/pct_chg/amount/turnover/pe/volume/spark/date/source/is_demo`，并带 `as_of`；未知/场外基金用原有逻辑或演示兜底。

### 2.4 缓存、限频与降级

- 新增 `InMemoryTTLCache`：`get(key)` 返回 `(value, fresh: bool)`；`set(key, value)`；线程锁；大小上限（如 512）。
- 通用调用模式（每个 provider 方法）：
  1. 读缓存：若 fresh → 返回并标 `stale: false`；
  2. 否则在锁外/内请求真实接口（加超时，`requests` 用 `Session`，`timeout=(3, 8)`；User-Agent 与 Referer 按需）；
  3. 成功 → 更新缓存，`registry.mark_ok(name, latency_ms)`，返回 `stale: false`；
  4. 失败 → `registry.mark_error(name, err, latency_ms, cooldown=60~300s)`；若有 stale 缓存 → 返回 stale 数据并标 `stale: true`（保留原 `as_of`）；否则返回演示数据（`is_demo: true`，`source: "demo"`）。
- 请求冷却：若 `registry.available(name)` 为 False（冷却中），直接跳过网络请求 → stale/演示，避免每 5 秒反复打失败接口。
- TTL 建议：交易时段 5–30s；非交易时段按数据域 5–30 分钟；周末/夜间只在首次请求拉一次并缓存到当天。可由 `market_status.is_trading` 动态选择 TTL。
- 所有 TTL 与轮询周期在服务端与前端分别控制，前端主要按“面板刷新节奏”调度；后端 TTL 作为最终保护。

### 2.5 市场状态

`market_status.py`（或写在 `realtime.py` 内）：

```
MarketStatus:
  phase: "pre_open" | "auction" | "trading" | "lunch" | "closed" | "holiday"
  label: "未开盘" | "集合竞价" | "交易中" | "午间休市" | "已收盘" | "休市"
  is_trading: bool
  trade_date: str | None   # 来自最新快照/分时的时间戳
  as_of: str               # ISO 时间（北京时间）
```

- 使用 `zoneinfo.ZoneInfo("Asia/Shanghai")`；周一至周五 09:30–11:30、13:00–15:00 为交易中；9:15–9:25 集合竞价；11:30–13:00 午休；其余非交易时间/周末为休市/已收盘。
- 节假日不单独维护日历（Phase 1 以周末 + 数据日期判断；后续可加交易日历）。**trade_date 以数据源时间戳为准**，不直接用本地日期。

---

## 3. API 设计（Phase 1 新增/升级）

> 通用约定：成功返回 JSON；业务错误 `{detail: "..."}`；所有信号类响应包含以下 provenance 字段（顶层或逐项）：
> `source`（`tencent` / `eastmoney` / `sina` / `demo`）、`source_label`（"腾讯行情" / "东方财富" / "新浪财经" / "演示数据"）、`is_demo: bool`、`as_of: ISO 时间`、`stale: bool`、`trade_date: "YYYY-MM-DD"`。

### 3.1 `GET /api/market/status`
- 返回 `{phase, label, is_trading, trade_date, as_of, server_time}`；用于前端决定轮询周期与标题栏状态。

### 3.2 `GET /api/market/index-strip`
- 无参数；返回顶部资产条所需指数快照。
- Response:
```json
{
  "items": [
    {"symbol":"sh.000001","code":"000001","name":"上证指数","price":3619.74,"prev_close":3616.04,
     "open":3625.95,"high":3641.24,"low":3603.73,"change":3.70,"pct_chg":0.10,
     "amount":620427172292.1,"volume":423009350,"turnover":0.87,"pe":16.46,"pb":0,
     "time":"2026-12-18 16:14:27","spark":[]}
  ],
  "market_status": {"phase":"closed","label":"已收盘","is_trading":false},
  "source":"tencent","source_label":"腾讯行情","is_demo":false,"stale":false,
  "as_of":"2026-12-19T15:40:00+08:00","trade_date":"2026-12-18"
}
```
- 指数清单：上证指数、深证成指、创业板指、沪深300、中证500、科创50、上证50、中证1000（8 个；若腾讯某只失败则该项降级为演示并标 `is_demo:true` 逐项，整体 `is_demo` 仅在全部为演示时 true？**约定：顶层 `is_demo` = 任一项为演示；建议逐项带 `is_demo`，前端逐项显示**）。
- 缓存 TTL：交易中 5s / 非交易 5min。

### 3.3 `GET /api/market/intraday/{symbol}?range=1d`
- symbol 支持 `sh.000001` 等指数、`sh.510300`、`sh.600519`；非法返回 404/400；场外基金不支持。
- Response:
```json
{
  "symbol":"sh.000001","name":"上证指数","type":"index","trade_date":"2026-12-18",
  "prev_close":3616.04,"open":3625.95,"high":3641.24,"low":3603.73,"price":3619.74,"pct_chg":0.10,
  "points":[{"time":"09:30","price":3625.95,"avg_price":3625.95,"volume":4251067,"amount":5930582047.1}],
  "total_volume":423009350,"total_amount":620427172292.1,
  "source":"tencent","source_label":"腾讯行情","is_demo":false,"stale":false,
  "as_of":"2026-12-19T15:40:00+08:00","trade_date":"2026-12-18"
}
```
- 缓存 TTL：交易中 20s / 非交易 30min；`points` 最多 242 个。
- 演示数据：按交易日与 symbol 种子生成 242 个点，与真实形态一致（含 11:30→13:00 平盘衔接）。

### 3.4 `GET /api/market/breadth`
- Response 核心字段：
```json
{
  "trade_date":"2026-12-18",
  "up":1653,"down":3763,"flat":239,
  "by_market":[{"name":"沪市","up":726,"down":1527,"flat":102},{"name":"深市","up":881,"down":1932,"flat":127},{"name":"北证","up":46,"down":304,"flat":10}],
  "limit_up":50,"limit_down":12,"broken_limit_up":17,
  "multi_board":10,"max_board":3,
  "amount_total":1346705000000.0,
  "temperature":{"score":34,"label":"偏冷","formula":"0.45×上涨占比 + 0.30×涨停/(涨停+跌停) + 0.25×指数平均涨跌幅映射","note":"仅由真实行情统计计算，不含社区舆情"},
  "source":"eastmoney","source_label":"东方财富 + 腾讯行情","is_demo":false,"stale":false,
  "as_of":"...","trade_date":"2026-12-18"
}
```
- 温度公式（0–100，教学指标，非投资建议）：
  - `advance_ratio = up / max(up+down+flat, 1)` → 0..1
  - `limit_score = limit_up / max(limit_up+limit_down, 1)`（若都为 0 取 0.5）
  - `index_pct = 上证/深证/创业板 平均涨跌幅` → 映射 `clamp(0.5 + index_pct/4, 0, 1)`（±2% 打满）
  - `score = round(100 * (0.45*advance_ratio + 0.30*limit_score + 0.25*index_map))`
  - 标签：`<25 冰点 / 25–45 偏冷 / 45–60 中性 / 60–80 偏暖 / ≥80 火热`（可调整并写入口径词典）
- 数据来源：ulist 涨跌家数 + 三池 tc + 指数成交额（或两市成交额 = 上证+深证指数成交额）；`multi_board` = 涨停池中 `lbc>=2` 的数量；`max_board=max(lbc)`。
- 全部示例数字仅示意；真实值以接口为准。缓存 TTL：交易中 15s / 非交易 5min。

### 3.5 `GET /api/market/sectors?kind=industry|concept|region&limit=20`
- 默认 `industry`，`limit` 1–50（默认 20）。
- Response:
```json
{"kind":"industry","label":"行业板块","items":[
  {"code":"BK1509","name":"水产饲料","pct_chg":5.10,"main_inflow":137540185.0,"lead_stock":{"symbol":"sh.603668","code":"603668","name":"天马科技","pct_chg":9.94}}
],
"source":"eastmoney","source_label":"东方财富","is_demo":false,"stale":false,"as_of":"...","trade_date":"2026-12-18"}
```
- 领涨股 symbol 由 `f140`（代码）+ `f141`（1 沪 / 0 深）拼接；缺失时为 null。
- 东财 `clist/get` 限流时三类板块均回退新浪真实备用源（`source=sina`，`source_label=新浪财经（备用源）`，label 带「新浪备用源」），新浪源不提供主力净流入（`main_inflow=null`）；详见 3.52。
- 缓存 TTL：30s / 5min。

### 3.6 `GET /api/market/sector/{code}`
- 板块简版详情（`code` 如 `BK1509`）：返回 `{code, name, pct_chg, main_inflow?, members:[{symbol, code, name, price, pct_chg, amount, turnover, main_inflow?}], source..., as_of...}`；成员按涨幅降序 Top 20；名称/涨幅可从列表缓存匹配（否则用缺省 code 名称或从成员推断）；不存在/无成分返回空列表 + 正常结构。
- 缓存 TTL：交易中 30s / 非交易 5min；前端 `#/sector/:code` 简页（标题 + 返回 + 成分表 + 点击个股去详情）。
- `code` 现支持 `BKxxxx`（东财）、`new_xxx`（新浪行业）、`gn_xxx`（新浪概念）、`diyu_xxx`（新浪地域）、`hangye_xxx`（新浪分类行业）；后三类详情返回 `members_total/members_partial/stats` 与 `source=sina`，详见 3.52。

### 3.7 `GET /api/market/movers?metric=speed|change_5m|amount&limit=20`
- `speed` → `fid=f22`（涨速%）；`change_5m` → `fid=f11`（5分钟涨跌%）；`amount` → `fid=f6`（成交额）。
- Response 每项：`{symbol, code, name, price, pct_chg, speed, change_5m, amount, turnover, main_inflow, main_inflow_ratio}`；带 `metric`, `label`, provenance。排序为对应指标降序（成交额为降序；不提供跌幅榜，异动雷达关注正异动，后续可加）。
- 缓存 TTL：交易中 15s / 非交易 5min。

### 3.8 `GET /api/market/moneyflow?limit=10&period=today|3d|5d`
- `period` 默认 `today`，支持 `today` / `3d` / `5d`，其他值 400（`period 仅支持 today / 3d / 5d`）；`limit` 1–20（默认 10）。
- 返回 `{period, period_label, pct_label, limit, inflow:[...], outflow:[...], trade_date, source..., is_demo, stale...}`；每项 `{symbol, code, name, price, pct_chg, volume:null, amount:null, turnover:null, pe:null, volume_ratio:null, change_5m:null, speed:null, main_inflow, main_inflow_ratio}`（多日窗口非盘中字段为 null）；`inflow` 按对应 fid 正序、`outflow` 倒序。
- **字段映射（参考 AkShare `stock_fund_flow_individual_rank_em`）**：
  - `today`：`fid=f62`，fields `f2,f3,f12,f13,f14,f62,f184` → `pct_chg=f3`、`main_inflow=f62`、`main_inflow_ratio=f184`；
  - `3d`：`fid=f267`，fields `f2,f12,f13,f14,f127,f267,f268` → `pct_chg=f127`（3日涨跌幅）、`main_inflow=f267`、`main_inflow_ratio=f268`；
  - `5d`：`fid=f164`，fields `f2,f12,f13,f14,f109,f164,f165` → `pct_chg=f109`（5日涨跌幅）、`main_inflow=f164`、`main_inflow_ratio=f165`。
  - 额外请求 `f13` 用于 `em_symbol` 生成 `sh./sz./bj.` 前缀；多日窗口 `pct_chg` 是周期涨跌幅，不是当日涨跌幅；unknown period 在 provider 层抛 `ProviderError`。
- 服务层 `SituationService.get_moneyflow(limit, period)`；缓存 key `moneyflow:{period}:{limit}`；东财失败/冷却时走 stale 缓存→演示数据（`is_demo=true`），演示 3/5 日数据由 `DemoRealtimeProvider.moneyflow(limit, td, period)` 确定性生成。
- 缓存 TTL：交易中 20s / 非交易 10min；前端 `MoversFlowPanel` 资金流 tab 有「今日 / 3日 / 5日」chips，表头按 `pct_label` 切换，脚注按 `period_label` 显示；见 3.53（D-057）。
- 说明：东财 `clist` 对开发 IP 仍限流，3/5 日真实返回尚未现场复核；不得把演示数据当作真实资金动向。

### 3.9 `GET /api/market/news?limit=30`
- Response `{items:[{id, title, summary, published_at, url, source:"新浪财经", tags:[...]}], source, source_label, is_demo, stale, as_of, trade_date?}`。
- 标题从 `【...】` 提取，无括号时截取正文前 32 字；`summary` 截断 160 字；时间统一格式 `YYYY-MM-DD HH:mm:ss`；无 `docurl` 时 `url: null`。
- 缓存 TTL：交易中 30s / 非交易 5min；演示数据 10 条明确标注。

### 3.10 `GET /api/market/announcements?symbols=sh.600519,sz.300750`（或从 watchlist 默认读取）
- 仅提取 A 股 6 位股票代码（ETF/指数/场外基金跳过）；最多 10 个；无有效代码时返回 `{items:[], note:"当前自选没有 A 股股票代码"}`。
- Response `{items:[{id:art_code, title, published_at, display_time, url, stocks:[{symbol, code, name}], category}], source:"eastmoney", ...}`；`url` 若不能确认可用则优先返回 `null`，前端不强制外链（或使用东方财富公告搜索页链接）。
- 缓存 TTL：5–10min。

### 3.11 自选接口升级：`GET/POST/DELETE /api/watchlist`
- 兼容原有响应字段（items[].symbol/code/name/type/price/change/pct_chg/date/spark/source/source_label/is_demo）；新增 `amount, turnover, pe, volume, as_of, stale, market_status`。
- 行情获取改为：先走最新实时快照（Tencent），失败则 stale 缓存，再失败用演示；`spark` 来自分时（取最近 30 个点）或保留原 20 日走势（若分时失败）——Phase 1 用分时迷你走势，缓存 20–30s。
- `POST/DELETE` 返回同 list；存储格式保持 `data/watchlist.json` 的 `{"symbols":[...]}` 向后兼容（后续可扩 `notes/groups`，本轮不改结构）。

### 3.12 `GET /api/instruments?q=&type=&limit=`（全市场代码 / 拼音首字母搜索）
- `q` 为空：只返回本地 catalog（供 Lab/选股列表使用，200 条）。
- `q` 非空：
  1. **本地**：`catalog.search_instruments` 匹配 symbol / code / 中文名 / 拼音首字母（`_PINYIN`，如 `gzmt`、`zsyh`）/ 完整拼音（`_PINYIN_FULL`，如 `guizhoumaotai`、`hushen300`、`yifangdaxiaofei`；本地 38 个预设标的全覆盖）/ asset_class；查询按空格分词，所有词元都必须命中（支持 `茅台 gzmt`、`gzmt 茅台` 这类中文+拼音混合检索）；按精确代码 = 首字母前缀(0.5) > 完整拼音前缀(0.6) > 代码前缀 > 名称前缀 > 多词元/包含匹配排序；
  2. **远端**（非强制演示、且不是 `type=fund`）：腾讯 smartbox `https://smartbox.gtimg.cn/s3/?v=2&q=<q>&t=all`，解析成 `{symbol, code, name, type, exchange, asset_class, currency, description, pinyin}`；A 股/北交所仅保留 `GP-A→stock`、`ZS→index`、`ETF/LOF→etf`；港股仅保留 `hk` 市场 `GP` 类型且非 `8xxxx` 人民币柜台 → `hk.<5位>` `{type: stock, asset_class: 港股, currency: HKD}`（同一批查询再批量取一次腾讯快照，字段 63 为 `GP-FUND` 的归为 `etf / 港股基金` 并使用交易所简称名称，如 盈富基金 02800、恒生科技ETF 03032）；过滤 US/窝轮(QZ)/场外基金/债券；按查询词缓存 300 秒；失败静默回退本地；
  3. **合并**：远端顺序优先，遇到本地同一标的则用本地更完整的中文名/描述；本地补充其余命中；`limit` 1–200；远端标的元信息（名称/类型/资产类别/币种）写入 `SituationService._meta_cache`，`resolve_instrument` 与详情页可沿用；
  4. 响应结构保持 `{items, total}`，item 新增可选 `pinyin` 与 `currency`。
- 实测：`gzmt→sh.600519 贵州茅台`、`guizhoumaotai/maotai→贵州茅台`、`wuliangye→五粮液`、`zhaoshangyinhang→招商银行`、`zhongguopingan→中国平安`、`ningdeshidai→宁德时代`、`hushen300→沪深300`、`huangjinetf→黄金ETF`、`yifangdaxiaofei→易方达消费行业股票`、`tianhonghushen300→天弘沪深300ETF联接A`、`茅台 gzmt→贵州茅台`（离线/演示与在线一致）；`pfyh→sh.600000 浦发银行`、`hs300→sh.000300 / sh.510300…`；港股 `范式智能/fszn/fanshizhineng/06682→hk.06682 范式智能`（拼音为 fszn，不是 fzzn）、`腾讯→hk.00700 腾讯控股`、`阿里巴巴→hk.09988 阿里巴巴-W`、`盈富基金→hk.02800 盈富基金（ETF · 港股基金）`；离线 pytest 使用本地拼音表 + mock smartbox 验证（16 项）。
- 前端入口：`Ctrl+K` 全局命令面板、侧边栏搜索按钮、态势全景顶部“搜索股票”按钮、行情页搜索、自选面板搜索；结果展示 `代码 · 拼音首字母 · 类型 · 资产类别`。

### 3.13 港股动态标的（`hk.<5位代码>`，S1-022）
- **可解析范围**：`hk.\d{5}` 且首位非 8；`catalog.guess_instrument` 返回 `type=stock, exchange=港交所, asset_class=港股, currency=HKD`；`SituationService.resolve_instrument` 在非演示模式下取腾讯快照补名称/价格，并在字段 63 = `GP-FUND` 时改判 `type=etf, asset_class=港股基金`；元信息缓存 300 秒。
- **快照（`qt.gtimg.cn/q=hk06682`）字段差异**：`3` 现价、`4` 昨收、`5` 开盘、`6/29` 成交量(股)、`30` 时间、`31/32` 涨跌/涨跌幅、`33/34` 最高/最低、`37` 成交额（**直接为港元**，A 股为万元需 ×10000）、`38` 换手（港股该源为 0 → 返回 null）、`39` PE、`43` 振幅、`44/45` 流通/总市值（亿港元）、`46` 英文名（故 PB 返回 null）、`47/48` 为 52 周高/低（**不是涨跌停价** → limit_up/limit_down 返回 null）、`63` 类型（`GP` / `GP-FUND`）、`75` 币种 HKD。响应含 `currency`、`hk_type`。
- **分时（`minute/query?code=hk06682`）**：交易时段过滤为 09:30–12:00 与 13:00–16:00（含 16:08 收市竞价点，放宽至 16:20 内）；成交量单位为**股**、成交额为港元，均价 = 累计成交额 / 累计成交量（A 股分时成交量为手，需 ×100）；其余结构沿用 `/api/market/intraday/{symbol}`。
- **日线（`TencentProvider.get_daily_kline`，仅非演示模式）**：
  - `qfq`/`hfq`：`web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?param=hk06682,day,<start>,<end>,1200,<qfq|hfq>`；返回块键 `qfqday`/`hfqday`；**该接口忽略 start、只返回 end 之前最近 count 条**（count ≥ 1600 会异常截断为 640），因此每页 1200 条按 `end = 最早日期 - 1 天` 向前翻页、本地按请求区间过滤，最多 6 页；每行 `[date, open, close, high, low, volume(股), {公司行动}, 换手%, 成交额(万港元), ...]`，其后 2 列可能为 0。
  - `none`（不复权）：`fqkline/get?param=hk06682,day,<start>,<end>,1200,`，块键 `day`，6 列不含成交额（amount 为 null，不伪造）；同样按 end 向前翻页兜底。
  - `pct_chg` 由排序去重后的收盘价 `pct_change()*100` 计算（保留 4 位小数）；缓存沿用 `data/cache/klines/{symbol}_d_{adjust}`。
  - A 股链路（BaoStock → AkShare）不变；`KlineService._fetch_daily` 对 `hk.` 只走 `tencent` 链，失败回退演示数据并标注 `is_demo`。
- **详情与自选**：`GET /api/instruments/hk.06682` 返回动态标的 + 日线最新收盘行情（`source=tencent`，`is_demo=false`）；自选 `build_item` 带 `currency`；港股基金/ETF 的 `amount` 单位港元，前端成交额列在后缀标「港元」；行情页价格区显示「港元计价」与币种行。
- **明确不支持**：港股回测（`POST /api/lab/backtest` 对 `hk.` 返回 400：交易成本/T+0/整手规则不同）与港股进入 Lab 对比（`POST /api/lab/compare` 对 `hk.` 返回 400：港元/人民币跨币种未做汇率折算，且前端 Lab/回测下拉只列本地目录）；基本面、公告、资金流；港股指数与美股；港股 K 线无成交额时不显示日均成交额；`get_announcements` 仅取 6 位 A 股代码。
- **测试**：`test_smartbox_parser`（HK GP 保留、8xxxx/窝轮/美股过滤）、`test_hk_quote_and_kline_parsing`（伪造响应验证快照字段、分页、amount 万元换算）、`test_instrument_search_merges_remote`（mock 港股结果写入 meta）、`test_dynamic_instrument_resolution_demo`（演示模式港股详情/K 线/回测与 Lab 拒绝/8xxxx 404）、`test_watchlist_add_remove`（港股加入自选、currency 字段）。

---

- **口径词典（S1-017 / 2026-12-19；2026-12-20 整合入学习中心，见 3.42 / D-045）**：`GET /api/...` 无新增后端接口，词典为前端静态数据 `src/lib/glossary.ts`（`GLOSSARY_ENTRIES`，字段 `id/term/category/short/detail/formula/source/caveats/docSlug/docTitle/related`）。页面 `src/components/learn/GlossaryView.tsx`（学习中心 `#/learn/glossary`、`#/learn/glossary/:id`，旧 `#/glossary`、`#/glossary/:id` 兼容；进入 `:id` 时清空筛选并滚动高亮对应卡片）；支持关键词搜索（词条/正文/公式/来源/局限）、分类 chips、左侧目录（`GLOSSARY_CATEGORIES`）。
- **概念卡联动**：面板 `PanelShell` 的 `?` 已展示口径摘要；各面板摘要底部通过 `GlossaryLink`（`src/components/GlossaryLink.tsx`）跳 `#/learn/glossary/:id`；行情页图表下方加入 K 线复权 / 均线 / 区间统计 / 港股口径链接。新增指标时必须同时在 `glossary.ts` 补词条，并在对应面板 `explain` 中加入 `GlossaryLink`。
- **快捷键（S1-015）**：`src/App.tsx` 统一键盘监听（输入框/文本域/下拉/可编辑元素聚焦时不触发单键快捷键）：`Ctrl+K` 开关命令面板；`?` 打开 `ShortcutHelp`（`src/components/ShortcutHelp.tsx`）；`G` 后 900ms 内按 `Digit1..Digit9`/`Numpad1..9` 切换到 `NAV_ITEMS` 第 N 项（D-045 后为 7 项：1 全景、2 行情、3 基金、4 实验室、5 策略回测、6 学习中心、7 设置；行情跳转最近查看的标的）；`Esc` 关闭帮助/命令面板/面板说明。侧边栏底部「快捷键与帮助 ?」按钮；命令面板页面列表不再单列口径词典，搜索时单独产出「概念」结果组。
- **测试**：Electron 实测 `?` 打开/`Esc` 关闭帮助、`G+7` 进词典（32 条）、关键词“回撤”筛出 3 条、分类“市场广度”筛出 4 条、目录/面板 `?` 链接跳转并高亮、`guizhoumaotai`/`茅台 gzmt`/`yifangdaxiaofei` 搜索命中、`G+2`/`G+1` 切页、无控制台错误。

### 3.14 技术指标与参数（S2-003，浏览器端计算）
- 模块 `src/lib/indicators.ts`（无后端依赖，全部输入为当前图表 bars/closes，数据不足返回 `null` 不补 0）：`ema`、`boll(closes, period=20, multiplier=2)`（总体标准差 ddof=0）、`macd(closes, fast=12, slow=26, signal=9)`（柱体 ×2）、`kdj(bars, period=9, kSmooth=3, dSmooth=3)`（K/D 初值 50，J=3K−2D）、`rsi(closes, N)` 与 `rsiSet(closes, periods)`（默认 6/12/24，Wilder 平滑，avgLoss=0 时 avgGain=0 取 50 否则 100）、`wr(bars, period=10)`（−100~0，区间 0 取 −50）、`cci(bars, period=14)`（TP=(H+L+C)/3，平均绝对偏差，0.015 系数）、`dmi(bars, period=14, adxPeriod=6)`（Wilder 平滑 +DM/−DM/TR → +DI/−DI → DX → ADX）。`IndicatorKey = macd | kdj | rsi | boll | wr | cci | dmi | none`。
- **参数模型**：`INDICATOR_PARAM_DEFS`（每指标 `{key,label,min,max,step,default}[]`；MACD fast/slow/signal、KDJ period/kSmooth/dSmooth、RSI p1/p2/p3、BOLL period/multiplier、WR period、CCI period、DMI period/adxPeriod）、`defaultIndicatorParams()` 生成默认值；`MarketPage` 状态 `paramValues: IndicatorParamMap`，`updateIndicatorParam` 钳制到 min/max（整数步取整，小数步 0.1 精度）并保证 MACD `slow > fast`（fast 超过 slow 时 slow=fast+1，slow 低于 fast 时 fast=max(2, slow−1)）；`resetIndicatorParams` 仅重置当前指标。参数存于内存（不持久化）。`chartOption` 的 `useMemo` 依赖 `[kline.data, indicator, paramValues]`。
- `MarketPage` 渲染：MACD/KDJ/RSI/WR/CCI/DMI 用第三网格副图（grids 主图 42%、成交量 9%、副图 17%；RSI y 轴固定 0–100、WR 固定 −100~0，其余自适应）；BOLL 叠加主图三条线；legend/tooltip 动态包含指标 series 名（RSI 名称随参数变化为 `RSI{p}`、WR 为 `WR{p}`、CCI 为 `CCI{p}`、DMI 为 `+DI/-DI/ADX`）；`<EChart height={560}>`。
- 说明入口：`.chart-indicator-note` 第一行显示 `indicatorNote(indicator, params)`（按实际参数生成公式说明）+ `GlossaryLink`（id 与指标 key 一致：`macd`/`kdj`/`rsi`/`boll`/`wr`/`cci`/`dmi`）；第二行 `.indicator-params` 为参数输入框与「恢复默认」按钮。`glossary.ts` 对应 7 个词条（K线与指标分类），写清公式、默认参数、经验阈值与钝化/滞后/非买卖信号等局限。
- 验证（Electron）：贵州茅台日 K 依次切换 MACD/KDJ/RSI/BOLL/WR/CCI/DMI/无指标，参数输入个数（3/3/3/2/1/1/2）与默认值正确；MACD fast 改 6 → 说明变 `MACD(6,26,9)`；fast 改 30 → 自动 `MACD(30,31,9)`；恢复默认回 `MACD(12,26,9)`；BOLL 倍数改 2.5 → `BOLL(20,2.5)`；DMI tooltip 显示 `+DI 17.40 / -DI 23.15 / ADX 17.83`；无控制台错误。

### 3.15 盘口与分时成交（S2-002 初版）
- **接口**：`GET /api/market/tape/{symbol}?limit=40` → `SituationService.get_tape`（TTL 交易 6s / 休市 600s，`_cached` 主源 `tencent`）。响应：`{symbol, code, name, type, exchange, asset_class, currency, price, prev_close, change, pct_chg, timestamp, bids:[{price,volume}], asks:[{price,volume}], volume_unit, trades:[{time,price,volume,amount,side}], trade_count, book_supported, trades_supported, note, trade_date, source, source_label, is_demo, stale, as_of}`。
- **盘口（A 股股票/ETF）**：`TencentProvider.get_quotes` A 股分支读取 `[9..18]` 买一~买五、`[19..28]` 卖一~卖五（每档 价/量，量单位手）；港股分支 `bids/asks` 为空，指数字段为 0 被过滤。`book_supported = type in {stock, etf} and not symbol.startswith("hk.")`；不支持时 `bids/asks/trades` 为空且 `note` 说明（指数：无五档盘口与逐笔成交；港股：暂不提供五档盘口与分时成交）。
- **分时成交（A 股股票/ETF）**：`TencentProvider.get_recent_trades(symbol, limit)`：`stock.gtimg.cn/data/index.php?appn=detail&action=timeline&c=sh600519` 取日期与分页区间（`|` 分隔），从末页向前最多读 8 页 `action=data&p=<page>`；每条 `index/time/price/change/volume/amount/side`（volume 单位手，amount 元，side `B/S/M` → `buy/sell/neutral`）；仅保留 `09:25–11:30` 与 `13:00–15:00` 的记录（过滤 15:00 后盘后固定价格交易等）；结果按时间倒序返回最近 `limit` 条。失败（`NoDataError` 或异常）只丢 trades 并 `note` 追加“分时成交明细暂不可用”，保留盘口。**不使用**东财 `push2` 的 `details/clist`（限流 `RemoteDisconnected`）。
- **演示数据**：`DemoRealtimeProvider.tape` 仅对 A 股股票/ETF 生成 5 档价位（`price ± tick×档位`、确定性挂单量）与最近 40 笔分时成交（最新在前），单位手；指数/港股与真实模式一致返回空与 `note`。
- **前端**：`src/components/detail/TapePanel.tsx`（`MarketPage` 的 `分时盘口` tab）：`分时走势` 大图（ECharts 高 320，价格/均价/量，A 股/港股时间轴标签自适应：港股含 16:00）；`五档盘口`（卖五→卖一、中间最新价/涨跌/昨收、买一→买五；价格相对昨收红涨绿跌，挂单量 `fmtCompact` + 比例条，`买盘合计/卖盘合计` 与买卖比例条，单位「手」）；`分时成交`表（时间/价格/成交量/成交额/方向标签「买/卖/中」，最新在前，最多 40 行，滚动区 406px）。轮询：先 `useApi('/api/market/status')` 取 `is_trading`，交易中 tape 6s / 分时 15s，休市不轮询；手动刷新按钮同时重载两者。词典词条 `order-book`、`trades`（现共 32 条）。
- **测试**：`test_tape_quote_book_and_trades_parsing`（伪造腾讯响应：5 档买卖解析、成交明细分页/过滤盘后/方向映射/最新在前）、`test_tape_endpoint_demo`（演示模式 A 股 5 档+40 笔、limit、指数/港股空+note、404/400）；Electron 实测：贵州茅台盘口 5 卖+5 买、分时成交 40 笔（方向 买18/卖8/中14）、分时图 1 张；沪深300 与范式智能在盘口 tab 显示对应说明；无控制台错误。

### 3.16 分钟 K（S2-003 部分）
- **数据源**：`https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={tx},{m1|m5|m15|m30|m60},,{count}`（**不要用 `web.ifzq.gtimg.cn`**，当前会 301 到不可达的 `web3` 主机；count 取 320，范围 60–640）。仅 A 股股票/ETF/指数有数据，港股 m5 返回空。
- **解析**（`TencentProvider.get_minute_kline`）：行 `[YYYYMMDDHHMM, open, close, high, low, volume, {}, ...]` → `date="YYYY-MM-DD HH:MM"`、`open/high/low/close`、`volume`、`amount=None`（末位字段口径未确认，不估算）、`pct_chg=None`；按 date 排序去重；`hk.` 或非法周期抛 `NoDataError`。
- **服务层**（`KlineService._get_minute_kline`）：`PERIODS` 含分钟周期；不读写日线 Parquet；`self._minute_cache`（key `symbol:period`，TTL 交易 20s / 休市 600s，进程内）；演示模式用 `DemoProvider.get_minute_kline(inst, period, 320)` 生成 A 股交易时段网格的确定性 bars；非演示先取腾讯，失败/空回退演示；**港股直接 `ServiceError` 400**（不生成假分钟 K）；响应 `adjust="none"`、`adjust_label="分钟 K（不复权）"`，`start/end/count` 为分钟时间字符串。
- **前端**（`MarketPage`）：`KlinePeriod` 类型含分钟；`PERIOD_OPTIONS` 增加 `1分/5分/15分/30分/60分`；`minuteMode` 时隐藏时间区间/复权 seg 并显示 `.minute-hint`「分钟 K · 最近 320 根 · 不复权」；x 轴标签 `value.slice(5)` 显示 `MM-DD HH:MM`；区间速览单位用 `PERIOD_UNIT_LABELS`；`hkInstrument = symbol.startsWith('hk.') || detail.data?.currency === 'HKD'`，`effectivePeriod` 对港股分钟请求回退 `daily`（避免切换瞬间 400），港股分钟按钮 disabled + title 说明，并 `useEffect` 重置 `period` 为 `daily`。
- **测试**：`test_minute_kline_demo_and_parsing`（演示模式 m1–m60 响应结构、港股 400、非法周期 400、伪造腾讯 mkline 解析/排序/改用 `ifzq.gtimg.cn`/港股与非法周期抛 `NoDataError`）；Electron 实测：贵州茅台日 K/1/5/15/30/60 分切换、区间 320 根、时间轴与指标正常；5分→切港股自动回「日K」且分钟按钮禁用、无控制台错误。

### 3.17 详情页资讯公告聚合（S2-006 部分，含研报）
- **接口**：`GET /api/instruments/{symbol}/disclosures?limit=15`（limit 1–30）→ `SituationService.get_disclosures`。响应：`{symbol, code, name, type, exchange, asset_class, currency, announcements:{items, count, codes, note, source, source_label, is_demo, stale}, news:{items, scanned, keywords, matched_count, note, source, source_label, is_demo, stale}, reports:{items, count, note, source, source_label, is_demo, stale}, trade_date, source:"eastmoney+sina", source_label:"东方财富公告/研报 · 新浪财经快讯", is_demo, stale, as_of}`。
- **公告栏**：复用 `get_announcements([symbol])` 缓存（TTL 交易 180s/休市 600s；仅 type=stock 且 6 位代码的 A 股查东财；指数/ETF/港股/场外基金为空并保留 note）；items 为东财原始公告结构（id/title/published_at/display_time/url/category/stocks）；最多取 `limit` 条。
- **快讯栏**：复用 `get_news(50)` 缓存（TTL 交易 30s/休市 300s；新浪 7×24）+ `SituationService.filter_news_items(items, keywords, limit)` 静态方法：关键词 = 名称（指数仅名称；其他为名称 + 代码去重）、匹配范围 title/summary/tags 的小写包含，返回前 `limit` 条；`scanned/keywords/matched_count/note` 明示匹配范围有限；`note` 按指数 / 港股 / ETF / A 股分别说明。
- **研报栏**：`EastmoneyRealtimeProvider.get_research_reports(code, limit≤20)` → `https://reportapi.eastmoney.com/report/list`（近 365 天，`Referer: data.eastmoney.com`）；归一 `{id, title, org, published_at(YYYY-MM-DD), rating(emRatingName||sRatingName), s_rating, eps_this, pe_this, eps_next, pe_next, industry, researcher, url}`；无数据返回 `[]`；独立缓存 provider `eastmoney_report`（TTL 交易 600s/休市 1800s），失败回退演示 `DemoRealtimeProvider.reports` 并标 `is_demo`；仅 A 股 6 位代码查询，指数/ETF/港股给 note。
- **前端**：`MarketPage` `disclosures` tab「资讯公告」（`src/components/detail/DisclosurePanel.tsx`，`useApi` 拉取 + 刷新按钮）；公告 + 快讯双栏 `.disclosure-layout`（≥1100px 双列，以下单列），研报全宽 `.disclosure-reports`（`.report-list` 双列）；公告标题外链 `target="_blank" rel="noreferrer"`；各栏独立 `SourceBadge`、stale 徽标、演示提示；`fmtNewsTime` 对 `00:00` 只显示 `MM-DD`；底部 `.disclosure-foot` 说明“公告=事实、快讯=线索、研报=观点” + `GlossaryLink`（`news`/`provenance`）。
- **测试**：pytest 26 项通过——`test_disclosures_endpoint_demo`（演示公告/快讯/研报非空、字段齐全、limit 截断、指数/港股空公告与研报说明、404/400）、`test_filter_news_items_keywords`、`test_em_fund_flow_and_reports_parsing`（含研报解析与空列表）。Electron 实测：贵州茅台公告 15 条（首条“2026年中期权益分派实施公告”）、研报 15 条（中邮证券“买入”、预测 EPS/PE）、宁德时代/五粮液公告与研报；沪深300/范式智能空公告说明 + 快讯 0 条提示；无控制台错误。

### 3.18 板块详情统计（S2-007 部分）
- **接口**：`GET /api/market/sector/{code}` 响应在原 `{code,name,pct_chg,main_inflow,members,trade_date}` 基础上新增 `lead_stock`, `members_total`（int|null）, `members_partial`（bool）, `stats: {up, down, flat, avg_pct, amount_total, basis, partial}`；并带统一 provenance（`source/source_label/is_demo/stale/as_of`）。
- **新浪行业备用源（`new_xxx`）**：`SinaAltProvider.get_industry_info` 增加 `lead_stock`（来自 `_industry_raw` 第 8/9/12 字段；缺失时取成分第一名）；`get_industry_count(code)` 调 `Market_Center.getHQNodeStockCountSimple?node=`（失败返回 None）；`get_industry_members(code, 100)` 拉取按涨幅降序最多 100 只，总数更少时截断；`fetch_sina` 返回 `_source="sina"`, `_source_label="新浪财经（备用源）"`。
- **统计函数**：`SituationService.sector_stats(members, total=None)` 静态方法：`up/down/flat` 按 `pct_chg >0 / <0 / 其余`；`avg_pct` 为有 `pct_chg` 成分的均值（2 位）；`amount_total` 为有 `amount` 成分的合计；`basis/partial` 三态：total 已知且大于展示数 → `按涨幅排序展示的前 N 只（共 M 只）` + partial=True；total 等于展示数 → `全部 N 只成分股` + partial=False；total=None → `展示的 N 只成分股（按涨幅排序的前 N 只）` + partial=True。东财 `BKxxxx` 与演示路径调用 `sector_stats(members)`（展示 20 只，partial=True，`members_total=None`）。
- **前端**：`src/pages/SectorPage.tsx` 重写：`.stat-grid` 6 格（板块涨幅 / 主力净流入（估算）/ 成分股展示/总数 / 上涨/下跌/平盘 / 平均涨跌幅 / 领涨股可点击）；`.sector-stats-line` 显示“统计口径：{basis} · 部分数据，不代表全板块；展示成分股合计成交额 …；新浪备用源无主力净流入字段”；成分股表列：`# / 股票（第 1 名涨>0 带“领涨”徽标） / 最新价 / 涨跌幅 / 成交额 / 换手率 / 市盈率 / 主力净流入（估算）`；`explain` 写明数据源、备用源缺口与统计仅覆盖展示成分股；`GlossaryLink`（`sectors`/`main-inflow`/`provenance`）。
- **测试**：pytest 23 项通过——新增 `test_sector_stats_helper`（全员/部分/总数未知/空列表）、`test_sector_detail_demo_stats`（demo 行业与 BK 板块统计和领涨股、非法代码 400）。Electron 实测 `#/sector/new_zzhy`（造纸行业）：来源徽标“新浪财经（备用源）”、24/24 只、涨 11/跌 7/平 6、平均 +0.56%、合计成交额 65.53 亿、领涨顺灏股份 +10.05%，点击领涨股进入 `#/market/sz.002565`，无控制台错误。

### 3.19 观察池元数据、排序、分组管理与批量操作（S2-008 部分）
- **存储**：`data/watchlist.json` 结构 `{"symbols": [...], "meta": {symbol: {"group": str, "note": str, "tags": [str]}}}`；兼容旧 `{"symbols":[...]}`。`WatchlistService.normalize_meta(group, note, tags)`：group 空白折叠 ≤24 字（空 → `默认分组`）、note strip ≤300、tags 支持逗号/分号/空白拆分或数组，去重、每项 ≤16、最多 8；全部默认 → 删除 meta 条目。
- **服务方法**：`_read_payload()` / `_write_payload()`（原子 tmp 替换）；`export_data()` → `{version:1, exported_at, symbols, meta}`；`import_data(symbols, meta, mode)`（合法代码离线校验 `get_raw_instrument or guess_instrument`，非法进 `skipped`；merge 保留原有、replace 清空原有；仅对最终 symbols 中的代码应用 meta；返回 list 结果 + `imported/skipped/mode`）；`update(symbol, group, note, tags)`（不在自选 → 404）；`add(symbol, group=None)`。
- **API**：`GET /api/watchlist/export`；`POST /api/watchlist/import`（`WatchlistImportRequest{symbols(1–200), meta: dict[str, {group?, note?, tags?}], mode: merge|replace}`）；`PATCH /api/watchlist/{symbol}`（`WatchlistUpdateRequest{group?, note?, tags?}`，全量替换）；`POST /api/watchlist` 支持可选 `group`。
- **行情叠加**：`SituationService.watchlist_payload(symbols, meta)` 在 `_cached` 结果（或回退路径）之后按 `meta` 叠加 `group/note/tags`，并输出 `groups` 列表；`WatchlistService.list()` 的离线回退路径同样调用 `_attach_meta`。
- **前端** `WatchlistLivePanel`：`.watch-toolbar`（分组 chips + 导入/导出按钮 + 隐藏文件 input）、行内 `.watch-edit-row` 编辑表单（分组 input+datalist、标签、备注、保存/取消）、分组徽标 `.watch-group-badge`、`.watch-meta-line`（最多 3 个 `.watch-tag` + `+N` + `.watch-note`）、操作提示 `.watch-action-note`；`api.patch` 新增于 `src/api/client.ts`；`WatchlistItem`/`WatchlistResponse` 类型新增 `group/note/tags/groups/imported/skipped` 等。
- **测试**：pytest 24 项通过——`test_watchlist_meta_import_export`（导出结构、默认分组、PATCH 清洗与截断、默认值清除 meta、404、add 带分组、merge/replace 导入与 skipped、非法 mode 422、旧 `{"symbols":[...]}` 兼容与无效代码过滤）。Electron 实测：沪深300ETF 编辑为 核心/#宽基#ETF/备注 → 行显示与 chips `核心（1）` → 筛选 1 行 → 导出提示 → 导入含 sh.600036 的 JSON → `已合并导入 1 个标的`、招商银行显示 银行/#金融#股份行/备注 → 清理恢复为 5 只默认分组；无控制台错误；`data/watchlist.json` 最终 `meta: {}`。
- **排序（D-027）**：`WatchlistService.reorder(symbols)`（`POST /api/watchlist/reorder`，`WatchlistReorderRequest{symbols 1–200}`）：去重、拒绝未知代码 400（避免陈旧客户端静默丢失/挪位），请求中省略的现有代码按原相对顺序追加到末尾；重写 `symbols` 数组（meta 不动），返回 list 结果 + `affected`。顺序即行情缓存键（`"watchlist:" + ",".join(symbols)`），排重后首次拉取会重新请求快照；导出 `symbols` 即带顺序。前端：`persistOrder(nextSymbols, message)` 调接口并以响应 `setData`；`handleDragStart/DragOver/Drop` 使用 HTML5 DnD（仅行首 `.watch-drag-handle` 可拖，`tr` 接 `dragover/drop`）；`handleDragKey` 在 handle 聚焦时响应 `ArrowUp/ArrowDown` 调用 `moveSymbolBy`；`canDrag = activeGroup === '全部' && !busy && editingSymbol === null`，筛选分组时禁用拖拽并在 handle 的 title 说明；拖拽时行加 `.dragging`/`.drag-over` 样式。
- **分组管理（D-027）**：`rename_group(from_name, to_name)`：`from` 折叠空白≤24，`from` 为空/默认分组 → 400；`to` 走 `normalize_meta`，为默认分组 → 400（提示用删除分组并入默认）；遍历 meta 中 group==from 的条目改写为 to，`affected==0` → 400「分组不存在或没有成员」；返回 list + `affected/renamed{from,to}`。`delete_group(name)`：默认分组/空 → 400；把该组成员 `normalize_meta(None, note, tags)` 降级为默认分组（保留标签/备注；无其他字段则移除 meta 条目），`affected==0` → 400；返回 list + `affected/deleted_group`。前端 `.watch-group-manager` 面板（「管理分组」按钮切换，`.watch-group-row` 行内重命名 input + 保存/取消、删除采用两步确认「确认删除（并入默认分组）」），侧边 chips 自动更新；当前筛选组被改名/删除时 `groupFilter` 同步为目标组/全部。
- **批量操作（D-027）**：`WatchlistService.batch(symbols, action, group=None)`（`POST /api/watchlist/batch`，`WatchlistBatchRequest{symbols 1–200, action: remove|set_group, group?≤24}`）：单次加锁原子写入；`targets` 为存在于自选的所选代码，`missing` 返回不在自选的代码，全部不存在 → 400；`remove` 删除 symbols 与 meta；`set_group` 对每个目标保留原 note/tags 并把 group 设为 `normalize_meta(group)["group"]`（默认分组时清理该字段，全默认则删 meta 条目）；返回 list + `affected/missing/action(/group)`。前端：表格新增复选框列 `.watch-select-col` 与 `.watch-batch-bar`（全选当前可见列表、已选 N 项、目标分组 input+datalist、设为分组、移除所选需二次确认、取消选择）；选择集合在响应后按仍存在的 symbol 修剪（`applyWatchlist`）；导出/导入模式 UI 新增「覆盖导入」复选框 `importMode`（merge/replace）。
- **测试（D-027）**：pytest 31 项通过——`test_watchlist_reorder_groups_batch`：初始顺序、完整逆序 reorder 写入磁盘与导出、部分重排省略项保留相对顺序与重复去重、未知/空列表 400/422、恢复顺序；重命名清洗并保留成员标签备注、改名为默认/重命名默认/不存在分组 400；删除分组并入默认并保留标签备注、重复删除/删除默认 400；批量设组保留原备注标签并返回 `missing`、批量移除原子删除 symbols 与 meta、全不存在 400、非法 action 422。Electron 实测（备份并恢复默认 5 只）：ArrowDown 后沪深300ETF 移至第 2 位；拖拽国债ETF 到首行提示“已调整顺序：国债ETF 移至 沪深300ETF 之前”；勾选前两行设为“测试组A” → chips `测试组A（2）` 与行徽标更新；管理分组重命名为“测试组B”（2 个标的）；删除分组（二次确认）→ 2 只并入默认分组且徽标/排序保留；批量移除 2 项 → 剩余 3 只；`data/watchlist.json` 恢复为默认 5 只 + `meta: {}`；无控制台错误、无 4xx/5xx。

### 3.20 同业对比与板块表排序（S2-009 部分 / S2-001 面包屑）
- **位置**：`src/pages/SectorPage.tsx`（纯前端，无新增 API/类型字段；复用 `SectorDetailResponse.members` 中的 `price/pct_chg/amount/turnover/pe` 与 `stats.partial/basis`、`lead_stock`）。
- **同业对比**：`.peer-section`（标题 + 说明） + `.peer-grid` 4 张 `.peer-card`：① 市盈率中位数（`pe != null && finite && pe > 0` 的样本，`median()`，副标题“有效样本 n / 展示数（剔除 ≤0 与缺失）”）；② 换手率中位数（有效样本数）；③ 成交额中位数（`fmtCompact`）；④ 展示成分中领涨/最弱（领涨为可点击按钮，最弱显示名称与涨跌幅）。`stats.partial` 为真时显示 `.peer-note` 黄色选择偏差提示。
- **排序**：`SortKey = 'default' | 'pct_chg' | 'price' | 'amount' | 'turnover' | 'pe'`；`toggleSort` 首次点击某列按降序、再次点击切换升/降序；`sortedMembers` 对 `null` 值无论方向都排最后；表头为 `.th-sort` 按钮 + `ArrowUpDown`/`ArrowDown`/`ArrowUp` 图标（active 高亮）；序号按当前顺序重排；“领涨”徽标使用 `topGainerSymbol = data.lead_stock?.symbol ?? 展示成员中 pct_chg 最大者`，不随排序变化。
- **面包屑（S2-001）**：`.breadcrumb`：`态势全景`（`link-btn` → `/`） / `板块主线`（静态） / 当前板块名；位于 `PageHeader` 之上。
- **词典**：`pe-turnover` 增补板块页同业对比口径；`SectorPage` 词典链接加入 `pe-turnover`。
- **验证（Electron，造纸行业）**：面包屑“态势全景 / 板块主线 / 造纸行业”；同业对比卡：PE 中位数 30.40（有效样本 16/24，剔除负值与缺失）、换手率中位数 1.02%（24/24）、成交额中位数 6164.05 万（24/24）、领涨顺灏股份 +10.05% / 最弱山鹰国际 -9.47%；涨跌幅点击两次由 +10.05% 首行切到 -9.47% 首行；市盈率降序首行 155.17 尾行 -217.33（含负值）、升序首行 -217.33；PE 排序下“领涨”徽标仍在顺灏股份；重进页面恢复默认顺序；无控制台错误。

### 3.21 详情页 tab 深链与面包屑（S2-001）
- **路由**：`#/market/<symbol>` 默认 K 线 tab；`#/market/<symbol>?tab=tape` 分时盘口；`#/market/<symbol>?tab=disclosures` 资讯公告；`#/market/<symbol>?tab=fundflow` 资金流向（仅沪深 A 股股票显示该 tab）；`#/market/<symbol>?tab=fundamentals` 基本面（仅沪深 A 股股票显示该 tab）；非法 `tab` 或缺失归一为 `kline`。
- **App → 页面**：`src/App.tsx` 传 `symbol={route.segments[1] ?? 'sh.000300'}` 与 `tab={route.query.get('tab')}`；`MarketPage` 的 `DetailTab = 'kline' | 'tape' | 'disclosures' | 'fundflow' | 'fundamentals'`，`normalizeTab()` 统一取值；`useState` 初始值来自 `tabFromUrl`，`useEffect([tabFromUrl, symbol])` 同步；`selectTab(next)` 同时 `setTab(next)` 与 `navigate(next === 'kline' ? '/market/<symbol>' : '/market/<symbol>?tab=<next>')`。`tab` 按钮改用 `selectTab`，不再直接 `setTab`。K 线相关 hooks（detail/kline/watchlist）不依赖 tab，切换 tab 不重复请求。`stockExtrasSupported`（资金流向与基本面共用，显示条件 `inst.symbol === symbol && type === 'stock' && currency !== 'HKD' && 非 hk/bj`）必须校验 `inst.symbol === symbol`（防止从股票页跳到 ETF 的过渡帧用旧 `inst` 挂载面板触发 400）。
- **面包屑**：行情页 `.breadcrumb`：`态势全景`（`link-btn` → `/`）/ `行情`（`link-btn` → `selectTab('kline')`）/ 当前名称；板块页 `.breadcrumb` 同理（`/` 与静态“板块主线”）。
- **自选入口**：`WatchlistLivePanel` 行内操作按钮顺序：`Activity`（title 查看分时盘口 → `/market/<symbol>?tab=tape`，stopPropagation）、`Pencil`（编辑元数据）、`X`（移除）；行本身仍点击进入默认 K 线 tab。
- **验证（Electron）**：直达 `#/market/sh.600519?tab=disclosures` → 资讯公告激活、公告 15 条；点分时盘口 → hash `?tab=tape`、盘口 10 行、分时成交 40 笔；刷新保持 `?tab=tape`；点 K 线与指标 → hash 清 query；自选首行快捷按钮 → `#/market/sh.510300?tab=tape` 且沪深300ETF 分时盘口激活；面包屑返回 `#/`；无控制台错误。

### 3.22 个股资金流面板（S2-004 初版）
- **接口**：`GET /api/instruments/{symbol}/fundflow?days=30`（days 5–60）→ `SituationService.get_fund_flow`。响应：`{symbol, code, name, currency, days: [{date, main_net, small_net, medium_net, large_net, super_large_net, main_ratio, small_ratio, medium_ratio, large_ratio, super_large_ratio, close, pct_chg}], windows: {"1"|"3"|"5"|"10": {days, start_date, end_date, main_net, super_large_net, large_net, medium_net, small_net}}, latest, note, trade_date, source, source_label, is_demo, stale, as_of}`。
- **主源**：`EastmoneyRealtimeProvider.get_fund_flow(symbol, days)`（D-062：优先 `push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=&klt=101&secid={1|0}.{code}&fields1=f1,f2,f3,f7&fields2=f51..f65` 返回完整历史；异常或无 klines 才回退 `push2.eastmoney.com` 同路径为最新 1 行兜底；`_get_json` 锁串行）；`sh→1.`、`sz→0.`，`bj/hk` 抛 `ProviderError("个股资金流目前仅支持沪深 A 股")`；13 列解析：`date, main_net, small_net, medium_net, large_net, super_large_net, main_ratio, small_ratio, medium_ratio, large_ratio, super_large_ratio, close, pct_chg`；无行则 `ProviderError`。`_cached(..., "eastmoney_flow", ...)` TTL 交易 120s / 休市 1800s；`eastmoney_flow` 为独立 provider 健康（`ProviderRegistry` 增加 `eastmoney_flow` / `eastmoney_report`，`SOURCE_LABELS` 同步），失败不影响广度/公告；回退顺序 缓存(stale)→演示。
- **演示与聚合**：`DemoRealtimeProvider.fund_flow(inst, trade_date, days)` 生成最近 N 个工作日确定性序列（`main = super_large + large`，`medium = -main×U(0.55,0.95)`，`small = -(main+medium)`，占比 = 净额 / 随机成交额 ×100）；`SituationService.flow_windows(rows)` 对末 1/3/5/10 行求和（缺值忽略，全缺为 None）。
- **不支持品类**：`get_fund_flow` 对非 `stock`、`hk.`、`bj.` 返回 400「个股资金流目前仅支持沪深 A 股股票（指数 / ETF / 港股 / 北交所暂不支持）。」；场外基金 400；未知代码 404。
- **前端**：`src/components/detail/FundFlowPanel.tsx`（`MarketPage` tab `fundflow`）：`.flow-window-grid` 4 卡、`.flow-breakdown-grid` 4 卡、ECharts 柱状图（近 10 日主力净流入 ÷1e8 亿元，正红负绿，tooltip 展示日期/涨跌幅/主力/超大/大/中/小单）、`.banner-warn` 演示提示、`SourceBadge`、刷新按钮、`GlossaryLink`（`main-inflow`/`provenance`）。`?tab=fundflow` 深链由 `normalizeTab` 识别；非支持品类不显示 tab，深链渲染 `EmptyState` 说明且不请求接口。
- **测试与现状**：pytest 含 `test_fund_flow_endpoint_demo_and_windows`（演示端点、窗口=末 N 日求和、limit days、不支持品类 400、404）、`test_em_fund_flow_and_reports_parsing`（伪造 fflow 响应验证列序与窗口、bj/hk 拒绝）、`test_fund_flow_probe.py` 2 项（新浪板块字段归一化；push2his 优先/push2 兜底/双失败）。D-062 实测：`push2his.eastmoney.com` 对 `sh.600519`/`sz.300750` 返回 30 个交易日真实数据（`source=eastmoney_flow`、`is_demo=false`，1/3/5/10 日窗口可算）；Electron 详情页资金流向 tab 显示真实数据与窗口；ETF 不显示资金流向 tab、`?tab=fundflow` 深链显示说明；无控制台错误。

### 3.23 基本面摘要 / F10 精简版（S2-005 大部分完成）
- **接口**：`GET /api/instruments/{symbol}/fundamentals` → `SituationService.get_fundamentals(symbol)`。响应：`{symbol, code, name, currency:"CNY", profile: {org_name, org_name_en, former_name, industry, industry_csrc, market, security_type, chairman, president, legal_person, secretary, reg_capital, employees, website, email, phone, address, reg_address, province, profile, business_scope, found_date, listing_date, issue_price}, reports: [{report_date, report_name, notice_date, eps, bps, ocf_per_share, revenue, revenue_yoy, net_profit, net_profit_yoy, deducted_profit, deducted_yoy, roe, gross_margin, net_margin, debt_ratio, current_ratio, quick_ratio}], valuation: {price, pe, pb, total_market_cap, float_market_cap, timestamp} | null, note, trade_date, source, source_label, is_demo, stale, as_of}`。
- **主源**：`EastmoneyRealtimeProvider.get_company_profile`（`https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax?code=SH600519`，`jbzl[0]` + `fxxg[0]`，日期截 10 位；`reg_capital` 原始单位为万元，前端 `×10000` 显示为元）与 `get_financial_indicators(symbol, limit≤12)`（`https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew?type=0&code=SH600519`，`type=0` 为报告期口径、`type=1` 为年报口径；字段映射 `EPSJB/BPS/MGJYXJJE/TOTALOPERATEREVE/TOTALOPERATEREVETZ/PARENTNETPROFIT/PARENTNETPROFITTZ/KCFJCXSYJLR/KCFJCXSYJLRTZ/ROEJQ/XSMLL/XSJLL/ZCFZL/LD/SD`，按 `REPORT_DATE` 倒序，无数据抛 `ProviderError`）。`_f10_code` 仅接受 `sh`/`sz` + 6 位数字，`hk`/`bj` 直接拒绝；`_f10_get` 带 `Referer` 并复用既有 `_session` 锁。
- **服务层**：仅沪深 A 股股票（`type == "stock"` 且非 `hk.`/`bj.`；指数/ETF/港股/北交所 400 说明；场外基金 400 提示去基金页；未知 404）。`_cached(f"fundamentals:{symbol}", ttl, "eastmoney_f10", fetch, demo)`，TTL 交易 3600s/休市 21600s；`fetch` 中公司概况为可选（失败返回 `{}` 不影响财务指标），估值快照来自 `TencentProvider.get_quotes([symbol])`（失败为 `None`）；`DemoRealtimeProvider.fundamentals(inst, trade_date)` 生成 6 期确定性演示财务（`eps/bps/ocf_per_share/revenue/revenue_yoy/net_profit/net_profit_yoy/deducted_profit/deducted_yoy/roe/gross_margin/net_margin/debt_ratio/current_ratio/quick_ratio`，`is_demo=true`）与“演示”公司概况。`note` 固定说明报告期累计口径、按公告日披露与非实时、估值快照不同步。
- **前端**：`src/components/detail/FundamentalsPanel.tsx`（`MarketPage` tab `fundamentals`，仅 `stockExtrasSupported` 时显示与挂载；`?tab=fundamentals` 深链由 `normalizeTab` 识别；非支持品类渲染 `EmptyState` 不请求接口）：4 张高亮卡（最新报告期营业总收入、归母净利润+扣非、加权 ROE、毛利率/净利率/资产负债率）、公司概况键值表（`.fund-kv-row`）+ 经营范围 `<details>`、估值快照 4 卡（最新价/PE/PB/总市值+流通市值，标注行情快照时间）、公司简介、财务指标 14 列表格（报告期+公告日、营收/同比、归母/同比、扣非、ROE、毛利率、净利率、资产负债率、EPS、每股净资产、每股经营现金流，`.fund-table` 横向滚动）、`.banner-warn` 演示提示、`SourceBadge`、刷新按钮、`GlossaryLink`（`fundamentals`/`pe-turnover`/`provenance`）。
- **PIT / 口径**：表格同时展示 `report_name`/`report_date` 与 `notice_date`，提示财报按公告日披露、三季报为年初至 9 月 30 日累计口径不可当年报，ROE 为报告期累计未年化；估值 PE/PB 为行情快照口径可能与最新报告期不同步，亏损公司 PE 可能为负。
- **测试与实测**：pytest 28 项通过——`test_fundamentals_endpoint_demo`（演示 profile/reports 字段齐全与 6 期、估值 None、指数/ETF/港股/北交所/场外基金 400、未知 404）、`test_em_fundamentals_parsing`（伪造 `CompanySurvey` 与 `ZYZBAjaxNew` 响应：字段映射、日期截断、注册股本/员工/发行价、倒序、空值处理、拒绝 hk/bj）。Electron 实测贵州茅台真实数据：2026三季报营收 1332.84 亿（+1.82%）、归母净利 644.67 亿（-0.25%）、扣非 643.25 亿、ROE 24.47%、毛利率 89.58%、净利率 50.94%、资产负债率 11.90%、EPS 51.53、BPS 216.95、每股经营现金流 67.24；8 行财务表、14 项公司概况、估值 PE 23.07/PB 7.92/总市值 1.90 万亿，来源徽标「东方财富（F10）」；五粮液正常；沪深300ETF `?tab=fundamentals` 不显示该 tab、无请求、无控制台错误。

### 3.24 板块财务摘要对比（S2-009 补全，D-026）
- **接口**：`GET /api/market/sector/{code}/fundamentals?limit=10`（limit 钳制 1–20，默认 10）→ `SituationService.get_sector_fundamentals(code, limit)`。响应：`{code, name, requested, selected, items: [{symbol, code, name, pct_chg, price, report_name, report_date, notice_date, revenue, revenue_yoy, net_profit, net_profit_yoy, deducted_profit, deducted_yoy, roe, gross_margin, net_margin, debt_ratio, current_ratio, quick_ratio, eps, bps, ocf_per_share, source, source_label, is_demo, stale}], skipped: [{symbol, code, name, reason}], medians: {revenue_yoy, net_profit_yoy, roe, gross_margin, net_margin, debt_ratio} | null, median_samples: {..}, report_periods: [..], period_mixed, basis, partial: true, real_count, demo_count, sector_source, sector_source_label, note, trade_date, source, source_label, is_demo, stale, as_of}`。
- **服务层**：先 `get_sector(code)` 拿展示成员（按涨幅降序），取前 `limit` 只带 `symbol` 成员；`ThreadPoolExecutor(max_workers=min(4, n))` 并发调用 `get_fundamentals`（共享逐只缓存 `fundamentals:{symbol}`、provider `eastmoney_f10`、TTL 交易 1h/休市 6h）；成员失败或非沪深 A 股（ETF/指数/港股/北交所/场外基金）不抛错，记入 `skipped` 并附 `reason`（截断 120 字），结果按原展示顺序排序。`financial_medians(items)` 为静态纯函数：对 6 个字段仅取非空有限值，`statistics.median` 后保留 2 位，并返回各字段有效样本数 `median_samples`。整体来源：板块/全部成员为演示 → `demo`/`is_demo=true`；含部分演示 → `source="eastmoney_f10"`、`source_label="东方财富（F10） / 部分演示数据"`、`is_demo=true`；全部真实 → `source="eastmoney_f10"`、`source_label="东方财富（F10）"`；`stale` 为板块或任一成员 stale 的或；`note` 固定说明累计口径、公告日、非实时、ROE 未年化、非空样本中位数、涨幅头部样本选择偏差。
- **前端**：`src/components/SectorFinancialCompare.tsx` 在 `SectorPage` 成分股表下方渲染（`members.length > 0` 时）；默认不请求（避免进入板块即发 N 次 F10），点击「加载财务摘要」才拉取；样本数 `<select>` 选项 5/10/15/20，切换时若已加载则立即重拉；`staleResult`（已加载结果的板块 code 与当前 code 不同）提示刷新。展示：`SourceBadge` + stale 徽标 + `basis`/纳入与未纳入计数；`is_demo` 黄色警示（全演示 / 部分演示文案区分）；`period_mixed` 黄色提示并列出 `report_periods`；4 张中位数卡（加权 ROE、营收同比、归母净利同比、毛利率，副文案“有效样本 n / N 只（仅统计非空值）”，同比/净利按 `pctClass` 着色）；财务明细表 `.sector-fin-table`（最小宽 1020px 横向滚动）：股票（名称+代码+涨跌幅，演示行“演示”徽标，整行点击进 `/market/<symbol>`）、报告期（名称+报告日+公告日）、营业总收入、营收同比、归母净利润、净利同比、加权 ROE、毛利率、净利率、资产负债率（副行速动比率）、EPS；中间 8 个数值列头可排序（`th-sort`，再次点击切升降，缺失值置底）；未纳入清单（前 8 条）、`note`、口径提示、`GlossaryLink`（`fundamentals`/`pe-turnover`/`provenance`）。
- **测试与实测**：pytest 30 项通过——`test_financial_medians_helper`（中位数剔除 None、样本数、全空返回 None）、`test_sector_fundamentals_demo`（演示板块 `new_zzhy`：selected=10、items+skipped=10、字段齐全、报告期 2026三季报、中位数与样本数、basis/note、limit=3 与 limit=0 钳制、非法板块 400）。Electron 实测 `#/sector/new_zzhy`（造纸行业，新浪行业备用源 24/24）：点击加载 2.5s 返回 10 只真实 F10 三季报——顺灏股份（营收 8.00 亿 / -11.06% / 归母 -558.56 万 / -108.30% / ROE -0.31% / EPS -0.01）、美利云（2.59 亿 / -4.33% / 5193.17 万 / +60.57% / ROE 3.68%）、宜宾纸业（16.01 亿 / -7.45% / -6633.42 万 / ROE -30.23% / 资产负债率 86.75% / 速动 0.21）等；中位数卡 ROE 2.67%、营收同比 +2.89%、归母净利同比 +1.22%、毛利率 19.04%（有效样本均 10/10）；来源徽标「东方财富（F10）」；按营收同比排序降序结果 +221.01% → -11.06% 正确；无控制台错误、无 4xx/5xx。

### 3.25 资讯公告：重要性的规则标注、只看重要与翻页（S2-006 补全，D-028）
- **重要性规则（服务端静态方法，透明启发式，不是编辑判断）**：
  - `SituationService.classify_announcement(item)`：拼接 `title`，按 `ANNOUNCEMENT_IMPORTANCE_RULES` 顺序命中即 high，`importance_reason` 为类别名：风险与监管（立案/处罚/警示函/监管函/问询函/风险提示/退市/终止上市/停牌/复牌/特别处理/诉讼/仲裁/冻结/失信/违规）、定期报告（年度报告/半年度报告/季度报告/年报/半年报/季报）、业绩预告/快报（业绩预告/业绩快报/业绩预增/业绩预亏/预增/预亏）、利润分配/回购（利润分配/权益分派/分红/回购）、股东与股本（增持/减持/质押/解除限售/限售股上市流通）、资本运作/重组（重大资产重组/资产重组/收购/出售资产/吸收合并/合并/分立）、重大合同/经营（重大合同/中标/签订/停产/复产/投产/涨价/降价）、再融资（向特定对象发行/非公开发行/可转换公司债券/配股/定增）；未命中为 normal、`importance_reason=None`；所有条目追加 `importance_rule="keyword"`。不命中“变更办公地址/临时股东大会通知/募集资金现金管理”等一般公告。
  - `classify_news_item(item)`：仅标题，规则 `NEWS_IMPORTANCE_RULES`：公司重大事项（立案/处罚/警示函/问询/退市/ST/停牌/复牌/重组/收购/回购/分红/业绩预告/业绩快报/预增/预亏/减持/增持/中标/重大合同/解禁/股东大会）、宏观政策（降准/降息/央行/利率/关税/新规/证监会/财政部/发改委/国常会/MLF/LPR/特别国债）、市场风险（风险提示/暴跌/熔断/暂停交易/异常波动）；`importance_rule="keyword"`。
  - `classify_report(item)`：`rating` 含 `POSITIVE_REPORT_RATINGS`（买入/增持/推荐/强推/强烈推荐/优于大市/跑赢行业/审慎增持）任一 → high，`importance_reason="评级偏积极"`、`importance_rule="rating"`；中性/减持/缺失为 normal。特别提示：这是评级方向的粗分类，不代表研报质量。
- **公告抓取**：`EastmoneyRealtimeProvider.get_announcements(codes, page=1, page_size=20)` 透传 `page_index`/`page_size`（clamp 1–50）；`SituationService.get_announcements(symbols, page=1, page_size=20)` 缓存键 `announcements:{codes}:p{page}:s{size}`，返回 `items`（已分类）＋`page/page_size/has_more`（`len(raw) >= page_size`）；演示 `DemoRealtimeProvider.announcements` 每只生成 18 条含上述各类关键词模板（首条标题带“离线演示数据”），首页多标的合计截断 60，按时间倒序；演示 `get_announcements` 对分类后列表分页切片并按 `start+size < len` 计算 has_more。
- **研报抓取**：`get_research_reports(code, limit=8, page=1)` 透传 `pageNo`/`p`/`pageNum`（pageSize clamp 1–20）；`SituationService` 缓存键按 `reports:{code}:p{page}:s{size}`；演示 `DemoRealtimeProvider.reports(name, code, td, limit, page)` 先生成 6 条固定池（评级按 买入/增持/中性 轮换）再按页切片。
- **`GET /api/instruments/{symbol}/disclosures?limit=15`（更新）**：各分区新增 `high_count`、`has_more`、`next_offset`（有更多时为当前页长，否则 null）、`page_size`、`importance_note`；`announcements` 用 `page_size=limit_n`，`reports` 用 `page_size=min(limit_n, 20)`，`news` 固定 `has_more=false`。
- **`GET /api/instruments/{symbol}/disclosures/more?section=announcements|reports&offset=0&limit=15`** → `SituationService.get_disclosure_more`：场外基金 400、未知 404；`section` 仅 `announcements|reports`（其他 400，明确快讯不翻页）；`limit` clamp 1–20；`offset` 必须 ≥0 且为 `limit` 的整数倍（否则 400“分页按页对齐”），`page = offset // limit + 1`；公告复用 `get_announcements([symbol], page, limit)`（指数/ETF/港股空列表 + note）；研报仅 A 股 6 位代码（其他空 + note），真实/演示均走 `_cached(..., "eastmoney_report", ...)` 并分类；返回 `{symbol, section, offset, limit, page, items, count, has_more, next_offset, note, importance_note, trade_date, source, source_label, is_demo, stale, as_of}`；`has_more` 为上游返回满页且 `items` 非空（末页恰满时可能多请求一次空页后结束，属可接受近似）。
- **前端 `DisclosurePanel`**：顶部 `.disclosure-filter-bar`：复选框“只看重要”＋说明“规则自动标注：公告/快讯按标题关键词、研报按偏积极评级；非编辑判断，可能漏标或误标。当前已加载 X / Y 条标注为重要”；三栏标题右侧显示 `重要 n / 已加载 N`；条目在标题下显示 `.badge-important`（`重要 · {importance_reason}`，title 标注规则类型与非编辑判断）；`importantOnly` 时各栏只过滤当前已加载列表，空结果区分“被筛掉”与“本来无数据”；公告/研报栏底部 `.disclosure-more` 提供「加载更多公告/研报（已加载 N 条）」，`api.get('/disclosures/more?...')` 追加到 `extra` 并记录每栏分页状态（`moreMeta`，未加载时从初始 `has_more/next_offset/page_size` 推导），加载完成显示「已加载全部 N 条」、错误就地显示；「刷新」或切换标的重置 `extra/moreMeta`；快讯提示不支持翻页。`ImportanceFields` / `DisclosureMoreResponse` 等类型加入 `src/types.ts`。
- **测试与实测**：pytest 33 项通过——`test_disclosures_endpoint_demo` 扩展（15 条公告、has_more/next_offset/page_size、high_count、三类重要性字段、importance_note 含“关键词/评级”）；`test_disclosure_importance_rules`（11 条公告样例、新闻宏观/日常、研报买入/增持/中性/None）；`test_disclosures_more_pagination_demo`（公告页 2 得 3 条且与首页不重叠、limit=2 分页、offset 未对齐 400、研报 limit=4 后页 2 条、非法 section/负 offset 400、指数/ETF 空列表说明、404/400）；`test_em_fund_flow_and_reports_parsing` 扩展研报 pageNo/p 参数与公告 page_size/page_index 解析。Electron 实测贵州茅台：初始公告 15 条（重要 5）、快讯 1 条（重要 0）、研报 15 条（重要 15）；加载更多公告 → 30 条（重要 8/30）按钮仍可继续；研报连续加载 3 次 → 59 条全部加载（重要 55/59）并显示“已加载全部 59 条研报。”；勾选「只看重要」→ 公告 8 条、快讯 0 条（空态说明）、研报 55 条，页面可见条目均带“重要”徽标；取消筛选恢复；点刷新恢复 15/15/15 并重置分页；无控制台错误、无 4xx/5xx。

### 3.26 研究实验室：收益归因 CAPM（S3-A / D-029）
- **接口**：`POST /api/lab/attribution`（`LabAttributionRequest{symbols 1–6, benchmark 默认 sh.000300, range 别名, start?, end?, risk_free_rate 0–0.2 默认 0.02, rolling_window 20–250 默认 60}`）→ `LabService.attribution`。响应：`{range, start, end, trading_days, dates, benchmark:{symbol,name,type,source,source_label,is_demo,total_return,annualized_return,annualized_vol,max_drawdown,sharpe}, series, benchmark_series, drawdowns, benchmark_drawdown, metrics:[{symbol,name,type,source,source_label,is_demo,total_return,annualized_return,annualized_vol,max_drawdown,sharpe,calmar,best_day,worst_day,sortino,beta,alpha_daily,alpha_annual,alpha_t,alpha_p_approx,alpha_significant,beta_t,r_squared,correlation,residual_vol_annual,tracking_error,information_ratio,active_return_annual,up_capture,down_capture}], rolling:{window,available,dates,beta,alpha_annual,volatility,sharpe,correlation 各为 symptom→数组}, drawdown_episodes:{symbol:[...], __benchmark__:[...]}, annual_returns:{years,benchmark,by_symbol}, monthly_returns:{months,benchmark,by_symbol}, sources, source_labels, is_demo, risk_free_rate, price_adjust:"qfq", model:"CAPM-OLS", generated_at, notes}`。
- **计算口径**：标的与基准均取 `KlineService.get_kline(..., adjust="qfq", period="daily")`，按日期内连接对齐，共同交易日 `<30` 返回 400；港股拒绝（跨币种）。日无风险利率 `(1+rf)^(1/252)-1`；CAPM OLS 用 numpy 闭式解：`y=r_i-rf_d, x=r_m-rf_d`，`β=Σdx·dy/Σdx²`，`α_日=mean(y)-β·mean(x)`，`α_年=α_日×252`（算术年化，文档化）；残差方差 `SSE/(n-2)` → `SE(β)=√(MSE/Sxx)`，`SE(α)=√(MSE(1/n+x̄²/Sxx))`，`t=估计值/SE`，`α_p_approx=erfc(|t|/√2)`（大样本正态近似），`α_significant=|t_α|≥1.96`；`R²=1-SSE/SST`；残差波动 `√MSE×√252`；主动收益 `r_i-r_m`，跟踪误差 `std(active,ddof=1)×√252`，年化主动收益 `mean(active)×252`，信息比率 `年化主动收益/TE`；上/下行捕获为基准涨（跌）日平均收益之比（各需 ≥5 个样本日，否则 None）；Sortino 下行偏差 `√mean(min(r-rf_d,0)²)×√252`。滚动窗口在日收益上用 pandas rolling：β 由滚动协方差/方差，α 用超额收益滚动均值减 β×基准滚动均值，波动/夏普/相关性同步滚动，序列对齐到 `dates[w:]`（长度 `trading_days - window`；不足窗口时 `available=false` 且空数组）。回撤区间：收盘净值峰-谷-修复扫描，取最深 Top3（未修复的 `recovery_date=null`、`total_days` 至区间末）；分年度/月度收益用自然年内日收益复利（首尾年为区间内部分期间）。`notes` 固定 8 条左右：模型依赖、显著性近似、R² 解释力、基准/价格指数不含股息、未扣费、回撤口径、不构成投资建议、滚动不足提示。
- **前端**：`src/components/lab/AttributionPanel.tsx` 挂载于 `#/lab` 顶部页签「收益归因（Beta / Alpha）」（`LabPage` 本地 `labTab`，默认 compare 保留原风险对比页签与侧栏；归因页签自带设置侧栏：预设 4 组、基准 `<select>`（沪深300/中证500/中证1000/上证50/沪深300ETF，附价格指数 vs 含分红近似说明）、标的筛选（≤6，排除基金与港股，与 `/api/instruments` 同源）、区间、无风险利率、滚动窗口 60/120/250，变更即重跑（序列号防竞态）；首次加载显示“拉取日线并做 CAPM 回归可能需要十余秒”）。结果区：meta 行 + 基准摘要条；归一净值 vs 基准（虚线）；归因表（15 列，含 β、年化 α、t 值显著性徽标“近似显著/不显著/无法检验”、R²、TE、IR、上下行捕获、数据来源）；4 张滚动图（β 参考线 1.0、α 参考线 0%、波动、夏普 0）；标的切换 chips + 回撤区间双表（标的与基准）；分年度收益表；月度收益热力表（年×12 月，红涨绿跌）；口径/注意事项列表 + `GlossaryLink`（`beta`/`alpha`/`r-squared`/`tracking-error`/`information-ratio`/`sortino`/`sharpe-calmar`/`provenance`）+ 教程链接 + 演示警示。相关 CSS：`.lab-tabs`、`.attribution-benchmark`、`.attribution-benchmark-bar`、`.attribution-table`（min-width 1480px 横向滚动）、`.attribution-chart-grid/.attribution-chart-card/.chart-caption`、`.attribution-episode-table`、`.attribution-annual-table`、`.monthly-heatmap/.monthly-cell`、`.attribution-glossary`、`.attribution-demo-note`。
- **测试与实测**：pytest 35 项通过——`test_lab_attribution_helpers`（合成 14 日收益与 numpy polyfit 对照 β/α、R²、相关、TE、主动收益、IR、上下行捕获；回撤区间样例峰值/谷底/修复/未修复）与 `test_lab_attribution_demo`（演示端点字段/滚动长度 `days-window`/回撤区间/年度与月度结构/notes；6m+250 窗口 `rolling.available=false` 与提示；空/超限/港股/rf 越界/窗口越界/未知基准校验）。Electron 实测（`force_demo=False` 真实 BaoStock）：贵州茅台 vs 沪深300 3y（728 共同交易日，2023-12-18~2026-12-18）年化收益 +1.14%、波动 23.36%、Sharpe -0.04、Sortino -0.06、MaxDD -27.92%、β 0.536、年化 α -1.37%（t=-0.11，不显著）、R² 0.179、TE 22.83%、IR -0.18、上行捕获 0.39、下行捕获 0.38；基准沪深300 年化 +6.48%/波动 18.46%/MaxDD -22.95%；沪深300ETF β 1.005、α +2.47%（t=1.47 不显著）、R² 0.977、TE 2.85%；4 张滚动图、2 张回撤区间表（各 3 行）、分年度 4 行、月度 52 格正常；切换基准沪深300ETF 后摘要条与数值更新；股债金 3 标的切换明细后月度热力表标题变为“国债ETF”；6 个月 + 250 日窗口显示滚动不可用说明；全程无控制台错误、无 4xx/5xx。

### 3.27 研究数据面板与因子检验（S3-001 / S3-002 初版，D-030）
- **数据面板**：`backend/tradegame_backend/research/dataset.py`（`ResearchDatasetService`）：
  - `UNIVERSES`：`hs300`（沪深300历史成分）、`zz500`（中证500历史成分）、`hs300_sample`（历史并集等距抽样 30 只，快速体验，不代表指数整体）、`demo`（本地 A 股代码合成行情，仅演示）；`catalog()` 返回每个股票池的 `built/meta`。
  - 构建：`start_build(universe, years 1–5)` 在 `force_demo` 模式同步生成演示面板；真实模式起守护线程 `_build_job`，状态由 `status(universe)` 返回 `{state: idle|building|ready|error, progress, total, message, meta}`（前端每 1.2 秒轮询）。真实构建流程：`query_trade_dates` 取近 years 年交易日（截取约 `years×252+5` 天，至少 150 天）→ 每 `SNAPSHOT_STEP=60` 个交易日一次 `query_index_constituents(index, day)`（`constituents/{index}_{date}.json` 缓存），形成 `membership{day: [symbols]}`；取并集，若是抽样池用 `np.linspace` 等距选 30 只；逐只 `BaostockProvider.get_research_daily(symbol, start, end)`（`query_history_k_data_plus` 后复权 `adjustflag=1`，字段 `date,open,high,low,close,preclose,volume,amount,turn,tradestatus,pctChg,isST`，保留停牌行）；每只按完整交易日历 reindex，缺行 `trade_status=0/volume=0/close NaN`，数值列清洗；`_flag_limits` 近似标记涨跌停（阈值：ST 5%、300/301/688/689 开头 20%、其他 10%；`|pct_chg| >= 阈值 − 0.25` 且非停牌）；保存 `data/research/panels/panel_{universe}.parquet` 与 `data/research/meta_{universe}.json`（原子替换），内存缓存按 `built_at` 失效。面板列：`date,symbol,code,name,open,high,low,close,preclose,volume,amount,turn,pct_chg,trade_status,is_st,limit_up,limit_down`。
  - meta：`dataset_id, universe, universe_label, index, years, start, end, trade_days, requested_size, actual_size, full_union_size, size_basis(full|sample_N|demo), skipped/skipped_count, snapshots, membership, snapshot_step_days, price_adjust:"hfq", source, source_label, is_demo, built_at, caveats`。caveats 固定写明：成分按约 60 交易日快照近似、后复权、停牌补齐、涨跌停近似（未识别新股无涨跌幅限制）、残余幸存者偏差、无 PIT 财务/行业/成本以外约束。
  - 演示面板：本地目录全部 A 股代码（约 10–12 只），252×years+1 个工作日，市场因子 + 个股 β/特质波动随机游走，生成 OHLC/成交量/额/换手/涨跌停标记，`is_demo=true`，caveats 写明合成数据、IC 接近 0 属正常。**未在本次实现**：PIT 财务批量入库（BaoStock 季度接口带 `pubDate` 已验证可用，但全池抓取耗时过长）、行业分类面板。
- **因子引擎**：`backend/tradegame_backend/research/factors.py`：
  - `FACTOR_DEFS`（6 个量价因子，服务端单一事实源）：`mom_60_5`（`close(t−5)/close(t−65)−1`，lookback 65）、`rev_20`（`−(close(t)/close(t−20)−1)`）、`rev_5`、`vol_20`（`−std(日收益,20)`）、`turn_20`（`−mean(换手率,20)`）、`amt_20`（`−ln(mean(成交额,20))`）；所有因子值方向统一为“越大越预期收益高”；每项含 `name/category/lookback/formula/summary/data_needed/caveats`。
  - `prepare_matrices(panel)`：日期×代码宽表（`close` 前值填充、`open_raw` 不复权用于成交、`tradable = trade_status==1 & volume>0 & open 非空`、`limit_up/limit_down`、`turn`、`amount`、`ret1`）；`compute_factor_frame` 仅用滚动/滞后（无负向 shift）。
  - `analyse_factor_values(factor_frame, matrices, meta, factor, rebalance_days, groups, cost_bps, risk_free_rate)`（与因子公式解耦，便于合成测试）：有效调仓参数仅 `rebalance_days ∈ {5,10,20,60}`、`groups 3–10`、`cost_bps 0–200`、`rf 0–0.2`；`start_idx = max(lookback,20)+1`，信号日 `T`，`entry_idx=T+1`，`exit_idx=min(entry_idx+rebalance, n−1)`；股票池 = `members_on(T)`（≤T 最近快照）∩ 面板列；T+1 必须可交易、非涨停、开盘价有效；`fwd = 卖出价/买入价−1`，卖出日跌停/停牌则向后最多 10 个交易日找首个可卖开盘价，找不到用名义退出日 `close`（前值填充）近似；`len(eligible) < max(groups,5)` 的期跳过；横截面 MAD 去极值 → 按因子值升序 `np.array_split` 等权分组（G1 最低、G_last 最高）；RankIC = 因子秩与前向收益秩的 Pearson 相关；top/bottom 组换手 `1 − |当期∩上期|/当期数`（首期 1.0）；每期成本 `2 × 换手 × cost_bps/10000`，`net = (1+gross)(1−cost)−1`，多空 `net = top_net − bottom_net`；期收益年化 `periods_per_year = 252/rebalance_days`，夏普按 rf；有效调仓期数 <2 返回 400 提示。返回 `{factor, params, dataset(摘要), trading_days, n_periods, ic{mean,std,icir,t_stat,positive_ratio,n_periods,icir_formula,periods? no: periods 在顶层}, groups{dates,list[{group,label,series,metrics}]}, long_short{dates,gross,net,top_net,bottom_net,metrics_gross,metrics_net,metrics_top_net}, turnover{average_top,average_long_short,periods}, by_year, periods(逐期明细), dataset_caveats, caveats, is_demo, generated_at}`；`caveats` 动态包含演示警示、T+1 成交/跌停顺延、等权未中性化、成本模型、快照近似、涨跌停近似、多重检验警告与因子自身 caveats。
  - `FactorLabService`（`services.py` 挂到 `AppServices.factor_lab`）：`overview()` 返回 `{factors, universes, demo_mode, rebalance_options, methodology, notes}`；`run(universe, factor, ...)` 调 `datasets.load` + `run_factor_analysis`；`AppServices` 另挂 `research_datasets = ResearchDatasetService(settings, self.baostock)`。
- **API**：`GET /api/lab/factors`；`POST /api/lab/research/dataset/build`（`ResearchDatasetBuildRequest{universe, years 1–5}`）；`GET /api/lab/research/dataset/status?universe=`；`POST /api/lab/factors/test`（`FactorTestRequest{universe, factor, rebalance_days 5–60, groups 3–10, cost_bps 0–200, risk_free_rate 0–0.2}`）；服务层未知股票池/因子/参数错误 400，未构建数据集 404，Pydantic 越界 422。
- **前端**：`#/lab` 新增第三个页签「因子检验」，`src/components/lab/FactorLabPanel.tsx`：左侧设置栏（股票池下拉 + 描述、数据集状态盒：idle 显示年限选择+构建按钮与耗时提示；building 显示进度条+消息+说明；ready 显示来源徽标/区间/交易日/股票数（抽样说明）/快照数/价格口径/构建时间 + 抽样/演示警示 + 按年限重建；error 显示重试；6 张因子卡片单选（公式/摘要）、调仓周期 seg、分组数 seg(3/5/10)、单边成本 seg(0/5/10/20/30)、运行按钮）；结果区：meta 行 + 来源徽标 + 演示/抽样警示；6 张统计卡（RankIC 均值与标准差/正占比、ICIR/t 与显著性启示、多空成本后/成本前/最大回撤、最高组年化、最低组年化、平均换手）；「自动读数」4 条（IC 与 t 显著性、分组单调性、多空与成本、样本与多重检验）；3 张 ECharts 图（分组累计净值、多空累计净值 gross/net、每期 RankIC 红绿柱）；分组表现表、分年度表、`<details>` 调仓期明细表；因子定义（公式/说明/数据依赖）与 caveats 列表、数据集 caveats 折叠、词典链接（`factor/rank-ic/lookahead-bias/survivorship-bias/sharpe-calmar/provenance`）与教程链接；可选参数变更清空旧结果，运行失败显示 banner。CSS：`.factor-*` 系列（配置卡、进度条、统计网格、图表两列、表格两列、读数色调）。
- **测试与实测**：pytest 38 项通过——`test_factor_engine_signal_and_noise`（构造 16 期、每期按股票序号已知收益率的合成市场：完美信号 IC 均值=1、G1→G5 年化递增、多空成本后 < 成本前、首期换手 1 后续 0；纯噪声 IC 均值绝对值 <0.25；T+1 全市场不可交易时首期被跳过（16→15 期）；零成本 net==gross）、`test_factor_formulas_no_lookahead`（6 因子末值有限、`mom_60_5`/`rev_20` 与手工计算一致、把 80 日之后价格 ×5 不改变 80 日因子值）、`test_research_dataset_and_factor_endpoint_demo`（overview、idle→build demo→ready、因子端点字段/6 因子全部可跑、错误 400/404/422）。真实构建实测（`hs300_sample`, 2 年）：2024-12-05~2026-12-18，495 交易日，30 只，385 只历史成分并集，10 个快照，0 失败，首次 153 秒（之后读 parquet 缓存，因子检验每次约 0.1–0.2 秒）；`mom_60_5` 22 期 IC 均值 0.0158（ICIR 0.192、t 0.254、正值占比 54.6%），多空成本前年化 +20.72%/成本后 +20.61%、最大回撤 -19.08%、平均最高组换手 52.3%，G1 -4.84% → G5 +17.42% 但 G2/G4 为负（非单调）；`rev_5` 24 期 IC 均值 0.1175（ICIR 1.268、t 1.750、正值占比 66.7%，仍不显著），多空成本后年化 +26.15%、换手 81.9%；`rev_20`/`vol_20`/`turn_20`/`amt_20` IC 均值分别为 0.0499/0.0659/0.0103/-0.0172，多空成本后 -5.5%/+4.3%/-15.1%/-16.6%。Electron 实测「因子检验」页签：自动选中已构建的 `hs300_sample`，状态盒与抽样警示正常，6 因子卡片/3 统计图/5 行分组表/2 行分年度表/22 行调仓明细/13 条 caveats/6 个词典链接渲染正常；切换 `rev_5` 后旧结果清空、重跑显示 IC 0.117（t=1.75 不显著）与“在常规 5% 水平下与 0 无法区分”；全程无控制台错误、无 4xx/5xx。

### 3.28 因子样本外验证、参数台账与实验档案（S3-004 部分 / S3-006，D-031）
- **因子验证（`research/factors.py`）**：`build_validation(trial_periods, dates, lookback, risk_free_rate, oos_fraction, folds)` 与 `run_factor_validation(panel, meta, factor_id, groups, cost_bps, risk_free_rate, oos_fraction=0.4, folds=3)`；`FactorLabService.run` 新增 `include_validation=True`、`oos_fraction`（0.2–0.5）、`walk_forward_folds`（2–4），`POST /api/lab/factors/test` 返回新增 `validation`（`include_validation=false` 时 `null`）。
  - **子区间摘要** `_subset_summary(periods, periods_per_year, rf)`：对给定 period 子集计算 IC 均值/标准差/t（mean/std×√N，std=0 时为 null）/正比例、最高组/最低组/多空成本前后年化、夏普、最大回撤；`_selection_score(summary)` = IC 均值/IC 标准差（带方向 ICIR 未年化）。
  - **样本内外切分（holdout）**：`cut_idx = round(len(dates)*(1−oos_fraction))`，夹在 `[start_idx+5, len−5]`，`split_date=dates[cut_idx]`；对网格 `[5,10,20,60]` 每个调仓周期用完整面板运行 `analyse_factor_values` 得到 periods，按 `signal_date < split_date` / `>=` 切分；每个 trial 行 `{rebalance_days, status:"ok"|"skipped", reason, total_periods, score, is_summary, oos_summary}`；有效候选需 IS 期数 ≥2 且 score 非空；`best` = 样本内 score 最大者（可能 OOS 为空 → 警告）；`available` = best 存在且 OOS 摘要非空。**警告**：参数尝试次数（网格数）、OOS 期数 <3 不稳定、IS IC>0 而 OOS IC≤0/空（信号方向未延续）、IS 多空净年化>0 而 OOS≤0（不稳定/过拟合）、|IS−OOS 多空年化| > max(0.15, 0.5×|IS|)（差异较大）、IS 期数不足/无有效候选。
  - **滚动前推（walk-forward）**：`usable = dates[start_idx:]`（长度 < (folds+1)×10 时不可用并给 message）；`np.array_split` 分 `folds+1` 段，首段初始训练、第 1..folds 段依次为测试；每折 `test_start..test_end`，对网格内每个调仓周期取 `signal_date < test_start` 作为训练期、`test_start..test_end` 作为测试期，训练期数 ≥2 且测试期 ≥1 才候选，按训练 score 选一个（卖出/测试期属于被选中 trial 的 periods），`total_attempts += len(grid)` 每折累计（默认 12）；汇总 `oos_aggregate` = 各折被选中测试期拼接后 `_subset_summary`，附 `chosen_horizons/average_rebalance_days`（不同折可能不同调仓周期，年化按平均调仓周期近似）与说明；每折记录 `{fold, train_end, test_start, test_end, evaluated_params, chosen_rebalance_days, train_score, train_summary, oos_summary, note}`；无有效折时 `available=false`。**警告**：滚动规则/总评估次数、汇总 OOS IC>0 但 |t|<1.96、汇总 OOS 多空净年化 ≤0。
  - `validation` 顶层：`{enabled, grid, oos_fraction, walk_forward_folds, holdout, walk_forward, warnings(holdout+walk_forward), notes}`。
- **实验档案（`research/experiments.py`，`ExperimentService`，挂 `AppServices.experiments`）**：
  - 存储：`data/experiments/{exp_id}.json` + 同 id `.md`（Markdown 草稿）；`exp_id = exp-YYYYMMDD-HHMMSS-<6hex>`，读取/删除前用 `^exp-[A-Za-z0-9-]{6,40}$` 校验防路径穿越；原子写（tmp replace）；不存在 404。`_store` 同时渲染并写入 Markdown。
  - `save_factor(...)`：调用 `FactorLabService.run`（含验证）→ record `{id, kind:"factor", title(默认 因子检验：{因子名} · {股票池}), created_at, note≤500, request{...}, data_version=dataset_id, data_source, is_demo, summary{...}, result{完整结果+validation}}`；`_factor_summary` 提取 factor_id/name/formula、universe/size_basis/start/end、params、n_periods、ic_mean/ic_t/icir/ic_positive_ratio、ls_gross/net annualized、ls_net_max_drawdown、average_top_turnover、groups 年化序列、holdout best/OOS IC/IC t/OOS LS net、walk_forward available/folds/OOS IC/t/LS net、validation_summary{warnings[:8]}。`save_attribution(...)` 调 `LabService.attribution` → record `{kind:"attribution", title(默认 收益归因：{标的} vs {基准}), request, data_version=start~end|price_adjust|trading_days d, summary{benchmark, start, end, trading_days, risk_free_rate, metrics 精简字段}, result}`。
  - 查询：`list(kind∈{factor,attribution}|None, limit 1–100)` 按文件 mtime 倒序（轻量 meta 不含 result；返回 `{items,total,root}`）；`get(id)` 返回完整 record + 动态生成的 `markdown` 字段；`markdown(id)` 返回 `{id, filename, markdown}`；`delete(id)` 删 json+md 返回 `{id, deleted:true}`。
  - Markdown 渲染：因子档案含基本信息/数据版本、结果摘要与分组表+分年度表、样本外与参数台账（样本内外最佳参数/OOS 摘要、滚动前推各折与汇总）、参数尝试与警告、局限与偏差（result.caveats）、复现 HTTP 请求 JSON、档案路径与“不构成投资建议”声明；归因档案含基本信息、CAPM 归因结果表（β/α/t/显著性/R²/TE/IR 等）、分年度收益表、notes、复现请求与声明。
- **API**：`POST /api/lab/experiments/factor`（`ExperimentFactorRequest` 继承 FactorTestRequest + title≤80/note≤500）、`POST /api/lab/experiments/attribution`（继承 LabAttributionRequest + title/note）、`GET /api/lab/experiments?kind=&limit=`、`GET /api/lab/experiments/{exp_id}`、`GET /api/lab/experiments/{exp_id}/markdown`、`DELETE /api/lab/experiments/{exp_id}`；`factor_lab` 路由转发 include_validation/oos_fraction/walk_forward_folds。
- **前端**：
  - `FactorLabPanel`：自动读数新增「样本外检验」「滚动前推」；新增 `.factor-validation-panel`：验证警告清单（黄）、子节“样本内外切分”（`SubsetCard` 样本内/样本外对照、规则说明、trials 表 7 列、样本内最佳行高亮 `.factor-best-row`、跳过行显示原因）、子节“滚动前推”（汇总 `SubsetCard`、每折表、不可用提示）、验证 notes；新增 `.factor-save-panel`（标题 input、备注/假设 input、保存按钮，POST `/api/lab/experiments/factor`，成功显示档案 id/标题，失败 banner；参数/因子变化清空保存信息）。
  - `AttributionPanel`：新增保存面板（POST `/api/lab/experiments/attribution`，提交 symbols/benchmark/range/rf/rolling_window/title/note；重跑清空保存信息）。
  - 新组件 `ExperimentArchivePanel` 挂 `#/lab` 第四页签「实验档案」：工具栏（标题/说明/刷新、类型筛选 chips 全部/因子检验/收益归因、存放目录）；左侧 `.experiment-card` 列表（类型徽标、标题、SourceBadge、时间/id、因子摘要 RankIC/t/多空净年化/样本外 IC + 抽样警示，或归因基准/标的 β·α、备注、查看/导出 Markdown/删除两步确认）；右侧详情：读取 `GET /api/lab/experiments/{id}`，因子显示 4 卡（全区间 RankIC、多空年化、样本内外切分、滚动前推）+ 参数/样本摘要 + 验证警告 + `<details>` Markdown 全文；归因显示基准/区间 2 卡 + 指标表（年化收益/波动/夏普/最大回撤/Beta/Alpha/α t/R²/TE/IR）+ Markdown 全文；导出使用 Blob 下载 `{id}.md`。相关 CSS `.experiment-*`、`.factor-validation-panel/.factor-subsection/.factor-oos-grid/.factor-trial-table/.factor-fold-table/.factor-save-*` 等。
- **测试与实测**：pytest 40 项通过——`test_build_validation_holdout_and_walk_forward`（220 交易日 4 组合成 period 序列：选中 10 日、holdout best=10、walk-forward 3 折均选 10 日、total_attempts=12、OOS aggregate 期数≥3 且 IC>0；翻转后半段 IC/多空为负后触发“样本外/转负/差异较大”警告）；`test_experiment_archive_demo`（保存因子档案→JSON/MD 落盘→列表/筛选→详情含 markdown 与 validation→markdown 接口→保存归因→列表 2 条→删除清理→404/400）；`test_research_dataset_and_factor_endpoint_demo` 扩展 validation 字段/关闭验证/参数校验 422；真实抽样（`hs300_sample`）实测 `rev_5`：holdout 最佳 60 日（IS IC 0.162 t 0.96、多空 -2.36% → OOS IC -0.286 t -0.95、3 期、多空 -34.23%）、walk-forward 3 折选中 60/20/60 日、汇总 OOS IC -0.025（t -0.20，10 期）、多空 -34.63%，5 条警告；`mom_60_5`：holdout 最佳 20 日（IS IC 0.0145、多空 31.04% → OOS IC 0.0174、多空 9.19%），滚动汇总 OOS IC -0.0096、多空 +9.66%；Electron 实测因子检验页验证面板（6 条自动读数、5 条警告、2 张切分卡 + 1 张滚动汇总卡、4 行 trials 表且仅 1 行高亮、3 行折表）、保存因子实验、实验档案列表/详情/Markdown 折叠（68 行）、保存归因、档案出现 2 条（真实示例保存在 `data/experiments/`：`exp-20261220-020120-f55fea` 因子检验 46KB JSON+MD、`exp-20261220-020122-575db5` 归因 152KB JSON+MD），无控制台错误/无 4xx/5xx。

### 3.29 策略组合回测（S3-003 初版）与成本敏感性（S3-005 部分）（D-032）
- **模块**：`backend/tradegame_backend/research/strategies.py`（`StrategyLabService`，挂 `AppServices.strategy_lab = StrategyLabService(self.kline, self.research_datasets)`）。
- **策略目录**：`STRATEGIES`：`factor_top` 因子高分组组合、`etf_momentum` ETF 动量轮动、`rebalance` 股债金定期再平衡；`ETF_POOL` 8 只（沪深300/中证500/创业板/科创50/红利/国债/黄金/纳指 ETF，含名称与分组）；`REBALANCE_PRESETS` 3 组：`60_20_20`（0.6 沪深300ETF + 0.2 国债ETF + 0.2 黄金ETF）、`50_50`（沪深300/国债）、`global`（0.4 沪深300 + 0.2 纳指 + 0.2 黄金 + 0.2 国债）；`COST_GRID=[0,5,10,20,30,50]`、`STRATEGY_REBALANCE_OPTIONS=[5,10,20,60]`、`YEAR_OPTIONS=[1,2,3,5]`、`LOOKBACK_OPTIONS=[20,60,120]`。
- **因子高分组（`factor_top`）**：`validate_params(rebalance, 5, cost_bps, 0.02)`、因子查 `FACTOR_BY_ID`、`datasets.load(universe)` → `run_factor_analysis`；策略净值 `long_short.top_net`、基准 `benchmark.series`（股票池等权成本前每期再平衡，`factor_result["benchmark"]` 由 `analyse_factor_values` 新增输出：每期所有有效股票前向收益均值，`periods[].benchmark_return` 同步记录）；策略指标 `long_short.metrics_top_net`，成本前年化 `groups[-1].metrics.annualized_return`；成本敏感性用 `periods[].top_return_gross` 与 `cost_units = 2 × top_turnover` 重算 `_period_metrics`；逐期明细 `{rebalance_date, entry_date, exit_date, n_holdings, rank_ic, gross_return, net_return, turnover, benchmark_return}`；`factor_info{id,name,formula,ic_mean,ic_t,turnover_average}`；`data.dataset` 摘要与 caveats（含数据偏差）；notes 含“不构成投资建议”。
- **ETF 动量（`etf_momentum`）**：校验 ETF 必须在 `ETF_POOL`、≥2 只、去重；基准须在池内；`lookback 10–250`、`hold_top 1..min(5, len(etfs))`、`rebalance_days∈{5,10,20,60}`、`years 1–5`、`cost 0–200`。`_load_etf_bars`：对每只 ETF 调 `KlineService.get_kline(range_key="1y", adjust="qfq", period="daily", start=today−years*365−20, end=today)`，取开盘/收盘价，按共同交易日对齐（≥40 天，`open.dropna`，`close.ffill`）。信号：`start_idx=lookback`，信号索引 `range(start_idx, n_dates−1, rebalance)`；动量 = `close[i]/close[i−lookback]−1`，仅取 >0，按降序取前 `hold_top`（无正动量→现金收益 0）；买入 `entry=i+1` 开盘、卖出 `exit=min(entry+rebalance, n−1)` 开盘，等权 gross=均值（现金 0）；换手：首期持有则 1，此后 `1 − |prev∩cur|/max(|prev|,|cur|)`（空仓切换 1，均空仓 0），`cost_units=2×turnover`，net=`(1+gross)(1−units×cost/10000)−1`。基准 = 所选 benchmark ETF 买入持有（entry0→各 exit 开盘，`r_k = open[exit_k]/open[prev_exit]−1`），同调仓日估值。输出含 `holdings[{symbol,name,score}], cash, gross_return, net_return, turnover` 的逐期明细；`_etf_sources` 汇总来源/演示标记；`data.caveats=[]`，策略 caveats 明示“不构成投资建议”。
- **股债金再平衡（`rebalance`）**：预设权重和必须为 1；`symbols = weights keys ∪ {benchmark}`；`boundaries=range(0,n,rebalance)` 并补 `n−1`；entries/ exits 相邻切片（首期入场为第 0 天开盘）；每期 `asset_returns = open[exit]/open[entry]−1`，`gross = dot(target_weights, asset_returns)`；首期 `turnover=1.0, units=1.0`（单边建仓）；此后 `end_weights = target*(1+returns)/(1+gross)`，`turnover = 0.5×Σ|target − end_weights|`，`units=2×turnover`；net 同上；`average_turnover` 为第二期起均值；逐期明细 `{rebalance_date, entry_date, exit_date, turnover, gross_return, net_return, weights, asset_returns}`；基准 = benchmark ETF 买入持有（同调仓日开盘估值）。
- **成本敏感性（所有策略）**：`_cost_sensitivity(gross_returns, cost_units, ppy, rf, base_cost, grid=COST_GRID)`：对网格中每个成本（并入当前 base）重算 `net=(1+g)(1−u×rate)−1` → `{cost_bps,total_return,annualized_return,annualized_vol,sharpe,max_drawdown}`；`_cost_drag` = 成本前终值 − 成本后终值；`excess_annualized = 策略年化 − 基准年化`；年化按 `252/rebalance_days` 复利期数年化，夏普用无风险 2%。结果字段：`{strategy, params, start, end, n_periods, dates, equity, benchmark_equity, benchmark_label, drawdown, benchmark_drawdown, metrics, benchmark_metrics, gross_annualized_return, average_turnover, cost_drag_total, excess_annualized, cost_sensitivity, periods, factor_info?/preset_info?, data{source,source_label,is_demo,price_adjust,data_version,dataset?,sources?,source_labels?,caveats[]}, is_demo, generated_at, notes, caveats}`；权益/回撤按调仓期端点（调仓日估值，不是逐日盯市）；`_drawdown` 计算回撤序列。
- **API**：`GET /api/lab/strategies`（catalog：strategies/etf_pool/rebalance_presets/rebalance_options/lookback_options/year_options/cost_grid/datasets/demo_mode/notes）；`POST /api/lab/strategies/run`（`StrategyRunRequest{strategy, years 1–5, cost_bps 0–200, universe, factor, rebalance_days 5–60, etfs?, lookback 10–250, hold_top 1–5, benchmark, preset}`）；服务层未知策略/ETF/预设/参数 400，未构建数据集 404，Pydantic 越界 422。
- **实验档案扩展**：`POST /api/lab/experiments/strategy`（`ExperimentStrategyRequest` 继承 StrategyRunRequest + title≤80/note≤500）→ `ExperimentService.save_strategy` 服务端重算并保存 `kind="strategy"`；`summary{strategy_id,name,params,start,end,n_periods,annualized_return,annualized_vol,sharpe,max_drawdown,total_return,win_rate,benchmark_label,benchmark_annualized_return,benchmark_max_drawdown,excess_annualized,gross_annualized_return,average_turnover,cost_drag_total,cost_sensitivity,warnings[:4]}`；`_render_strategy_markdown` 输出策略 vs 基准表、成本敏感性表、逐期调仓明细（动量→持仓/现金；再平衡→换手；因子→股票数/RankIC）、局限/notes、复现请求、免责声明；`list(kind)` 支持 `strategy`。
- **前端**：`#/lab` 第 4 页签「策略回测」（`StrategyLabPanel`，实验档案顺延为第 5 页签）：策略卡片（3 种）；因子高分组面板含股票池下拉、数据集状态盒（idle 构建/年限、building 进度条+轮询、ready 区间/股票数/抽样/演示警示、error）、因子下拉（取自 `/api/lab/factors`）+ 公式说明；ETF 面板含 8 只 ETF 复选网格、回看窗口 20/60/120、持有 1/2/3 只、基准下拉、年限 1/2/3/5；再平衡面板含 3 个预设权重卡与年限；公共调仓周期 5/10/20/60 与成本 0/5/10/20/30/50 bps。结果：meta+SourceBadge、演示/抽样警示、6 统计卡（年化成本后/成本前、相对基准年化差、波动/夏普、最大回撤/基准回撤/胜率、平均换手/成本拖累、数据口径）、4 条自动读数（收益 vs 基准、风险与回撤、成本敏感性、样本与局限，含“不构成投资建议”）、净值曲线（策略实线/基准虚线）、回撤曲线、成本敏感性柱状图（当前成本柱高亮）、成本敏感性表 6 行（高亮当前行）、`<details>` 逐期明细表（按策略显示因子/持仓/再平衡列）、保存到实验档案面板、口径与局限 + `GlossaryLink`（`factor/turnover-cost/sharpe-calmar/walk-forward/provenance`，词典新增 `walk-forward` 与 `turnover-cost` 共 45 条）。`ExperimentArchivePanel` 新增「策略回测」筛选、策略卡片摘要（年化/成本前/最大回撤/相对基准/期数）与策略详情（年化/基准对照/换手成本/参数 4 卡 + 成本敏感性表 + caveats + Markdown 全文）。CSS：`.strategy-etf-list/.strategy-etf-item` 等。
- **测试与实测**：pytest 42 项通过——`test_strategy_lab_demo`（catalog；demo 数据集下 3 策略端点：公共字段、长度与净值终值一致、基准标签、逐期字段、成本单调非增、零成本无拖累、成本 50 bps 收益 ≤ 0 bps；再平衡首期换手 1 后续 ≤0.5、预设权重和 1；14 项校验错误：未知策略/因子/ETF/预设、<2 ETF、hold_top 超限、lookback 250+60 数据不足、未构建数据集、lookback 越界 422）；`test_strategy_experiment_archive_demo`（策略档案保存/列表/详情/Markdown/删除）；Electron 实测三策略真实数据：股债金 60/20/20（2y，2024-12-02~2026-12-18，25 期）年化 +5.98% vs 沪深300ETF +3.49%，波动 11.35% vs 14.75%，最大回撤 -16.61% vs -19.06%，平均换手约 1%，成本 0→50bps 年化 6.07%→5.63%；ETF 动量（4 只、1y、60 日回看、持前 2，2026-03-06~2026-12-18，10 期）年化 -22.31% vs -15.01%，换手 45%，成本 0→50bps -21.43%→-25.77%；因子高分组（hs300_sample，抽样警示）年化 +15.88%（成本前 +17.42%，基准股票池等权 +1.53%），最大回撤 -19.39%，换手 52%，0→50bps 17.41%→9.91%；保存策略档案并在实验档案查看（成本表 6 行、Markdown 89 行），无控制台错误/无 4xx/5xx。

### 3.30 PIT 财务面板与价值/质量因子（S3-001 / S3-002 扩展，D-033）
- **财务接口**：`BaostockProvider._run_query(query_fn, with_fields=True)` 同时返回字段名；`query_profit_data(symbol, year, quarter)` / `query_growth_data` 取第一行转 dict（空字符串转 None）。
- **财务面板**：`ResearchDatasetService.start_financial_build(universe)` / `financial_status(universe)` / `load_financials(universe)`；API `POST /api/lab/research/financials/build`（`FinancialBuildRequest{universe}`，无价格面板数据集时 400）、`GET /api/lab/research/financials/status?universe=`。季度列表 `_quarters_for_meta`：`[(start_year−1,4)] + 起始年各季 + … + 结束年当前季`；逐股逐季查询 profit/growth，原始响应缓存 `data/research/financials/{symbol}.json`；每行 `{symbol, pub_date, stat_date, eps_ttm, net_profit, roe_avg, total_share, np_margin, gp_margin, yoy_ni, yoy_equity, yoy_eps, is_annual}`（`is_annual = stat_date.endswith("-12-31")`）；清理 pub_date/stat_date 缺失行，按 (symbol,pub_date,stat_date) 去重；输出 `financials_{universe}.parquet` + `fin_meta_{universe}.json`（`dataset_id:"fin:{panel_dataset_id}"`、quarters、symbols_total/covered、rows、skipped、source_label、is_demo、caveats）。force_demo 模式用确定性合成 PIT 财务（相同 pub_date 规则、每股 4 参数 + 季度结构），meta `is_demo=true`。真实构建实测 hs300_sample：13 季 / 30 只 / 356 行 / 0 跳过 / 约 246 秒。
- **财务因子**：`FACTOR_DEFS` 新增 `ep_ttm`（`eps_ttm/close`）、`bp`（`bps_est=(net_profit/roe_avg/total_share)` 仅 roe>0 且 net_profit>0 且 total_share>0；`bps_est/close`）、`roe_annual`（仅年报行 `stat_date` 以 `-12-31` 结尾的 `roe_avg`）、`np_yoy`（`yoy_ni`）；`requires_financials=True`，其余 6 个量价因子 False（定义后 `setdefault`）。`_financial_asof_matrix(financials, dates, symbols, value_column, annual_only)`：过滤有效值 → 按 (pub_date, stat_date) 排序、同 pub_date 取最后一条 → `reindex(dates, method="ffill")` → 未公告前保持 NaN（严格 PIT，无前视）。`compute_factor_frame(factor_id, matrices, financials=None)` 分发财务因子；`run_factor_analysis/run_factor_validation` 透传 `financial_rows`；`FactorLabService.run` 对财务因子 `load_financials`（`NotFoundError` 转 `ServiceError` 400），结果附 `financials{dataset_id,source_label,is_demo,symbols_covered,rows,built_at,caveats}`、`dataset.financial_dataset_id`，财务 caveats 前置 3 条；验证对财务因子同样跑 4 档调仓周期/样本内外/滚动前推。`StrategyLabService._run_factor_top` 对财务因子同样加载财务面板并前置 caveats。
- **前端**：`FactorLabPanel` 因子卡片 10 张（`requires_financials` 的卡片使用 `badge-warn` 并追加「· 需财务」）；`needsFinancials = selectedFactor.requires_financials`；选中财务因子时拉取 `financials/status` 并在 building 时 1.2 秒轮询；财务数据盒（idle：说明 + 构建按钮（`panelReady` 才可用，否则「请先构建研究数据集」）；building：进度条 + 进度/总数 + 说明；ready：`SourceBadge` + 覆盖股票（covered/total）、报告期数量与前 4 个季度、记录行数、构建时间 + 演示警示；error：错误 + 重试）；运行按钮状态：`!ready` → 请先构建数据集；`needsFinancials && !financialReady` → 请先构建 PIT 财务数据；`runFactor` 同样守卫；`useEffect([universe])` 重置财务状态；结果因子定义区新增「财务数据版本：`dataset_id` · source_label · 覆盖股票 · 行数 · 演示数据?」。`StrategyLabPanel` 因子下拉含 10 个因子，选择财务因子时显示黄色提示“请先到「因子检验」页签构建 PIT 财务数据”。
- **测试与实测**：pytest 44 项通过——`test_pit_financial_asof_unit`（合成 2 只股票 × 3 条公告：ep 在公告日前 NaN、公告日后按最近已公告值/收盘价；bp 按 netProfit/roe/shares 推导；roe_annual 不被季报覆盖；np_yoy 随新公告更新；`ep_ttm` 无财务表抛 `ServiceError`）；`test_pit_financial_factors_demo`（未构建财务 400 提示、无效/未建面板 universe 400、演示构建 ready、元数据覆盖数与季度、`ep_ttm` 带验证、`bp/roe_annual/np_yoy` 端点、策略 factor_top 使用 `roe_annual`、caveats 含 pub_date/公告日）；`test_factor_formulas_no_lookahead` 跳过财务因子、`test_research_dataset_and_factor_endpoint_demo` 因子列表更新为 10 个并断言 requires_financials 分组。真实 `hs300_sample` 财务构建 30 只/13 季/356 行/约 246 秒，4 因子实测：`ep_ttm` 24 期 IC 0.0368（t=0.913）多空成本后 -7.66%、holdout 最佳 60 日 OOS IC 0.033、滚动 OOS IC 0.034（t=0.554）多空 -11.57%；`bp` IC -0.0107（t=-0.273）多空 +10.49%、OOS 多空 +9.44%；`roe_annual` IC 0.0426（t=1.315）多空 -0.0%、OOS IC 0.0812 多空 +14.22%；`np_yoy` IC -0.0101（t=-0.185）多空 -1.71%、OOS IC -0.1013 多空 -25.04%；全部 |t|<1.96 不显著并展示抽样/财务/样本外警告。Electron 实测：因子卡片 10 张、选 `ep_ttm` 财务盒显示“财务数据已就绪 BaoStock（…pubDate…）覆盖 30/30 只、13 个季度、356 行”，运行后定义区显示“财务数据版本 fin:hs300_sample…”，IC 0.037（t=0.91 不显著）、验证面板与警告正常；切 `roe_annual` 重跑 IC 0.043（t=1.31 不显著）正常；无控制台错误/无 4xx/5xx。

### 3.31 事件研究（S3-007 大部分完成，D-034）
- **模块**：`backend/tradegame_backend/research/events.py`（`EventStudyService(datasets)` 挂 `AppServices.event_study`；`compute_event_study(panel, meta, event_type, financial_rows=None, financial_meta=None)` 与 `catalog()`）；API `GET /api/lab/events`、`POST /api/lab/events/study`（`EventStudyRequest{universe, event_type}`）。
- **事件类型**：`earnings`（需 PIT 财务：`pub_date` 去重按 symbol/pub_date/stat_date 取最后一条；事件日 = `bisect_right(dates, pub_date)` 的第一个严格晚于公告日的交易日；`report_type=年报/季报·中报`）、`limit_up` / `limit_down`（面板 `limit_up/limit_down` 为 True 的交易日）；没有满足边界的事件时返回 `n_events=0` 的完整空结构（不是错误）。缺 PIT 财务的财报事件 400 提示先构建；未知事件类型/未知股票池 400；数据集缺失 404。
- **计算**：`prepare_matrices(panel)` → `returns = close.pct_change().iloc[1:]`（后复权、停牌前值填充→收益 0）→ 市场收益 = 当日横截面等权均值 → `AR = returns - market`（首行补 0 以对齐日期）；`WINDOWS=[(-1,0),(0,1),(-2,2),(0,5),(1,5)]`，标签 `[-1, 0]` 等；`MAX_PRE=5, MAX_POST=10`，事件索引须满足 `idx-5 >= 0` 且 `idx+10 < n`，否则 `skipped_boundary += 1`；AR 切片非有限则 `skipped_missing += 1`；CAR = 窗口内 AR 之和（按相对日索引切片）；`_stats` 输出 `{n, mean, median, std, t_stat=mean/std×√n（std≤1e-12 时 None）, win_rate=P(CAR>0)}` 以及 `mean_car_bps=mean×10000`。时间线：事件 AR 矩阵（n×16）逐日平均 → `mean_ar / mean_ar_bps / cumulative_mean_ar / counts`，`relative_days=-5..10`。`by_year` 按事件日年份分组重算各窗统计；`by_group` 仅财报事件按 年报/季报·中报；`events_sample` 按事件日倒序最近 30 个（symbol/name/event_date/pub_date/report_type/yoy_ni/cars）。
- **输出**：`{event{id,name,requires_financials,description}, params{universe,event_type,max_pre,max_post,windows}, dataset{...摘要, financial_dataset_id?}, financials{...}|null, n_events, n_candidates, skipped_boundary, skipped_missing, relative_days, windows[{label,start,end,n,mean,median,std,t_stat,win_rate,mean_car_bps}], window_map{label:stats}, timeline{...}, by_year[{year,events,windows{label:stats}}], by_group[{group,events,windows{...}}], events_sample[...], caveats[], notes[], is_demo, generated_at}`。caveats 必含：描述性非因果/简化市场调整未估 Beta、同日多事件相关使 t 偏乐观、事件日边界跳过、财报只有日期无时刻（保守取 pub_date 之后首个交易日，可能错位）、涨停/跌停为近似标记且不可交易、**含事件日 0 的窗口机械包含涨跌停当日幅度，判断事件后走势应看 [+1,+5] 与时间线 +1 以后**、抽样/演示警示、“不构成投资建议”。
- **前端**：`src/components/lab/EventStudyPanel.tsx` 挂 `LabPage` 第 5 页签「事件研究」（实验档案顺延第 6，`LabPage` 页签类型六项；`.lab-tabs` 加 `flex-wrap: wrap`）；侧栏：股票池下拉（非演示模式隐藏 demo 池，默认已构建或 hs300_sample）、数据集状态盒（idle 提示去因子检验构建 / building / ready 区间+只数+抽样或演示 / error）、3 类事件卡片（财报带 yellow「需 PIT 财务」）、财报事件额外请求并显示 PIT 财务状态盒（idle 指引 / building / ready 覆盖股票+行数 / error）、事件窗口径说明、运行按钮（数据集未就绪/财报缺财务时禁用并切换文案）。结果区：meta + SourceBadge（数据源 + PIT 财务源）+ 演示/抽样警示 + 财务版本行；`n_events=0` 时 EmptyState（显示候选与边界跳过数）；5 张 `.event-stat-grid` CAR 卡（均值/中位数/t/胜率/n）；时间线 ECharts（均 AR 红正绿负柱 + 累计 CAR 蓝线，y 轴百分比）；分年度表（年度/事件数/CAR [-1,0]/[0,+1]/[0,+5]/[+1,+5]，每格均值+t+胜率）；分组对照表（年报 vs 季报/中报；无分组时显示涨跌停说明，提示含事件日 0 窗口机械幅度）；`<details>` 事件样本明细表（事件日/公告日/标的→`/market/<symbol>?tab=disclosures`/类型/归母净利同比/4 窗 CAR 红绿着色）；口径/notes 列表 + `GlossaryLink`（`event-study`/`lookahead-bias`/`survivorship-bias`/`provenance`）；CSS `.event-stat-grid`（5 列，≤1300px 3 列，≤900px 2 列）、`.event-table`（min-width 620px）、`.event-dataset-box`、`.event-window-hint`。
- **测试与实测**：pytest 46 项通过——`test_event_study_synthetic`（40 交易日 2 只合成股票：pub_date = 第 20 个交易日，股票 A 在事件日与次日各 +2%，市场为等权均值，精确验证 [0,+1]=0.02、[-1,0]=0.01、[+1,+5]=0.01、时间线索引 5/6 为 0.01、事件日严格晚于 pub_date、年报分组、caveats 含公告日/不构成投资建议；无财务报错；涨停同口径且 caveats 含“事件日 0”；跌停无事件返回 n=0 与空时间线）；`test_event_study_endpoint_demo`（catalog 3 类/5 窗；未建财务财报 400；未知股票池 400；未知事件 400；构建演示数据集+财务后财报事件 ≥10、5 窗 n=n_events、16 日时间线、年度与两组分组表、样本明细 event_date>pub_date、演示/公告日/不构成投资建议 caveats；涨跌停端点计数守恒与 caveats、financials=null）。真实实测 hs300_sample：财报 213 有效事件（319 候选/103 边界跳过），CAR [-1,0] +0.03%（t=0.11，胜率 46%）、[0,+1] +0.21%（t=1.00，胜率 52%）、[-2,+2] +0.14%（t=0.41）、[0,+5] +0.17%（t=0.38）、[+1,+5] -0.00%（t=-0.01，胜率 46%）；2025 104 个/2026 109 个；年报 37/季报·中报 176；涨停 75 个（含 0 窗口 +10.36%/+10.66%、[+1,+5] -0.55% t=-0.48 胜率 43%）；跌停 30 个（[-1,0] -9.28%、[0,+1] -9.17%、[+1,+5] -0.62% t=-0.40 胜率 50%）。Electron 实测 6 页签、财报事件 5 卡/2 年度行/2 分组行/30 明细/11 条说明/4 个词典链接、涨停 5 卡与事件样本说明、切回财报正常，无控制台错误与 4xx/5xx。

### 3.32 多因子合成与因子相关性（S3-002 扩展，D-035）
- **模块**：`backend/tradegame_backend/research/factors.py` 追加 `normalize_factor_frame(frame)`、`combine_factor_frames(frames, weights, min_periods)`、`run_composite_analysis(panel, meta, factor_ids, *, weights=None, rebalance_days=20, groups=5, cost_bps=10, risk_free_rate=0.02, include_validation=True, oos_fraction=0.4, folds=3, financial_rows=None)`、`compute_factor_correlation(panel, meta, factor_ids, *, financial_rows=None)`；`FactorLabService.run_composite(universe, factor_ids, ...)`、`FactorLabService.correlation(universe, factor_ids)`、`_load_financials_if_needed`、`_attach_financials`。API `POST /api/lab/factors/composite`（`FactorCompositeRequest`）、`POST /api/lab/factors/correlation`（`FactorCorrelationRequest`）、`POST /api/lab/experiments/composite`（`ExperimentCompositeRequest` → `ExperimentService.save_composite`）。
- **标准化与合成**：`normalize_factor_frame` 对每个交易日横截面做 `rank(axis=1, pct=True)` → 减行均值、除行总体标准差（ddof=0，标准差 ≤1e-12 时结果 NaN），缺失保留；`combine_factor_frames` 对每个因子取 z，`weighted_sum += z.fillna(0)*w`、`weight_sum += valid*w`、`valid_count += valid`，合成 = `weighted_sum / weight_sum`（`weight_sum > 1e-12`），再用 `valid_count >= min_periods` 掩码；`min_periods = max(1, n − n//3)`（2–3 因子→2，4–6 因子→4）；权重默认等权（1/n），自定义时要求长度一致且全部 >0，再归一。因子校验：未知/重复/少于 2 或多于 6 → 400；`validate_params` 校验调仓/分组/成本/无风险利率。合成因子定义：`id=composite`、`name=多因子合成（n 因子等权/自定义权重）`、`category=多因子`、`lookback=max(成分 lookback)`、`requires_financials=any`、formula 说明 rank→z→加权、caveats 含等权/缺失/继承成分 caveats（前 6 条）。合成后调用 `analyse_factor_values` 得到与单因子同构结果并加 `composite{components[{id,name,weight}], weights_mode, normalization, min_factors, missing_policy}`；`include_validation` 时对 4 个调仓周期逐一 `analyse_factor_values` 再 `build_validation`；`FactorLabService.run_composite` 对含财务因子的合成加载 PIT 财务（缺失 400）并附 `financials` 与 `dataset.financial_dataset_id`。`ExperimentService.save_composite` 调 `factor_lab.run_composite` 重算后落盘，kind=`factor`，record 附 `composite`，Markdown 类型行「多因子合成」、参数行列出成分及权重、复现请求为 `POST /api/lab/factors/composite`。
- **相关性**：对每个因子计算完整矩阵（同面板 reindex），逐交易日对每对 (a,b) 取双方有限值，`mask.sum() >= 5` 才统计；分别 rank 后 `np.corrcoef`，`std <= 1e-12` 跳过；非有限跳过；`corr_sum/corr_days` 累加，输出 `matrix[a][b] = round(sum/days, 3)` 或 `None`，对角 1.0；`pairs` 为 a<b 的 `{a,a_name,b,b_name,corr,days}`；`max_abs_corr`；`high_corr_pairs` 为 |corr| ≥ 0.7；附 `factors[{id,name,category,requires_financials}]`、`dates_count/start/end`、`dataset` 摘要、`financials`（含财务因子时）、`caveats`（横截面 Spearman 均值/≥5 只、0.7 阈值含义、非时间序列相关、随区间漂移、演示/抽样警示、“不构成投资建议”）、`notes`、`is_demo`、`generated_at`。校验：未知/重复/不足 2 或多于 10 → 400。
- **前端**：`FactorLabPanel` 顶部 `mode: 'single' | 'composite' | 'correlation'` 三段控件 `.factor-mode-seg`；`maxFactors = composite ? 6 : 10`；`selectedFactors` 默认 `['mom_60_5','rev_5']`，`toggleFactor` 上限禁用；`needsFinancials` 按当前模式计算（单因子看 `factorId`，其余看已选）；`[mode, factorId, selectedFactors, rebalance, groups, costBps]` 变化重置 `result/corrResult/runError/saveInfo`；`runFactor` 按模式分别 POST 三个端点；`saveExperiment` 按 `result.factor.id === 'composite'` 走 `/api/lab/experiments/composite` 并提交 `factors`；相关性结果组件直接内联于 `FactorLabPanel`：`.corr-stat-grid`（4 卡）、`.corr-matrix`（表头 `code` 因子 id、行首中文名 + id、`.corr-cell` + `corr-diag/corr-strong-pos/corr-mid-pos/corr-strong-neg/corr-mid-neg` 颜色类）、`.corr-pair-table`（按 |corr| 降序排序，有效日 `days / dates_count`，徽标 `高度重叠/中度相关/低相关`）、说明 + `GlossaryLink`；合成结果内部渲染 `.factor-composite-box`（标题显示标准化/权重模式/最少有效因子 + 说明 + `.factor-composite-chips` 成分权重）；定义区副标题用 `result.factor.name`。CSS 新增 `.factor-mode-seg`、`.factor-select-actions`、`.factor-card-list-compact`（max-height 290px 滚动）、`.factor-card-compact`（disabled 0.42 透明）、`.factor-check`、`.factor-composite-chips/chip`、`.corr-stat-grid`（≤1300px 两列）、`.corr-matrix`（min-width 720px）、`.corr-row-name/id`、`.corr-cell`（min-width 58px）、`.corr-diag` 与四个相关性颜色类、`.corr-pair-table`（min-width 620px）。词典新增 `factor-composite`（共 47 条）。
- **测试与实测**：pytest 48 项通过——`test_composite_factor_helpers`（3 股手算 rank-z 为 ±√1.5 / 0、行均值 0 总体标准差 1、同因子合成等于自身、反向合成抵消为 0、单缺失重归一并降级为 ±1、min_periods=2 屏蔽单有效因子、min_periods=1 + 零权重处理）；`test_factor_composite_and_correlation_demo`（未建财务时合成/相关性均 400；构建演示 PIT 财务后相关性 3 因子矩阵对称/对角 1/|ρ|≤1/3 对/日期/财务版本/caveats 含 Spearman/0.7/演示/不构成投资建议；重复/未知/单因子 422/400 校验；两因子合成 `composite` 定义/权重 0.5/min_factors 2/lookback 65/验证 4 网格+4 trials/无财务；三因子合成含 `ep_ttm` 权重 1/3、min_factors 2、财务版本、include_validation=false → validation=null、caveats 含公告日；错误校验；`POST /api/lab/experiments/composite` 生成 kind=factor 档案且 Markdown 含“多因子合成”与复现端点并可删除）。真实 `hs300_sample` 实测：10 因子相关性 495 日 max|ρ| 0.719（`vol_20 × turn_20`）、唯一高相关对，`ep_ttm × bp` 0.560、`turn_20 × amt_20` 0.498；`mom_60_5+rev_5` IC −0.030（t −0.60）/多空净 −10.33%/holdout 60 日 OOS IC −0.037、OOS 多空 −28.25%/滚动 OOS IC +0.042、+4.15%；`mom_60_5+rev_5+ep_ttm` IC −0.016（t −0.31）/多空净 −5.08%/holdout 20 日 OOS −0.061、−20.72%；`ep_ttm+bp+roe_annual` IC 0.039（t 0.92 不显著）/多空净 +1.80%/holdout 60 日 OOS +0.031、+13.08%/滚动 +0.021、+2.37% 并提示样本内外多空差异。Electron 实测三模式切换、相关性矩阵（4 卡、11 列头、10 行、10 对角、45 对明细、9 条说明）、3 因子合成（33.3% chips、财务版本、3 条验证警告、保存 `exp-20261220-024730-c6471a`），无控制台错误/无 4xx/5xx。

### 3.33 因子中性化与行业分类缓存（S3-002 扩展，D-036）
- **行业分类**：`providers.BaostockProvider.query_stock_industry(symbol)`（`_run_query(..., with_fields=True)` → `_row_dict`，字段 `updateDate,code,code_name,industry,industryClassification`）。`ResearchDatasetService.ensure_industry(universe) -> (industries: dict[symbol, industry], record)`：若 `data/research/industry_{universe}.json` 存在且 `industries` 非空直接返回；否则读取面板 symbols；演示（`meta.is_demo` 或 force_demo）按排序索引 `% 6` 赋 `演示行业-金融/电子/医药/食品饮料/电力设备/计算机`，`source=demo/is_demo=true`；真实逐只查询（单只失败记入 `missing`，不中断），全部失败抛 `ServiceError`；记录含 `source=baostock`、`source_label=BaoStock（证监会行业分类，查询日快照）`、`classification=证监会行业分类`、`details`、`fetched_at`、`caveats`（查询日快照非历史时点；当日 <2 只类别并入“其他”；至少 10 只才回归），原子写入（`.json.tmp` → replace）。`get_industry_record(universe)` 读缓存。面板构建 caveats 更新为“历史财务（PIT）与行业分类按需单独构建并缓存（行业为查询日快照，非历史时点分类）”。
- **市值暴露** `build_size_exposure(matrices)`：`mcap = amount * 100 / turn`（`turn>0` 且 `mcap>0`，否则 NaN）→ `ffill()` → `log` → `rolling(20, min_periods=1).mean()`（仅用 ≤T 数据）。
- **中性化** `neutralize_factor_frame(frame, dims, *, size_exposure=None, industry_labels=None)`：`dims = normalize_neutralize_dims(dims)`（去重、规范顺序 `size`→`industry`、未知维度抛 `ServiceError`）；空 dims 返回副本；缺 size/industry 输入抛 `ServiceError`；逐日：`valid = isfinite(y)`（+ size 有限、+ 行业标签缺失记“未分类”），`valid.sum() < NEUTRALIZE_MIN_STOCKS(10)` 跳过；`y_rank = rank(pct=True)` → z（`std(ddof=0)`≤1e-12 跳过）；`X` 列：截距、[size 截面 z（std≤1e-12 取 0 列）]、[行业：当日计数 <2 的原始类别映射为“其他”，按（-计数, 名称）排序，第一个为基准，其余生成 0/1 列且非恒定才加入]；`design.shape[0] <= design.shape[1] + 1` 跳过；`beta = lstsq(X, y_z)`，`resid = y_z - X@beta`，`r_std≤1e-12` 跳过；`result[row, idx] = (resid - resid.mean())/r_std`；输出 DataFrame 与原 index/columns 相同，其余 NaN。
- **装饰** `decorate_factor_for_neutralization(factor, dims)`：无 dims 设 `neutralize=[]`、`neutralize_label=None`；否则 `name = f"{name} · {label}"`（`label` 为 `市值/行业/市值+行业` + `中性化`），`neutralize=dims`、`neutralize_label=label`，caveats 前置 1–3 条：总口径（rank→z、OLS 含截距、`NEUTRALIZE_MIN_STOCKS`、不足置空）、市值近似（成交额÷换手率、log 20 日尾随均值、前值填充误差）、行业快照（BaoStock query_stock_industry 查询日、证监会行业大类、非历史时点、行业变更偏差），再接原 factor caveats。
- **接入**：`run_factor_analysis(..., neutralize=None, industry_map=None)` 与 `run_factor_validation(...)`：计算因子帧后若 dims 非空中性化并装饰 factor，再调用 `analyse_factor_values`（主结果 `result["params"]["neutralize"] = dims`）；`run_composite_analysis(..., neutralize=None, industry_map=None)`：合成帧 `analysis_frame`，dims 非空 → `neutralize_factor_frame(composite, ...)`（全 NaN 抛 `ServiceError("中性化后没有有效因子值…")`）、`composite_def = decorate_factor_for_neutralization(composite_def, dims)`，主分析、`result["params"]["neutralize"]`、holdout/walk-forward 全部用 `analysis_frame` + `composite_def`；无 dims 时 `composite_def` 也写 `neutralize=[]/neutralize_label=None`。`analyse_factor_values`：`factor.get("neutralize")` 非空时把分组 caveat 改为“分组为等权组合，已做 X 中性化（每日横截面 OLS 取残差）；中性化只剔除对应暴露，不保证因子有效，组内股票数较少时单期收益噪声大。”`FactorLabService._industry_map_if_needed(universe, dims)`：仅含 industry 时调用 `datasets.ensure_industry`；`run(..., neutralize=None)`、`run_composite(..., neutralize=None)` 作为最后一个位置参数（兼容旧位置调用），并透传给验证；`overview()` 增 `neutralize_options`（4 项）与方法论“可选中性化”一条。
- **Schema/API**：`FactorTestRequest`、`FactorCompositeRequest` 新增 `neutralize: list[str] = Field(default_factory=list, max_length=2)`（`ExperimentFactorRequest`/`ExperimentCompositeRequest` 继承）；`POST /api/lab/factors/test` 与 `/composite` 在末尾传 `payload.neutralize`；`POST /api/lab/experiments/factor` 与 `/composite` 传 `payload.neutralize`（`save_factor`/`save_composite` 签名在 `walk_forward_folds` 之后、`title` 之前插入 `neutralize`，调用 `factor_lab.run/run_composite` 传第 10 个位置参数）；`request.neutralize`、`_factor_summary` 增 `neutralize`、`_render_factor_markdown` 在参数与备注之间插入 `- 中性化：{neutralize_label}` 行。
- **前端**：`FactorLabPanel` 增 `NEUTRALIZE_OPTIONS`（不中性化 `[]` / 市值 `['size']` / 行业 `['industry']` / 市值+行业 `['size','industry']`）、`neutralizeKey()` 排序键、`neutralize` 状态（默认 `[]`）；reset effect 依赖含 `neutralize`；`runFactor` 的 test/composite payload 带 `neutralize`（correlation 不带）；`saveExperiment` 用 `result.params.neutralize ?? neutralize` 作为 `savedNeutralize`；侧栏 `mode !== 'correlation'` 时在调仓周期之前渲染“中性化（可选）”分段 + 动态 footnote（不中性化/市值/含行业说明，含“首次使用约需数秒至 1 分钟下载并缓存”）；合成结果 `.factor-composite-box` 副标题追加“合成后已做 {neutralize_label}（残差作为合成得分）”；单因子/合成定义框 `.factor-def-box` 增「中性化：{label}（…口径与局限见下方）」段落；底部 glossary 链接增 `neutralize`。`src/types.ts`：`FactorLabOverview.neutralize_options?`、`FactorTestResponse.factor.neutralize?/neutralize_label?`、`params.neutralize?`。词典新增 `neutralize`「中性化（市值 / 行业）」（48 条），`factor` 词条 caveat 改为“可选中性化只剔除对应线性暴露…”。
- **测试与实测**：pytest 49 项通过——新增 `test_factor_neutralization_unit`（24 股 × 6 日合成：空 dims 透传；size 中性化每日均值 0/总体 std 1/与 size 相关系数 <1e-8、原始相关 >0.7；industry 中性化总均值 0、非基准类 B/C/“其他”残差和 <1e-8（最大类 A 为基准不约束）；size+industry 均值 0 且与 size 正交；可用股票 9 只全 NaN；`normalize_neutralize_dims(["industry","size","size"]) == ["size","industry"]`、未知维度/缺暴露抛 `ServiceError`；装饰器名称后缀、caveats 含证监会/流通市值并保留原 caveat；`build_size_exposure` 手算 `log(1e10)`、d2 零换手前值填充 `log(1e10)`、s01 两日均值 `(log(2e10)+log(1e10))/2`）；`test_factor_composite_and_correlation_demo` 增 `neutralize: ["size"]` 单因子（名称后缀/params/caveats、include_validation=false）与 `["industry","size"]`（规范顺序、触发 `industry_demo.json` 生成、is_demo/≥10 只、caveats 含证监会）、合成 `["industry"]`、重复维度 200、未知维度 400、>2 项 422、合成档案含 `neutralize: ["size"]`/summary/`中性化：市值中性化`；`test_research_dataset_and_factor_endpoint_demo` params 断言加 `neutralize: []`。真实 `hs300_sample`：行业 30/30、16 个行业大类、首次约 5–7 秒；`rev_5` 不中性化 IC 0.118（t 1.75）多空净 +26.15% → 市值 0.108（1.59）+16.14% / 行业 0.056（1.20）+13.87% / 双中性 0.053（1.19）+12.22%，双中性 holdout 60 日 OOS IC −0.125 / −25.12%、滚动 +0.026 / +3.06%（6 警告）；`vol_20` 双中性后 IC 0.071（t 1.42）多空 +25.52%、holdout 60 日 OOS +0.264 / +80.77%、滚动 +0.083 / +24.35%（3 警告，样本内仍不显著）；`ep_ttm` 双中性 IC 0.057（t 1.35）+14.11% 但 holdout OOS −0.047 / −16.91%（6 警告）；合成 `ep+bp+roe` 双中性 IC 0.066（t 1.50）+28.98% 但 holdout 20 日 OOS −0.012 / −21.98%（6 警告）。Electron 实测四选项、合成（市值+行业）标题“多因子合成（2 因子等权）· 市值+行业中性化”与副标题、单因子 5 日反转双中性结果（IC 0.053/t 1.19/多空 +12.22%）与 6 条验证警告、caveat 更新为“已做市值+行业中性化…”、9 个词典链接；保存档案 `exp-20261220-030144-24481c`（MD 含“中性化：市值+行业中性化”行）；无控制台错误/无 4xx/5xx。

### 3.34 策略级滚动前推：ETF 动量轮动（S3-004 策略部分 / S3-008，D-037）
- **入口与参数**：`strategies.StrategyLabService.run(..., include_validation=True, walk_forward_folds=3)`；`_run_etf_momentum(..., include_validation=True, walk_forward_folds=3, min_start_idx=None)`：`start_idx = max(lookback, min_start_idx or 0)`；基准期收益 `bench_returns` 计算后写入每期 `log[i]["benchmark_return"]`；`result["validation"]` 仅在 `include_validation and min_start_idx is None` 时调用 `_etf_momentum_walk_forward(etfs, rebalance_days, cost_bps, benchmark, years, folds)`；`run()` 校验 folds 2–4（`ServiceError`）并在 factor_top/rebalance 结果中写入 `validation{available:false, message, grid:{}, warnings:[], notes:[]}`。
- **算法**（`_etf_momentum_walk_forward`）：`looks = LOOKBACK_OPTIONS=[20,60,120]`、`holds = sorted({1,2,3} ∩ ≤min(5,len(etfs))])`、combos = looks × holds、`common_start = max(looks)`；逐组合调用内部 `_run_etf_momentum(..., include_validation=False, min_start_idx=common_start)`，`ServiceError` 记入 `skipped_combos`；可用组合 <2 或参考组合 `n_periods < max(6, folds+3)` → unavailable。`initial = max(3, n // (folds+1))`（若 `initial >= n - folds` 则 `initial = max(3, n - folds)`，仍不足则 unavailable）；`chunks = np.array_split(range(initial, n), folds)`。每折：`train_n = chunk[0]`；对各组取 `periods[:train_n]` 的 `net_return` 调 `_period_metrics(..., periods_per_year=252/rebalance, rf=0)` 得 `annualized_return` 作为 selection score，键 `(score, -lookback, -hold_top)` 取最大；以选中组合在 `chunk` 上计算 `oos_metrics`/`oos_benchmark_metrics`；串联 `oos_net/oos_gross/oos_bench` 与 `oos_exit_dates`。汇总 `oos_summary`、`equity/_cumulative`、`benchmark_equity`、`drawdown/_drawdown`；`grid_results`（全部组合在共同起点上的全样本指标 + `is_full_sample_best`）；`full_sample_best` 为全样本成本后年化最高的组合在全部 OOS 索引上的指标；`warnings` 6 类 + `notes` 5 条。
- **API/档案**：`StrategyRunRequest` 与 `ExperimentStrategyRequest` 增 `include_validation: bool = True`、`walk_forward_folds: int = Field(3, ge=2, le=4)`；`api.lab_strategies_run` / `lab_experiment_strategy` 末尾传这两项；`ExperimentService.save_strategy(..., include_validation=True, walk_forward_folds=3, title=None, note=None)` 更新请求字段并传 `strategy_lab.run`；`_strategy_validation_summary`（available/message 或 folds/total_attempts/selection_metric/oos 指标/full_sample_best/chosen_params/warnings）写入 `_strategy_summary()["validation"]`；`_render_strategy_markdown` 在成本敏感性之后、调仓期明细之前渲染「## 策略级滚动前推（参数选择）」（网格/样本外/全样本最佳 bullet、逐折表、`### 参数选择警告`）。
- **前端**：`src/types.ts` 新增 `StrategyValidation` 与 `StrategyRunResponse.validation?`；`StrategyLabPanel.tsx` 增 `validationEquityOption`（equity_dates/equity vs benchmark_equity，策略蓝实线/基准灰虚线）；`readings` 在 `validation.available && oos_summary` 时增加「策略级滚动前推」读数（OOS 年化/基准/夏普/回撤，tone 由年化>0 且超额>0 决定），否则保留「样本与局限」并附 `validation.message`；结果区在成本敏感性 `</section>` 后、调仓期明细 `<details>` 前插入 `.strategy-validation-panel`：不可用显示原因；可用显示警告列表（`.factor-validation-warnings`）、`.factor-stat-grid.strategy-oos-grid` 3 卡（OOS·成本后、基准买入持有、全样本最佳参数后视对照）、参数台账脚注、OOS 净值 EChart、逐折表 `.factor-fold-table`（选中参数徽标）、参数网格表 `.factor-trial-table`（`factor-best-row` 高亮 + `全样本最佳` 徽标）、notes、GlossaryLink（`walk-forward`/`turnover-cost`）。未新增 CSS 类（复用既有 factor-* 样式）。
- **测试与实测**：pytest 51 项通过——`test_strategy_walk_forward_selection_unit`（FakeMomentum 返回 12 期受控收益：20/1 前 6 期 +2% 后 6 期 −5%，60/2 前 6 期 −1% 后 6 期 +3%，其余 0；folds=3 → 初始 3 期、折训练期 [3,6,9]、选中参数 (20/1),(20/1),(60/2)、全样本最佳 (60/2)、OOS total = 1.02³×0.95³×1.03³−1、唯一最佳行、警告文本、equity 长度 10、folds=4 + 2 只 ETF → hold_top [1,2]）；`test_strategy_walk_forward_endpoint_demo`（rebalance unavailable；ETF 2y demo：grid 9/27 次/folds 3、periods 含 benchmark_return、折 train_periods 单调、OOS periods 守恒、equity 长度 = periods+1、网格唯一最佳、include_validation=false → null、folds 1/5 → 422、保存档案 request/summary.validation/Markdown 并删除）；真实 4 ETF 2y（沪深300/红利/国债/黄金）：基准 +8.03%，OOS +18.48%（基准 −8.70%），三折均选 20/1，全样本最佳 20/1 +27.89% vs 同批 OOS +18.48%；1y 版本 OOS −24.78% vs 基准 −35.37%。Electron 实测（默认 4 ETF 含创业板 2y）：再平衡 unavailable 提示、ETF 验证面板（3 折、OOS −19.49% vs 基准 −8.70%、全样本最佳 20/2 +20.38% vs 同批 OOS −3.21%、9 行网格、警告、净值图 canvas、自动读数）、保存 `exp-20261220-031221-0d7d95`；无控制台错误/4xx。

### 3.35 定期定额定投 DCA 策略（S3-003 扩展，D-038）
- **入口**：`strategies.STRATEGIES` 新增 `dca`；`StrategyLabService.run(..., dca_symbol="sh.510300")` 分派 `_run_dca(symbol, interval=rebalance_days, cost_bps, years)`；`money_weighted_annualized(purchase_dates, purchase_amounts, final_date, final_value)` 二分法 XIRR（`[-0.999999, 10]`，200 次迭代，天/365.25）；`StrategyRunRequest` 增 `dca_symbol`；`api.lab_strategies_run` / `lab_experiment_strategy` 与 `ExperimentService.save_strategy(..., dca_symbol="sh.510300", title=None, note=None)` 透传并写入 `request.dca_symbol`。
- **计算**：`_load_etf_bars([symbol], years)` → 单列 `open/close`；`schedule = [idx for idx in range(first_idx, n_dates, interval) if valid[idx] and idx < n_dates-1]`（<2 期报 400）；`simulate(cost_value)`：每期 `fee = 1 × cost/10000`，`units += (1−fee)/open`，`invested += 1`，`cost_total += fee`；`final_value = units × close_end`，`profit`，`return_on_invested = profit/invested`，`irr = money_weighted_annualized(buy_dates, [1]*n, end_date, final_value)`；一次性对照 `lump_units = invested*(1−rate)/open_first`，`lump_final`、`lump_roi`、`lump_annualized = (lump_final/invested)^(1/span_years)−1`，`span_years = (end−first_buy).days/365.25`；`cost_rows` 对 0/5/10/20/30/50∪base 各 simulate 一次（行含 DCA 字段 + 通用 `total_return/annualized_return/annualized_vol=None/sharpe=None/max_drawdown=None`）；`dca_points` 按从首次定投日到期末的每个交易日滚动 units/invested → `market_value = units_running × close`；`dca` 汇总（含 `underlying_total_return/underlying_annualized_return/underlying_max_drawdown` 用收盘价峰值回撤、`zero_cost_*`、`lump_sum_*`、`span_years`）；通用 `metrics/benchmark_metrics` 映射（`total_return`=定投 ROI / 一次性 ROI，`annualized_return`=IRR / 一次性年化，`max_drawdown`=底层回撤，`periods`=期数）；`validation` 固定 unavailable 说明；`caveats` 5 条 + `notes` 3 条。
- **档案**：`_strategy_summary` 写入 `dca`（有则）；`_render_strategy_markdown` 对 `dca` 分派 `_render_dca_markdown`（头部参数/数据版本/样本、`## 定投摘要` 定投 vs 一次性对照表、`## 成本敏感性（每次买入按单边 bps 计费）`、`## 定投买入明细`、`## 局限与注意事项`、`## 复现` 仍为 `POST /api/lab/strategies/run` 与 request JSON）。
- **前端**：`types.ts` 增 `StrategyDcaMetrics`、`StrategyDcaPoint`、`StrategyRunResponse.dca/dca_points/params.dca_symbol{_name}`、`StrategyCostRow` 的 `final_value/profit/return_on_invested/irr_annualized/cost_total/lump_sum_annualized?`、`StrategyPeriodRow` 的 `price/amount/fee/units/cumulative_units/cumulative_invested/asset_return_to_end?`。`StrategyLabPanel`：`dcaSymbol` 状态（默认 `sh.510300`，reset 依赖含 dcaSymbol）；`buildPayload` dca 分支 `{strategy:'dca', dca_symbol, rebalance_days, cost_bps, years}`；侧栏 dca 块（定投标的下拉 aria-label=定投标的、定投频率 每周/每两周/每月/每季 复用 `rebalanceDays`、年限段 aria-label=定投年限 复用 `years`、footnote 说明每期 1 单位与无滚动前推）；共享“调仓周期”块对 dca 隐藏；成本标题对 dca 改“单边交易成本（bps，每次买入计费）”；通用结果区条件改为 `result.strategy.id !== 'dca'`，新增 `DcaResultView`（props: result/saveTitle/setSaveTitle/saveNote/setSaveNote/saving/saveError/saveInfo/onSave）：meta + SourceBadge + demo 警示、6 张 `.factor-stat-grid` 卡（累计投入/期末市值浮盈/投入回报率 vs 一次性/IRR 年化 vs 一次性/成本影响/底层 ETF）、ECharts（累计投入虚线阶梯橙 `#f59e0b` + 账户市值蓝 `#38bdf8`）、成本敏感性表（`.factor-year-table`，当前行 `.factor-best-row` + 徽标，列：成本/期末市值/浮动盈亏/投入回报率/IRR/累计费用/一次性年化）、`<details>` 定投买入明细（8 列）、不可用滚动前推说明块、保存面板、局限/notes、词典链接（`turnover-cost`/`range-stats`/`provenance`/`sharpe-calmar`）与教程链接、数据版本脚注。
- **测试与实测**：pytest 53 项通过——`test_dca_money_weighted_unit`（XIRR 手算：单笔 −100→+110 约 10%、两笔 −100/−100→+231（`100x²+100x−231=0 → x=1.1`）约 10%、−100→+90 约 −10%、空输入/终值 0 → None）；`test_strategy_dca_demo`（策略列表、演示 2y DCA 结构/成本单调/points 末点/买入明细/validation/caveats/data_version、非法标的与间隔 400、档案 summary.dca/request/Markdown 并删除）；`test_strategy_lab_demo` 策略列表断言更新为 4 个。真实 `hs300_sample` 之外（ETF 真实数据）实测：沪深300ETF 2y 月度 25 期 期末 23.8126 / ROI −4.75% / IRR −4.56% / 一次性 +6.93%（年化 +3.34%）/ 底层 +7.04% mdd −22.24% / 50 bps IRR −4.93%；黄金ETF 2y 月度 期末 23.4654 / ROI −6.14% / IRR −5.90% / 一次性 +28.47%（年化 +13.05%）/ 底层 +28.60% mdd −39.78%；沪深300 频率对照 weekly 100 期 IRR −4.71%、biweekly 50 期 −4.68%、monthly 25 期 −4.56%、quarterly 9 期 −3.88%。Electron 实测 DCA 侧栏与两标的运行结果、成本表当前行、25 行买入明细、8 条 notes、4 个词典链接、保存 `exp-20261220-032121-bee909`（黄金 ETF 月度定投），无控制台错误/4xx。

### 3.36 多因子合成：自定义权重与顺序正交化（S3-002 扩展，D-039）
- **自定义权重**：`FactorCompositeRequest` 增 `weights: list[float] | None = Field(default=None, max_length=6)`、`orthogonalize: bool = False`；`FactorLabService.run_composite(..., neutralize=None, weights=None, orthogonalize=False)` 位置参数追加并透传 `run_composite_analysis(..., weights=weights, orthogonalize=bool(orthogonalize))`；既有校验：`weights` 长度 ≠ 因子数 → 400，非正/非有限 → 400；归一化 `norm_weights`；`composite.raw_weights = [float(item) for item in raw_weights]` 记录未归一化原始输入（等权时为全 1），用于档案精确重放；`composite.weights_mode = "custom"` 时名称「多因子合成（n 因子自定义权重）」。
- **顺序正交化**：`orthogonalize_factor_frames(frames, *, min_stocks=NEUTRALIZE_MIN_STOCKS)`（位于 `normalize_factor_frame` 之后）：`z_frames = [normalize_factor_frame(f) for f in frames]`；第 0 个直接保留；第 i 个逐日：`valid = isfinite(y)`，遍历前序 orth 行，若该行全 NaN 跳过基向量，否则加入 bases 并 `valid &= isfinite(base)`；`valid.sum() < max(min_stocks, len(bases)+3)` 跳过该日；对 `pos` 上 `y` 做 `[1, base_1..base_k]` 的 `lstsq`，`resid = y - Xβ`，`r_std<=1e-12` 跳过；输出 `(resid−mean)/r_std`，其余 NaN。`run_composite_analysis`：`if orthogonalize: frames = orthogonalize_factor_frames(frames, min_stocks=NEUTRALIZE_MIN_STOCKS)` 后再 `combine_factor_frames`；`composite_def` 增 `orthogonalize` 字段、`formula`/`summary` 改述、caveats 前置正交化说明（顺序影响、仅线性、不保证独立/提升）；`result["composite"]` 增 `orthogonalize`、`orthogonalize_order`（开启时为 `cleaned` 顺序，否则 `[]`）。
- **API/档案**：`api.lab_factors_composite` 末尾传 `payload.weights, payload.orthogonalize`；`ExperimentService.save_composite(..., neutralize=None, weights=None, orthogonalize=False, title=None, note=None)` → `run_composite(..., 12 个位置参数)`；`request` 增 `weights`（None 或 list）与 `orthogonalize`；`_factor_summary` 增 `orthogonalize`、`composite`（含 `raw_weights`/`orthogonalize`/`orthogonalize_order`）；`_render_factor_markdown` 参数行追加“已按顺序正交化（a → b）/未正交化”。`api.lab_experiment_composite` 透传 `weights`/`orthogonalize`。
- **前端**：`FactorLabPanel` 状态 `factorWeights: Record<string, number>`、`orthogonalize: boolean`；派生 `compositeWeightValues = selectedFactors.map(id => factorWeights[id] ?? 1)`、`compositeWeightsEqual`、`compositeWeightSum`、`weightsKey`（加入 reset effect 依赖）；多选因子块后新增权重/正交化块（`.composite-weight-row` 行：顺序号/因子名/`input[type=number]`（min 0.1 step 0.1，aria-label `{因子名} 权重`，非正回退 1）/归一化百分比；「恢复等权」清空 `factorWeights`；label 显示“当前 等权/自定义”；「正交化」seg `aria-label="正交化"` 两项：不正交化/顺序正交化 + 说明）；`runFactor` composite payload 增 `weights: compositeWeightsEqual ? undefined : compositeWeightValues`、`orthogonalize`；`saveExperiment` composite payload 用 `result.composite.raw_weights ?? components.map(weight)`（仅 custom）与 `Boolean(result.composite.orthogonalize)`；结果 `.factor-composite-box` 标题加 `；顺序正交化/未正交化`，副标题按开启/关闭显示正交化顺序或“未做正交化”；词典 `factor-composite` 更新自定义权重与正交化说明。`types.ts`：`FactorTestResponse.composite.{raw_weights?,orthogonalize?,orthogonalize_order?}`、`params.{weights?,orthogonalize?}`。CSS 新增 `.composite-weight-list/-row/-index/-name/-input/-share`、`.composite-weight-actions`、`.composite-orth-label`。
- **测试与实测**：pytest 54 项通过——新增 `test_composite_orthogonalize_unit`（手算：正交化后第二因子与第一因子 corr 与点积 <1e-8、均值 0/std 1；部分缺失只在共同有效股票上残差化；首因子整日 NaN 跳过基向量保持第二因子原标准化；可用股票 <10 整行 NaN；空列表）；扩展 `test_factor_composite_and_correlation_demo`（自定义权重 [1,3] → 0.25/0.75、raw_weights、custom 名称后缀、orthogonalize 标记/顺序/公式/caveats/validation None；加权正交合成档案保存后 summary.ic_mean/ls_net_annualized 与直接运行完全一致、raw_weights [1,3]、Markdown“已按顺序正交化”；长度不符/0/负数 → 400）。真实 `hs300_sample` 实测：`vol_20+turn_20` 等权 IC 0.0353（t 0.42）多空净 −13.71%；顺序正交化 IC 0.0338（t 0.41）−3.65%；1:2 IC 0.0330（t 0.40）−11.46%；1:2+正交化 IC 0.0133（t 0.18）−16.50%（回撤 −53.21%）、holdout 10 日 OOS IC 0.022 / 多空 +23.97%、滚动 −0.009 / −12.18%；2:1 IC 0.0549（t 0.66）−6.64%、OOS +0.360 / +89.66%。`ep+bp+roe` 等权 IC 0.0388（t 0.92）+1.80% → 正交化 IC 0.0196（t 0.47）−1.23%、OOS −0.017/−14.50%；正交化+市值行业中性化 IC 0.0567（t 1.40）+29.79% 但 holdout OOS −0.114/−10.54%。Electron 实测：权重 1:2（33.3%/66.7%）、顺序正交化、结果标题“多因子合成（2 因子自定义权重）”、合成盒“自定义权重；顺序正交化”“已按选择顺序做横截面 OLS 正交化：vol_20 → turn_20”、IC 0.013/t 0.18/多空 −16.50%、4 警告；保存 `exp-20261220-033141-3c27ab`（raw_weights [1,2] 重算一致），无控制台错误/4xx。

### 3.37 规则化网格交易策略（S3-003 扩展，D-040）
- **入口**：`strategies.STRATEGIES` 新增 `grid`；`StrategyLabService.run(..., dca_symbol, grid_symbol="sh.510300", grid_step_pct=5.0, grid_levels=8, base_fraction=0.5)` 分派 `_run_grid(symbol, step_pct, levels, base_fraction, cost_bps, years)`；`grid_band(price, reference, step_pct, levels)`：`floor((price/reference − 1)/(step_pct/100) + 1e-9)` 截断 `[−levels, levels]`；`StrategyRunRequest`/`ExperimentStrategyRequest` 增 `grid_symbol`、`grid_step_pct`（2–20）、`grid_levels`（3–15）、`base_fraction`（0.2–0.8）；API 与 `save_strategy` 透传并写 request。
- **模拟**：`_load_etf_bars([symbol], years)`，要求 ≥60 个有效交易日；`reference = open[first_idx]`；有效日不足 60 抛 `ServiceError`；`simulate(cost_value)`：`base_units = base×(1−rate)/reference`、`buy_lot_cash = (1−base)/levels`、`sell_lot_units = base_units/levels`、`cash = 1−base`、`fees = base×rate`、`traded_notional = base`、`pos_band = 0`；自 `first_idx+1` 起每日以一个开盘价计算 `target_band`：`target_band > pos_band` 且 `units ≥ sell_lot_units×0.999` 且 `pos_band < levels` → 卖 1 份 `sell_lot_units`（按开盘价、扣费，记录 trade，`pos_band += 1`），否则 `pos_band = target_band`；`target_band < pos_band` 且 `cash ≥ buy_lot_cash×0.999` 且 `pos_band > −levels` → 买 1 份 `(buy_lot_cash−fee)/price`（`cash −= buy_lot_cash`，`pos_band −= 1`），否则 `pos_band = target_band`；收盘 `equity = units×close + cash`，统计收盘价高于上界/低于下界天数；日收益 `daily` 从初始 1.0 开始连乘归一到 `_period_metrics(daily, 252, rf)`；基准 `bench_units = (1−rate)/reference`，`bench_values = bench_units×close`，同样日收益。`cost_sensitivity` 对 0/5/10/20/30/50∪base 各 simulate，行含 `trade_count`、`final_value`；`gross_annualized_return` = 零成本年化；`average_turnover = traded_notional/span_years`；`cost_drag_total` = 零成本累计收益 − 当前成本累计收益；`validation{available:false,message}`；`grid` 摘要与 `grid_trades`；`periods = grid_trades`；`data.data_version = grid:{symbol}|step{step}|levels{n}|base{int(base*100)}|{start}~{end}|qfq`。
- **档案**：`_strategy_summary` 增 `grid`；`_render_grid_markdown`（「策略 vs 基准（每日收盘盯市）」「成本敏感性」「网格成交明细（每日开盘价执行，每日最多 1 格）」「局限与注意事项」「复现」）；`_render_strategy_markdown` 对 grid 分派。
- **前端**：`types.ts` 增 `StrategyGridSummary`、`StrategyGridTrade`、`StrategyCostRow.{win_rate?,trade_count?,final_value?}`、`StrategyPeriodRow` grid 可选字段（`side/units_after/cash_after/band_before/band_after/notional`）、`StrategyRunResponse.{grid?,grid_trades?,params.grid_*}`。`StrategyLabPanel`：状态 `gridSymbol='sh.510300'`、`gridStep=5`、`gridLevels=8`、`baseFraction=0.5`（reset 依赖含 4 者）；`buildPayload` grid 分支 `{strategy:'grid', grid_symbol, grid_step_pct, grid_levels, base_fraction, cost_bps, years}`；侧栏 grid 块（标的下拉 aria-label=网格标的；网格步长 3/5/8/10% aria-label=网格步长；上下格数 5/8/10/12 aria-label=网格格数；底仓比例 30%/50% aria-label=底仓比例；年限 aria-label=网格年限；footnote 模型说明）；通用调仓周期块对 dca/grid 隐藏；结果分支 `result.strategy.id === 'grid'` → `GridResultView`，通用结果区条件 `!== 'dca' && !== 'grid'`；`GridResultView`：meta + SourceBadge + 演示警示、6 卡、每日盯市净值 vs 基准 ECharts、成本敏感性表（成本/累计/年化/波动/夏普/回撤/成交笔数/期末净值，当前行高亮）、`<details>` 成交明细（日期/方向徽标/成交价/份额/金额/费用/成交后份额/现金/网格带前后）、不可用滚动前推说明、保存面板、局限/notes、词典链接（新增 `grid-trading`「网格交易（规则化网格）」共 49 条）与教程链接、数据版本脚注。
- **测试与实测**：pytest 56 项通过——`test_grid_engine_synthetic`（grid_band 边界与浮点；假 60 日行情精确 8 笔成交、跳空 2 格次日补卖、份额/现金手算、成本行单调、validation 不可用）；`test_strategy_grid_demo`（5 策略列表、demo 2y 端点结构/计数守恒/成本单调/交易行/非法标的 400 与参数 422/档案 summary.grid 与 Markdown 并删除）；`test_strategy_lab_demo` 与 `test_strategy_dca_demo` 列表断言更新为 5 个。真实 `hs300_sample` 之外真实 ETF 数据：沪深300ETF 2y 5%/8/50%：89 笔（45 买/44 卖）、网格累计 +9.57%/年化 +4.73%/波动 5.32%/夏普 0.89/回撤 −5.57%，基准累计 +6.93%/年化 +3.45%/波动 16.48%/回撤 −22.24%，超额 +1.28%，零成本 +5.05%、0→50 bps 5.05/4.89/4.73/4.41/4.09/3.45；3%/10/50% 134 笔年化 3.56%、10%/6/50% 56 笔 5.09%、5%/8/30% 76 笔 4.05%（回撤 −20.77%）；黄金ETF 5%/8/50%：40 笔年化 +5.30% vs 基准 +13.52%（超额 −8.22%，越上界 263 天、期末仓位 16%）；1y 5%/8/50% 年化 −3.88% vs 基准 −9.89%（超额 +6.01%）。Electron 实测 5 张策略卡、网格侧栏默认 5%/8 格/50% 底仓/2 年、结果 6 卡（+4.73%/+1.28%/5.32% 波动/−5.57% 回撤/89 笔/仓位 22%）、净值图、6 行成本表高亮（+9.57%/+4.73%/89/1.0957）、89 行成交明细、8 条说明、5 个词典链接、保存 `exp-20261220-033916-cb042e`，无控制台错误/无 4xx。

### 3.38 事件研究实验档案（S3-007 / S3-006 补全，D-041）
- **后端**：`ExperimentService.__init__(settings, factor_lab, lab, strategy_lab=None, event_study=None)`（`services.py` 传 `self.event_study`）。`_event_summary(result)` → `{event_id, event_name, universe, universe_label, size_basis, start, end, is_demo, n_events, n_candidates, skipped_boundary, windows[{label,n,mean,t_stat,win_rate}], by_group[组名], financial_dataset_id}`。`save_event(universe, event_type="earnings", title=None, note=None)`：`result = event_study.run(universe, event_type)`；`record = {id, kind:"event", title(≤80 或「事件研究：{事件名} · {universe_label}」), created_at, note, request:{universe, event_type}, data_version=dataset.dataset_id, data_source=dataset.source_label, is_demo, summary, result}`；`_store` 原子写 JSON+MD。`list(kind)` 允许集合 `{"factor","attribution","strategy","event"}`，否则 `ServiceError("kind 仅支持 factor、attribution、strategy 或 event")`。`_render_event_markdown`：头部（类型/生成时间/事件类型 name+id/数据集版本与来源/样本区间·股票数·size_basis/有效事件·候选·skipped_boundary·skipped_missing/PIT 财务版本行/备注）；「## 事件窗统计（CAR = 窗口内每日异常收益之和）」表（窗口/事件数/均值/中位数/t 值/胜率/均值 bps）；「## 逐日异常收益时间线（相对事件日）」表（相对日/平均 AR bps/累计平均 CAR）；「## 分年度稳健性」表（年度/事件数/各窗 mean(t)）；「## 分组对照」表；「## 事件样本明细（最近 min(15,N) / 共 M 个）」表（事件日/公告日/标的 name(symbol)/报告类型/归母净利同比/各窗 CAR）；「## 局限与注意事项」（caveats+notes）；「## 复现」`POST /api/lab/events/study` + request JSON + JSON 路径 + 免责。
- **API**：`schemas.ExperimentEventRequest(EventStudyRequest)` 增 `title`（≤80）/`note`（≤500）；`api.lab_experiment_event` → `save_event(payload.universe, payload.event_type, payload.title, payload.note)`；`POST /api/lab/experiments/event`。
- **前端**：`types.ts` `ExperimentSummaryItem.kind` 增 `'event'`。`EventStudyPanel` 新增 saving/saveTitle/saveNote/saveInfo/saveError 状态（eventType 变化与 runStudy 开始时清空 saveInfo/saveError）与 `saveEventExperiment()`（POST `/api/lab/experiments/event`）；结果区口径面板之前渲染 `.factor-save-panel`（说明、错误/成功提示、标题/备注输入、「保存当前事件研究」按钮）。`ExperimentArchivePanel`：`EventExpSummary` 接口；`kindLabel` 支持 event；`kindFilter` 联合类型与筛选按钮增 `event`（`事件研究（N）`）；卡片摘要 event 分支（事件名、有效事件/候选、CAR [0,+1] 均值与 t、抽样池徽标）；详情 event 分支（4 卡：事件类型+5 窗列表 / 有效事件·候选·边界跳过 / CAR [0,+1] 均值·t·胜率 / 股票池·样本区间·大小基准·PIT 财务；事件窗表 窗口/事件数/CAR 均值/t/胜率；前 4 条 caveats 预览）；`plainPct()` 新增（胜率显示为 52% 而非 +52%）；空状态文案补事件研究。
- **测试与实测**：pytest 57 项通过——`test_event_experiment_archive_demo`（未建 PIT 财务财报事件保存 400 且提示 PIT 财务；构建后保存 kind=event、summary 的 event_id/is_demo/n_events/5 窗 label/financial_dataset_id/size_basis/end、list kind=event total 1 与 kind=factor 0、detail request/data_version demo:/Markdown 各节与 `POST /api/lab/events/study`/不构成投资建议/PIT 财务版本行、markdown 导出、涨停事件无需财务保存与默认标题、未知事件 400、非法 kind 400、删除后计数 0）；真实 `hs300_sample` 财报公告保存为 `exp-20261220-091734-e0dc63`（213 有效事件，[0,+1] +0.21%/t 1.00/胜率 52%，MD 含 6 大节）；Electron 实测事件研究页保存面板与保存成功、档案筛选「事件研究（1）」、卡片摘要、详情 4 卡 + 5 行窗口表 + 4 条 caveats + Markdown 折叠、胜率 52% 无加号，无控制台错误/4xx。

### 3.39 多因子合成：滚动已实现 RankIC 加权（S3-002 扩展，D-042）
- **参数**：`FactorCompositeRequest` 与 `ExperimentCompositeRequest` 增 `weight_mode: str | None = None`（equal/custom/ic）与 `ic_lookback_periods: int = Field(6, ge=3, le=12)`；`FactorLabService.run_composite(..., neutralize, weights, orthogonalize, weight_mode, ic_lookback_periods)`；`api.lab_factors_composite` / `lab_experiment_composite` 透传；`save_composite` 参数与 request 增加 `weight_mode`、`ic_lookback_periods`（weights 仅 custom 时记录）。校验：`ic`/`equal` 传 weights → 400；`custom` 缺 weights → 400；未知模式 → 400；`custom` 长度/正数校验沿用。
- **IC 序列**：`IC_LOOKBACK_DEFAULT=6`、`IC_MIN_PERIODS=3`；`_component_ic_periods(frame, matrices, meta, factor_def, *, rebalance_days, groups, cost_bps, risk_free_rate, common_lookback)` 以 `definition["lookback"]=common_lookback`（=各成分最大 lookback）调用 `analyse_factor_values` 取 `periods[{signal_date, exit_date, rank_ic}]`，`ServiceError` 返回 `[]`。
- **合成构建**：`build_ic_weighted_composite(cleaned, frames_by_id, matrices, meta, *, rebalance_days, groups, cost_bps, risk_free_rate, ic_lookback_periods=6)`：`z_frames = normalize_factor_frame`；`weights_as_of(as_of_date)`：对每个成分收集 `exit_date <= as_of_date` 且 `rank_ic` 非空的 IC → `tail = realized[-N:]`；`count < 3` → 记 0；否则 `max(0, mean(tail))`；任一成分 `count < 3` → 等权 `fallback="warmup"`；`sum <= 1e-12` → 等权 `fallback="nonpositive"`；否则归一化权重。逐日（缓存 weight_cache）用加权 z 合成（缺失按权重和重归一、`valid_count >= min_periods`，与 `combine_factor_frames` 语义相同）；`signal_indices = range(max(common_lookback,20)+1, len(dates)-1, rebalance_days)` 生成 `history[{signal_date, weights[{id, weight}], ic_counts, fallback}]` 与 `meta_info{ic_lookback_periods, min_ic_periods, common_lookback, weight_rule, history}`。返回 `(composite, history, meta_info)`。
- **run_composite_analysis**：`weight_mode=="ic"` 时 `raw_weights=[1]*n`、`weights_mode="ic"`；frames（正交化后）构建 `frames_by_id`；ic 模式主帧用 `build_ic_weighted_composite(..., rebalance_days)`、`components[].weight` = `weights_history` 中各期权重平均（无 history 时 1/n）、`effective_weights` 用于 components；composite_def：name「多因子合成（n 因子 IC 加权）」、formula `w_i(t) = 截至信号日 T 已实现的前 N 期成分 RankIC 均值（≥3 期；负值截断为 0 后归一；预热期或全 ≤0 时等权）；z_i 为成分当日横截面 rank→z（如正交化）…`、summary 改述、caveats 置入 IC 加权口径；`result["composite"]` 增 `weights_history`、`ic_lookback_periods`、`min_ic_periods`、`weight_note`（components weight 为各期平均）。中性化：`size_exposure` 只算一次；验证循环中 `weights_mode=="ic"` 且 `rebalance != rebalance_days` 时重新 `build_ic_weighted_composite(..., rebalance_days=rebalance)` 并按需 `neutralize_factor_frame` 后再 `analyse_factor_values`。
- **Markdown**：因子档案参数行在 ic 模式下显示「{name}（各期平均 {w*100:.1f}%）」与「IC 加权（近 N 期已实现 RankIC 均值，≥3 期；负值截断为 0 后归一；预热期/全 ≤0 等权；权重随调仓期变化）」。
- **前端**：`FactorLabPanel` 增 `weightMode: 'equal'|'custom'|'ic'`（默认 equal）与 `icLookback=6` 状态（reset 依赖含二者）；合成侧栏「加权方式」seg（`aria-label="加权方式"`，三项 等权/自定义权重/IC 加权）：等权 footnote；自定义权重行 + 恢复等权；IC 加权显示「IC 回看期数」seg（`aria-label="IC 回看期数"`，近 3/6/12 期）+ 规则 footnote；因子多选提示“等权：每只 x%”仅在 equal 显示；`runFactor` composite payload `weights`（仅 custom）、`weight_mode`、`ic_lookback_periods`；`saveExperiment` payload `weight_mode`、`ic_lookback_periods`、`weights`（仅 custom 用 raw_weights）；结果合成盒标题权重模式文案含「IC 加权」，副标题 IC 口径，chips 权重为平均值；新增 `<details className="factor-composite-history">` 权重历史表（信号日 / 各成分权重 / 状态：预热·等权 / 全 ≤0·等权 / IC 加权）与脚注。`types.ts` 同步。词典 `factor-composite` 补 IC 加权说明（仍 49 条）。
- **测试与实测**：pytest 58 项通过——`test_ic_weighted_composite_unit`（预热等权、T=81 权重 1/0、未来 exit 的 IC 忽略、合成值等于 A 的 rank-z、全负 `nonpositive` 回退、N=3 截断均值 0.25/0.75）；`test_factor_composite_and_correlation_demo` 扩展 IC 端点/组合/档案与校验。真实 `hs300_sample`：`vol+turn` IC 0.0464（t 0.57）−9.20%（等权 0.0353/−13.71%）、OOS 0.3372/+70.25%、滚动 0.0565/+5.27%、11 期预热、平均权重 65%/35%；`ep+bp+roe` IC 0.0171（0.43）−9.28%、OOS 0.0731/+4.60%、滚动 0.0268/−6.65%、平均 42.8%/15.3%/41.9%；`mom+rev5+ep` IC −0.0547（−0.87）−12.58%、滚动 +0.044/+36.13%；`ep+bp+roe` IC+正交化 0.0128（0.27）−9.53%；IC+正交化+中性化 0.0307（0.76）+13.83% 但 holdout OOS −14.02%、滚动 −5.88%（6 警告）；全部 |t|<1.96，单次 5.0–8.6 秒。Electron 实测 IC 加权模式与权重历史 `<details>` 22 个信号日、chips 71.6%/28.4%、IC −0.035/多空 −10.64%、保存 `exp-20261220-092600-3d80f4`，无控制台错误/4xx。

### 3.40 Lab 收尾：策略参数热力图与「送入实验室」入口（S3-008，D-043）
- **路由与预填**：`App.tsx` lab 分支：`rawTab` 白名单校验为 `LabTab`（`compare|attribution|factors|strategies|events|archive`），`rawSymbols` 按逗号切分为 `initialSymbols`；`<LabPage key={`${initialTab ?? 'compare'}|${rawSymbols ?? ''}`} initialTab={initialTab} initialSymbols={initialSymbols} />`。`LabPage` 导出 `LabTab` 类型，`useState<LabTab>(initialTab ?? 'compare')`，`{labTab === 'attribution' && <AttributionPanel initialSymbols={initialSymbols} />}`。`AttributionPanel({ initialSymbols })`：`selected` 惰性初始化 `initialSymbols.slice(0, MAX_SELECTION)` 或 `['sh.600519']`；`detailSymbol` 惰性初始化为 `initialSymbols[0]` 或 `'sh.600519'`。
- **入口**：`MarketPage` hero-meta-row 按钮「送入实验室」→ `navigate('/lab?tab=attribution&symbols=' + encodeURIComponent(inst.symbol))`；`WatchlistLivePanel` `.watch-row-actions` 图标按钮（FlaskConical size 13，title「送入实验室（收益归因）」，aria-label `将 ${item.name} 送入实验室归因`，stopPropagation）→ 同一路由；`SectorPage` PageHeader actions 条件渲染「领涨股送入实验室」（`data?.lead_stock?.symbol`）→ `symbols=lead_stock.symbol`。
- **热力图**：`StrategyLabPanel` 状态 `heatmapMetric: 'annualized'|'sharpe'|'max_drawdown'`（默认 annualized）；`validationHeatmapOption`（`useMemo([result, heatmapMetric])`，EChartsOption|null）：从 `result.validation.grid_results` 取 `lookbacks/holds` 去重升序；`metricOf(row)`；`data` 项 `{value:[holdIdx, lookbackIdx, 缩放值（percent×100 或 sharpe）], raw, row}`；`grid{left:72,right:18,top:12,bottom:58}`；`tooltip.trigger='item'` 显示 `回看 X 日 / 持有 K 只`、年化、夏普、最大回撤、平均换手、期数、`全样本最佳`；`xAxis` category `持有 K 只` + `splitArea`；`yAxis` category `回看 N 日` `inverse:true` + `splitArea`；`visualMap` continuous 水平居底（`min/max` 由值域缩放、`inRange.color ['#15803d','#1f2937','#b91c1c']`、`formatter: (value: unknown) => formatValue(Number(value ?? 0))`）；`series[0]` heatmap（`data: data as never`、label 显示当前指标、emphasis 蓝框、itemStyle 深色边框）。UI 位置：`.strategy-validation-panel` 的 OOS 净值后、滚动折表前：分节标题「参数热力图（回看窗口 × 持有只数，全样本成本后）」、`seg` `aria-label="热力图指标"`（年化收益/夏普/最大回撤）、EChart height 280、footnote 强调全样本含事后挑参偏差、样本外看逐折与滚动汇总。
- **验证与实测**：`npm run build:ui` 通过（期间修复 visualMap formatter 参数类型为 `OptionDataValue` 兼容的 `unknown`）；pytest 58 项通过（无后端改动）。Electron 实测 MarketPage 送入实验室（sh.600519 → attribution tab、贵州茅台 chip）、自选行 5 个图标按钮（首行 sh.510300 → 沪深300ETF chip）、`#/lab?tab=strategies` 重挂载后策略页签激活、ETF 动量轮动验证面板 4 个分节与 3 个热力图指标切换（夏普/最大回撤/年化收益）canvas 正常，无控制台错误/无 4xx。

### 3.41 Phase 4 日常闭环设计基线（规划，D-044）
> 本节仅登记总体规划与接口/存储契约索引；**详细设计（字段、校验、降级、验收）以 `docs/product/daily-loop-plan.md` 为准**。截至 2026-12-20 尚未实现代码；每个里程碑（M1–M5）实施时在 `api.py`/`services.py`/`types.ts` 落地并回填本节与测试映射。

- **后端子包**：`backend/tradegame_backend/daily/`：`store.py`（原子写 tmp→replace、JSON 容错读取）、`review.py`（`DailyReviewService(situation, watchlist, experiments=None)`）、`alerts.py`（`AlertService(settings, situation)`）、`screener.py`（`ScreenerService(settings, situation, watchlist)`）、`journal.py`（`JournalService(settings)`）、`learning.py`（`LearningProgressService(settings)`）、`backup.py`（`BackupService(settings)`）；均挂到 `AppServices`（具体属性名实施时确定并同步 `AGENTS.md`）。
- **本地存储** `data/daily/`：`alerts.json`（`{rules, settings:{desktop_notify:false}}`）、`alert_log.json`（最近 1000 条触发日志）、`screener_pool.json`（`{symbols, updated_at}` ≤100）、`screener_presets.json`（`{presets}`）、`reviews/YYYY-MM-DD.json`（`{date, sections, auto, edited_markdown, saved_at, data_meta}`）与 `YYYY-MM-DD.md`、`journal.jsonl`（append-only）、`learning_progress.json`；全部 UTF-8、原子写、不上传。
- **API 契约（前缀 `/api/daily`）**：
  - 复盘（M1，S4-005）：`GET /api/daily/review/draft?date=YYYY-MM-DD`（缺省最近交易日；非法日期 400；未来日期按当日；返回 `{date, generated_at, sections:{indices,breadth,sectors,moneyflow,watchlist,alerts,news,experiments}, markdown, data_meta, caveats, is_demo}`）、`POST /api/daily/review/save`（`{date, markdown, note?}`，空 markdown 400，写 JSON+MD）、`GET /api/daily/review/list?limit=30`、`GET /api/daily/review/{date}`、`DELETE /api/daily/review/{date}`。
  - 预警（M2，S4-002/S4-003）：`GET/POST /api/daily/alerts/rules`、`PUT/DELETE /api/daily/alerts/rules/{id}`、`POST /api/daily/alerts/evaluate`（对启用规则按当前自选/快照评估，幂等可轮询、写冷却与日志；返回 `{evaluated_at, market_status, triggers, suppressed_cooldown, data_meta}`）、`GET /api/daily/alerts/log?limit=100&rule_id=`、`POST /api/daily/alerts/log/clear`。规则字段 `{id, name, enabled, scope:{type:symbol|watchlist, symbols, groups}, type, params, cooldown_minutes(1–1440), note, created_at, updated_at, last_triggered_at, last_triggered_day}`；v1 类型 `price_above/price_below/pct_change_up/pct_change_down/volume_ratio_above/amplitude_above/new_announcement/news_keyword`，字段缺失时规则不得假装触发；同一规则同一标的冷却内只记一次。
  - 选股（M3，S4-001）：`GET /api/daily/screener/fields`（字段目录含 `available` 与说明）、`GET/POST /api/daily/screener/pool`、`POST /api/daily/screener/run`（`{pool:{type:watchlist|watchlist_group|custom|sector, group?, sector_code?}, conditions:[{field, op(>,>=,<,<=,between), value, value2?}], sort?, limit?}`，返回 `{evaluated_count, matched_count, skipped:[{symbol, reason}], items:[{symbol,name,type,price,pct_chg,currency,fields,hit_reasons,trade_date}], data_meta:{source,source_label,is_demo,stale,as_of,pool_label,coverage_note}, caveats, generated_at}`）、`GET/POST/DELETE /api/daily/screener/presets`。v1 候选池 watchlist / watchlist_group / custom，不提供全市场池。
  - 日志（M4，S4-006）：`GET/POST/PUT/DELETE /api/daily/journal/entries`；条目 `{id, date, kind:note|trade_review|decision, title, body, emotion(1–5)?, followed_plan?, tags[], created_at, updated_at}`；规则型偏差提示不计分不排名。
  - 学习（M5，S4-007）：`GET/PATCH /api/daily/learning/progress`（`tasks/quizzes/concepts_read/updated_at`）。
  - 备份（M5，S4-008）：`GET /api/daily/backup/export`、`POST /api/daily/backup/import`（`mode: merge|replace`，非法条目进 `skipped`，失败不破坏旧数据）。
- **前端**：`NAV_ITEMS` 新增 `#/daily`「日常」（位于策略回测后，图标 `ListChecks`/`Sun`），`G+数字` 快捷键与命令面板 `PAGE_ITEMS` 同步；`DailyPage` 页签随里程碑上线：每日复盘（M1）/ 预警中心（M2）/ 条件选股（M3）/ 决策日志（M4），不显示空占位。自选行新增「设置预警」入口（M2）；态势全景顶部/快讯附近加「今日复盘」与「今日触发 N 条」入口；学习中心显示进度（M5）；设置页「数据备份与恢复」（M5）；通知优先应用内 toast + 未读计数，可选桌面通知默认关（Electron Notification / 主进程 IPC，待实施时确定并记录）。
- **术语与文案**：统一用“规则触发 / 命中条件 / 值得研究 / 筛选线索，不构成建议”；严禁“买入/卖出/加仓/减仓/目标价/稳赚/必涨”；预警页与选股页固定提示“应用关闭后不会监控”“仅筛选线索/规则提示，不构成投资建议”。

### 3.42 学习中心 2.0：课程 + 概念词典统一模块与教程扩容（D-045）
- **路由与导航**：`NAV_ITEMS` 移除 `glossary`、保留 7 项（1 全景、2 行情、3 基金、4 实验室、5 策略回测、6 学习中心、7 设置）；`App.tsx` 的 `learn` 分支：`/learn/glossary[/:id]` → `<LearnPage view="glossary" glossaryId={segments[2]} />`，其余 `/learn[/:slug]` → `<LearnPage slug={segments[1]} />`；`glossary` 旧路径渲染同一 `<LearnPage view="glossary" glossaryId={segments[1]} />`，导航高亮条件 `item.key === 'learn' → first === 'learn' || first === 'glossary'`；`PAGE_TITLES.glossary = '学习中心 · 概念词典'`。`BookMarked` 不再用于导航；`GlossaryLink` 改跳 `/learn/glossary/${id}`；`ShortcutHelp` 按钮跳 `/learn/glossary`。
- **组件**：`src/pages/LearnPage.tsx`：导出 `LearnPage({ slug, view, glossaryId })`；内部 `LearnTabs`（课程与学习路径 / 概念词典 / 进度）、`LearnCatalog`（Hero 统计+进度条、`LEARNING_STAGES` 5 阶段卡片、使用指南、词典分类速查、清空进度）、`LearnReader`（课程侧栏、H2 `本章目录` 锚点、`ReactMarkdown` 自定义 `h2/h3` 以 `headingId` 写入稳定 id、完成标记条、上一章/下一章）；`extractToc` 跳过 fenced code block，`headingId(text)` 生成 `sec-<slug>`（保留 CJK）；`createDocComponents` 对 `h2/h3` 计算相同 id；`useApi('/api/docs')` 与 `useApi('/api/docs/:slug')`。`src/components/learn/GlossaryView.tsx`：由原 `GlossaryPage.tsx` 迁出，`focusId` 变化时清空筛选并滚动 `#glossary-${id}`；旧 `src/pages/GlossaryPage.tsx` 删除。
- **本机学习进度**：`tg.learn.progress.v1`（JSON 字符串数组 slug）；`loadReadSlugs` 容错 localStorage/JSON 异常返回 `[]`；`saveReadSlugs` 失败静默；总览页仅当有已读时显示「清空本机学习进度」；进度只统计存在于 `/api/docs` 列表的 slug；不改后端，`/api/docs` 契约与 58 项 pytest 保持不变。
- **CommandPalette**：`PAGE_ITEMS` 仅保留学习中心（keywords 含 词典/口径/glossary/概念/指标/公式/词条）；`PaletteItem.group` 增加 `'概念'`；非空搜索词追加匹配 `GLOSSARY_ENTRIES` 的概念结果（term/short/category/id，上限 6，跳 `/learn/glossary/:id`），图标 `BookMarked`；课程结果仍为「教程」组。
- **教程文档**：`docs/tutorial/*.md` 10 篇（slug 不变），统一结构 + 参考答案；`DocsService` 读取 frontmatter 生成 `slug/title/summary/category/order/read_minutes/content`（`read_minutes = max(1, round(len(body)/500))`），`docs/tutorial/` 紧跟前端动态读取无需重启后端；新增/调整章节时需同步 `LEARNING_STAGES`（未列入的章节会落到「更多章节」兜底）并校验章内链接有效性（`#/learn/<slug>`、`#/learn/glossary/<id>`）。
- **验证**：`npm run build:ui` 通过；pytest 58 passed；Electron 实测（CDP 9333）学习中心总览/阅读器/目录滚动/已读标记/刷新保持/清空进度、概念词典 49 条/搜索/焦点、旧 `/glossary/:id` 兼容、`Ctrl+K` 概念结果、`?` 帮助 G+1–7、行情页 `GlossaryLink` → `/learn/glossary/macd`，无控制台错误/无 ≥400 请求。前端构建产物体积 2.03 MB（未做路由级代码分割，属既有状态）。

### 3.43 Phase 4 M1：每日复盘草稿（S4-005，D-046）
- **后端**：`daily/store.py`（`read_json`/`write_json`/`write_text` 原子写）；`daily/review.py` `DailyReviewService(settings, situation, watchlist, experiments)` → `AppServices.daily_review`；`Settings.daily_dir` / `daily_reviews_dir` 在 `ensure_dirs()` 创建。`SECTION_ORDER = (indices, breadth, sectors, moneyflow, watchlist, alerts, news, experiments)`，`SECTION_TITLES` 中文标题；各节 builder 独立 try/except + 子列表隔离，返回统一字段 `key/title/status/markdown/items/note/source/source_label/is_demo/stale/as_of/trade_date`；`_merge_prov` / `_aggregate_prov` 合并 provenance（忽略 `local` 来源计入 `source`，source_label 按 ` / ` 去重）；`alerts` 固定 placeholder 不造数据；`news` 自选关键词无命中回退最新 5 条并写明“未筛选、可能不完整”；`experiments` 展示 `ExperimentService.list(limit=5)` + 学习占位。`draft(date)`：缺省取 `get_market_status()['trade_date']`，未来日期 clamp 到 `now_shanghai().date()`，所选日期≠最新交易日写入 caveat；生成 `auto_markdown`（标题/元信息/8 节含每节 provenance 行/局限列表）与 `markdown`（auto + 「我的记录 / 明日关注」占位）。`save(payload)` 校验日期格式/未来/空白 markdown/长度（400），写 `reviews/{date}.json` 与 `.md`；`list_saved(limit=30)` 日期倒序摘要（has_notes/bytes/is_demo）；`get_saved` / `delete_saved` 不存在 404，非法日期 400。路由：`GET /api/daily/review/draft`、`POST /api/daily/review/save`（`DailyReviewSaveRequest`）、`GET /api/daily/review/list`、`GET/DELETE /api/daily/review/{date}`，静态路径先于 `{date}` 注册；`schemas.py` 请求字段全部由服务层返回 400（不设 pydantic max_length 以免 422）。
- **前端**：`DailyPage.tsx`：`fromDraft`/`fromSaved` → `DailyReviewView`；初始 `Promise.all([list, draft])` 并在列表含该日期时自动载入已保存记录；`handleDateChange` 仅当历史列表含该日期才 GET（避免 404 控制台噪声），否则生成草稿；`generateDraft` retains `myNotes`；`buildFinalMarkdown(auto, notes)` 拼接 `## 我的记录 / 明日关注`；`handleSave` 发送 `date/markdown/my_notes/auto_markdown/sections/data_meta/caveats/is_demo/stale/trade_date/source/source_label`；`handleDelete` `window.confirm` 二次确认后 DELETE 并刷新列表、当前日期保留草稿标记未保存；`handleCopy`（clipboard + execCommand 回退）、`handleDownload`（Blob `daily-review-{date}.md`）；`requestSeq` 防乱序；`orderedSections` 固定顺序 + 未知键兜底；`SectionCard` 展示状态徽标/来源/缓存/数据时间/正文/说明；`sectionSourceBadge` 区分纯演示、含演示混合、真实；右上角历史列表 + 使用说明（含 `daily-review`/`provenance`/`demo-data` 词典链接与实验记录模板）。
- **导航与搜索**：`NAV_ITEMS` 8 项（新增 `daily`「日常」位于策略回测后，图标 `ListChecks`，`G+1..8`）；`PAGE_TITLES.daily='日常'`；`SituationPage` 顶部按钮「今日复盘」与底部链接；`CommandPalette` `PAGE_ITEMS` 新增日常页（keywords 每日复盘/草稿/日志/daily/review）；`GlossaryLink` 仍指向 `/learn/glossary/:id`；词典新增分类「日常与复盘」与 `daily-review`（共 50 条，`GlossaryView`/学习中心动态计数）。
- **测试与实测**：`backend/tests/test_daily_review.py` 3 项（demo 草稿全节、保存列表读取删除与校验、mock 故障降级）；全量 61 passed；`npm run build:ui` 通过。Electron 真实数据（2026-12-20 休市 → 数据交易日 2026-12-18）实测：8 节渲染；sectors partial（行业新浪备用源 + 概念/地区演示）、moneyflow demo（东财限流）、其余真实；手写→刷新保留；保存→JSON/MD 落盘→刷新自动载入；旧日期 2025-01-02 草稿带“不会回溯历史”caveat，保存并删除成功；复制成功；词典 `/learn/glossary/daily-review` 与 `Ctrl+K`「每日复盘」页面+概念命中；`?` 帮助显示 G+1–8；无控制台错误/无 4xx/5xx。

### 3.44 Phase 4 M2：观察池规则与预警中心（S4-003 + S4-002，D-047）
- **后端**：`daily/alerts.py` `AlertService(settings, situation, watchlist)` → `AppServices.alerts`（`DailyReviewService(..., alerts=alerts)` 注入）；本地 `data/daily/alerts.json`（`settings.desktop_notify=false, poll_seconds=25` + `rules`）与 `data/daily/alert_log.json`（最新在前 ≤1000）。规则 `RULE_TYPE_DEFS` 8 种（price_above/below、pct_change_up/down、amplitude_above、volume_ratio_above、new_announcement、news_keyword），字段 `type,label,field,param_label,unit,min,max,step,needs_value,description`；校验集中在 `_normalize_rule`（名称 1–40、备注 ≤300、enabled 必须 bool、scope 仅 symbol/watchlist、symbol 1–20 可解析标的、watchlist 分组须存在且解析后非空、阈值范围、冷却 1–1440 且新公告 ≥60 / 快讯 ≥5、未知类型/非法值 400、未知 ID/非法 ID 404）。更新按 `model_fields_set` 局部合并；type/scope/params 变化重置 `_cooldown/_seen_announcements/_seen_news`；公开输出过滤下划线内部字段。`TencentProvider.get_quotes` A 股增 `volume_ratio=num(49)`；`SituationService.watchlist_payload` item 增 `prev_close/open/high/low/amplitude/volume_ratio/limit_up/limit_down`（演示振幅与 `crc32` 量比确定性生成）。
- **评估**：`evaluate()` 仅在锁内读规则/日志，汇总启用规则作用域标的 → 一次 `watchlist_payload`（失败写 notes 并跳过行情规则）；懒加载公告/快讯。行情规则 `_evaluate_quote_condition` 返回 trigger/none/skip；缺失字段写 `skipped` 原因不伪造；`new_announcement`/`news_keyword` 首次建立基线（notes），之后仅新 ID 触发并按标的归属；`trigger_rule` 用 `_cooldown[symbol]` + `_seconds_since` 检查冷却，写日志（含 `snapshot`、来源/演示/stale/data_time/trade_date/read:false），更新 `last_triggered_at/last_triggered_day`；日志前插截断 1000；聚合 `data_meta`，返回 `triggers/suppressed_cooldown/skipped/notes/unread_count/today_trigger_count/log_total` 等。`status()` 轻量读取；`list_log(limit, rule_id)`；`mark_log_read()`；`clear_log()`；`list_rules/create_rule/update_rule/delete_rule/update_settings`。`DailyReviewService._build_alerts` 改读规则/日志（无规则显示引导；有规则显示启用数与今日触发，`source=local / 本机预警日志`），caveat 同步更新。
- **API/Schema**：`AlertScopeInput`、`AlertRuleRequest`、`AlertRuleUpdateRequest`、`AlertSettingsRequest`；路由 `GET/POST /api/daily/alerts/rules`、`PUT/DELETE /api/daily/alerts/rules/{rule_id}`、`POST /api/daily/alerts/evaluate`、`GET /api/daily/alerts/log`、`POST /api/daily/alerts/log/clear|read`、`PATCH /api/daily/alerts/settings`、`GET /api/daily/alerts/status`（均 `to_thread`）。
- **前端**：`DailyPage({tab, symbol})` 由 `App.tsx` 解析 query；顶部页签 每日复盘/预警中心（`navigate('/daily')` 或 `/daily?tab=alerts`）；复盘初始化改 `reviewInitialized` 懒加载；`AlertsCenter.tsx`（初始加载 rules/log/status/watchlist，打开即标已读，15s 可见刷新；工具条新建/评估/刷新/桌面通知开关/状态；评估结果 notes/skipped；表单 noValidate + 自定义校验，作用域 symbol（InstrumentSearch + chips）或 watchlist 分组 chips，类型/参数/冷却/备注；规则列表开关/编辑/删除确认；日志筛选/已读/清空确认/快照展示；侧栏说明与词典链接）。`useAlertMonitor` 在 `App.tsx`：30s 刷新 status，25s 在可见且 `is_trading` 时 evaluate，新触发弹 `.alert-toast`（10s，跳预警中心）并派发 `tg-alerts-changed`；桌面通知需设置开启且权限 granted；侧栏「日常」未读 `.nav-badge`。`SituationPage` 30s status + 标题「预警中心」按钮（今日触发/未读 badge），`WatchlistLivePanel` 60s rules + `DataMeta extra` “预警 N 条 · 今日触发 M 次” + 行内 `预警 N` 标记 + 行尾铃铛 → `#/daily?tab=alerts&symbol=`；`api/client.ts` 增 `put`；`types.ts` 增预警类型与 WatchlistItem 字段；词典新增 `alert-rule`（51 条）并更新 `daily-review`。
- **测试与实测**：`backend/tests/test_daily_alerts.py` 4 项 + `test_daily_review.py` 更新；全量 65 passed；`npm run build:ui` 通过。Electron 实测（2026-12-20 休市）：预填/创建/评估/冷却二次抑制/停用/编辑/删除/自选分组规则/桌面通知开关/清空日志/示例规则与自选徽标/词条 51 条/复盘预警章节；模拟 `is_trading=true` 拦截 status 后约 26s 自动轮询弹 toast 并跳转预警中心（测试后删除临时规则、清空日志，保留示例规则「贵州茅台价格关注（示例）」与 `desktop_notify=false`）；最终无控制台错误/无 4xx/5xx。

### 3.45 Phase 4 M3：条件选股（候选池内，S4-001，D-048）
- **后端**：`daily/screener.py` `ScreenerService(settings, situation, watchlist)` → `AppServices.screener`；本地 `data/daily/screener_pool.json`（手动关注池 ≤100）与 `data/daily/screener_presets.json`（预设 ≤30）。`FIELDS` 7 个（price/pct_chg/amplitude/volume_ratio/turnover/amount/pe，含 unit/precision/note）、`OPS` 5 个（> >= < <= between）、`POOLS`（watchlist/watchlist_group/custom 可用，sector 不可用 P1）。`update_pool` add/remove/clear + skipped；`run`：校验池/条件/排序/limit（全部 `ServiceError` 400），解析候选池（自选/分组用 `export_data`），一次 `situation.watchlist_payload`，仅对条件字段缺失或无快照的标的写 `skipped` 不默认命中，排序字段缺失不跳过仅置底，生成结构化 `hit_reasons{field,label,op,value,value2,actual,text}` 与 `fields` 原始值，输出 `coverage_note/caveats/data_meta/items`；`save_preset/list_presets/delete_preset`（`preset_` + hex，404）。API：`GET /api/daily/screener/fields`、`GET/POST /api/daily/screener/pool`、`POST /api/daily/screener/run`、`GET/POST /api/daily/screener/presets`、`DELETE /api/daily/screener/presets/{preset_id}`；Schema `ScreenerPoolRequest/ScreenerPoolInput/ScreenerConditionInput/ScreenerSortInput/ScreenerRunRequest/ScreenerPresetRequest`。`SituationService.watchlist_payload` 演示报价补确定性 `turnover` 与股票 `pe`。
- **前端**：`ScreenerCenter.tsx` 挂在 `DailyPage` 第三页签 `?tab=screener`（`App.tsx` 解析 review|alerts|screener）。初始加载 fields/pool/presets/watchlist；候选池分段 + P1 禁用说明；条件行（字段/运算符/阈值/between 上限/增删）最多 8 条；排序/条数/运行；客户端校验（空手动池不发请求、between value ≤ value2）；结果摘要 + SourceBadge/缓存/时间 + coverage + 演示警示 + 结果表（名称跳行情、命中原因 chips、fields 原始值、加入自选/关注池/送入实验室）+ 跳过明细 + caveats；侧栏关注池（InstrumentSearch 添加 / chips 移除 / 清空确认）、筛选方案（保存/载入/删除确认）、字段口径与词典链接。`types.ts` 增 `Screener*`；`CommandPalette` 日常关键词；词典新增 `screener`（共 52 条）；`.screener-*` CSS（flex 条件行/排序行，修复竖排错位）。
- **测试与实测**：`backend/tests/test_daily_screener.py` 3 项（字段/池/校验、默认与 PE 跳过/排序置底/分组/自定义池/方案、mock 快照缺失/失败）；全量 68 passed；build 通过。Electron 真实数据：默认涨跌幅≥0 命中 2/5（贵州茅台 +2.02%、沪深300ETF +0.22%）；PE>0 命中 2 股票、3 ETF 跳过；between 校验拦截；分组池 5/5；侧栏搜索 600519 加入关注池 → 手动池 1/1；加入自选/关注池/名称跳详情/送入实验室、方案保存载入删除、清空关注池后前端拦截空池运行；无控制台错误/无 4xx/5xx。巡检报告见 `docs/product/system-audit-2026-12-20.md`（D-049，含坏链/过期路线图/表单 stepMismatch 等修复）。

### 3.46 Phase 4 M4：决策 / 研究日志与规则型偏差提示（S4-006，D-050）
- **后端**：`daily/journal.py`：`JournalService(settings)` 挂到 `AppServices.journal`；本地 `data/daily/journal.jsonl`（每行一条 JSON；新增追加保存/修改删除原子重写，读取容忍损坏行缺字段）。`KINDS=(note,trade_review,decision)`；`KIND_LABELS`；校验 `_parse_date`（YYYY-MM-DD、≤今天、空创建日期→今天）、`title` 1–80、`body` ≤10000、`emotion` 1–5 整数或空、`followed_plan` bool 或空、`tags` ≤12 个且每个 ≤20 字（字符串列表或逗号/空白分隔字符串，去前导 `#` 去重保序），非法 `ServiceError` 400；`update_entry` 按 `model_fields_set` 合并，仅实际变化时 `edit_count+1`；非法/不存在 ID 404。`TIP_RULES` 5 条 + `compute_journal_tips(entries)`：`chasing_streak`（连续 ≥3 条标签含 追涨）、`high_emotion_no_reason`（decision/trade_review 且 emotion=5 且正文去空白 <10 字）、`plan_not_followed`（tracked 中 false ≥2）、`missing_exit_plan`（decision/trade_review 标题+正文+标签未含 止损/止盈/退出条件/卖出条件/离场条件）、`frequent_edits`（edit_count ≥3）；输出 `{rule,title,message,basis,hit_count,entries[≤8]}`，无 score/rank/level 字段。`list_entries(kind,limit)` 返回 `items/total/all_total/limit/kind/tips/tip_rules/counts/updated_at/note`；`export(format)` 支持 markdown/md/json，返回 `{ok,format,filename,content_type,content,count,exported_at}`，其他 400。
- **API/Schema**：`JournalEntryRequest`（date/kind/title/body/emotion/followed_plan/tags）、`JournalEntryUpdateRequest`（全可选）；路由 `GET/POST /api/daily/journal/entries`、`PUT/DELETE /api/daily/journal/entries/{entry_id}`、`GET /api/daily/journal/export`，全部 `asyncio.to_thread`。
- **前端**：`DailyPage` 第四页签「决策日志」（`#/daily?tab=journal`，`App.tsx` 解析 review|alerts|screener|journal；页签提示仅剩 M5）；`JournalCenter.tsx`：只读声明、工具条（写一条记录/刷新/计数）、新建/编辑表单（noValidate + 客户端日期/标题/标签/正文校验，情绪下拉、是否按计划下拉、标签输入）、时间线（按类型筛选 chips、日期/类型/标题/情绪/按计划徽标/标签/修改次数/正文/时间、编辑/删除二次确认）、侧栏可复盘提示（命中数、消息、规则依据、命中条目、折叠全部 5 条规则）、导出 Markdown/JSON Blob 下载、口径与词典链接。`types.ts` 增 `JournalKind/JournalEntry/JournalTip/JournalTipRule/JournalListResponse/JournalSaveResponse/JournalDeleteResponse/JournalExportResponse`；词典 `decision-journal`（53 条，分类 日常与复盘，docSlug `09-experiment-template`，related `daily-review/screener/provenance`）；`styles.css` `.journal-*`；`CommandPalette` 日常关键词与副标题。
- **测试与实测**：`backend/tests/test_daily_journal.py` 3 项（CRUD/10 组非法输入 400/无变化不累计修改数/损坏行容忍/JSONL 落盘/导出与非法格式/404；5 类规则命中、关联条目、无评分排名等级字段、修正后消失；服务层非法 emotion/tags/followed_plan、空日期、重建服务持久化）；全量 71 passed；build 通过。Electron 实测：`#/daily?tab=journal` 四页签与决策日志渲染；新建笔记（情绪 3、标签 复盘/白酒）、决策记录（情绪 5 空正文、未按计划、无退出条件）、交易复盘与连续 3 条追涨标签 → 侧栏出现规则提示（追涨连续、高情绪理由不足、未按计划、未提及退出条件）；编辑记录（修改次数累计、内容未变不累计）、修正后提示消失；删除二次确认、导出 Markdown/JSON 下载、词条跳转 `#/learn/glossary/decision-journal`、刷新持久化；无控制台错误/无 4xx/5xx。测试数据写入后已清理，保留空 `data/daily/journal.jsonl`（或按实际最终状态记录）。

### 3.47 Phase 4 M5：学习任务与进度 + 数据导出与备份（S4-007 / S4-008，D-051）
- **后端学习进度**：`daily/learning.py` `LearningService(settings)` → `AppServices.learning`；本地 `data/daily/learning_progress.json`。`GET /api/daily/learning/progress` → `{version, updated_at, tasks:[{id,done_at}], quizzes:[{id,answer,correct,attempts,last_at}], concepts_read[], chapters_read[], task_ids, counts:{tasks_done,tasks_total,quizzes_recorded,quizzes_correct,concepts_read,chapters_read}, note}`；`PATCH /api/daily/learning/progress`（`LearningProgressUpdateRequest`：tasks/quizzes/concepts_read/chapters_read 均为可选 Any，服务层校验；`model_fields_set` 局部更新、数组整体替换）非法 `ServiceError` 400。任务 ID `week1-day1..6`、题目 ID `slug#qN`、ID 正则 `[a-z0-9-]{1,80}`、答案 ≤2000、attempts 0–10000；`_load` 容忍损坏条目；`export_data`/`import_data`（merge 按 ID 合并/并集，replace 替换；replace 分区非空全无效时保留原分区）供备份使用。
- **后端备份**：`daily/backup.py` `BackupService(settings, watchlist, alerts, screener, review, journal, learning, experiments)` → `AppServices.backup`；`GET /api/daily/backup/export?include_experiments=false` 返回 `{ok, filename, format, content_type, exported_at, includes, counts, size_bytes, content, note}`，`content` 为 `{format:"tradegame-backup", version:1, app, app_version, exported_at, disclaimer, sections}`；sections：`watchlist`、`alerts`、`screener`、`reviews:{records}`、`journal:{entries}`、`learning`、可选 `experiments:{records}`。`POST /api/daily/backup/import`（`BackupImportRequest`）先校验 format/version/sections（400 不改文件），按 watchlist→alerts→screener→reviews→journal→learning→experiments 顺序；非法项进 `skipped:[{section,item,reason}]`；replace 分区非空全无效时保留原分区；merge 冲突跳过；复盘写 JSON+MD；实验档案重写 JSON 并渲染/降级写 MD；返回 `{ok, mode, imported_at, backup_exported_at, applied_sections, sections, skipped, warnings, counts, note}`。服务方法：`AlertService.export_data/import_data`、`ScreenerService.export_data/import_data`、`DailyReviewService.export_records/import_data`、`JournalService.export_entries/import_data`、`LearningService.export_data/import_data`、`ExperimentService.render_markdown`。
- **前端学习中心**：`LearnPage.tsx` 挂载加载进度；旧 `localStorage` `tg.learn.progress.v1` 迁移合并 `chapters_read` 后移除（失败回退本机旧标记并提示重试）；`LearningProgressPanel.tsx`（四项统计+6 任务清单+清空确认）；`ChapterQuiz.tsx` 解析 `## 自测题`/`### 参考答案`（`parseSelfTest`），提交作答/自评/只查看不记录；`GlossaryView.tsx` 增 `readIds/onToggleRead` 与「标记已读」按钮及已读 N/55；`LearnReader` 挂 `ChapterQuiz`；`types.ts` `LearningProgress*`。
- **前端备份**：`src/components/settings/BackupPanel.tsx`（导出自选/规则/关注池/方案/复盘/日志/学习进度，可选实验档案；选文件本地校验并显示核对信息/分区计数/导出时间，merge/replace 分段与 replace 二次确认，导入结果与跳过明细 up to 50 条，错误/信息 banner）；接入 `SettingsPage.tsx`（并更新路线图/本地存储说明/概念词典 55 条）。
- **词典/教程/文库**：`glossary.ts` 增 `learning-progress`、`data-backup`（共 55 条），更新 `daily-review`/`decision-journal` 过期说明；`docs/tutorial/00-start-here.md` 第一周六个任务、自测/进度/设置备份说明同步。
- **测试与实测**：`backend/tests/test_daily_learning_backup.py` 3 项；全量 74 passed；build 通过。Electron 实测：学习中心进度/任务/章节自测提交与自评/仅查看不记录/概念已读/localStorage 迁移、设置页导出/无效文件/合并导入/覆盖恢复原备份计数一致、实验档案 JSON+MD 均在、0 console error/0 ≥400（详见 D-051 与 implementation-plan）。

### 3.48 学习中心经典专著研读：Luenberger《投资科学》+ Hull《期权、期货及其他衍生品》（S4-009，D-052）
- **章节**：`docs/tutorial/` 新增 12 讲原创中文讲义：投资科学 `10-investment-science-cashflow`（order 11）、`11-investment-science-utility-portfolio`（12）、`12-investment-science-capm-apt`（13）、`13-investment-science-performance`（14）、`14-investment-science-derivatives`（15）、`15-investment-science-risk-capstone`（16），category `投资科学`；Hull `16-hull-futures-hedging`（17）、`17-hull-rates-swaps`（18）、`18-hull-options-binomial`（19）、`19-hull-bsm-greeks`（20）、`20-hull-volatility-strategies`（21）、`21-hull-credit-risk-var`（22），category `Hull 衍生品`。每讲含 frontmatter `title/order/summary/category`、学习目标、核心概念/公式/数值示例、在软件里动手/纸面推演、常见误区、`## 自测题` + `### 参考答案`、下一步；`DocsService` 自动枚举与返回 `read_minutes`，无需后端接口改动。
- **前端**：`LearnPage.tsx` 新增 `BookTrackDef`/`BOOK_TRACKS` 两书定义与「经典专著研读」区域（书系卡 + 进度 x/6 + 讲义卡片），`stagedSlugs` 合并基础阶段与书系 slug，Hero/统计 fallback 22、PageHeader 副标题、Guide 说明更新；`styles.css` 新增 `.learn-book-tracks/.learn-book-track*`；`CommandPalette` 关键词扩展；`SettingsPage` 学习中心计数更新为 10 章基础 + 12 讲经典 + 69 词条。学习进度、自测、概念已读、备份自动覆盖新章节。
- **词典/教程**：`glossary.ts` `GLOSSARY_CATEGORIES` 增「经典金融理论」，新增 14 词条（`time-value-npv`、`bond-duration-convexity`、`expected-utility`、`efficient-frontier`、`capm-apt`、`performance-attribution`、`forward-futures-pricing`、`interest-rate-swap`、`binomial-option-pricing`、`black-scholes-merton`、`option-greeks`、`volatility-smile`、`value-at-risk`、`credit-risk-cds`），每条含 docSlug 到新讲义；共 69 条/8 类；`docs/tutorial/00-start-here.md` 更新学习中心说明与两书阅读路径；**全部原创导读、非原书照抄；衍生品章节仅理论、不接入交易/回测、不构成投资建议**。
- **验证**：文档审计 22 章、69 词条无坏链/重复；`npm run build:ui` 通过；`pytest` 74 passed；Electron 0 console error/0 ≥400（22 章/2 书系/自测解析/8 类 69 词条实测）。

### 3.49 日志与诊断包（PLT-003，D-053）
- **后端**：`diagnostics.py`：`EventLog(<data_dir>/logs/events.jsonl, max_items=300)`（线程安全 deque + JSONL append；消息清洗 ≤300；>512KB 压缩为最近 300；读取容忍损坏行）；`AppServices.events` 注入 `ProviderRegistry.event_sink`；`ProviderRegistry.mark_error` 记 provider warning；`main.py` `ServiceError` handler 记 api 事件（4xx info/5xx warning），未处理 `Exception` handler 记 error 并返回统一 JSON 500；`ProviderRegistry.snapshot()` 补全 10 个 provider（新增 `eastmoney_flow/report/f10`）；`Settings.logs_dir`。
- **诊断包**：`GET /api/system/diagnostics?limit=100`（clamp 1..300）→ `format:"tradegame-diagnostics", version:1, generated_at, app, system, data{data_dir,cache,watchlist_count,alerts_rules,alert_log_total,journal_total,learning_counts,screener_pool,screener_presets,directories{daily,experiments,research,logs},tracked_dirs_total_bytes,logs_events}, recent_events, privacy_note, read_only`；`GET /api/system/diagnostics/export` → `{ok, filename, format, content_type, generated_at, size_bytes, content, summary{providers,events,daily_files,experiments}, privacy_note}`；所有字符串中用户 home 目录替换为 `~`；不包含自选备注/复盘日志正文/API Key/账户信息。
- **前端**：`DiagnosticsPanel.tsx` 挂 `SettingsPage`：摘要 4 格（数据源数/异常、数据体积、最近事件数、生成时间）、导出诊断包 JSON、刷新最近事件、折叠事件列表（level/category/time/message）；`types.ts` 增诊断类型；CSS `.diagnostics-*`/`.diag-*`。
- **测试**：`backend/tests/test_diagnostics.py` 2 项（EventLog 环形/落盘/重读/截断；bundle/export/providers 10/隐私不含私人内容/400 与 provider 事件/导出事件/limit）；全量 pytest 76 passed；Electron `#/settings` 实测 10 providers、触发 400 后事件记录、导出诊断包成功（故意触发的 400 除外无错误）。

### 3.50 自动化回归：前端单测 + Electron 冒烟脚本（PLT-007，D-054）
- **前端单测**：`tests/frontend/core.test.mjs`（`node:test` + Vite SSR `ssrLoadModule`，无新增依赖）：`format.ts`、`metrics.ts`、`indicators.ts`（公式/边界/参数默认值/无前视前缀一致性）、`glossary.ts` + `docs/tutorial`（69 词条/8 类/14 经典金融理论/22 章/frontmatter/标准章节/docSlug/related 链接）。
- **Electron 冒烟**：`scripts/smoke-electron.cjs`（Node 22+ 内置 fetch/WebSocket 直连 CDP，无 Playwright 依赖）：连接 `--remote-debugging-port=9333`，只读巡检 19 个路由/页签（全景、行情 5 tab、基金、实验室、回测、日常 4 页签、学习中心 22 章/2 书系、投资科学01/Hull BSM04 自测题解析、词典 69/8 类、BSM 词条延伸阅读、设置备份/诊断/10 providers），收集 console error/exception/HTTP>=400，JSON 报告且非零退出；`package.json` 增 `test:ui`、`smoke:electron`、`verify`。
- **验证**：`npm run test:ui` 5/5 passed；`smoke:electron` 19/19 ok 0 错误；pytest 76 passed；`build:ui` 通过。

### 3.51 A 股法定节假日交易日历（S1-024，D-055）
- **数据**：`scripts/build_cn_trade_calendar.py`（AkShare `calendar_trade_date_hist_sina`，兼容旧名）生成 `backend/tradegame_backend/data/cn_trade_dates.json`（2018-01-01~2026-12-31，2184 交易日，source/fetched_at/start/end/available_last_date）。
- **后端**：`trading_calendar.py`（`is_trade_day`/`previous_trade_day`/`describe_calendar`/`calendar_meta`；范围外工作日回退并标 `covered=false`）；`realtime.latest_trade_date/get_market_status` 使用交易日历：节假日与周末 `closed/休市/is_trading=false`，交易日 09:15 前 `trade_date` 为上一交易日、之后为当日；`/api/market/status` 增 `is_trade_day`/`calendar`；`/api/system/status` 增 `trading_calendar`；预警轮询、复盘草稿、缓存 TTL 等统一使用该状态。
- **前端/词典**：`types.ts` `MarketStatus`/`SystemStatus` 扩展；`SettingsPage` 运行环境显示交易日历范围、路线图更新；`glossary.ts` `market-status` 更新；教程 `01-market-and-rules` 更新；巡检报告标注已修复。
- **验证**：`test_trading_calendar.py` 3 项（2026 国庆/春节/周末、2026-10-08 各时段、最新交易日、超范围回退、API/system 状态）；全量 pytest 79 passed；`npm run verify` 通过；Electron 状态 `is_trade_day:true`/`calendar.covered:true` 与设置页显示正确；`smoke:electron` 19/19。

### 3.52 东财板块限流：概念 / 地区 / 行业新浪真实备用源（S1-018 部分，D-056）
- **背景**：东财 `push2.eastmoney.com/api/qt/clist/get` 仍对当前 IP 限流（`RemoteDisconnected`）；此前仅行业板块有新浪备用源（`newSinaHy.php`，`new_xxx` 代码），概念 / 地区在东财限流时回退演示数据。2026-12-21 实测新浪分类板块接口 `https://money.finance.sina.com.cn/q/view/newFLJK.php?param=class|area|industry` 可返回概念（`gn_xxx`，172 个）/ 地区（`diyu_xxx`，31 个）/ 分类行业（`hangye_xxx`，84 个）的涨幅、领涨股等字段。
- **`SinaAltProvider`（`realtime.py`）**：
  - `_fetch_raw(cache_key, url, params)`：按 `(cache_key)` 缓存原始解析字典 30 秒（`_lock` 线程安全）；解析文本首 `{` 至末 `}`；每行按逗号拆分至少 13 段（`code,name,count,avg_price,?,pct_chg,inamount,outamount,lead_symbol,lead_pct_chg,lead_price,lead_pct2,lead_name`）。
  - `_industry_raw()` → `newSinaHy.php`（`new_xxx` 传统行业）；`_class_raw(kind)` → `newFLJK.php`，`concept→param=class`、`region→param=area`、`industry2→param=industry`；`_boards_from_raw()` 输出 `{code,name,pct_chg(2 位),main_inflow:null,lead_stock:{symbol,code,name,pct_chg}}`，按 `pct_chg` 降序；`get_alt_boards(kind,limit)` 分派 concept/region/industry。
  - `_raw_for_code(code)` 按前缀选择缓存：`gn_→concept`、`diyu_→region`、`hangye_→industry2`、其余 `new_→industry`；`_parts_for_code` 先精确查找，未命中时按小写不区分大小写回查（新浪部分概念 code 含大写，如 `gn_CXOgn`）；`get_sector_info(code)` 返回规范 `code=parts[0]`（可把请求的小写 `gn_cxogn` 归一为 `gn_CXOgn`）、`name/pct_chg/main_inflow:null/lead_stock`；不存在抛 `ProviderError`。
  - `get_industry_members(code,limit)` 走 `Market_Center.getHQNodeData?node=<code>&sort=changepercent&asc=0&num=limit`（`gn_`/`diyu_` 节点同样支持）；`get_industry_count(code)` 走 `Market_Center.getHQNodeStockCountSimple?node=<code>`（失败返回 null，不阻断）。
- **`SituationService`（`situation.py`）**：
  - `get_sectors(kind,limit)`：`always_try=True`，fetch 内先检查 `not force_demo and registry.available("eastmoney_list")` 再调用东财；失败记录 `primary_error/primary_latency` 后调用 `sina_alt.get_alt_boards(kind,limit)`。返回 `{kind,label,items,trade_date,_source:"sina",_source_label:"新浪财经（备用源）",_primary_error,_primary_latency_ms}`；`label` 为 `行业板块（新浪备用源）` / `概念板块（新浪备用源）` / `地域板块（新浪备用源）`。`_cached` 将主源错误记为 `eastmoney_list` error（冷却 120s 或按错误消息 90/300s）、将 `sina` 记 ok；若新浪也失败则回退缓存或演示。冷却期内 fetch 会因 `available("eastmoney_list")==false` 直接跳过东财而走新浪，避免继续撞限流。
  - `get_sector(code)`：正则 `(?:new_|gn_|diyu_|hangye_)[A-Za-z0-9_]+` 识别新浪代码；fetch 先 `get_sector_info(code)` 取规范化 `info["code"]`，再用规范 code 调 `get_industry_count/members(code,100)`（总数更少时截断）；返回 `members/lead_stock/members_total/members_partial/stats` 与 `source_label=新浪财经（备用源）`；缓存键用 `cache_code=board_code.lower()`；新浪失败回退缓存/演示。`BKxxxx` 路径保持不变；其他非法代码 400 文案列出 `BKxxxx/new_xxx/gn_xxx/diyu_xxx/hangye_xxx`。
- **前端/文案/词典**：`SectorPage` 说明区分三类新浪来源与「无主力净流入显示 —」；`SectorPanel` 看什么/口径/脚注同步（东财 Top 20，新浪最多 100）；`glossary.ts` `sectors` 更新；`daily/review.py` 复盘 `sectors` 说明改为三类均回退新浪、无主力净流入显示 —。
- **本题未做/限制**：资金流排行（`clist` f62）与个股资金流（`fflow`）保留 stale 缓存 → 明确标注的演示数据策略（限流冷却照常记录），未接入定义/字段不一致的新浪/同花顺资金流；资金流 3/5 日窗口在本批次尚未实现（**2026-12-21 D-057 已补，见 3.53**）；风格板块无接口。
- **测试与实测**：新增 `backend/tests/test_sector_fallback.py` 3 项：① `test_sina_alt_boards_and_info_from_classification_cache`（假 `_fetch_raw` 覆盖概念/地区/行业 + 混合大小写 `gn_cxo`→`gn_CXO`、排序、领涨股、缺失报错）；② `test_sectors_concept_region_sina_fallback_and_sector_detail`（东财抛错 → 三类列表 200 且 `source=sina`/label 正确、`main_inflow=null`、`eastmoney_list` 记 error；概念/地区详情 `gn_`/`diyu_` 200 含 40 只总数、partial 口径、非法代码 400）；③ `test_sectors_fallback_still_works_when_eastmoney_in_cooldown`（预置 `eastmoney_list` error 冷却，确认不调用东财仍返回概念新浪列表）。全量 pytest **82 passed**；`npm run test:ui` 5/5；`npm run build:ui` 通过；真实网络探针（2026-12-21 盘后）：行业/概念/地区列表均 `source=sina`（如概念 信息安全 +8.19% 拓尔思、地域 安徽省 +2.69%、行业 飞机制造 +5.17%）；详情 `gn_CXOgn` 与 `gn_cxogn` 均归一为 `gn_CXOgn`（CXO概念，24/24 成分）、`gn_xxaq` 信息安全 15/15、`diyu_310000` 上海市 100/446 partial、`new_zzhy` 造纸行业 24/24。Electron 实测：概念/地区 tab 显示 `新浪财经（备用源）` 与 12 条真实板块，点击信息安全进入 `#/sector/gn_xxaq`（15 行、全部 15 只口径、`main_inflow` 显示 —、无演示警示），`#/sector/gn_CXOgn` 与 `#/sector/gn_cxogn` 均显示 CXO概念 24 行与新浪备用源徽标；0 控制台错误/0 ≥400；`smoke:electron` 19/19。
- **文档**：`docs/decisions.md` D-056、`work-items.md` S1-018/S1-008/R-003/S2-007、`implementation-plan.md`、`README.md`、`AGENTS.md`、`docs/product/system-audit-2026-12-20.md`、`docs/research/data-sources-phase1.md`（顶部更新说明）。

### 3.53 资金流排行 3日 / 5日窗口（S1-010 部分，D-057）
- **后端**：`realtime.py` 增 `MONEYFLOW_PERIODS`（today/3d/5d 的 fid、fields、pct/flow/ratio 字段）与 `EastmoneyRealtimeProvider.get_moneyflow_top(period, po, limit)`；多日 items 非盘中字段 null，`pct_chg` 取窗口涨跌幅（f127/f109）；`get_top` 保留给异动雷达。`DemoRealtimeProvider.moneyflow(limit, trade_date, period)` 用 `_seed_for(symbol, date, f"demo-moneyflow-{period}")` 确定性生成 3/5 日数据（与今日不同）。`SituationService.get_moneyflow(limit, period)` 校验三值、返回 `period_label`/`pct_label`、缓存键 `moneyflow:{period}:{limit}`；`api.py` `/market/moneyflow` 增 `period` 参数（默认 today）。
- **前端**：`MoversFlowPanel.tsx` 增 `FLOW_PERIODS` 周期 chips（今日/3日/5日，`aria-pressed`），`useLiveApi` 依赖 `flowPeriod`；表头第三列用 `moneyflow.data.pct_label ?? '涨跌幅'`；脚注 `{period_label}主力净流入排行…`；口径说明写明多日窗口为东财按周期汇总、不是简单外推/复合收益，限流回退缓存或演示。`types.ts` `MoneyFlowResponse` 增可选 `period_label`/`pct_label`。
- **词典**：`main-inflow` 增全景今日/3日/5日字段、周期汇总 caveat 与 3/5 日限流标注。
- **测试**：新增 `backend/tests/test_moneyflow_periods.py` 2 项：`test_moneyflow_demo_periods`（三周期 200/字段/标签/limit/排序/symbol/确定性/默认 today/非法 period 400）与 `test_eastmoney_moneyflow_top_field_mapping`（假 `_clist` 断言 fid/fs/fields/pz/po、f13、f3 哨兵值、周期字段、null 字段、未知周期 ProviderError）。全量 pytest 84 passed；`npm run test:ui` 5/5；`npm run build:ui` 通过。
- **实测**：Electron 真实模式（东财 `clist` 限流→source=demo 徽标）：资金流 tab 今日/3日/5日 chips 切换后表头 `涨跌幅`/`3日涨跌幅`/`5日涨跌幅` 与脚注 `今日/3日/5日主力净流入排行` 正确，净流出 Top 8 正常，`/api/market/moneyflow?limit=8&period=3d|5d` 均 200；0 控制台错误/0 ≥400；`smoke:electron` 19/19。限制：真实东财 3/5 日字段因限流未现场复核（映射来自 AkShare）；真实备用源未接入，东财失败仍回退 stale/演示。

### 3.54 性能基线本地采样与展示（PLT-004，D-058）
- **后端**：新增 `performance.py`：`RequestMetrics(max_samples=1000)` 线程安全环形缓冲；`record(method, route, status, duration_ms)` 仅存路由模板/状态/耗时；`percentile` 最近秩 p50/p95/p99；`summary` 输出 overall（保留样本 p50/p95/p99/max/avg + 生命周期 total_requests/error_requests + samples_kept/capacity）与按 `(method, route)` 汇总的路由列表（默认 top 50，`routes_limit` 1–100）；`build_performance_snapshot` 输出 `tradegame-performance` v1（`app/runtime/requests/notes`）。`main.py`：`TRADEGAME_PROCESS_STARTED_AT`（electron 注入 epoch）→ `boot_seconds`/`boot_basis=electron_spawn`，否则 `module_import`；HTTP middleware 仅记录 `/api/*` 的路由模板（`request.scope["route"].path`）与状态/耗时，不记录查询串/请求体/响应体；`AppServices.performance`；`GET /api/system/performance?routes=50`（`routes` 由 `RequestMetrics.summary` 钳制 1–100）。`diagnostics.build_bundle` 增 `performance`（top 20）并在 `privacy_note` 说明。
- **前端**：`src/lib/perf.ts` 采集 navigation/paint、`tg:app-mounted`（App `useEffect`）、`tg:first-api-response`（`api/client.ts` 首个成功响应）、前端 API 调用耗时/错误、`PerformanceObserver('longtask')`、`performance.memory`、resource 统计；暴露 `window.__tradegamePerf.snapshot()`；`api/client.ts` 用 try/finally 记录每次请求耗时且不改变错误处理。`PerformancePanel.tsx` 挂设置页（诊断面板之后）：4 张摘要卡、后端路由延迟表、前端会话明细、采样说明、刷新采样；`types.ts` 增 `PerformanceSnapshot/PerformanceRouteStat/PerformanceRequestsSummary`；`styles.css` 增 `.performance-panel/.perf-*`；`smoke-electron.cjs` 设置页断言性能面板；`scripts/perf-baseline.cjs` + `npm run perf:baseline`。
- **测试与实测**：`backend/tests/test_performance.py` 2 项（`RequestMetrics` 分位数/路由/环形/重置/boot 计时；API middleware 路由模板聚合 `/api/docs/{slug}`、4xx 计数、`/api/system/performance` 数值、routes 钳制、diagnostics `performance` 与隐私）；全量 pytest **86 passed**；`npm run test:ui` 5/5；`npm run build:ui` 通过；`smoke:electron` 19/19。冷启动基线（2026-12-21，Windows 11 / Python 3.12.12 / Electron 45.8.2 / 1440×900 / 真实模式）：后端 boot 0.839s（electron_spawn），进程派生 → app mounted 3.33s、FCP 3.36s、首个 API 响应 3.50s；页内 DOMContentLoaded/load 171.7ms、FCP 296ms、首个 API 响应 436ms、长任务 2 个（129ms/最大 77ms）、JS 堆 12.78MB；启动 18 个 API 请求 p50 161.75ms / p95 534.18ms / 0 错误。运行期设置页：首个 API 响应 534ms、页面挂载 328ms、FCP 368ms、后端 p95 679–793ms、刷新采样计数 19→21、0 控制台错误/0 ≥400；`npm run perf:baseline` 输出 ok=true。
- **局限**：采样在内存、最多 1000 条、重启清零；不是 APM/持续监控与自动门禁；总体 total/error 为生命周期计数而分位/路由基于保留样本；最近秩分位无插值；冷启动受本机缓存/杀毒/网络影响；未采集 Electron 主进程/后端 RSS；前端 longtask/memory 依赖 Chromium。

### 3.55 无障碍与色觉友好（PLT-005，D-059）
- **偏好模块**：`src/lib/a11y.ts`：`A11Y_STORAGE_KEY='tg.a11y.v1'`、`DEFAULT_A11Y_PREFS={density:'comfortable',dirGlyphs:true,reduceMotion:false}`、`normalizeA11yPrefs` 容错、`loadA11yPrefs`/`saveA11yPrefs`（写 localStorage + 派发 `tg-a11y-changed`）、`initA11yPrefs`（main.tsx 启动调用，设置 `<html data-density/data-dir-glyphs/data-reduce-motion>`）、`activateOnKey`（Enter/Space 且忽略子控件事件）。
- **设置页**：`AccessibilityPanel.tsx` 挂设置页（性能基线之后）：方向符号 开启/关闭、密度 舒适/紧凑、减少动效 跟随系统/减少动效、恢复默认、banner 提示保存成功；仅本机 localStorage，不参与计算、不上传、不进入备份。
- **CSS**：`--text-faint` `#5f7087→#7b8da4`（对 panel/panel-2 对比度 5.15/4.77:1；text/muted/up/down/accent 亦 ≥4.5:1）；方向 ▲▼ 伪元素（`.num/.stat-value/.stat-card-value/td.num > span` 的 `.up/.down`，排除 `.perf-route-table` 与 `.index-pill-dot`）；`.text-warn`；skip-link（聚焦 top 8px）；全局 `:focus-visible` 2px accent 焦点环 + 可点击行内缩进焦点环；`data-density="compact"` 紧凑内边距/行高/字号/卡片间距；`prefers-reduced-motion` 与 `data-reduce-motion="on"` 缩短动画/过渡与取消平滑滚动。
- **键盘/语义**：`App.tsx` 增加跳过链接按钮、`main#main-content tabIndex=-1 aria-label`、`aside aria-label`；导航保持 `aria-label`/`aria-current`；`SectorPanel`、`MoversFlowPanel`（异动与资金流表）、`SectorPage` 成分股表、`SectorFinancialCompare` 财务表行加 `tabIndex=0`、`aria-label` 与 Enter/Space 导航；`FactorLabPanel` 两处高相关警告类 `down→text-warn`。
- **测试/实测**：`tests/frontend/core.test.mjs` 第 6 项（默认值/非法输入回退/部分字段合并）；`smoke-electron.cjs` 设置页断言 `.a11y-panel`。Electron CDP 实测默认 dataset、▲▼ `::after`、装饰点 none、skip-link 聚焦 top 8 与点击聚焦 main-content、aria-current、紧凑 padding/表格行高变化、关闭符号后 none、减少动效 transition 0.15s→1e-05s、恢复默认、板块表首行 Enter 跳转 `#/sector/new_fjzz`；0 控制台错误/0 ≥400；`npm run test:ui` 6/6；`npm run build:ui` 通过；`smoke:electron` 19/19；pytest 86 passed。
- **局限**：未做读屏软件逐页人工测试与 axe 扫描；自选观察池等复杂行内控件表格未逐行加键盘激活；密度仅两档而非字号滑杆；▲▼ 为 CSS 视觉增强不进入复制文本；对比度抽检核心颜色变量，未全面审计图表色板；显示偏好仅 localStorage 不随备份迁移。

### 3.57 多源行情抽样交叉校验（S1-020，D-060）与交易日历覆盖提醒（D-061）
- **多源校验模块 `source_validation.py`**：固定样本 `SAMPLE_INDICES` 7 个（上证/深证/创业板/沪深300/中证500/科创50/上证50）与 `SAMPLE_SECURITIES` 5 个（贵州茅台/宁德时代/沪深300ETF/黄金ETF/国债ETF）；`parse_sina_quotes`（新浪简版指数成交额万元×10000、全量个股/ETF 涨跌幅由现价/昨收计算、成交额元）、`fetch_tencent_quotes`（复用 `TencentProvider.get_quotes`，成交额已换算元）、`fetch_eastmoney_quotes`（ulist.np，失败抛错记录）、`FIELD_TOLERANCES`（price abs 0.02 / rel 0.05%；pct_chg abs 0.03pp；amount abs 1万 / rel 0.5%）、`compare_value`/`compare_quotes`/`summarize_rows`、`check_breadth_consistency`（7 项）、`build_validation_report`（`tradegame-source-validation` v1）、`render_markdown_report`、`run_validation(fetchers=..., breadth_fetcher=...)` 支持注入离线测试。
- **脚本**：`scripts/validate_market_sources.py` 手动只读，`--out` JSON / `--md-out` Markdown；生成 `docs/research/source-validation-2026-12-21.json|md`。2026-12-21 实跑：腾讯/新浪 12/12 可用；东财 ulist/breadth `RemoteDisconnected` 记不可用；Tencent vs Sina price 12/12、pct_chg 12/12、amount 11/12 一致，唯一差异 **创业板指 sz.399006 成交额**（腾讯 3426.70 亿 vs 新浪简版 1267.84 亿，相对差 63.0%），据此明确新浪简版指数成交额不用于两市成交额校验/替代；个股/ETF 成交额差 <0.001%、涨跌幅差 ≤0.005pp 在容差内；东财广度线上内部一致性本次因限流未校验（代码/测试已覆盖）。
- **交易日历覆盖提醒（D-061）**：`trading_calendar.py` 增 `calendar_freshness(meta, today=None)`（`ok`/`ending_soon`/`expired`/`unavailable`、`days_remaining`、`refresh_needed`、`warning`、`refresh_command`）并并入 `calendar_meta(today=None)`；`/api/system/status.trading_calendar` 含新字段；`SettingsPage` 顶部 `.calendar-warning` 黄色 `role="status"` 提示；`types.ts` 同步。2026-12-21 AkShare `calendar_trade_date_hist_sina` 返回 8797 行、最后 2026-12-31，无 2027 数据；当前提醒剩余 10 天与更新命令 `--end 2027-12-31`。
- **测试**：`backend/tests/test_source_validation.py` 4 项（新浪解析/单位/涨跌幅；容差与汇总；广度一致性；注入 fetcher 报告与 markdown/降级）；`test_trading_calendar.py` 增 freshness 测试；全量 pytest **91 passed**；前端无逻辑改动（Settings 警告 + 类型），build/test:ui 通过；Electron 设置页显示日历提醒；`smoke:electron` 19/19。

### 3.58 资金流备用源探测与个股资金流历史端点修正（S1-018 / S1-010 / S2-004，D-062）
- **探针模块/脚本**：`backend/tradegame_backend/fund_flow_probe.py`（`parse_sina_board_rows` 归一化新浪板块净流入；`run_probe()` 探测东财 clist/ulist、push2/push2his fflow、新浪板块/个股今日/个股历史、同花顺；`_timed` 记录可用/耗时/错误；`ths` 401 记不可用）；`scripts/probe_fund_flow_sources.py --out` 手动只读；报告 `docs/research/fund-flow-probe-2026-12-21.json|md`；`backend/tests/test_fund_flow_probe.py` 2 项（新浪板块字段归一化；`get_fund_flow` push2his 优先、失败回退 push2、双失败抛错）。
- **探测结果**：东财 clist/ulist `RemoteDisconnected`；push2 fflow 返回 1 行（lmt=30/60 仍 1 行）；push2his fflow 返回完整 30/60 行；新浪 `ssl_bkzj_bk` 可用但为板块净流入（全部单口径），不接入个股排行；新浪 `ssl_qsfx_zjlrqs` 仅有 netamount/r0_net 无 r1–r3 分档、`ssi_ssfx_flzjtj` 仅当日；同花顺 401。
- **端点修正**：`EastmoneyRealtimeProvider.get_fund_flow` 主 URL 改为 `push2his.eastmoney.com`；若异常或无 klines 再试 `push2.eastmoney.com`；两失败才抛错由服务层回退 stale/演示。解析与窗口逻辑不变。实测真实 API（临时数据目录、`force_demo=False`）：`sh.600519` `days=30` → 200、`source=eastmoney_flow`、`is_demo=false`、30 行（2026-11-10~2026-12-21）、1/3/5/10 日窗口 -3.31/-6.37/-10.67/-17.56 亿；`sz.300750` 30 行、今日 +1.47 亿；`sh.510300` 仍 400 不支持。大盘资金流排行（S1-010）继续 stale→演示；S2-004 标 ✅，S1-010/S1-018 保持部分完成。
- **验证**：全量 pytest（含 `test_fund_flow_probe.py` 2 项）最终 93 passed；`npm run test:ui` 6/6；`npm run build:ui` 通过；Electron 详情页资金流向 tab 实测真实数据与窗口正常、`smoke:electron` 19/19。

### 3.59 场外基金真实净值（S5-001，D-063）
- **数据层 `backend/tradegame_backend/fund_data.py`**：`EastmoneyFundProvider`（name=`eastmoney_fund`）：
  - `https://fund.eastmoney.com/pingzhongdata/{code}.js` 为主源：解析 `fS_name`、`Data_netWorthTrend`（`x` 毫秒转北京时间日期、`y` 单位净值）、`Data_ACWorthTrend`（日期/累计净值）、`Data_fluctuationScale`（`categories/series` 最新规模，亿元）、`Data_currentFundManager`（现任经理姓名去重）；单位/累计净值缺失时互相兜底，非法日期/非正净值跳过。
  - `https://api.fund.eastmoney.com/f10/lsjz?fundCode=&pageIndex=1&pageSize=20` 仅用于最新披露补全（需要 `Referer: https://fundf10.eastmoney.com/jjjz_{code}.html`；上游 pageSize 上限 20）；失败/异常静默返回 `[]`，不阻断主历史。
  - `https://fundf10.eastmoney.com/jjfl_{code}.html` 解析管理费率/托管费率/销售服务费率（HTML 去标签后正则 `label + 数字%`，转小数，`---`/缺失→null）；>=500 或异常重试 1 次，最终失败返回空（服务层回退 `catalog.py` 的 `fee_rate` 并标 `fee_source="catalog"`）。
  - `merge_nav_series(parsed, latest_rows)` 把 lsjz 新日期并入单位/累计净值映射，保留 pingzhongdata 已有值；lsjz `LJJZ="--"` 不覆盖已有累计净值。
- **服务层 `FundService(settings, registry, provider)`**：
  - 缓存：每只基金独立内存缓存 `code -> (timestamp, dataset)`（交易 30 分钟 / 休市 2 小时，基于 `get_market_status().is_trading`）；每只独立 4 线程并发获取，单只失败不影响其他。
  - 回退链：新鲜缓存 → 网络成功（`registry.mark_ok`）→ 网络失败（`registry.mark_error(..., cooldown=120s)`）时 stale 缓存（`stale=true`、`data_note` 提示可能滞后）→ 无缓存则演示数据（`is_demo=true`、`source="demo"`、`data_note` 写明真实源失败原因）；强制演示模式（`force_demo=True`）或 registry 冷却且无缓存也走演示；不写 parquet。
  - 指标：真实模式用累计净值（`nav_basis="cumulative_nav"`，取近 3 年 `end-3*365-7d` 切片，至少 60 个交易日）；`_compute_metrics(slice_3y, 0.02)` 给出 `annualized_return`（→`return_3y_annualized`）、`annualized_vol`、`max_drawdown`、`sharpe`、`calmar`；`_period_return(series, days)` 用 `end - days` 自然日窗口内首尾点近似 1 月(30)/3 月(91)/6 月(183)/1 年(365) 收益；不足/异常返回 null。`_monthly_series` 取近 3 年月末累计净值（约 37 点，附加同日 `unit_nav`）。
  - 教学星级：仅真实行、样本内按近 3 年夏普排名分位（≤20% 5 星、≤40% 4、≤60% 3、≤80% 2、其余 1），样本 <3 只或夏普缺失为 null；每行 `rating_note` 明示演示方法/非晨星官方/样本数。演示行保留 3–5 确定性星级并标“演示星级”。
  - 汇总：`real_count/demo_count/stale_count`；`sample = 真实行（若有）否则全部`，`summary.{avg_return_1y,avg_fee_rate,avg_rating}` 只统计 sample 有效值，`sample_count=len(sample)`；`data_as_of=max(nav_date)`；顶层 `source` 为 `eastmoney_fund`（全真实）/ `mixed`（部分演示）/ `demo`（全演示），`is_demo = demo_count>0`，`mixed = real_count>0 and demo_count>0`；`disclaimer` 按全真实/混合/全演示三套文案，全真实附 stale 数量说明。
- **API `/api/funds/overview` 新字段**：顶层 `source_label,mixed,real_count,demo_count,stale_count,data_as_of`，`summary.sample_count`；基金项 `custody_fee,sales_service_fee,fee_source,rating_note,aum_date,managers,stale,data_note,nav_date,latest_nav,latest_cumulative_nav,nav_basis`，`rating/阶段收益` 可 null；`nav_series[]` 保留 `{date,nav,unit_nav?}`（真实行 `nav` 为累计净值）。`ProviderRegistry` 新增 `eastmoney_fund`（`LABELS`/`NOTES`/初始化列表/`SOURCE_LABELS`），provider 总数 11；`diagnostics` 与 smoke 断言同步。
- **前端 `FundsPage.tsx`/`types.ts`**：按 `mixed/is_demo/stale_count` 切换 banner 文案与颜色（真实为蓝色说明，混合/演示/缓存为黄色提示）；统计卡 `sample_count` 文案区分演示/真实；表格逐行「演示」「缓存」徽标、null 显示 `—`、可键盘 Enter/Space 选中；详情显示月线累计净值 ECharts、8 指标卡（近1/3/6月、近1年、近3年年化、最大回撤、年化波动、夏普）、单位/累计净值、管理/托管/销售服务费、规模及日期、经理、教学星级与口径说明；`GlossaryLink id="fund-nav"`；路线图显示 S5-001 已完成、S5-002/S5-003 下一步；`SourceBadge` 使用 `source_label` 而非固定“演示数据”。
- **测试/实测**：`backend/tests/test_funds_real.py` 3 项（解析与合并/费率 HTML、真实模式指标+星级+缓存+stale、部分失败 mixed + registry 健康 + force_demo 不触网）；`test_diagnostics.py` 与 `smoke-electron.cjs` 更新为 11 provider；`tests/frontend/core.test.mjs` 与 smoke 更新为 70 词条（`test:ui` 6/6、smoke 19/19、`funds` 等待真实接口 4.5s）。2026-12-21 真实模式 10/10 真实、约 1.88s、`as_of=2026-12-21`；Electron `#/funds` 实测真实净值、无演示徽标/无 4xx；全量 pytest 96 passed。
- **局限**：数据源为公开非官方接口、可能限流/改版；累计净值未按红利再投资复利；阶段收益按自然日窗口近似；各基金净值日期不同步；费率回退目录值可能非最新；星级为小样本自造教学口径，非晨星官方评级、不构成投资建议。

## 4. 前端设计

### 4.1 页面与路由

- `#/`：新的 `SituationPage`（态势全景）取代旧 Dashboard（旧 DashboardPage 删除或改为重定向）；导航标签“全景”（原“总览”）。
- `#/market/:symbol`、`#/sector/:code`、`#/funds`、`#/lab`、`#/backtest`、`#/learn`、`#/learn/:slug`、`#/learn/glossary`、`#/learn/glossary/:id`（旧 `#/glossary`、`#/glossary/:id` 兼容）、`#/settings`；行情页支持 `?tab=tape|disclosures|fundflow|fundamentals` 深链（见 3.21）。
- 全局 `Ctrl+K` 搜索弹窗（CommandPalette）：数据来源为 `/api/instruments` + 本地页面列表 + `/api/docs` + 本地 `GLOSSARY_ENTRIES`（「概念」分组）；支持键盘上下/回车/Esc；`?` 打开快捷键与帮助弹窗。

### 4.2 态势全景布局（1440×900 基准）

```
PageHeader（紧凑）：标题“态势全景” + 副标题 + 市场状态/数据时间 + 刷新按钮
┌ 顶部资产条：8 个指数快捷卡（名称/点位/涨跌幅/小 sparkline）──────────────────┐
├ 第一排：指数分时三联（2/3 宽）           │ 市场广度与温度（1/3 宽）          ┤
│  3 × IntradayMiniChart（价/均价/量）      │  涨跌家数分布条 + 明细             │
│  hover 时间同步联动                        │  涨停/跌停/炸板/连板/最高板         │
│                                            │  两市成交额 + 温度仪表/公式说明     │
├ 第二排：板块主线（行业/概念/地区 tabs）    │ 异动雷达 / 资金流排行（tabs）       ┤
│  排行榜表格（Top 12–15）                   │  涨速 / 5分钟涨跌 / 成交额          │
│  领涨股可点；行可点进板块页                │  主力净流入 / 净流出 Top 10         │
├ 第三排：自选观察池（分组/排序/实时快照）   │ 快讯 / 自选公告（tabs）             ┤
│  价格/涨跌幅/成交额/换手/迷你走势/备注      │  时间线 + 来源链接 + 刷新            │
└───────────────────────────────────────────────────────────────────────────┘
底部（折叠）：口径词典快捷入口 / 今日学习 / 数据源状态
```

- 面板实现为独立组件（`src/components/situation/` 或 `src/pages/situation/`）：`IndexStrip`、`IntradayPanel`、`BreadthPanel`、`SectorPanel`、`MoversFlowPanel`、`WatchlistLivePanel`、`NewsPanel`、`PanelShell`（统一 header/meta/states/menu）。
- 每条数据面板头部使用 `PanelMeta`（`SourceBadge` + 数据时间 + stale/demo 提示 + `?` 口径按钮）。
- 轮询策略：`useLiveApi(loader, deps, intervalMs)`：挂载立即请求；根据 `/api/market/status` 的 `is_trading` 选择轮询间隔（交易中 5–15s，休市 60s 或仅手动刷新）；`document.visibilityState !== 'visible'` 时暂停；请求 in-flight 防重入；失败保留旧数据并显示 stale/error 小标，不整页报错。
- 所有面板独立 loading/empty/error/stale/demo；一个面板失败不影响其他面板。

### 4.3 图表规则（ECharts）

- **分时图**：x 轴用 242 个时间点（category），价格线白色/亮青色、均价线金黄 `#f59e0b`、价格线下方淡面积渐变；量柱在下（红涨绿跌或按行情涨跌着色）；y 轴左价格、右涨跌幅（±%）；昨收虚线/基准；tooltip 显示时间/价/均价/涨跌/成交量；hover 时 3 图时间光标联动（`echarts.connect` 或共享 hover index 状态）；午休压缩不显示空白。
- **温度仪表**：可用简单进度弧/分段条（非必须 ECharts）；展示 0–100 分数、标签、三项分项（涨跌占比/涨跌停对比/指数平均涨跌）；`?` 显示公式与“仅真实行情统计，不含社区舆情”。
- **表格**：紧凑模式，数字 `.num`，红涨绿跌；行高 28–32px；板块行含领涨股小标签；空/加载骨架。
- **配色**：沿用 `--up`（红）/`--down`（绿）/ 黄色强调；同时提供 +/- 符号，不只靠颜色。

### 4.4 全局搜索（Ctrl+K）

- 输入即过滤（本地合并结果，debounce 120ms）：
  - 标的：`/api/instruments?q=`（本地目录，含代码/名称/类型）；可扩展拼音首字母；
  - 页面：静态列表（态势全景/行情/基金/研究实验室/策略回测/学习中心/设置）；
  - 教程：`/api/docs` 标题（本地缓存一次）。
- 键盘：↑↓ 选择、Enter 跳转、Esc 关闭、点击遮罩关闭；`Ctrl+K`/`Cmd+K` 打开；`?` 打开快捷键帮助（Phase 1 可放帮助弹窗）。
- 跳转：标的 → `#/market/{symbol}`；页面 → 对应 hash；教程 → `#/learn/{slug}`。

### 4.5 前端文件规划

```
src/pages/SituationPage.tsx            # 态势全景（组合各面板）
src/pages/SectorPage.tsx               # 板块简页 #/sector/:code
src/components/situation/
  IndexStrip.tsx
  IntradayPanel.tsx                    # 含分时图 option 构造
  BreadthPanel.tsx
  SectorPanel.tsx
  MoversFlowPanel.tsx                  # 异动雷达 / 资金流 两个 tab
  WatchlistLivePanel.tsx
  NewsPanel.tsx
  PanelShell.tsx / PanelMeta.tsx
src/components/CommandPalette.tsx
src/components/Provenance.tsx          # SourceBadge 扩展/配合 PanelMeta
src/hooks/useLiveApi.ts
src/lib/situation.ts                   # 格式化/计算辅助
src/types.ts                           # 新增响应类型
```

---

## 5. 演示数据（Demo）与降级

- 原则：**离线可完整演示；演示数据必须明显标注**；演示与真实不混用（同一响应 `source` 单一；如某项单独降级可用逐项 `is_demo` 并在 UI 标注）。
- 演示内容：
  - 指数快照：基于固定基准价 + 日期种子生成当日涨跌/成交额；
  - 分时：几何随机游走 242 点（09:30–11:30 / 13:00–15:00），生成均价/量；固定种子保证同一天内可复现；
  - 广度：与演示指数/市场温度自洽（涨跌家数、涨跌停、炸板、连板）；
  - 板块：固定 8–12 个行业/概念/地区条目与领涨股（映射到 catalog 内真实代码的演示行情）；
  - 异动/资金流：由演示快照生成 Top 列表；
  - 快讯/公告：固定示例文本 + 明确“演示数据”标签，不冒充真实新闻。
- 每个真实调用失败顺序：fresh cache → 真实接口 → stale cache（标记 stale）→ demo（标记 is_demo）。
- 测试：所有新接口在 `Settings(force_demo=True)` 下可返回 200 且结构完整；`is_demo == True`。

---

## 6. 应用图标设计（替换 Electron 默认图标）

**目标**：一眼识别为“行情/交易图表”工具，清晰、简洁、小尺寸（16–32px）可辨；不使用 Electron 默认原子图标。

- **视觉方案**：深色圆角方形底板（`#0b1422`→`#10233a` 渐变，细青蓝描边）；中央三根红/绿 K 线（红涨绿跌）由左下向右上排列，叠加一条金色/青色上升折线（带节点），右下/左上留白；无文字（避免小尺寸糊成一团）。
- **文件**：
  - `build/icon.svg`（矢量源稿）
  - `build/icon.png`（512×512，透明/圆角）
  - `build/icon.ico`（多尺寸 16/24/32/48/64/128/256，Windows 窗口/任务栏/打包用）
  - `public/icon.png`（Vite 前台/浏览器标签页 favicon）
- **Electron 接入**：`electron/main.cjs` 创建 `BrowserWindow` 时传 `icon: path.join(appRoot, 'build', 'icon.ico')`（或 png，Windows 优先 ico）；`index.html` 增加 favicon `<link rel="icon" type="image/png" href="./icon.png" />`；`app.setAppUserModelId` 已有，打包时在 electron-builder 配置 `win.icon = build/icon.ico`。
- **生成方式**：用 Python/Pillow 在 1024 画布绘制并降采样生成各尺寸 PNG 与 ICO（脚本可放 `scripts/make_icon.py` 便于复现）；绘制后在 Electron 窗口/任务栏与 16px 下检查辨识度。

---

## 7. 测试与验收

### 7.1 后端（pytest，离线 `force_demo=True`）

- 新接口全部返回 200，字段类型/长度正确：`index-strip`（8 项）、`intraday`（242 点）、`breadth`（up+down+flat 自洽、temperature 0–100）、`sectors`（3 类 kind）、`sector/{code}`、`movers`（3 种 metric）、`moneyflow`（inflow/outflow 非空）、`news`（items 非空）、`announcements`（无股票代码/有代码两种情况至少不报错）。
- `watchlist` 新字段在 demo 下可用；增删后返回结构一致。
- 非法参数（未知 symbol / 非法 kind/metric/limit）返回 400/404；`force_demo` 下不访问网络。
- 真实源冒烟脚本：`scripts/smoke_realtime.py`（不在 pytest 中，手动运行，打印各 provider 延迟与样例；失败不影响 CI）。

### 7.2 前端与 Electron

- `npm run build:ui` 通过（tsc strict + vite build）。
- Electron 实测：
  - 首屏 6 区可见/可滚动；真实数据来自腾讯/东财/新浪；点击板块→板块页、领涨股→详情、自选→详情、快讯外链（如允许）；
  - `Ctrl+K` 搜索“茅台/510300/回测”并跳转；
  - 断网/接口失败：显示 stale 或演示并标注；不白屏；
  - 无控制台错误；1440×900 与 1920×1080 截图检查。
- 5 问验收脚本（见 route-design 1.1）逐条回答并截图存档；性能记录：启动时间、首屏接口耗时、轮询间隔。

---

## 8. 与工作项的映射

- 1.1 对应 `R-002/R-003`（初版完成）、`S1-002/S1-003/S1-004/S1-007/S1-008/S1-009/S1-010/S1-011` 的后端与数据部分；
- 1.2 对应 `S1-005/S1-006/S1-007` 前端、`S1-014` 部分；
- 1.3 对应 `S1-008/S1-009/S1-010/S1-011/S1-012`、`S2-007` 简版板块页；
- 1.4 对应 `S1-013/S1-015/S1-016/S1-017`、`PLT-004` 基线。
- 未在 Phase 1 实现（保持待办）：社区/股吧与模拟舆情（已决策不做）、资金流真实备用源（3/5 日窗口已由 D-057 上线，真实返回待复核）、L2 十档/逐笔、风格板块（无接口）、完整快捷键体系、打包安装包。

---

## 9. 风险与回滚

- 接口改版/限流：Provider 失败即熔断冷却 + stale/演示降级；接口路径与字段集中在 provider，改版只需改一处。
- **实测补充（2026-12-19）**：东财 `clist/get` 会限流（`RemoteDisconnected`），而同域 `ulist.np/get`、`push2ex` 池仍可用。因此将东财健康状态拆为 `eastmoney`（广度/公告）与 `eastmoney_list`（板块/异动/资金流），每个线程独立 `requests.Session`，请求加进程内锁串行；行业板块与异动榜在东财失败时回退新浪备用源（`newSinaHy.php` / `Market_Center.getHQNodeData`，行业代码如 `new_zzhy` 可进 `#/sector/new_zzhy`）；资金流/概念地区暂回退演示并标注。`_cached` 支持 `_source/_source_label/_primary_error` 覆盖，实现“主源失败→备用源→缓存/演示”的溯源链。
- 首屏请求过多：合并请求（指数条一次批量；广度用 1 次 ulist + 3 次池 + 1 次快照；榜单只 Top N）；面板级并行；缓存 TTL 分域设置；控制每屏交易时段请求数 < 12 次/15s。
- 视觉过密：三排布局 + 折叠低频面板；1440×900 优先保证核心六区；窄屏（<1180）单列降级。
- 回归：旧 `/api/market/overview` 保留（旧引用可能仍在测试/文档），新首页改用新接口；如不需要后续再清理。
