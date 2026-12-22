from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Body, Query, Request, Response
from fastapi.responses import StreamingResponse

from .config import APP_NAME, APP_VERSION
from .providers import iso_now
from .schemas import (
    AiChatRequest,
    AiConfigUpdateRequest,
    AiDiscoverRequest,
    AiProfileCreateRequest,
    AiProfileUpdateRequest,
    AiSessionCreateRequest,
    AiSessionRenameRequest,
    AiSkillImportRequest,
    AiSkillToggleRequest,
    AlertRuleRequest,
    AlertRuleUpdateRequest,
    AlertSettingsRequest,
    BacktestRequest,
    DailyReviewSaveRequest,
    ExperimentAttributionRequest,
    ExperimentCompositeRequest,
    ExperimentEventRequest,
    ExperimentFactorRequest,
    ExperimentStrategyRequest,
    EventStudyRequest,
    FactorCompositeRequest,
    JournalEntryRequest,
    JournalEntryUpdateRequest,
    BackupImportRequest,
    LearningProgressUpdateRequest,
    FactorCorrelationRequest,
    FactorTestRequest,
    FinancialBuildRequest,
    FundCompareRequest,
    FundMyRequest,
    LabAttributionRequest,
    LabCompareRequest,
    ResearchDatasetBuildRequest,
    ScreenerPoolRequest,
    ScreenerPresetRequest,
    ScreenerRunRequest,
    StrategyRunRequest,
    WatchlistAddRequest,
    WatchlistBatchRequest,
    WatchlistGroupRenameRequest,
    WatchlistGroupRequest,
    WatchlistImportRequest,
    WatchlistReorderRequest,
    WatchlistUpdateRequest,
)
from .services import AppServices

router = APIRouter(prefix="/api")


def _services(request: Request) -> AppServices:
    return request.app.state.services


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION, "time": iso_now()}


@router.get("/system/status")
async def system_status(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).system_status)


@router.post("/system/providers/check")
async def check_providers(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).check_providers)


@router.get("/system/diagnostics")
async def system_diagnostics(request: Request, limit: int = 100) -> dict:
    return await asyncio.to_thread(_services(request).diagnostics_bundle, limit)


@router.get("/system/diagnostics/export")
async def system_diagnostics_export(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).diagnostics_export)


@router.get("/system/performance")
async def system_performance(request: Request, routes: int = 50) -> dict:
    return await asyncio.to_thread(_services(request).performance_snapshot, routes)


@router.get("/instruments")
async def instruments(
    request: Request,
    q: str = "",
    instrument_type: str | None = Query(None, alias="type"),
    limit: int = 50,
) -> dict:
    return await asyncio.to_thread(_services(request).instruments, q, instrument_type, limit)


@router.get("/instruments/{symbol}")
async def instrument_detail(request: Request, symbol: str) -> dict:
    return await asyncio.to_thread(_services(request).kline.instrument_detail, symbol)


@router.get("/instruments/{symbol}/disclosures")
async def instrument_disclosures(request: Request, symbol: str, limit: int = 15) -> dict:
    return await asyncio.to_thread(
        _services(request).situation.get_disclosures, symbol, limit
    )


@router.get("/instruments/{symbol}/fundflow")
async def instrument_fundflow(request: Request, symbol: str, days: int = 30) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_fund_flow, symbol, days)


@router.get("/instruments/{symbol}/fundamentals")
async def instrument_fundamentals(request: Request, symbol: str) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_fundamentals, symbol)


@router.get("/instruments/{symbol}/etf")
async def instrument_etf(request: Request, symbol: str) -> dict:
    return await asyncio.to_thread(_services(request).etfs.get_etf, symbol)


@router.get("/instruments/{symbol}/disclosures/more")
async def instrument_disclosures_more(
    request: Request, symbol: str, section: str, offset: int = 0, limit: int = 15
) -> dict:
    return await asyncio.to_thread(
        _services(request).situation.get_disclosure_more, symbol, section, offset, limit
    )


@router.get("/market/sector/{code}/fundamentals")
async def sector_fundamentals(request: Request, code: str, limit: int = 10) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_sector_fundamentals, code, limit)


@router.get("/instruments/{symbol}/kline")
async def instrument_kline(
    request: Request,
    symbol: str,
    range_key: str = Query("1y", alias="range"),
    adjust: str = "qfq",
    period: str = "daily",
    start: str | None = None,
    end: str | None = None,
) -> dict:
    return await asyncio.to_thread(
        _services(request).kline.get_kline,
        symbol,
        range_key,
        adjust,
        period,
        start,
        end,
    )


@router.get("/market/overview")
async def market_overview(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).market.overview)


@router.post("/market/refresh")
async def market_refresh(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).situation.refresh)


@router.get("/market/status")
async def market_status(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).situation.status)


@router.get("/market/index-strip")
async def market_index_strip(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_index_strip)


@router.get("/market/intraday/{symbol}")
async def market_intraday(request: Request, symbol: str) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_intraday, symbol)


@router.get("/market/tape/{symbol}")
async def market_tape(request: Request, symbol: str, limit: int = 40) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_tape, symbol, limit)


@router.get("/market/breadth")
async def market_breadth(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_breadth)


@router.get("/market/sectors")
async def market_sectors(request: Request, kind: str = "industry", limit: int = 20) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_sectors, kind, limit)


@router.get("/market/sector/{code}")
async def market_sector(request: Request, code: str) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_sector, code)


@router.get("/market/movers")
async def market_movers(request: Request, metric: str = "speed", limit: int = 20) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_movers, metric, limit)


@router.get("/market/moneyflow")
async def market_moneyflow(request: Request, limit: int = 10, period: str = "today") -> dict:
    return await asyncio.to_thread(_services(request).situation.get_moneyflow, limit, period)


@router.get("/market/news")
async def market_news(request: Request, limit: int = 30) -> dict:
    return await asyncio.to_thread(_services(request).situation.get_news, limit)


@router.get("/market/announcements")
async def market_announcements(request: Request, symbols: str | None = None) -> dict:
    services = _services(request)

    def run() -> dict:
        if symbols is not None:
            selected = [item.strip() for item in symbols.split(",") if item.strip()]
        else:
            selected = services.watchlist.symbols()
        return services.situation.get_announcements(selected)

    return await asyncio.to_thread(run)


@router.get("/watchlist")
async def watchlist(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.list)


@router.post("/watchlist")
async def watchlist_add(request: Request, payload: WatchlistAddRequest) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.add, payload.symbol, payload.group)


@router.get("/watchlist/export")
async def watchlist_export(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.export_data)


@router.post("/watchlist/import")
async def watchlist_import(request: Request, payload: WatchlistImportRequest) -> dict:
    meta = {symbol: entry.model_dump() for symbol, entry in payload.meta.items()}
    return await asyncio.to_thread(
        _services(request).watchlist.import_data, payload.symbols, meta, payload.mode
    )


@router.post("/watchlist/reorder")
async def watchlist_reorder(request: Request, payload: WatchlistReorderRequest) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.reorder, payload.symbols)


@router.post("/watchlist/groups/rename")
async def watchlist_group_rename(request: Request, payload: WatchlistGroupRenameRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).watchlist.rename_group, payload.from_name, payload.to_name
    )


@router.post("/watchlist/groups/delete")
async def watchlist_group_delete(request: Request, payload: WatchlistGroupRequest) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.delete_group, payload.name)


@router.post("/watchlist/batch")
async def watchlist_batch(request: Request, payload: WatchlistBatchRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).watchlist.batch, payload.symbols, payload.action, payload.group
    )


@router.delete("/watchlist/{symbol}")
async def watchlist_remove(request: Request, symbol: str) -> dict:
    return await asyncio.to_thread(_services(request).watchlist.remove, symbol)


@router.patch("/watchlist/{symbol}")
async def watchlist_update(request: Request, symbol: str, payload: WatchlistUpdateRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).watchlist.update, symbol, payload.group, payload.note, payload.tags
    )


@router.get("/funds/overview")
async def funds_overview(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).funds.overview)


@router.get("/funds/search")
async def funds_search(request: Request, q: str = "", limit: int = 10) -> dict:
    return await asyncio.to_thread(_services(request).funds.search_funds, q, limit)


@router.post("/funds/my")
async def funds_add_my(request: Request, payload: FundMyRequest) -> dict:
    return await asyncio.to_thread(_services(request).funds.add_my_fund, payload.code)


@router.delete("/funds/my/{code}")
async def funds_remove_my(request: Request, code: str) -> dict:
    return await asyncio.to_thread(_services(request).funds.remove_my_fund, code)


@router.get("/funds/{code}/research")
async def fund_research(request: Request, code: str) -> dict:
    return await asyncio.to_thread(_services(request).fund_research.research, code)


@router.post("/funds/compare")
async def funds_compare(request: Request, payload: FundCompareRequest) -> dict:
    return await asyncio.to_thread(_services(request).fund_research.compare, payload.codes)


@router.post("/lab/compare")
async def lab_compare(request: Request, payload: LabCompareRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).lab.compare,
        payload.symbols,
        payload.range_,
        payload.start,
        payload.end,
        payload.risk_free_rate,
    )


@router.post("/lab/attribution")
async def lab_attribution(request: Request, payload: LabAttributionRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).lab.attribution,
        payload.symbols,
        payload.benchmark,
        payload.range_,
        payload.start,
        payload.end,
        payload.risk_free_rate,
        payload.rolling_window,
    )


@router.get("/lab/factors")
async def lab_factors(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).factor_lab.overview)


@router.post("/lab/research/dataset/build")
async def lab_research_dataset_build(request: Request, payload: ResearchDatasetBuildRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).research_datasets.start_build, payload.universe, payload.years
    )


@router.get("/lab/research/dataset/status")
async def lab_research_dataset_status(request: Request, universe: str = "hs300_sample") -> dict:
    return await asyncio.to_thread(_services(request).research_datasets.status, universe)


@router.post("/lab/research/financials/build")
async def lab_research_financials_build(request: Request, payload: FinancialBuildRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).research_datasets.start_financial_build, payload.universe
    )


@router.get("/lab/research/financials/status")
async def lab_research_financials_status(request: Request, universe: str = "hs300_sample") -> dict:
    return await asyncio.to_thread(
        _services(request).research_datasets.financial_status, universe
    )


@router.post("/lab/factors/test")
async def lab_factors_test(request: Request, payload: FactorTestRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).factor_lab.run,
        payload.universe,
        payload.factor,
        payload.rebalance_days,
        payload.groups,
        payload.cost_bps,
        payload.risk_free_rate,
        payload.include_validation,
        payload.oos_fraction,
        payload.walk_forward_folds,
        payload.neutralize,
    )


@router.get("/lab/events")
async def lab_events(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).event_study.catalog)


@router.post("/lab/events/study")
async def lab_events_study(request: Request, payload: EventStudyRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).event_study.run, payload.universe, payload.event_type
    )


@router.get("/lab/strategies")
async def lab_strategies(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).strategy_lab.catalog)


@router.post("/lab/strategies/run")
async def lab_strategies_run(request: Request, payload: StrategyRunRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).strategy_lab.run,
        payload.strategy,
        payload.years,
        payload.cost_bps,
        payload.universe,
        payload.factor,
        payload.rebalance_days,
        payload.etfs,
        payload.lookback,
        payload.hold_top,
        payload.benchmark,
        payload.preset,
        payload.include_validation,
        payload.walk_forward_folds,
        payload.dca_symbol,
        payload.grid_symbol,
        payload.grid_step_pct,
        payload.grid_levels,
        payload.base_fraction,
    )


@router.post("/lab/experiments/strategy")
async def lab_experiment_strategy(request: Request, payload: ExperimentStrategyRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).experiments.save_strategy,
        payload.strategy,
        payload.years,
        payload.cost_bps,
        payload.universe,
        payload.factor,
        payload.rebalance_days,
        payload.etfs,
        payload.lookback,
        payload.hold_top,
        payload.benchmark,
        payload.preset,
        payload.include_validation,
        payload.walk_forward_folds,
        payload.dca_symbol,
        payload.grid_symbol,
        payload.grid_step_pct,
        payload.grid_levels,
        payload.base_fraction,
        payload.title,
        payload.note,
    )


@router.post("/lab/factors/composite")
async def lab_factors_composite(request: Request, payload: FactorCompositeRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).factor_lab.run_composite,
        payload.universe,
        payload.factors,
        payload.rebalance_days,
        payload.groups,
        payload.cost_bps,
        payload.risk_free_rate,
        payload.include_validation,
        payload.oos_fraction,
        payload.walk_forward_folds,
        payload.neutralize,
        payload.weights,
        payload.orthogonalize,
        payload.weight_mode,
        payload.ic_lookback_periods,
    )


@router.post("/lab/factors/correlation")
async def lab_factors_correlation(request: Request, payload: FactorCorrelationRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).factor_lab.correlation, payload.universe, payload.factors
    )


@router.post("/lab/experiments/factor")
async def lab_experiment_factor(request: Request, payload: ExperimentFactorRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).experiments.save_factor,
        payload.universe,
        payload.factor,
        payload.rebalance_days,
        payload.groups,
        payload.cost_bps,
        payload.risk_free_rate,
        payload.include_validation,
        payload.oos_fraction,
        payload.walk_forward_folds,
        payload.neutralize,
        payload.title,
        payload.note,
    )


@router.post("/lab/experiments/composite")
async def lab_experiment_composite(request: Request, payload: ExperimentCompositeRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).experiments.save_composite,
        payload.universe,
        payload.factors,
        payload.rebalance_days,
        payload.groups,
        payload.cost_bps,
        payload.risk_free_rate,
        payload.include_validation,
        payload.oos_fraction,
        payload.walk_forward_folds,
        payload.neutralize,
        payload.weights,
        payload.orthogonalize,
        payload.weight_mode,
        payload.ic_lookback_periods,
        payload.title,
        payload.note,
    )


@router.post("/lab/experiments/event")
async def lab_experiment_event(request: Request, payload: ExperimentEventRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).experiments.save_event,
        payload.universe,
        payload.event_type,
        payload.title,
        payload.note,
    )


@router.post("/lab/experiments/attribution")
async def lab_experiment_attribution(request: Request, payload: ExperimentAttributionRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).experiments.save_attribution,
        payload.symbols,
        payload.benchmark,
        payload.range_,
        payload.start,
        payload.end,
        payload.risk_free_rate,
        payload.rolling_window,
        payload.title,
        payload.note,
    )


@router.get("/lab/experiments")
async def lab_experiments(request: Request, kind: str | None = None, limit: int = 30) -> dict:
    return await asyncio.to_thread(_services(request).experiments.list, kind, limit)


@router.get("/lab/experiments/{exp_id}/markdown")
async def lab_experiment_markdown(request: Request, exp_id: str) -> dict:
    return await asyncio.to_thread(_services(request).experiments.markdown, exp_id)


@router.get("/lab/experiments/{exp_id}")
async def lab_experiment_detail(request: Request, exp_id: str) -> dict:
    return await asyncio.to_thread(_services(request).experiments.get, exp_id)


@router.delete("/lab/experiments/{exp_id}")
async def lab_experiment_delete(request: Request, exp_id: str) -> dict:
    return await asyncio.to_thread(_services(request).experiments.delete, exp_id)


@router.post("/lab/backtest")
async def lab_backtest(request: Request, payload: BacktestRequest) -> dict:
    services = _services(request)
    return await asyncio.to_thread(
        services.backtest.run,
        symbol=payload.symbol,
        range_key=payload.range_,
        fast_window=payload.fast_window,
        slow_window=payload.slow_window,
        initial_capital=payload.initial_capital,
        commission_rate=payload.commission_rate,
        stamp_duty_rate=payload.stamp_duty_rate,
        slippage_rate=payload.slippage_rate,
        respect_price_limits=payload.respect_price_limits,
        include_mistake_comparison=payload.include_mistake_comparison,
        risk_free_rate=payload.risk_free_rate,
    )


@router.get("/daily/review/draft")
async def daily_review_draft(request: Request, date: str | None = None) -> dict:
    return await asyncio.to_thread(_services(request).daily_review.draft, date)


@router.post("/daily/review/save")
async def daily_review_save(request: Request, payload: DailyReviewSaveRequest) -> dict:
    return await asyncio.to_thread(_services(request).daily_review.save, payload)


@router.get("/daily/review/list")
async def daily_review_list(request: Request, limit: int = 30) -> dict:
    return await asyncio.to_thread(_services(request).daily_review.list_saved, limit)


@router.get("/daily/review/{date}")
async def daily_review_get(request: Request, date: str) -> dict:
    return await asyncio.to_thread(_services(request).daily_review.get_saved, date)


@router.delete("/daily/review/{date}")
async def daily_review_delete(request: Request, date: str) -> dict:
    return await asyncio.to_thread(_services(request).daily_review.delete_saved, date)


@router.get("/daily/alerts/rules")
async def daily_alerts_rules(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).alerts.list_rules)


@router.post("/daily/alerts/rules")
async def daily_alerts_rule_create(request: Request, payload: AlertRuleRequest) -> dict:
    return await asyncio.to_thread(_services(request).alerts.create_rule, payload)


@router.put("/daily/alerts/rules/{rule_id}")
async def daily_alerts_rule_update(request: Request, rule_id: str, payload: AlertRuleUpdateRequest) -> dict:
    return await asyncio.to_thread(_services(request).alerts.update_rule, rule_id, payload)


@router.delete("/daily/alerts/rules/{rule_id}")
async def daily_alerts_rule_delete(request: Request, rule_id: str) -> dict:
    return await asyncio.to_thread(_services(request).alerts.delete_rule, rule_id)


@router.post("/daily/alerts/evaluate")
async def daily_alerts_evaluate(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).alerts.evaluate)


@router.get("/daily/alerts/log")
async def daily_alerts_log(request: Request, limit: int = 100, rule_id: str | None = None) -> dict:
    return await asyncio.to_thread(_services(request).alerts.list_log, limit, rule_id)


@router.post("/daily/alerts/log/clear")
async def daily_alerts_log_clear(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).alerts.clear_log)


@router.post("/daily/alerts/log/read")
async def daily_alerts_log_read(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).alerts.mark_log_read)


@router.patch("/daily/alerts/settings")
async def daily_alerts_settings(request: Request, payload: AlertSettingsRequest) -> dict:
    return await asyncio.to_thread(_services(request).alerts.update_settings, payload)


@router.get("/daily/alerts/status")
async def daily_alerts_status(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).alerts.status)


@router.get("/daily/screener/fields")
async def daily_screener_fields(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).screener.fields)


@router.get("/daily/screener/pool")
async def daily_screener_pool_get(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).screener.get_pool)


@router.post("/daily/screener/pool")
async def daily_screener_pool_update(request: Request, payload: ScreenerPoolRequest) -> dict:
    return await asyncio.to_thread(_services(request).screener.update_pool, payload)


@router.post("/daily/screener/run")
async def daily_screener_run(request: Request, payload: ScreenerRunRequest) -> dict:
    return await asyncio.to_thread(_services(request).screener.run, payload)


@router.get("/daily/screener/presets")
async def daily_screener_presets(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).screener.list_presets)


@router.post("/daily/screener/presets")
async def daily_screener_preset_save(request: Request, payload: ScreenerPresetRequest) -> dict:
    return await asyncio.to_thread(_services(request).screener.save_preset, payload)


@router.delete("/daily/screener/presets/{preset_id}")
async def daily_screener_preset_delete(request: Request, preset_id: str) -> dict:
    return await asyncio.to_thread(_services(request).screener.delete_preset, preset_id)


@router.get("/daily/journal/entries")
async def daily_journal_entries(request: Request, kind: str | None = None, limit: int = 200) -> dict:
    return await asyncio.to_thread(_services(request).journal.list_entries, kind, limit)


@router.post("/daily/journal/entries")
async def daily_journal_create(request: Request, payload: JournalEntryRequest) -> dict:
    return await asyncio.to_thread(_services(request).journal.create_entry, payload)


@router.put("/daily/journal/entries/{entry_id}")
async def daily_journal_update(request: Request, entry_id: str, payload: JournalEntryUpdateRequest) -> dict:
    return await asyncio.to_thread(_services(request).journal.update_entry, entry_id, payload)


@router.delete("/daily/journal/entries/{entry_id}")
async def daily_journal_delete(request: Request, entry_id: str) -> dict:
    return await asyncio.to_thread(_services(request).journal.delete_entry, entry_id)


@router.get("/daily/journal/export")
async def daily_journal_export(request: Request, format: str = "markdown") -> dict:
    return await asyncio.to_thread(_services(request).journal.export, format)


@router.get("/daily/learning/progress")
async def daily_learning_progress(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).learning.get_progress)


@router.patch("/daily/learning/progress")
async def daily_learning_progress_update(request: Request, payload: LearningProgressUpdateRequest) -> dict:
    return await asyncio.to_thread(_services(request).learning.update_progress, payload)


@router.get("/daily/backup/export")
async def daily_backup_export(request: Request, include_experiments: bool = False) -> dict:
    return await asyncio.to_thread(_services(request).backup.export, include_experiments)


@router.post("/daily/backup/import")
async def daily_backup_import(request: Request, payload: BackupImportRequest) -> dict:
    return await asyncio.to_thread(_services(request).backup.import_data, payload)


# ---------------------------------------------------------------------------
# AI assistant / tools / skills / MCP (PLT-006)
# ---------------------------------------------------------------------------


@router.get("/ai/config")
async def ai_config(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).ai.get_config)


@router.patch("/ai/config")
async def ai_config_update(request: Request, payload: AiConfigUpdateRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.update_preferences, payload.model_dump(exclude_unset=True)
    )


@router.post("/ai/profiles")
async def ai_profile_create(request: Request, payload: AiProfileCreateRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.create_profile, payload.model_dump()
    )


@router.put("/ai/profiles/{profile_id}")
async def ai_profile_update(request: Request, profile_id: str, payload: AiProfileUpdateRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.update_profile, profile_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/ai/profiles/{profile_id}")
async def ai_profile_delete(request: Request, profile_id: str) -> dict:
    return await asyncio.to_thread(_services(request).ai.delete_profile, profile_id)


@router.post("/ai/models/discover")
async def ai_models_discover(request: Request, payload: AiDiscoverRequest) -> dict:
    return await _services(request).ai.discover_models(payload.model_dump())


@router.get("/ai/skills")
async def ai_skills(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).ai.list_skills)


@router.post("/ai/skills/import")
async def ai_skill_import(request: Request, payload: AiSkillImportRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.import_skill, payload.filename, payload.content_base64
    )


@router.get("/ai/skills/{name}")
async def ai_skill_get(request: Request, name: str) -> dict:
    return await asyncio.to_thread(_services(request).ai.get_skill, name)


@router.patch("/ai/skills/{name}")
async def ai_skill_toggle(request: Request, name: str, payload: AiSkillToggleRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.toggle_skill, name, payload.enabled
    )


@router.delete("/ai/skills/{name}")
async def ai_skill_delete(request: Request, name: str) -> dict:
    return await asyncio.to_thread(_services(request).ai.delete_skill, name)


@router.get("/ai/tools")
async def ai_tools(request: Request) -> dict:
    return await asyncio.to_thread(_services(request).ai.list_tools)


@router.get("/ai/mcp/info")
async def ai_mcp_info(request: Request) -> dict:
    base = str(request.base_url).rstrip("/")
    return await asyncio.to_thread(_services(request).ai.mcp_info, base)


@router.get("/ai/sessions")
async def ai_sessions(request: Request, limit: int = 30) -> dict:
    return await asyncio.to_thread(_services(request).ai.list_sessions, limit)


@router.post("/ai/sessions")
async def ai_session_create(request: Request, payload: AiSessionCreateRequest) -> dict:
    return await asyncio.to_thread(_services(request).ai.create_session, payload.title)


@router.get("/ai/sessions/{session_id}")
async def ai_session_get(request: Request, session_id: str) -> dict:
    return await asyncio.to_thread(_services(request).ai.get_session, session_id)


@router.patch("/ai/sessions/{session_id}")
async def ai_session_rename(request: Request, session_id: str, payload: AiSessionRenameRequest) -> dict:
    return await asyncio.to_thread(
        _services(request).ai.rename_session, session_id, payload.title
    )


@router.delete("/ai/sessions/{session_id}")
async def ai_session_delete(request: Request, session_id: str) -> dict:
    return await asyncio.to_thread(_services(request).ai.delete_session, session_id)


@router.post("/ai/chat")
async def ai_chat(request: Request, payload: AiChatRequest):
    services = _services(request)
    prepared = await asyncio.to_thread(services.ai.prepare_chat, payload)
    if not payload.stream:
        return await services.ai.chat_collect(prepared)

    async def event_stream():
        try:
            async for event in services.ai.chat_stream(prepared):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            raise

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def handle_mcp_request(request: Request, payload: Any) -> Any:
    services = _services(request)
    base = str(request.base_url).rstrip("/")
    result = await services.ai.mcp_handle(payload, base)
    if result is None:
        return Response(status_code=202)
    return result


@router.post("/mcp")
async def ai_mcp(request: Request, payload: Any = Body(...)) -> Any:
    return await handle_mcp_request(request, payload)


@router.get("/docs")
async def docs_list(request: Request) -> dict:
    items = await asyncio.to_thread(_services(request).docs.list)
    return {"items": items}


@router.get("/docs/{slug}")
async def docs_get(request: Request, slug: str) -> dict:
    return await asyncio.to_thread(_services(request).docs.get, slug)
