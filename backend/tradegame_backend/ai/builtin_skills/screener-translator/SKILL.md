---
name: screener-translator
description: 用户用自然语言描述选股思路（例如「自选里涨幅大于2%且量比大于1.5的股票」）并要求转成条件选股方案时使用；把话术转成可复算 JSON 条件并用 screener_run 验证，只展示不保存。
---

# 自然语言 → 条件选股条件

## 约束

- 条件选股 v1 只在**候选池**内运行：`pool.type` 仅支持 `watchlist`（全部自选）/ `watchlist_group`（分组名）/ `custom`（手动关注池），不覆盖全市场。
- 条件字段只能使用 `screener_fields` 返回的 7 个快照字段：`price`、`pct_chg`、`amplitude`、`volume_ratio`、`turnover`、`amount`、`pe`。
- 操作符：`>`、`>=`、`<`、`<=`、`between`（between 需要 `value` 与 `value2`，且 `value <= value2`）。
- 条件数量 1–8，多个条件为 AND；排序 `sort:{field, order:"asc"|"desc"}`；`limit` 1–100。
- 字段缺失或无快照的标的会进入 `skipped`，**不是不符合条件**；结果不覆盖全市场，需在回答中说明覆盖范围。

## 步骤

1. 先调用 `screener_fields` 获取当前字段名、标签、单位与允许操作符（不要凭记忆写字段名）。
2. 如果用户没说候选池，默认 `pool:{"type":"watchlist"}`，并明确写出假设；如果指定了分组，检查 `screener_pool` 或说明分组需存在。
3. 将自然语言拆成条件列表，生成规范 payload：
   ```json
   {"pool":{"type":"watchlist"},"conditions":[{"field":"pct_chg","op":">=","value":2}],"sort":{"field":"pct_chg","order":"desc"},"limit":20}
   ```
4. 调用 `screener_run(payload)` 现场验证（只读计算，不保存）；如果参数非法，按返回错误修正一次并说明。
5. 输出：可复制的条件表/JSON、验证结果（实际评估只数/命中/跳过数 + 命中原因）、覆盖范围与局限，并提示到 `#/daily?tab=screener` 手动保存方案（助手不会保存）。

## 禁止

- 不声称覆盖全市场、不把命中结果说成推荐或买卖信号、不承诺收益。
- 不编造字段/阈值未在工具里验证通过的结果。
