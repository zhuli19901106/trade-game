from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class WatchlistAddRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    group: str | None = Field(default=None, max_length=24)


class WatchlistUpdateRequest(BaseModel):
    group: str | None = Field(default=None, max_length=24)
    note: str | None = Field(default=None, max_length=300)
    tags: list[str] | None = Field(default=None, max_length=8)


class WatchlistMetaInput(BaseModel):
    group: str | None = Field(default=None, max_length=24)
    note: str | None = Field(default=None, max_length=300)
    tags: list[str] | None = Field(default=None, max_length=8)


class WatchlistImportRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=200)
    meta: dict[str, WatchlistMetaInput] = Field(default_factory=dict)
    mode: Literal["merge", "replace"] = "merge"


class WatchlistReorderRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=200)


class WatchlistGroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=24)


class WatchlistGroupRenameRequest(BaseModel):
    from_name: str = Field(min_length=1, max_length=24)
    to_name: str = Field(min_length=1, max_length=24)


class WatchlistBatchRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=200)
    action: Literal["remove", "set_group"]
    group: str | None = Field(default=None, max_length=24)


class LabCompareRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbols: list[str] = Field(min_length=1, max_length=6)
    range_: str = Field(default="3y", alias="range")
    start: str | None = None
    end: str | None = None
    risk_free_rate: float = 0.02


class LabAttributionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbols: list[str] = Field(min_length=1, max_length=6)
    benchmark: str = Field(default="sh.000300", min_length=1, max_length=32)
    range_: str = Field(default="3y", alias="range")
    start: str | None = None
    end: str | None = None
    risk_free_rate: float = 0.02
    rolling_window: int = Field(default=60, ge=20, le=250)


class ResearchDatasetBuildRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    years: int = Field(default=2, ge=1, le=5)


class FinancialBuildRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)


class FactorTestRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    factor: str = Field(default="mom_60_5", min_length=1, max_length=32)
    rebalance_days: int = Field(default=20, ge=5, le=60)
    groups: int = Field(default=5, ge=3, le=10)
    cost_bps: float = Field(default=10.0, ge=0.0, le=200.0)
    risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.2)
    include_validation: bool = True
    oos_fraction: float = Field(default=0.4, ge=0.2, le=0.5)
    walk_forward_folds: int = Field(default=3, ge=2, le=4)
    neutralize: list[str] = Field(default_factory=list, max_length=2)


class FactorCompositeRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    factors: list[str] = Field(min_length=2, max_length=6)
    rebalance_days: int = Field(default=20, ge=5, le=60)
    groups: int = Field(default=5, ge=3, le=10)
    cost_bps: float = Field(default=10.0, ge=0.0, le=200.0)
    risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.2)
    include_validation: bool = True
    oos_fraction: float = Field(default=0.4, ge=0.2, le=0.5)
    walk_forward_folds: int = Field(default=3, ge=2, le=4)
    neutralize: list[str] = Field(default_factory=list, max_length=2)
    weights: list[float] | None = Field(default=None, max_length=6)
    orthogonalize: bool = False
    weight_mode: str | None = Field(default=None, max_length=8)
    ic_lookback_periods: int = Field(default=6, ge=3, le=12)


class FactorCorrelationRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    factors: list[str] = Field(min_length=2, max_length=10)


class EventStudyRequest(BaseModel):
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    event_type: str = Field(default="earnings", min_length=1, max_length=32)


class StrategyRunRequest(BaseModel):
    strategy: str = Field(default="rebalance", min_length=1, max_length=32)
    years: int = Field(default=2, ge=1, le=5)
    cost_bps: float = Field(default=10.0, ge=0.0, le=200.0)
    universe: str = Field(default="hs300_sample", min_length=1, max_length=32)
    factor: str = Field(default="mom_60_5", min_length=1, max_length=32)
    rebalance_days: int = Field(default=20, ge=5, le=60)
    etfs: list[str] | None = Field(default=None, max_length=10)
    lookback: int = Field(default=60, ge=10, le=250)
    hold_top: int = Field(default=2, ge=1, le=5)
    benchmark: str = Field(default="sh.510300", min_length=1, max_length=32)
    preset: str = Field(default="60_20_20", min_length=1, max_length=32)
    include_validation: bool = True
    walk_forward_folds: int = Field(default=3, ge=2, le=4)
    dca_symbol: str = Field(default="sh.510300", min_length=1, max_length=32)
    grid_symbol: str = Field(default="sh.510300", min_length=1, max_length=32)
    grid_step_pct: float = Field(default=5.0, ge=2.0, le=20.0)
    grid_levels: int = Field(default=8, ge=3, le=15)
    base_fraction: float = Field(default=0.5, ge=0.2, le=0.8)


class ExperimentStrategyRequest(StrategyRunRequest):
    title: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ExperimentFactorRequest(FactorTestRequest):
    title: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ExperimentCompositeRequest(FactorCompositeRequest):
    title: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ExperimentEventRequest(EventStudyRequest):
    title: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ExperimentAttributionRequest(LabAttributionRequest):
    title: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ExperimentCreateResponse(BaseModel):
    ok: bool = True


class DailyReviewSaveRequest(BaseModel):
    date: str = ""
    markdown: str = ""
    my_notes: str = ""
    auto_markdown: str = ""
    sections: dict[str, Any] | None = None
    data_meta: dict[str, Any] | None = None
    caveats: list[str] | None = None
    is_demo: bool = False
    stale: bool = False
    trade_date: str | None = None
    source: str | None = None
    source_label: str | None = None


class AlertScopeInput(BaseModel):
    type: str = "symbol"
    symbols: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)


class AlertRuleRequest(BaseModel):
    name: str = ""
    enabled: bool = True
    scope: AlertScopeInput = Field(default_factory=AlertScopeInput)
    type: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    cooldown_minutes: int = 60
    note: str = ""


class AlertRuleUpdateRequest(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    scope: AlertScopeInput | None = None
    type: str | None = None
    params: dict[str, Any] | None = None
    cooldown_minutes: int | None = None
    note: str | None = None


class AlertSettingsRequest(BaseModel):
    desktop_notify: bool | None = None


class ScreenerPoolRequest(BaseModel):
    action: str = "add"
    symbols: list[str] = Field(default_factory=list)


class ScreenerPoolInput(BaseModel):
    type: str = "watchlist"
    group: str | None = None
    sector_code: str | None = None


class ScreenerConditionInput(BaseModel):
    field: str = ""
    op: str = ""
    value: float | None = None
    value2: float | None = None


class ScreenerSortInput(BaseModel):
    field: str = "pct_chg"
    order: str = "desc"


class ScreenerRunRequest(BaseModel):
    pool: ScreenerPoolInput = Field(default_factory=ScreenerPoolInput)
    conditions: list[ScreenerConditionInput] = Field(default_factory=list)
    sort: ScreenerSortInput | None = None
    limit: int = 50


class ScreenerPresetRequest(ScreenerRunRequest):
    name: str = ""
    note: str = ""


class JournalEntryRequest(BaseModel):
    date: str = ""
    kind: str = "note"
    title: str = ""
    body: str = ""
    emotion: int | None = None
    followed_plan: bool | None = None
    tags: list[str] = Field(default_factory=list)


class JournalEntryUpdateRequest(BaseModel):
    date: str | None = None
    kind: str | None = None
    title: str | None = None
    body: str | None = None
    emotion: int | None = None
    followed_plan: bool | None = None
    tags: list[str] | None = None


class LearningProgressUpdateRequest(BaseModel):
    tasks: Any = None
    quizzes: Any = None
    concepts_read: Any = None
    chapters_read: Any = None


class BackupImportRequest(BaseModel):
    mode: str = "merge"
    backup: Any = None


class FundMyRequest(BaseModel):
    code: str = ""


class FundCompareRequest(BaseModel):
    codes: list[str] = Field(default_factory=list)


class BacktestRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str = Field(min_length=1, max_length=32)
    range_: str = Field(default="3y", alias="range")
    fast_window: int = Field(default=20, ge=2, le=120)
    slow_window: int = Field(default=60, ge=3, le=250)
    initial_capital: float = Field(default=100000.0, ge=10000.0, le=100000000.0)
    commission_rate: float = Field(default=0.0003, ge=0.0, le=0.01)
    stamp_duty_rate: float = Field(default=0.0005, ge=0.0, le=0.01)
    slippage_rate: float = Field(default=0.001, ge=0.0, le=0.05)
    respect_price_limits: bool = True
    include_mistake_comparison: bool = True
    risk_free_rate: float = Field(default=0.02, ge=0.0, le=0.2)


# ---------------------------------------------------------------------------
# AI assistant / MCP (PLT-006)
# ---------------------------------------------------------------------------


class AiProfileCreateRequest(BaseModel):
    name: str = Field(default="新模型配置", max_length=60)
    base_url: str = Field(default="https://api.openai.com/v1", max_length=300)
    api_key: str | None = Field(default=None, max_length=500)
    model: str = Field(default="", max_length=120)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=200000)
    context_window: int = Field(default=0, ge=0, le=4000000)


class AiProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)
    clear_api_key: bool = False
    activate: bool = False
    model: str | None = Field(default=None, max_length=120)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=200000)
    context_window: int | None = Field(default=None, ge=0, le=4000000)


class AiConfigUpdateRequest(BaseModel):
    active_profile_id: str | None = None
    max_steps: int | None = None
    disabled_skills: list[str] | None = None


class AiDiscoverRequest(BaseModel):
    profile_id: str | None = None
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)


class AiSkillImportRequest(BaseModel):
    filename: str = Field(default="", max_length=200)
    content_base64: str = Field(default="", max_length=4000000)


class AiSkillToggleRequest(BaseModel):
    enabled: bool = True


class AiSessionCreateRequest(BaseModel):
    title: str = Field(default="新对话", max_length=80)


class AiSessionRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class AiChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(default="", max_length=12000)
    context: str | None = Field(default=None, max_length=2000)
    profile_id: str | None = None
    skill: str | None = Field(default=None, max_length=80)
    max_steps: int | None = None
    stream: bool = True
