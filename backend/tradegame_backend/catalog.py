from __future__ import annotations

import re
from typing import Any

# ---------------------------------------------------------------------------
# Instrument universe
#
# `_base_price`, `_demo_vol`, `_demo_drift` are ONLY used to synthesize demo
# data when real providers are unavailable. They are stripped from API output.
# `symbol` follows BaoStock's convention so it maps 1:1 to real data sources.
# ---------------------------------------------------------------------------

_DEMO_DEFAULTS = {
    "index": {"vol": 0.18, "drift": 0.035},
    "etf": {"vol": 0.19, "drift": 0.045},
    "stock": {"vol": 0.32, "drift": 0.06},
}

_INDEXES: list[dict[str, Any]] = [
    {
        "symbol": "sh.000001",
        "code": "000001",
        "name": "上证指数",
        "type": "index",
        "exchange": "上交所",
        "asset_class": "宽基指数",
        "description": "上海证券交易所全部上市股票按总市值加权计算，是观察沪市整体强弱最常用的温度计。",
        "_base_price": 3300.0,
        "_demo_vol": 0.17,
        "_demo_drift": 0.035,
    },
    {
        "symbol": "sz.399001",
        "code": "399001",
        "name": "深证成指",
        "type": "index",
        "exchange": "深交所",
        "asset_class": "宽基指数",
        "description": "选取深交所市值大、流动性好的 500 只股票，反映深市核心资产的表现。",
        "_base_price": 10500.0,
        "_demo_vol": 0.20,
        "_demo_drift": 0.04,
    },
    {
        "symbol": "sz.399006",
        "code": "399006",
        "name": "创业板指",
        "type": "index",
        "exchange": "深交所",
        "asset_class": "成长指数",
        "description": "创业板中市值大、流动性好的 100 只股票，成长风格突出，波动通常高于宽基主板指数。",
        "_base_price": 2150.0,
        "_demo_vol": 0.27,
        "_demo_drift": 0.05,
    },
    {
        "symbol": "sh.000300",
        "code": "000300",
        "name": "沪深300",
        "type": "index",
        "exchange": "中证指数",
        "asset_class": "宽基指数",
        "description": "沪深两市规模最大、流动性最好的 300 只股票，是 A 股核心资产的常用基准。",
        "_base_price": 3900.0,
        "_demo_vol": 0.18,
        "_demo_drift": 0.04,
    },
    {
        "symbol": "sh.000905",
        "code": "000905",
        "name": "中证500",
        "type": "index",
        "exchange": "中证指数",
        "asset_class": "宽基指数",
        "description": "剔除沪深300成分后总市值排名前 500 的股票，代表中盘风格，弹性通常大于沪深300。",
        "_base_price": 5800.0,
        "_demo_vol": 0.22,
        "_demo_drift": 0.045,
    },
    {
        "symbol": "sh.000852",
        "code": "000852",
        "name": "中证1000",
        "type": "index",
        "exchange": "中证指数",
        "asset_class": "宽基指数",
        "description": "由中证800以外规模偏小、流动性较好的 1000 只股票组成，代表 A 股小盘风格。",
        "_base_price": 6100.0,
        "_demo_vol": 0.24,
        "_demo_drift": 0.045,
    },
    {
        "symbol": "sh.000688",
        "code": "000688",
        "name": "科创50",
        "type": "index",
        "exchange": "中证指数",
        "asset_class": "成长指数",
        "description": "科创板中市值大、流动性好的 50 只股票，半导体与硬科技权重较高，波动较大。",
        "_base_price": 1000.0,
        "_demo_vol": 0.30,
        "_demo_drift": 0.05,
    },
    {
        "symbol": "sh.000016",
        "code": "000016",
        "name": "上证50",
        "type": "index",
        "exchange": "中证指数",
        "asset_class": "宽基指数",
        "description": "沪市规模最大、流动性最好的 50 只股票，金融与消费权重较高，偏大盘价值。",
        "_base_price": 2700.0,
        "_demo_vol": 0.17,
        "_demo_drift": 0.035,
    },
]

_ETFS: list[dict[str, Any]] = [
    {
        "symbol": "sh.510300",
        "code": "510300",
        "name": "沪深300ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "宽基权益",
        "description": "跟踪沪深300指数的场内基金，交易方式类似股票，是搭建核心权益仓位的常用工具。",
        "_base_price": 4.0,
        "_demo_vol": 0.18,
        "_demo_drift": 0.04,
    },
    {
        "symbol": "sh.510500",
        "code": "510500",
        "name": "中证500ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "宽基权益",
        "description": "跟踪中证500指数，代表 A 股中盘风格，常与沪深300搭配观察大小盘轮动。",
        "_base_price": 6.0,
        "_demo_vol": 0.22,
        "_demo_drift": 0.045,
    },
    {
        "symbol": "sz.159915",
        "code": "159915",
        "name": "创业板ETF",
        "type": "etf",
        "exchange": "深交所",
        "asset_class": "成长权益",
        "description": "跟踪创业板指，成长与科技权重较高，适合用来说明高波动资产的回撤特征。",
        "_base_price": 2.2,
        "_demo_vol": 0.27,
        "_demo_drift": 0.05,
    },
    {
        "symbol": "sh.588000",
        "code": "588000",
        "name": "科创50ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "成长权益",
        "description": "跟踪科创50指数，硬科技与半导体占比较高，波动和行业集中度都较突出。",
        "_base_price": 1.0,
        "_demo_vol": 0.30,
        "_demo_drift": 0.05,
    },
    {
        "symbol": "sh.512100",
        "code": "512100",
        "name": "中证1000ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "宽基权益",
        "description": "跟踪中证1000指数，代表小盘风格，与沪深300、中证500形成明显的大中小盘对照。",
        "_base_price": 2.4,
        "_demo_vol": 0.25,
        "_demo_drift": 0.05,
    },
    {
        "symbol": "sh.510880",
        "code": "510880",
        "name": "红利ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "红利策略",
        "description": "跟踪上证红利指数，偏重高股息、低估值公司，常被用来讨论价值与红利风格。",
        "_base_price": 3.1,
        "_demo_vol": 0.17,
        "_demo_drift": 0.045,
    },
    {
        "symbol": "sh.511010",
        "code": "511010",
        "name": "国债ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "债券",
        "description": "主要投资于国债的场内基金，波动远低于权益资产，是观察股债相关性与分散效果的常见样本。",
        "_base_price": 110.0,
        "_demo_vol": 0.035,
        "_demo_drift": 0.03,
    },
    {
        "symbol": "sh.518880",
        "code": "518880",
        "name": "黄金ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "商品",
        "description": "跟踪国内黄金现货价格，与股票相关性通常较低，常被用于讨论商品在组合中的角色。",
        "_base_price": 6.5,
        "_demo_vol": 0.14,
        "_demo_drift": 0.06,
    },
    {
        "symbol": "sh.513100",
        "code": "513100",
        "name": "纳指ETF",
        "type": "etf",
        "exchange": "上交所",
        "asset_class": "海外权益",
        "description": "跟踪纳斯达克100指数，提供海外科技股的配置敞口，同时涉及汇率与跨境交易机制。",
        "_base_price": 1.8,
        "_demo_vol": 0.22,
        "_demo_drift": 0.075,
    },
]

_STOCKS: list[dict[str, Any]] = [
    {
        "symbol": "sh.600519",
        "code": "600519",
        "name": "贵州茅台",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "白酒·消费",
        "description": "高端白酒龙头，长期被用作消费白马与高 ROE 公司的研究样本。",
        "_base_price": 1700.0,
    },
    {
        "symbol": "sz.000858",
        "code": "000858",
        "name": "五粮液",
        "type": "stock",
        "exchange": "深交所",
        "asset_class": "白酒·消费",
        "description": "浓香型白酒龙头之一，常与贵州茅台一起观察消费板块的表现。",
        "_base_price": 140.0,
    },
    {
        "symbol": "sz.300750",
        "code": "300750",
        "name": "宁德时代",
        "type": "stock",
        "exchange": "深交所",
        "asset_class": "新能源·电池",
        "description": "动力电池龙头，成长属性明显，波动通常高于传统蓝筹。",
        "_base_price": 260.0,
    },
    {
        "symbol": "sh.601318",
        "code": "601318",
        "name": "中国平安",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "保险·金融",
        "description": "综合金融集团，保险与投资业务占比高，常被用于金融板块研究。",
        "_base_price": 55.0,
    },
    {
        "symbol": "sh.600036",
        "code": "600036",
        "name": "招商银行",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "银行·金融",
        "description": "零售银行代表，常被用来观察银行股估值与高股息特征。",
        "_base_price": 40.0,
    },
    {
        "symbol": "sz.000333",
        "code": "000333",
        "name": "美的集团",
        "type": "stock",
        "exchange": "深交所",
        "asset_class": "家电·消费",
        "description": "家电龙头，业务多元且全球化程度较高，属于典型的大盘消费制造企业。",
        "_base_price": 75.0,
    },
    {
        "symbol": "sh.600900",
        "code": "600900",
        "name": "长江电力",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "水电·公用事业",
        "description": "大型水电运营商，现金流稳定、波动相对较小，常被视为偏防御的红利资产。",
        "_base_price": 29.0,
    },
    {
        "symbol": "sh.601899",
        "code": "601899",
        "name": "紫金矿业",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "有色·资源",
        "description": "以铜、金为主的矿业公司，业绩与商品价格周期高度相关，可用于理解周期股。",
        "_base_price": 18.0,
    },
    {
        "symbol": "sz.002594",
        "code": "002594",
        "name": "比亚迪",
        "type": "stock",
        "exchange": "深交所",
        "asset_class": "新能源车",
        "description": "新能源汽车与电池垂直整合企业，成长与制造业周期属性并存。",
        "_base_price": 300.0,
    },
    {
        "symbol": "sh.688981",
        "code": "688981",
        "name": "中芯国际",
        "type": "stock",
        "exchange": "上交所",
        "asset_class": "半导体",
        "description": "晶圆代工企业，科创板代表性科技公司，行业周期与资本开支影响较大。",
        "_base_price": 90.0,
    },
]

# Public attributes stay here; demo parameters are derived from asset_class/type.
_FUNDS_RAW: list[dict[str, Any]] = [
    {
        "symbol": "fund.110022",
        "code": "110022",
        "name": "易方达消费行业股票A",
        "category": "主动权益",
        "company": "易方达基金",
        "fee_rate": 0.015,
        "benchmark": "中证内地消费主题指数",
        "risk": "中高风险",
        "description": "主投消费行业的主动管理型股票基金，用来观察行业主题基金与宽基指数的差异。",
        "_demo_vol": 0.25,
        "_demo_drift": 0.065,
    },
    {
        "symbol": "fund.005827",
        "code": "005827",
        "name": "易方达蓝筹精选混合A",
        "category": "主动权益",
        "company": "易方达基金",
        "fee_rate": 0.015,
        "benchmark": "沪深300指数",
        "risk": "中高风险",
        "description": "偏大盘蓝筹的主动混合基金，用于讨论主动管理、规模与风格漂移。",
        "_demo_vol": 0.23,
        "_demo_drift": 0.06,
    },
    {
        "symbol": "fund.003096",
        "code": "003096",
        "name": "中欧医疗健康混合C",
        "category": "主动权益",
        "company": "中欧基金",
        "fee_rate": 0.015,
        "benchmark": "中证医药卫生指数",
        "risk": "中高风险",
        "description": "聚焦医药行业的主题基金，行业集中度高，适合用来说明主题基金的高波动特征。",
        "_demo_vol": 0.29,
        "_demo_drift": 0.055,
    },
    {
        "symbol": "fund.519736",
        "code": "519736",
        "name": "交银新成长混合",
        "category": "主动权益",
        "company": "交银施罗德基金",
        "fee_rate": 0.015,
        "benchmark": "沪深300指数",
        "risk": "中高风险",
        "description": "成长风格主动混合基金，演示数据下用于与指数基金做费用和波动的对照。",
        "_demo_vol": 0.24,
        "_demo_drift": 0.065,
    },
    {
        "symbol": "fund.161725",
        "code": "161725",
        "name": "招商中证白酒指数(LOF)A",
        "category": "指数基金",
        "company": "招商基金",
        "fee_rate": 0.010,
        "benchmark": "中证白酒指数",
        "risk": "高风险",
        "description": "跟踪白酒行业的被动指数基金，行业集中，适合观察“行业指数基金 ≠ 宽基分散”。",
        "_demo_vol": 0.30,
        "_demo_drift": 0.06,
    },
    {
        "symbol": "fund.000961",
        "code": "000961",
        "name": "天弘沪深300ETF联接A",
        "category": "指数基金",
        "company": "天弘基金",
        "fee_rate": 0.005,
        "benchmark": "沪深300指数",
        "risk": "中高风险",
        "description": "通过投资 ETF 跟踪沪深300的场外联接基金，适合用来讲解费率与跟踪误差。",
        "_demo_vol": 0.19,
        "_demo_drift": 0.042,
    },
    {
        "symbol": "fund.110020",
        "code": "110020",
        "name": "易方达沪深300ETF联接A",
        "category": "指数基金",
        "company": "易方达基金",
        "fee_rate": 0.005,
        "benchmark": "沪深300指数",
        "risk": "中高风险",
        "description": "沪深300场外指数基金，便于与同类产品比较费率、规模与跟踪效果。",
        "_demo_vol": 0.19,
        "_demo_drift": 0.042,
    },
    {
        "symbol": "fund.000171",
        "code": "000171",
        "name": "易方达裕丰回报债券A",
        "category": "债券",
        "company": "易方达基金",
        "fee_rate": 0.008,
        "benchmark": "中债综合指数",
        "risk": "中低风险",
        "description": "偏债混合/二级债基样本，用于观察债券底仓与少量权益增强的风险收益特征。",
        "_demo_vol": 0.045,
        "_demo_drift": 0.038,
    },
    {
        "symbol": "fund.000216",
        "code": "000216",
        "name": "华安黄金易ETF联接A",
        "category": "商品",
        "company": "华安基金",
        "fee_rate": 0.005,
        "benchmark": "国内黄金现货价格",
        "risk": "中高风险",
        "description": "黄金 ETF 的场外联接基金，用于观察商品资产与股债的分散效果。",
        "_demo_vol": 0.14,
        "_demo_drift": 0.06,
    },
    {
        "symbol": "fund.270042",
        "code": "270042",
        "name": "广发纳指100ETF联接人民币(QDII)A",
        "category": "QDII",
        "company": "广发基金",
        "fee_rate": 0.008,
        "benchmark": "纳斯达克100指数",
        "risk": "中高风险",
        "description": "投资海外科技股的 QDII 基金，涉及汇率、时差与额度限制等额外变量。",
        "_demo_vol": 0.22,
        "_demo_drift": 0.075,
    },
]

_FUND_DEMO_DEFAULTS = {"vol": 0.24, "drift": 0.055}


def _build_instruments() -> list[dict[str, Any]]:
    items = [*_INDEXES, *_ETFS, *_STOCKS]
    for item in items:
        defaults = _DEMO_DEFAULTS[item["type"]]
        item.setdefault("_demo_vol", defaults["vol"])
        item.setdefault("_demo_drift", defaults["drift"])
    return items


_INSTRUMENTS = _build_instruments()
_INSTRUMENT_MAP: dict[str, dict[str, Any]] = {i["symbol"]: i for i in _INSTRUMENTS}

_FUNDS: list[dict[str, Any]] = []
for _fund in _FUNDS_RAW:
    _fund = {**_fund, "type": "fund", "exchange": "场外"}
    _fund.setdefault("_demo_vol", _FUND_DEMO_DEFAULTS["vol"])
    _fund.setdefault("_demo_drift", _FUND_DEMO_DEFAULTS["drift"])
    _FUNDS.append(_fund)
_FUND_MAP: dict[str, dict[str, Any]] = {f["symbol"]: f for f in _FUNDS}

_PUBLIC_FIELDS = (
    "symbol",
    "code",
    "name",
    "type",
    "exchange",
    "asset_class",
    "currency",
    "description",
)

# Pinyin-initial abbreviations used by A-share trading software ("键盘宝" style
# search, e.g. gzmt -> 贵州茅台, zsyh -> 招商银行). Full-market coverage comes
# from the Tencent smartbox lookup; this local map keeps offline/demo search
# useful for the built-in universe.
_PINYIN: dict[str, str] = {
    "sh.000001": "szzs",
    "sz.399001": "szcz",
    "sz.399006": "cybz",
    "sh.000300": "hs300",
    "sh.000905": "zz500",
    "sh.000688": "kc50",
    "sh.000016": "sz50",
    "sh.000852": "zz1000",
    "sh.510300": "hs300etf",
    "sh.510500": "zz500etf",
    "sz.159915": "cybetf",
    "sh.588000": "kc50etf",
    "sh.512100": "zz1000etf",
    "sh.510880": "hletf",
    "sh.511010": "gzetf",
    "sh.518880": "hjetf",
    "sh.513100": "nzetf",
    "sh.600519": "gzmt",
    "sz.000858": "wly",
    "sz.300750": "ndsd",
    "sh.601318": "zgpa",
    "sh.600036": "zsyh",
    "sz.000333": "mdjt",
    "sh.600900": "cjdl",
    "sh.601899": "zjky",
    "sz.002594": "byd",
    "sh.688981": "zxgj",
    "fund.110022": "yfdxfhy",
    "fund.005827": "yfdlc",
    "fund.003096": "ozyljk",
    "fund.519736": "jyxcz",
    "fund.161725": "zszzbj",
    "fund.000961": "thhs300",
    "fund.110020": "yfdhs300",
    "fund.000171": "yfdyf",
    "fund.000216": "hahj",
    "fund.270042": "gfnsdq",
}


# Full pinyin used by search: "guizhoumaotai", "hushen300", "yifangdaxiaofei"...
# Digits/letters stay as-is ("300", "etf", "a"). Combined with _PINYIN initials
# this lets local/offline/demo search match code, Chinese name, initials, full
# pinyin and mixed queries like "茅台 gzmt".
_PINYIN_FULL: dict[str, str] = {
    "sh.000001": "shangzhengzhishu",
    "sz.399001": "shenzhengchengzhi",
    "sz.399006": "chuangyebanzhi",
    "sh.000300": "hushen300",
    "sh.000905": "zhongzheng500",
    "sh.000852": "zhongzheng1000",
    "sh.000688": "kechuang50",
    "sh.000016": "shangzheng50",
    "sh.510300": "hushen300etf",
    "sh.510500": "zhongzheng500etf",
    "sz.159915": "chuangyebanetf",
    "sh.588000": "kechuang50etf",
    "sh.512100": "zhongzheng1000etf",
    "sh.510880": "honglietf",
    "sh.511010": "guozhaietf",
    "sh.518880": "huangjinetf",
    "sh.513100": "nazhietf",
    "sh.600519": "guizhoumaotai",
    "sz.000858": "wuliangye",
    "sz.300750": "ningdeshidai",
    "sh.601318": "zhongguopingan",
    "sh.600036": "zhaoshangyinhang",
    "sz.000333": "meidejituan",
    "sh.600900": "changjiangdianli",
    "sh.601899": "zijinkuangye",
    "sz.002594": "biyadi",
    "sh.688981": "zhongxinguoji",
    "fund.110022": "yifangdaxiaofeihangyegupiao",
    "fund.005827": "yifangdalanchoujingxuanhunhe",
    "fund.003096": "zhongouyiliaojiangkanghunhea",
    "fund.519736": "jiaoyinxinchengzhanghunhe",
    "fund.161725": "zhaoshangzhongzhengbaijiuzhishua",
    "fund.000961": "tianhonghushen300etflianjiea",
    "fund.110020": "yifangdahushen300etflianjiea",
    "fund.000171": "yifangdayufenghuibaozhaiquana",
    "fund.000216": "huaanhuangjinyietflianjiea",
    "fund.270042": "guangfanasidake100etflianjiea",
}


def get_pinyin(symbol: str) -> str:
    return _PINYIN.get(symbol, "")


def get_pinyin_full(symbol: str) -> str:
    return _PINYIN_FULL.get(symbol, "")


def public_instrument(raw: dict[str, Any]) -> dict[str, Any]:
    """Strip internal demo parameters before sending to the UI."""
    if raw.get("type") == "fund":
        return {
            "symbol": raw["symbol"],
            "code": raw["code"],
            "name": raw["name"],
            "type": "fund",
            "exchange": "场外",
            "asset_class": raw["category"],
            "currency": "CNY",
            "description": raw["description"],
            "pinyin": _PINYIN.get(raw["symbol"], ""),
        }
    result = {key: raw.get(key) for key in _PUBLIC_FIELDS}
    result["currency"] = raw.get("currency") or "CNY"
    result["pinyin"] = raw.get("pinyin") or _PINYIN.get(raw.get("symbol", ""), "")
    return result


def list_instruments() -> list[dict[str, Any]]:
    return _INSTRUMENTS


def list_indexes() -> list[dict[str, Any]]:
    return [item for item in _INSTRUMENTS if item["type"] == "index"]


def get_raw_instrument(symbol: str) -> dict[str, Any] | None:
    return _INSTRUMENT_MAP.get(symbol)


def get_raw_fund(symbol: str) -> dict[str, Any] | None:
    return _FUND_MAP.get(symbol)


def list_funds() -> list[dict[str, Any]]:
    return _FUNDS


_DYNAMIC_SYMBOL_RE = re.compile(r"^(sh|sz|bj)\.(\d{6})$")
_HK_SYMBOL_RE = re.compile(r"^hk\.(\d{5})$")


def guess_instrument(
    symbol: str,
    *,
    name: str | None = None,
    price: float | None = None,
) -> dict[str, Any] | None:
    """Build a transient instrument description for symbols outside the catalog.

    Used so that clicking a stock discovered in live rankings / sector members
    leads to a working detail page. Returns None for malformed or unsupported
    symbols (e.g. sh.999999).
    """
    match = _DYNAMIC_SYMBOL_RE.match(symbol)
    if not match:
        hk_match = _HK_SYMBOL_RE.match(symbol)
        if not hk_match or hk_match.group(1).startswith("8"):
            # 8xxxx HK codes are RMB dual counters; not supported yet.
            return None
        hk_defaults = _DEMO_DEFAULTS.get("stock", _DEMO_DEFAULTS["stock"])
        return {
            "symbol": symbol,
            "code": hk_match.group(1),
            "name": name or hk_match.group(1),
            "type": "stock",
            "exchange": "港交所",
            "asset_class": "港股",
            "currency": "HKD",
            "description": "港股证券（腾讯行情动态识别，不在本地预设目录内）；以港元计价，基本面 / 公告 / 回测暂不支持。",
            "_base_price": float(price) if price else 20.0,
            "_demo_vol": hk_defaults["vol"],
            "_demo_drift": hk_defaults["drift"],
        }
    prefix, code = match.group(1), match.group(2)
    inst_type = "stock"
    asset_class = "A股"
    exchange = {"sh": "上交所", "sz": "深交所", "bj": "北交所"}[prefix]
    if prefix == "sh" and code.startswith("000"):
        inst_type, asset_class = "index", "指数"
    elif prefix == "sz" and code.startswith("399"):
        inst_type, asset_class = "index", "指数"
    elif (prefix == "sh" and code.startswith("5")) or (
        prefix == "sz" and code.startswith(("159", "160", "161", "162", "163", "164", "165", "166", "167", "168", "169", "18"))
    ):
        inst_type, asset_class = "etf", "ETF"
    elif prefix == "sh" and code.startswith("900"):
        inst_type, asset_class = "stock", "B股"
    elif prefix == "sz" and code.startswith("200"):
        inst_type, asset_class = "stock", "B股"
    elif prefix == "bj":
        inst_type, asset_class = "stock", "A股"
    elif prefix == "sh" and code.startswith(("600", "601", "603", "605", "688", "689")):
        inst_type, asset_class = "stock", "A股"
    elif prefix == "sz" and code.startswith(("000", "001", "002", "003", "300", "301")):
        inst_type, asset_class = "stock", "A股"
    else:
        return None
    defaults = _DEMO_DEFAULTS.get(inst_type, _DEMO_DEFAULTS["stock"])
    return {
        "symbol": symbol,
        "code": code,
        "name": name or code,
        "type": inst_type,
        "exchange": exchange,
        "asset_class": asset_class,
        "description": "实时行情中识别的标的（不在本地预设目录内）；行情与资料可能不如预设标的完整。",
        "_base_price": float(price) if price else 20.0,
        "_demo_vol": defaults["vol"],
        "_demo_drift": defaults["drift"],
    }


def search_instruments(
    query: str = "",
    instrument_type: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Local catalog search: code, Chinese name, pinyin initials, full pinyin.

    Queries are case-insensitive; whitespace separates mandatory tokens so
    mixed Chinese + pinyin queries such as "茅台 gzmt" work offline too.
    """
    needle = " ".join(query.strip().lower().split())
    tokens = [token for token in needle.split(" ") if token]
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for order, item in enumerate([*_INSTRUMENTS, *_FUNDS]):
        if instrument_type and item["type"] != instrument_type:
            continue
        symbol = item["symbol"]
        pinyin = str(item.get("pinyin") or _PINYIN.get(symbol, "")).lower()
        pinyin_full = str(item.get("pinyin_full") or _PINYIN_FULL.get(symbol, "")).lower()
        haystack = (
            f"{symbol} {item['code']} {item['name']} {pinyin} {pinyin_full} "
            f"{item.get('asset_class', '')} {item.get('category', '')}"
        ).lower()
        if tokens and not all(token in haystack for token in tokens):
            continue
        if not needle:
            score = 0.0
        elif needle in {item["code"], symbol}:
            score = 0.0
        elif pinyin and (needle == pinyin or pinyin.startswith(needle)):
            score = 0.5
        elif pinyin_full and (needle == pinyin_full or pinyin_full.startswith(needle)):
            score = 0.6
        elif item["code"].startswith(needle):
            score = 1.0
        elif item["name"].lower().startswith(needle):
            score = 1.5
        elif len(tokens) > 1:
            score = 1.8
        else:
            score = 2.0
        scored.append((score, order, public_instrument(item)))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored[:limit]]
