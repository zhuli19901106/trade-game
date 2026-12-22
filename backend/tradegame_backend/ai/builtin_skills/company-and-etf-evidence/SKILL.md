---
name: company-and-etf-evidence
description: 用户想查个股/指数/ETF 的行情、K 线统计、资金流、F10 基本面、公告研报快讯或 ETF 资料时使用；强调报告期/公告日、累计口径、演示缓存标注与事实/观点分离。
---

# 个股与 ETF 证据

## 工具

- `search_instruments(query, limit)`：按代码/中文名/拼音首字母搜索标的（A 股/指数/ETF/LOF/港股主板）。
- `instrument_detail(symbol)`：身份信息 + 最新行情快照。
- `instrument_kline(symbol, range="1y", adjust="qfq", period="daily")`：K 线 + 区间统计（区间支持 1m/3m/6m/1y/3y/5y/all；周期 daily/weekly/monthly；港股不支持分钟/回测）。
- `instrument_fundflow(symbol, days=30)`：仅沪深 A 股个股资金流（超大/大/中/小单、1/3/5/10 日窗口，估算口径）；其他品类返回 400 说明。
- `instrument_fundamentals(symbol)`：仅沪深 A 股 F10（公司概况、估值快照、最近报告期累计财务指标 + 公告日）。
- `instrument_disclosures(symbol, limit=10)`：公告（事实）/ 关键词匹配快讯（线索）/ 研报（机构观点与预测）；重要标记为规则自动标注而非编辑判断。
- `instrument_etf(symbol)`：仅沪深场内 ETF（折溢价/IOPV、跟踪误差、费率、季报前十大持仓；债券/QDII 未计算原因；黄金 518880 使用黄金9999 现货日线）。
- `sector_detail(code)` / `sector_fundamentals(code)`：板块成分与财务摘要对比（注意部分统计与选择偏差）。

## 口径提醒

- **财务指标**为报告期累计口径（非单季、非年化），按公告日披露；估值快照来自腾讯行情，与财报期不同步。
- **资金流**为估算/分档口径，演示或缓存时明确标注；不要写成「机构一定买入」。
- **公告与研报**：公告是事实、研报是机构观点与预测；不得把研报预测当事实，也不得把快讯关键词筛选说成全部相关新闻。
- **ETF**：IOPV 是行情源估算不是官方净值；溢价高不代表套利；跟踪误差只代表历史；季报持仓滞后；债券/QDII 无跟踪误差需说明原因。
- 演示（`is_demo`）/缓存（`stale`）数据必须标注；缺失显示「—」。
- 不提供买卖建议、目标价或涨跌预测。

## 回答方式

先给数据状态与时间，再按「价格/区间 → 资金/基本面/公告 → 结论与风险」组织；所有数字注明来源与口径。用户若问「能不能买」，回答只能提供研究问题与风险说明，不给买卖结论。
