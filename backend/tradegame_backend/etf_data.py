"""Eastmoney ETF profile, fees, holdings and index history provider (S5-002).

Public endpoints used (all read-only):
- ``fund.eastmoney.com/pingzhongdata/{code}.js``: full unit / cumulative NAV
  history (reused from S5-001; cumulative NAV is split/dividend adjusted)
- ``fundf10.eastmoney.com/jbgk_{code}.html``: basic profile, fees, tracking
  target, benchmark (fees also fall back to ``jjfl_{code}.html``)
- ``fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc|zqcc``: top-10
  stock / bond holdings from periodic reports
- ``push2his.eastmoney.com/api/qt/stock/kline/get``: index close history used
  for simplified tracking-error statistics

IOPV and the real-time premium/discount rate come from Tencent quotes in
``realtime.TencentProvider.get_quotes`` (fields 78/77), not from this module.
"""

from __future__ import annotations

import html as html_lib
import math
import re
import threading
import time
from datetime import date
from typing import Any

import pandas as pd
import requests

from .fund_data import parse_fee_html, parse_manager_history_html, parse_pingzhongdata
from .providers import ProviderError

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

# ETF code -> (index symbol, index short name, Eastmoney secid)
INDEX_MAP: dict[str, tuple[str, str, str]] = {
    "510300": ("sh.000300", "沪深300", "1.000300"),
    "510500": ("sh.000905", "中证500", "1.000905"),
    "159915": ("sz.399006", "创业板指", "0.399006"),
    "588000": ("sh.000688", "科创50", "1.000688"),
    "512100": ("sh.000852", "中证1000", "1.000852"),
    "510880": ("sh.000015", "上证红利", "1.000015"),
    "518880": ("118.AU9999", "黄金9999", "118.AU9999"),
}

TRACKING_SKIP_REASONS: dict[str, str] = {
    "511010": (
        "跟踪标的为上证 5 年期国债指数（债券指数，代码 000140）；2026-12-22 探测东财 push2his（1.000140）"
        "与新浪日线（sh000140）均无可用历史，暂未接入同口径指数日线，未计算跟踪误差。"
    ),
    "513100": (
        "跟踪标的为纳斯达克 100 指数（美元计价）；基金合同基准为经汇率调整后的总收益指数，"
        "且 QDII 净值存在时区/披露错位。东财可取得 NDX 与 USDCNH，但非同口径可靠序列，"
        "暂未接入，未计算跟踪误差。"
    ),
}

TRACKING_METHOD = "日收益差标准差年化（标准差 × √252），对比基金累计净值与跟踪标的（指数/现货）收盘价"
TRACKING_CAVEATS = [
    "简化口径：基金累计净值日收益与跟踪指数价格日收益之差的标准差年化；指数为价格指数、不含股息，基金累计净值经分红/拆分调整但不等同于红利再投资复利，因此跟踪偏离会混入分红差异。",
    "未计申赎冲击、抽样复制、成交流动性与基金合同允许的跟踪偏离目标；1 年/3 年窗口只代表历史，不代表未来跟踪表现。",
    "不同 ETF 的指数源与费用结构不同，不能仅凭跟踪误差大小判断哪只更好；需结合规模、流动性、费率与折溢价。",
]
TRACKING_CAVEATS_COMMODITY = [
    "简化口径：基金累计净值日收益与黄金 9999 现货收盘价日收益之差的标准差年化；基金累计净值经分红/拆分调整，现货价格不含持有成本、税费与现金拖累，跟踪偏离会混入这些口径差异。",
    "基金实际持仓为上海黄金交易所黄金现货合约等资产，日终估值时点与现货收盘可能不完全一致；未计申赎冲击、成交流动性与基金合同允许的跟踪偏离目标。",
    "1 年/3 年窗口只代表历史，不代表未来跟踪表现；不能仅凭跟踪误差大小判断哪只更好，需结合规模、流动性、费率与折溢价。",
]


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if text in ("", "-", "--", "---", "null", "None", "暂无"):
        return None
    try:
        number = float(text)
        return number if number == number else None
    except (TypeError, ValueError):
        return None


def _clean_cell(raw: str | None) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _cn_date(text: str | None) -> str | None:
    match = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text or "")
    if not match:
        return None
    return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"


def _cn_datetime_date(text: str | None) -> str | None:
    """Normalize ``2026年09月30日`` / ``2026-09-30`` to ISO date."""
    if not text:
        return None
    iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        return iso.group(0)
    return _cn_date(text)


def _parse_percent(raw: str | None) -> float | None:
    match = re.search(r"([\d.]+)\s*%", raw or "")
    if not match:
        return None
    value = _to_float(match.group(1))
    return round(value / 100.0, 6) if value is not None else None


def _parse_yi(raw: str | None, unit: str) -> float | None:
    match = re.search(rf"([\d,]+(?:\.\d+)?)\s*{re.escape(unit)}", raw or "")
    if not match:
        return None
    return _to_float(match.group(1))


def _pct_points(raw: str | None) -> float | None:
    match = re.search(r"([\d.,]+)\s*%", raw or "")
    return _to_float(match.group(1)) if match else None


def _num(raw: str | None) -> float | None:
    if not raw:
        return None
    match = re.search(r"-?[\d,]+(?:\.\d+)?", raw)
    return _to_float(match.group(0)) if match else None


def parse_jbgk_html(html: str) -> dict[str, Any]:
    """Parse ``fundf10.eastmoney.com/jbgk_{code}.html`` into normalized fields."""
    text = html or ""
    pairs: dict[str, str] = {}
    table_match = re.search(
        r"<table[^>]*class=[\"'][^\"']*info[^\"']*[\"'][^>]*>(.*?)</table>",
        text,
        re.S | re.I,
    )
    scope = table_match.group(1) if table_match else text
    # The upstream HTML omits some closing </td> tags (browsers auto-close
    # cells at the next <th>/<td>). Tokenize cells by the next cell boundary
    # instead of requiring explicit closing tags.
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", scope, re.S | re.I):
        cells = [
            (kind.lower(), _clean_cell(content))
            for kind, content in re.findall(
                r"<(th|td)[^>]*>(.*?)(?=<(?:th|td|/tr)\b)", row + "</tr>", re.S | re.I
            )
        ]
        index = 0
        while index < len(cells) - 1:
            if cells[index][0] == "th" and cells[index + 1][0] == "td":
                key, value = cells[index][1], cells[index + 1][1]
                if key and key not in pairs:
                    pairs[key] = value
                index += 2
            else:
                index += 1

    def get(key: str) -> str | None:
        value = pairs.get(key)
        return value if value else None

    inception_raw = get("成立日期/规模")
    inception_date = None
    inception_scale = None
    if inception_raw:
        parts = inception_raw.split("/")
        inception_date = _cn_datetime_date(parts[0])
        if len(parts) > 1:
            inception_scale = re.sub(r"\s+", "", parts[1]).strip() or None

    aum_raw = get("净资产规模")
    shares_raw = get("份额规模")
    managers_raw = get("基金经理人")
    managers = [
        name.strip()
        for name in re.split(r"[、,，]", managers_raw or "")
        if name.strip() and name.strip() != "--"
    ]

    objective = None
    goal_match = re.search(
        r"<label[^>]*>\s*投资目标\s*</label>.*?<p[^>]*>(.*?)</p>",
        text,
        re.S,
    )
    if goal_match:
        objective = _clean_cell(goal_match.group(1)) or None

    return {
        "full_name": get("基金全称"),
        "short_name": get("基金简称"),
        "fund_type": get("基金类型"),
        "issue_date": _cn_datetime_date(get("发行日期")),
        "inception_date": inception_date,
        "inception_scale": inception_scale,
        "aum": _parse_yi(aum_raw, "亿元"),
        "aum_date": _cn_datetime_date(aum_raw),
        "shares": _parse_yi(shares_raw, "亿份"),
        "shares_date": _cn_datetime_date(shares_raw),
        "company": get("基金管理人"),
        "custodian": get("基金托管人"),
        "managers": managers,
        "dividend": get("成立来分红"),
        "management_fee": _parse_percent(get("管理费率")),
        "custody_fee": _parse_percent(get("托管费率")),
        "sales_service_fee": _parse_percent(get("销售服务费率")),
        "subscription_fee_max": _parse_percent(get("最高认购费率")),
        "redemption_fee_max": _parse_percent(get("最高赎回费率")),
        "benchmark": get("业绩比较基准"),
        "tracking_target": get("跟踪标的"),
        "objective": objective,
    }


def _extract_apidata_content(text: str) -> str:
    if not text:
        return ""
    match = re.search(r"content:\"(.*?)\",arryear", text, re.S)
    if match:
        return match.group(1).replace('\\"', '"')
    match = re.search(r"content:'(.*?)',arryear", text, re.S)
    if match:
        return match.group(1).replace("\\'", "'")
    return ""


def parse_holdings_js(text: str, kind: str) -> dict[str, Any] | None:
    """Parse the latest report table from FundArchivesDatas.aspx (jjcc/zqcc)."""
    content = _extract_apidata_content(text)
    if not content:
        return None
    boxes = re.split(r"<div class=['\"]box['\"]>", content)
    for box in boxes:
        if "<tbody" not in box:
            continue
        date_match = re.search(r"截止至：\s*<font[^>]*>([^<]+)</font>", box)
        report_date = _cn_datetime_date(date_match.group(1)) if date_match else None
        head_match = re.search(r"<h4[^>]*>(.*?)</h4>", box, re.S)
        head_text = _clean_cell(head_match.group(1)) if head_match else ""
        period_match = re.search(r"\d{4}年\d季度[^ ]*明细", head_text)
        period_label = period_match.group(0) if period_match else (head_text[:80] or None)
        tbody = re.search(r"<tbody[^>]*>(.*?)</tbody>", box, re.S)
        if not tbody:
            continue
        items: list[dict[str, Any]] = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", tbody.group(1), re.S):
            cells = [_clean_cell(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            if len(cells) < 4:
                continue
            if len(cells) >= 9:
                # Stock / QDII layout: seq, code, name, price, chg, news, weight%, shares(万股), mv(万元)
                rank = _num(cells[0])
                code = cells[1]
                name = cells[2]
                weight = _pct_points(cells[6])
                shares_wan = _num(cells[7])
                market_value_wan = _num(cells[8])
            else:
                # Bond layout: seq, code, name, weight%, mv(万元)
                weight_index = next((idx for idx, cell in enumerate(cells) if "%" in cell), 3)
                rank = _num(cells[0])
                code = cells[1]
                name = cells[2]
                weight = _pct_points(cells[weight_index]) if weight_index < len(cells) else None
                shares_wan = None
                market_value_wan = (
                    _num(cells[weight_index + 1]) if weight_index + 1 < len(cells) else None
                )
            if not code and not name:
                continue
            items.append(
                {
                    "rank": int(rank) if rank is not None else len(items) + 1,
                    "code": code or None,
                    "name": name or code or "—",
                    "weight_pct": weight,
                    "shares_wan": shares_wan,
                    "market_value_wan": market_value_wan,
                }
            )
            if len(items) >= 10:
                break
        if items:
            return {
                "kind": kind,
                "report_date": report_date,
                "period_label": period_label,
                "items": items,
            }
    return None


def parse_etf_index_kline(payload: Any) -> dict[str, Any]:
    """Parse Eastmoney push2his single-index kline response to date->close."""
    if not isinstance(payload, dict):
        raise ProviderError("指数日线响应格式异常")
    data = payload.get("data") or {}
    closes: dict[str, float] = {}
    for line in data.get("klines") or []:
        parts = str(line).split(",")
        if len(parts) < 3:
            continue
        day = parts[0].strip()
        close = _to_float(parts[2])
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) and close is not None and close > 0:
            closes[day] = close
    if not closes:
        raise ProviderError("指数日线未返回有效收盘价")
    return {"name": data.get("name"), "closes": closes}


def compute_tracking_window(
    fund_nav: dict[str, float],
    index_close: dict[str, float],
    window_days: int,
    min_periods: int,
) -> dict[str, Any] | None:
    """Simplified tracking error / difference over a calendar-day window."""
    if not fund_nav or not index_close:
        return None
    fund = pd.Series(
        {pd.Timestamp(day): float(value) for day, value in fund_nav.items() if value and value > 0},
        dtype=float,
    ).sort_index()
    index = pd.Series(
        {pd.Timestamp(day): float(value) for day, value in index_close.items() if value and value > 0},
        dtype=float,
    ).sort_index()
    common = fund.index.intersection(index.index)
    if len(common) < 2:
        return None
    fund = fund.reindex(common)
    index = index.reindex(common)
    end = common.max()
    cutoff = end - pd.Timedelta(days=window_days)
    fund = fund[fund.index >= cutoff]
    index = index[index.index >= cutoff]
    if len(fund) < min_periods or len(index) < min_periods:
        return None
    fund_ret = fund.pct_change().dropna()
    index_ret = index.pct_change().dropna()
    ret_common = fund_ret.index.intersection(index_ret.index)
    fund_ret = fund_ret.reindex(ret_common)
    index_ret = index_ret.reindex(ret_common)
    if len(ret_common) < max(2, min_periods - 2):
        return None
    diff = fund_ret - index_ret
    std = float(diff.std(ddof=1)) if len(diff) > 1 else 0.0
    tracking_error = std * math.sqrt(252.0)
    fund_cum = float((1.0 + fund_ret).prod() - 1.0)
    index_cum = float((1.0 + index_ret).prod() - 1.0)
    return {
        "start": ret_common.min().strftime("%Y-%m-%d"),
        "end": ret_common.max().strftime("%Y-%m-%d"),
        "trading_days": int(len(ret_common)),
        "tracking_error": round(tracking_error, 4),
        "tracking_difference": round(fund_cum - index_cum, 4),
        "fund_return": round(fund_cum, 4),
        "index_return": round(index_cum, 4),
        "daily_diff_mean": round(float(diff.mean()), 6),
    }


class EastmoneyEtfProvider:
    """Fetches ETF profile/fees/holdings and index closes from public endpoints."""

    name = "eastmoney_fund"
    PINGZHONG_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
    JBGK_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"
    FEE_URL = "https://fundf10.eastmoney.com/jjfl_{code}.html"
    JJJL_URL = "https://fundf10.eastmoney.com/jjjl_{code}.html"
    HOLDINGS_URL = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx"
    INDEX_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

    def __init__(self) -> None:
        self._local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(
                {"User-Agent": USER_AGENT, "Referer": "https://fund.eastmoney.com/"}
            )
            self._local.session = session
        return session

    def _get(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        referer: str | None = None,
        attempts: int = 2,
        timeout: float = 10.0,
    ) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                response = self._session().get(
                    url,
                    params=params,
                    headers={"Referer": referer} if referer else None,
                    timeout=timeout,
                )
                if response.status_code in (429, 500, 502, 503, 504, 514):
                    last_error = ProviderError(f"HTTP {response.status_code}")
                    if attempt + 1 < attempts:
                        time.sleep(0.35)
                        continue
                    raise last_error
                response.raise_for_status()
                return response
            except ProviderError:
                raise
            except Exception as exc:  # noqa: BLE001 - network errors retried once
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(0.35)
                    continue
        raise ProviderError(str(last_error or "请求失败"))

    def _fetch_holdings(
        self, code: str, year: int, notes: list[str]
    ) -> dict[str, Any] | None:
        errors: list[str] = []
        for kind in ("jjcc", "zqcc"):
            try:
                response = self._get(
                    self.HOLDINGS_URL,
                    params={
                        "type": kind,
                        "code": code,
                        "topline": "10",
                        "year": str(year),
                        "month": "",
                    },
                    referer=f"https://fundf10.eastmoney.com/ccmx_{code}.html",
                    attempts=1,
                )
                parsed = parse_holdings_js(response.text or "", kind)
                if parsed:
                    return parsed
            except Exception as exc:  # noqa: BLE001 - holdings are optional metadata
                errors.append(f"{kind}: {str(exc)[:80]}")
        if errors:
            notes.append("持仓数据暂不可用（" + "；".join(errors) + "）")
        else:
            notes.append("基金档案未披露股票/债券前十大持仓（可能为黄金等商品 ETF，或最新报告期尚未披露）")
        return None

    def fetch_etf_profile(self, code: str, year: int | None = None) -> dict[str, Any]:
        response = self._get(
            self.PINGZHONG_URL.format(code=code),
            referer="https://fund.eastmoney.com/",
        )
        response.encoding = "utf-8"
        parsed = parse_pingzhongdata(response.text or "")
        if not parsed.get("cumulative_nav"):
            raise ProviderError(f"ETF {code} 历史净值未返回数据")

        notes: list[str] = []
        basic: dict[str, Any] = {}
        try:
            jb = self._get(
                self.JBGK_URL.format(code=code),
                referer=f"https://fundf10.eastmoney.com/jbgk_{code}.html",
            )
            jb.encoding = "utf-8"
            basic = parse_jbgk_html(jb.text or "")
        except Exception as exc:  # noqa: BLE001 - optional profile/fees page
            notes.append(f"基金基本概况页暂不可用（{str(exc)[:80]}），档案/费率字段可能缺失")

        if basic.get("management_fee") is None and basic.get("custody_fee") is None:
            try:
                fee_response = self._get(
                    self.FEE_URL.format(code=code),
                    referer=f"https://fundf10.eastmoney.com/jjfl_{code}.html",
                    attempts=1,
                )
                fee_response.encoding = "utf-8"
                fee_values = parse_fee_html(fee_response.text or "")
                for key, value in fee_values.items():
                    if value is not None and basic.get(key) is None:
                        basic[key] = value
            except Exception as exc:  # noqa: BLE001 - fee fallback page is optional
                notes.append(f"基金费率页暂不可用（{str(exc)[:80]}），管理费/托管费可能缺失")

        holdings = self._fetch_holdings(code, year or date.today().year, notes)
        return {
            "code": code,
            "name": parsed.get("name"),
            "unit_nav": parsed.get("unit_nav") or {},
            "cumulative_nav": parsed.get("cumulative_nav") or {},
            "aum": parsed.get("aum"),
            "aum_date": parsed.get("aum_date"),
            "managers": parsed.get("managers") or [],
            "basic": basic,
            "fees": {
                "management_fee": basic.get("management_fee"),
                "custody_fee": basic.get("custody_fee"),
                "sales_service_fee": basic.get("sales_service_fee"),
            },
            "holdings": holdings,
            "notes": notes,
        }

    def fetch_manager_history(self, code: str) -> list[dict[str, Any]]:
        response = self._get(
            self.JJJL_URL.format(code=code),
            referer=f"https://fundf10.eastmoney.com/jjjl_{code}.html",
            attempts=2,
        )
        response.encoding = "utf-8"
        return parse_manager_history_html(response.text or "")

    def fetch_index_kline(self, index_symbol: str, bars: int = 800) -> dict[str, Any]:
        if index_symbol.startswith("sh."):
            secid = "1." + index_symbol.split(".")[1]
        elif index_symbol.startswith("sz."):
            secid = "0." + index_symbol.split(".")[1]
        elif re.fullmatch(r"\d+\.[A-Za-z0-9]+", index_symbol):
            # push2his secid for non-A-share series such as 118.AU9999 (SGE gold spot).
            secid = index_symbol
        else:
            raise ProviderError(f"暂不支持的指数代码：{index_symbol}")
        response = self._get(
            self.INDEX_KLINE_URL,
            params={
                "secid": secid,
                "klt": "101",
                "fqt": "1",
                "lmt": str(max(20, min(int(bars), 2000))),
                "end": "20500101",
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            },
            referer="https://quote.eastmoney.com/",
            attempts=2,
        )
        return parse_etf_index_kline(response.json())
