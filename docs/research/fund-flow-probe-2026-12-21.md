# 资金流备用源探测与个股资金流端点核查（2026-12-21）

> 对应 S1-018 / S1-010 / S2-004；脚本 `scripts/probe_fund_flow_sources.py`，原始 JSON `docs/research/fund-flow-probe-2026-12-21.json`。仅手动只读探测，不进应用运行时/pytest 网络。

## 探测结果

| 候选源 | 可用 | 耗时 | 结论 |
|---|---|---|---|
| 东财 `clist/get`（大盘资金流排行 f62/f267/f164） | ❌ | 0.4 s | `RemoteDisconnected`，当前 IP 仍限流；大盘资金流排行继续 stale 缓存 → 明确标注演示 |
| 东财 `ulist.np/get` | ❌ | 1.1 s | `RemoteDisconnected`，当前 IP 仍限流 |
| 东财 `push2.eastmoney.com` `fflow/daykline` | ✅ | 0.16 s | 仅返回最新 **1 行**（lmt=30 仍 1 行），不足以计算 3/5/10 日窗口 |
| 东财 `push2his.eastmoney.com` `fflow/daykline` | ✅ | 0.30 s | 返回完整 **30 行**（lmt=30；另测 lmt=5/60 返回 5/60 行），列含主力/小单/中单/大单/超大单净额与占比、收盘、涨跌幅 |
| 新浪板块资金流 `MoneyFlow.ssl_bkzj_bk`（industry / concept 等） | ✅ | 0.04–0.17 s | 提供**板块**净流入 netamount / 净流入率 ratioamount（全部单口径），非东财“主力=超大单+大单”个股口径，主体亦不是个股；不接入为大盘个股排行备用源 |
| 新浪个股今日分时 `MoneyFlow.ssi_ssfx_flzjtj` | ✅ | 0.04 s | 仅当日日内分档 r0–r3（无历史序列），字段口径与东财不同 |
| 新浪个股历史 `MoneyFlow.ssl_qsfx_zjlrqs` | ✅ | 0.06 s | 30/80 行历史，但只有 netamount、r0_net 等字段，**无 r1–r3 分档**，无法还原东财五档与多日窗口 |
| 同花顺 `data.10jqka.com.cn/funds/ggzjl/` | ❌ | 0.20 s | HTTP **401 Unauthorized**（反爬/JS 校验），不自动抓取 |

## 处理决定

1. **个股资金流（S2-004）改用 `push2his.eastmoney.com` 优先**：`EastmoneyRealtimeProvider.get_fund_flow` 先请求 `push2his` 的 `fflow/daykline`（lmt=days，返回完整历史），仅当 `push2his` 失败/返回空时才回退 `push2.eastmoney.com` 的最新 1 行，双失败才由服务层回退 stale/演示。2026-12-21 实测 `sh.600519`、`sz.300750` 均返回 30 个交易日真实数据（如茅台 2026-12-21 主力净流入 -3.31 亿、近 3 日 -6.37 亿、近 5 日 -10.67 亿、近 10 日 -17.56 亿；宁德时代 今日 +1.47 亿），`source=eastmoney_flow`、`is_demo=false`。个股资金流面板恢复显示真实数据；`src` 失败时仍自动回退缓存/标注演示。
2. **大盘资金流排行（S1-010/S1-018）仍无同口径真实备用源**：东财 `clist` 对当前 IP 仍限流，今日/3日/5日字段仍未能现场复核；新浪板块资金流主体是板块且为“全部单口径净流入”，不能冒充个股“主力净流入”；同花顺 401；新浪个股历史缺分档。维持 stale 缓存 → 明确标注演示，不强行接入会误导的第三口径。S1-010/S1-018 保持部分完成，待东财 clist 恢复或出现口径透明、字段齐全的稳定源后再补。
3. 探测脚本与离线解析测试保留（`fund_flow_probe.py` + `test_fund_flow_probe.py` 2 项），后续复核可直接重跑。

## 验证

- `backend/tests/test_fund_flow_probe.py` 2 项（新浪板块字段归一化；`get_fund_flow` 优先 push2his、push2his 失败回退 push2、双失败抛错）；现有 fflow 解析/演示测试保持通过。
- 全量 pytest **93 passed**；`npm run test:ui` 6/6；`npm run build:ui` 通过；Electron 详情页 `#/market/sh.600519?tab=fundflow` 实测来源徽标「东方财富（资金流）」、今日/3日/5日/10日窗口 -3.31/-6.37/-10.67/-17.56 亿、超大单 -4.62 亿/大单 +1.31 亿、ECharts 柱状图 1 张、无演示警示、0 控制台错误；`smoke:electron` 19/19。
