---
name: watchlist-and-alerts
description: 用户想查看自选观察池、分组/备注、预警规则/触发日志，或把条件选股结果/筛选思路转成可复算条件时使用；所有写操作只能提示用户去对应页面确认完成。
---

# 自选、预警与条件选股

## 读取入口

- `watchlist`：自选列表、分组、备注/标签与最新行情字段；缺失字段显示「—」。
- `alerts_overview`：预警规则（启停/类型/冷却/阈值）、桌面通知设置、未读数与今日触发统计。
- `alerts_log(limit=20)`：最近触发日志（规则触发只代表条件满足，值得研究，不是买卖信号；应用关闭时不会监控）。
- `screener_fields`：条件选股可用字段（腾讯快照 7 项：price/pct_chg/amplitude/volume_ratio/turnover/amount/pe）与操作符、单位、口径。
- `screener_pool`：手动关注池。
- `screener_presets`：已保存的选股方案（只读查看，不能保存/删除）。
- `screener_run`：在候选池（watchlist / watchlist_group / custom）内执行条件筛选，**只读计算，不写文件**；结果带 `hit_reasons`、`skipped` 与 `coverage_note`。

## 工作方式

1. 用户问「自选里有什么异动/哪些触发预警」→ 先 `watchlist`、`alerts_overview`，必要时 `alerts_log`。
2. 用户问「帮我写一个选股条件」→ 先 `screener_fields` 确认字段和操作符，再给出结构化条件（JSON 或表格），可调用 `screener_run` 现场验证（若候选池为空则说明需要先有自选/关注池）。
3. 覆盖范围一律写清：只评估候选池 N 只，不覆盖全市场；缺失字段进入 `skipped`，不是「不符合」。
4. 如果用户要求新增/修改自选、预警或保存方案：告知去 `#/daily?tab=alerts` 或 `#/daily?tab=screener` 操作，助手不会代写本机数据。

## 禁止

- 不把预警触发写成「该买了/该卖了」；不把筛选结果说成推荐。
- 不编造未返回的行情字段或触发记录。
