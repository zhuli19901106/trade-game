"""Experiment archive (S3-006).

Every saved factor test or attribution run is stored as a full JSON record
under ``<data_dir>/experiments/{id}.json`` plus a Markdown draft
``{id}.md``. Records carry data version, request parameters, result payload
(including caveats / warnings) and a small summary for list views.

This is a local audit trail for learning/research, not a performance claim
and not investment advice.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now

EXP_ID_RE = re.compile(r"^exp-[A-Za-z0-9-]{6,40}$")


def _pct(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value) * 100:.{digits}f}%"
    except (TypeError, ValueError):
        return "—"


def _num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


class ExperimentService:
    def __init__(self, settings, factor_lab, lab, strategy_lab=None, event_study=None) -> None:
        self.settings = settings
        self.factor_lab = factor_lab
        self.lab = lab
        self.strategy_lab = strategy_lab
        self.event_study = event_study
        self.root = Path(settings.data_dir) / "experiments"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ ids
    def _new_id(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return f"exp-{stamp}-{uuid.uuid4().hex[:6]}"

    def _json_path(self, exp_id: str) -> Path:
        if not EXP_ID_RE.fullmatch(exp_id or ""):
            raise NotFoundError(f"未找到实验档案：{exp_id}")
        return self.root / f"{exp_id}.json"

    def _md_path(self, exp_id: str) -> Path:
        return self.root / f"{exp_id}.md"

    # ------------------------------------------------------------- summaries
    @staticmethod
    def _factor_summary(result: dict[str, Any]) -> dict[str, Any]:
        validation = result.get("validation") or {}
        holdout = validation.get("holdout") or {}
        walk_forward = validation.get("walk_forward") or {}
        oos = holdout.get("oos_summary") or {}
        wf_oos = walk_forward.get("oos_aggregate") or {}
        groups = result.get("groups", {}).get("list") or []
        return {
            "factor_id": result["factor"]["id"],
            "factor_name": result["factor"]["name"],
            "factor_formula": result["factor"]["formula"],
            "neutralize": list(result["factor"].get("neutralize") or []),
            "orthogonalize": bool((result.get("composite") or {}).get("orthogonalize")),
            "composite": result.get("composite"),
            "universe": result["dataset"]["universe"],
            "universe_label": result["dataset"]["universe_label"],
            "size_basis": result["dataset"]["size_basis"],
            "start": result["dataset"]["start"],
            "end": result["dataset"]["end"],
            "is_demo": bool(result.get("is_demo")),
            "params": result["params"],
            "n_periods": result["n_periods"],
            "ic_mean": result["ic"]["mean"],
            "ic_t": result["ic"]["t_stat"],
            "icir": result["ic"]["icir"],
            "ic_positive_ratio": result["ic"]["positive_ratio"],
            "ls_gross_annualized": result["long_short"]["metrics_gross"]["annualized_return"],
            "ls_net_annualized": result["long_short"]["metrics_net"]["annualized_return"],
            "ls_net_max_drawdown": result["long_short"]["metrics_net"]["max_drawdown"],
            "average_top_turnover": result["turnover"]["average_top"],
            "group_annualized_gross": [
                {
                    "group": group["group"],
                    "annualized_return": group["metrics"]["annualized_return"],
                }
                for group in groups
            ],
            "holdout_best_rebalance_days": holdout.get("best_rebalance_days"),
            "holdout_oos_ic_mean": oos.get("ic_mean"),
            "holdout_oos_ic_t": oos.get("ic_t"),
            "holdout_oos_ls_net_annualized": oos.get("ls_net_annualized"),
            "walk_forward_available": bool(walk_forward.get("available")),
            "walk_forward_folds": validation.get("walk_forward_folds"),
            "walk_forward_oos_ic_mean": wf_oos.get("ic_mean"),
            "walk_forward_oos_ic_t": wf_oos.get("ic_t"),
            "walk_forward_oos_ls_net_annualized": wf_oos.get("ls_net_annualized"),
            "validation_summary": {
                "holdout_available": bool(holdout.get("available")),
                "holdout_split_date": holdout.get("split_date"),
                "trial_count": holdout.get("trial_count"),
                "walk_forward_total_attempts": walk_forward.get("total_attempts"),
                "warnings": (validation.get("warnings") or [])[:8],
            },
        }

    @staticmethod
    def _attribution_summary(result: dict[str, Any]) -> dict[str, Any]:
        return {
            "benchmark": {
                "symbol": result["benchmark"]["symbol"],
                "name": result["benchmark"]["name"],
                "annualized_return": result["benchmark"]["annualized_return"],
            },
            "start": result["start"],
            "end": result["end"],
            "trading_days": result["trading_days"],
            "is_demo": bool(result.get("is_demo")),
            "risk_free_rate": result["risk_free_rate"],
            "metrics": [
                {
                    "symbol": item["symbol"],
                    "name": item["name"],
                    "annualized_return": item["annualized_return"],
                    "annualized_vol": item["annualized_vol"],
                    "sharpe": item["sharpe"],
                    "sortino": item["sortino"],
                    "max_drawdown": item["max_drawdown"],
                    "beta": item["beta"],
                    "alpha_annual": item["alpha_annual"],
                    "alpha_t": item["alpha_t"],
                    "alpha_significant": item["alpha_significant"],
                    "r_squared": item["r_squared"],
                    "tracking_error": item["tracking_error"],
                    "information_ratio": item["information_ratio"],
                }
                for item in result["metrics"]
            ],
        }

    # ----------------------------------------------------------------- save
    def _store(self, record: dict[str, Any]) -> dict[str, Any]:
        exp_id = record["id"]
        json_path = self._json_path(exp_id)
        md_path = self._md_path(exp_id)
        markdown = self._render_markdown(record)
        with self._lock:
            tmp_json = json_path.with_suffix(".json.tmp")
            tmp_json.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_json.replace(json_path)
            tmp_md = md_path.with_suffix(".md.tmp")
            tmp_md.write_text(markdown, encoding="utf-8")
            tmp_md.replace(md_path)
        return {
            "id": exp_id,
            "kind": record["kind"],
            "title": record["title"],
            "created_at": record["created_at"],
            "summary": record["summary"],
            "markdown_available": True,
        }

    def save_factor(
        self,
        universe: str,
        factor_id: str,
        rebalance_days: int = 20,
        groups: int = 5,
        cost_bps: float = 10.0,
        risk_free_rate: float = 0.02,
        include_validation: bool = True,
        oos_fraction: float = 0.4,
        walk_forward_folds: int = 3,
        neutralize: list[str] | None = None,
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        result = self.factor_lab.run(
            universe,
            factor_id,
            rebalance_days,
            groups,
            cost_bps,
            risk_free_rate,
            include_validation,
            oos_fraction,
            walk_forward_folds,
            neutralize,
        )
        request = {
            "universe": universe,
            "factor": factor_id,
            "rebalance_days": int(rebalance_days),
            "groups": int(groups),
            "cost_bps": float(cost_bps),
            "risk_free_rate": float(risk_free_rate),
            "include_validation": bool(include_validation),
            "oos_fraction": float(oos_fraction),
            "walk_forward_folds": int(walk_forward_folds),
            "neutralize": list(neutralize or []),
        }
        record = {
            "id": self._new_id(),
            "kind": "factor",
            "title": (title or "").strip()[:80]
            or f"因子检验：{result['factor']['name']} · {result['dataset']['universe_label']}",
            "created_at": iso_now(),
            "note": (note or "").strip()[:500],
            "request": request,
            "data_version": result["dataset"]["dataset_id"],
            "data_source": result["dataset"]["source_label"],
            "is_demo": bool(result.get("is_demo")),
            "summary": self._factor_summary(result),
            "result": result,
        }
        return self._store(record)

    def save_composite(
        self,
        universe: str,
        factors: list[str],
        rebalance_days: int = 20,
        groups: int = 5,
        cost_bps: float = 10.0,
        risk_free_rate: float = 0.02,
        include_validation: bool = True,
        oos_fraction: float = 0.4,
        walk_forward_folds: int = 3,
        neutralize: list[str] | None = None,
        weights: list[float] | None = None,
        orthogonalize: bool = False,
        weight_mode: str | None = None,
        ic_lookback_periods: int = 6,
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        result = self.factor_lab.run_composite(
            universe,
            factors,
            rebalance_days,
            groups,
            cost_bps,
            risk_free_rate,
            include_validation,
            oos_fraction,
            walk_forward_folds,
            neutralize,
            weights,
            orthogonalize,
            weight_mode,
            ic_lookback_periods,
        )
        effective_mode = (result.get("composite") or {}).get("weights_mode") or "equal"
        request = {
            "universe": universe,
            "factors": list(factors),
            "weights": list(weights) if effective_mode == "custom" and weights is not None else None,
            "weight_mode": effective_mode,
            "ic_lookback_periods": int(ic_lookback_periods),
            "orthogonalize": bool(orthogonalize),
            "rebalance_days": int(rebalance_days),
            "groups": int(groups),
            "cost_bps": float(cost_bps),
            "risk_free_rate": float(risk_free_rate),
            "include_validation": bool(include_validation),
            "oos_fraction": float(oos_fraction),
            "walk_forward_folds": int(walk_forward_folds),
            "neutralize": list(neutralize or []),
        }
        record = {
            "id": self._new_id(),
            "kind": "factor",
            "title": (title or "").strip()[:80]
            or f"多因子合成：{result['factor']['name']} · {result['dataset']['universe_label']}",
            "created_at": iso_now(),
            "note": (note or "").strip()[:500],
            "request": request,
            "data_version": result["dataset"]["dataset_id"],
            "data_source": result["dataset"]["source_label"],
            "is_demo": bool(result.get("is_demo")),
            "summary": self._factor_summary(result),
            "composite": result.get("composite"),
            "result": result,
        }
        return self._store(record)

    def save_attribution(
        self,
        symbols: list[str],
        benchmark: str = "sh.000300",
        range_key: str = "3y",
        start: str | None = None,
        end: str | None = None,
        risk_free_rate: float = 0.02,
        rolling_window: int = 60,
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        result = self.lab.attribution(
            symbols, benchmark, range_key, start, end, risk_free_rate, rolling_window
        )
        names = "、".join(item["name"] for item in result["metrics"])
        request = {
            "symbols": list(symbols),
            "benchmark": benchmark,
            "range": range_key,
            "start": start,
            "end": end,
            "risk_free_rate": float(risk_free_rate),
            "rolling_window": int(rolling_window),
        }
        record = {
            "id": self._new_id(),
            "kind": "attribution",
            "title": (title or "").strip()[:80]
            or f"收益归因：{names} vs {result['benchmark']['name']}",
            "created_at": iso_now(),
            "note": (note or "").strip()[:500],
            "request": request,
            "data_version": f"{result['start']}~{result['end']}|{result['price_adjust']}|{result['trading_days']}d",
            "data_source": " / ".join(sorted(set(result["source_labels"].values()))),
            "is_demo": bool(result.get("is_demo")),
            "summary": self._attribution_summary(result),
            "result": result,
        }
        return self._store(record)

    # ------------------------------------------------------------- strategy
    @staticmethod
    def _strategy_validation_summary(result: dict[str, Any]) -> dict[str, Any]:
        validation = result.get("validation") or {}
        if not validation.get("available"):
            return {
                "available": False,
                "message": validation.get("message") or "",
            }
        oos = validation.get("oos_summary") or {}
        folds = validation.get("fold_details") or []
        return {
            "available": True,
            "folds": validation.get("folds"),
            "total_attempts": validation.get("total_attempts"),
            "selection_metric": validation.get("selection_metric"),
            "oos_periods": oos.get("periods"),
            "oos_total_return": oos.get("total_return"),
            "oos_annualized_return": oos.get("annualized_return"),
            "oos_annualized_vol": oos.get("annualized_vol"),
            "oos_sharpe": oos.get("sharpe"),
            "oos_max_drawdown": oos.get("max_drawdown"),
            "benchmark_annualized_return": oos.get("benchmark_annualized_return"),
            "full_sample_best": validation.get("full_sample_best"),
            "chosen_params": [
                {
                    "fold": fold.get("fold"),
                    "lookback": fold.get("chosen_lookback"),
                    "hold_top": fold.get("chosen_hold_top"),
                    "test_start": fold.get("test_start"),
                    "test_end": fold.get("test_end"),
                }
                for fold in folds
            ],
            "warnings": list(validation.get("warnings") or []),
        }

    @staticmethod
    def _strategy_summary(result: dict[str, Any]) -> dict[str, Any]:
        metrics = result.get("metrics") or {}
        benchmark = result.get("benchmark_metrics") or {}
        return {
            "strategy_id": result["strategy"]["id"],
            "strategy_name": result["strategy"]["name"],
            "params": result.get("params") or {},
            "start": result["start"],
            "end": result["end"],
            "n_periods": result["n_periods"],
            "is_demo": bool(result.get("is_demo")),
            "annualized_return": metrics.get("annualized_return"),
            "annualized_vol": metrics.get("annualized_vol"),
            "sharpe": metrics.get("sharpe"),
            "max_drawdown": metrics.get("max_drawdown"),
            "total_return": metrics.get("total_return"),
            "win_rate": metrics.get("win_rate"),
            "benchmark_label": result.get("benchmark_label"),
            "benchmark_annualized_return": benchmark.get("annualized_return"),
            "benchmark_annualized_vol": benchmark.get("annualized_vol"),
            "benchmark_max_drawdown": benchmark.get("max_drawdown"),
            "excess_annualized": result.get("excess_annualized"),
            "gross_annualized_return": result.get("gross_annualized_return"),
            "average_turnover": result.get("average_turnover"),
            "cost_drag_total": result.get("cost_drag_total"),
            "cost_sensitivity": result.get("cost_sensitivity"),
            "validation": ExperimentService._strategy_validation_summary(result),
            "dca": result.get("dca"),
            "grid": result.get("grid"),
            "warnings": list(result.get("caveats") or [])[:4],
        }

    def save_strategy(
        self,
        strategy: str,
        years: int = 2,
        cost_bps: float = 10.0,
        universe: str = "hs300_sample",
        factor: str = "mom_60_5",
        rebalance_days: int = 20,
        etfs: list[str] | None = None,
        lookback: int = 60,
        hold_top: int = 2,
        benchmark: str = "sh.510300",
        preset: str = "60_20_20",
        include_validation: bool = True,
        walk_forward_folds: int = 3,
        dca_symbol: str = "sh.510300",
        grid_symbol: str = "sh.510300",
        grid_step_pct: float = 5.0,
        grid_levels: int = 8,
        base_fraction: float = 0.5,
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if self.strategy_lab is None:
            raise ServiceError("策略回测服务未初始化")
        result = self.strategy_lab.run(
            strategy,
            years,
            cost_bps,
            universe,
            factor,
            rebalance_days,
            etfs,
            lookback,
            hold_top,
            benchmark,
            preset,
            include_validation,
            walk_forward_folds,
            dca_symbol,
            grid_symbol,
            grid_step_pct,
            grid_levels,
            base_fraction,
        )
        request = {
            "strategy": strategy,
            "years": int(years),
            "cost_bps": float(cost_bps),
            "universe": universe,
            "factor": factor,
            "rebalance_days": int(rebalance_days),
            "etfs": list(etfs) if etfs is not None else None,
            "lookback": int(lookback),
            "hold_top": int(hold_top),
            "benchmark": benchmark,
            "preset": preset,
            "include_validation": bool(include_validation),
            "walk_forward_folds": int(walk_forward_folds),
            "dca_symbol": dca_symbol,
            "grid_symbol": grid_symbol,
            "grid_step_pct": float(grid_step_pct),
            "grid_levels": int(grid_levels),
            "base_fraction": float(base_fraction),
        }
        record = {
            "id": self._new_id(),
            "kind": "strategy",
            "title": (title or "").strip()[:80]
            or f"策略回测：{result['strategy']['name']}（{result['start']} ~ {result['end']}）",
            "created_at": iso_now(),
            "note": (note or "").strip()[:500],
            "request": request,
            "data_version": result["data"].get("data_version"),
            "data_source": result["data"].get("source_label"),
            "is_demo": bool(result.get("is_demo")),
            "summary": self._strategy_summary(result),
            "result": result,
        }
        return self._store(record)

    # ----------------------------------------------------------------- event
    @staticmethod
    def _event_summary(result: dict[str, Any]) -> dict[str, Any]:
        dataset = result.get("dataset") or {}
        return {
            "event_id": result["event"]["id"],
            "event_name": result["event"]["name"],
            "universe": (result.get("params") or {}).get("universe"),
            "universe_label": dataset.get("universe_label")
            or (result.get("params") or {}).get("universe"),
            "size_basis": dataset.get("size_basis"),
            "start": dataset.get("start"),
            "end": dataset.get("end"),
            "is_demo": bool(result.get("is_demo")),
            "n_events": result.get("n_events"),
            "n_candidates": result.get("n_candidates"),
            "skipped_boundary": result.get("skipped_boundary"),
            "windows": [
                {
                    "label": window.get("label"),
                    "n": window.get("n"),
                    "mean": window.get("mean"),
                    "t_stat": window.get("t_stat"),
                    "win_rate": window.get("win_rate"),
                }
                for window in (result.get("windows") or [])
            ],
            "by_group": [item.get("group") for item in (result.get("by_group") or [])],
            "financial_dataset_id": (result.get("financials") or {}).get("dataset_id"),
        }

    def save_event(
        self,
        universe: str,
        event_type: str = "earnings",
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if self.event_study is None:
            raise ServiceError("事件研究服务未初始化")
        result = self.event_study.run(universe, event_type)
        request = {"universe": universe, "event_type": event_type}
        dataset = result.get("dataset") or {}
        record = {
            "id": self._new_id(),
            "kind": "event",
            "title": (title or "").strip()[:80]
            or f"事件研究：{result['event']['name']} · {dataset.get('universe_label') or universe}",
            "created_at": iso_now(),
            "note": (note or "").strip()[:500],
            "request": request,
            "data_version": dataset.get("dataset_id"),
            "data_source": dataset.get("source_label"),
            "is_demo": bool(result.get("is_demo")),
            "summary": self._event_summary(result),
            "result": result,
        }
        return self._store(record)

    # ----------------------------------------------------------------- read
    def list(self, kind: str | None = None, limit: int = 30) -> dict[str, Any]:
        if kind and kind not in {"factor", "attribution", "strategy", "event"}:
            raise ServiceError("kind 仅支持 factor、attribution、strategy 或 event")
        limit_n = max(1, min(int(limit or 30), 100))
        items: list[dict[str, Any]] = []
        if not self.root.exists():
            return {"items": [], "total": 0, "root": str(self.root)}
        files = sorted(self.root.glob("exp-*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        total = 0
        for path in files:
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - skip corrupt archive files
                continue
            if not isinstance(record, dict) or not record.get("id"):
                continue
            if kind and record.get("kind") != kind:
                continue
            total += 1
            if len(items) >= limit_n:
                continue
            items.append(
                {
                    "id": record["id"],
                    "kind": record.get("kind"),
                    "title": record.get("title"),
                    "created_at": record.get("created_at"),
                    "note": record.get("note") or "",
                    "data_version": record.get("data_version"),
                    "data_source": record.get("data_source"),
                    "is_demo": bool(record.get("is_demo")),
                    "summary": record.get("summary") or {},
                }
            )
        return {"items": items, "total": total, "root": str(self.root)}

    def render_markdown(self, record: dict[str, Any]) -> str:
        """Render a stored record as Markdown (used by backup restore)."""
        return self._render_markdown(record)

    def get(self, exp_id: str) -> dict[str, Any]:
        path = self._json_path(exp_id)
        if not path.exists():
            raise NotFoundError(f"未找到实验档案：{exp_id}")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise ServiceError(f"实验档案文件损坏：{exp_id}") from exc
        record["markdown"] = self._render_markdown(record)
        return record

    def delete(self, exp_id: str) -> dict[str, Any]:
        path = self._json_path(exp_id)
        if not path.exists():
            raise NotFoundError(f"未找到实验档案：{exp_id}")
        with self._lock:
            path.unlink(missing_ok=True)
            self._md_path(exp_id).unlink(missing_ok=True)
        return {"id": exp_id, "deleted": True}

    def markdown(self, exp_id: str) -> dict[str, Any]:
        record = self.get(exp_id)
        return {
            "id": exp_id,
            "filename": f"{exp_id}.md",
            "markdown": record.pop("markdown"),
        }

    # ------------------------------------------------------------- markdown
    def _render_markdown(self, record: dict[str, Any]) -> str:
        if record.get("kind") == "factor":
            return self._render_factor_markdown(record)
        if record.get("kind") == "attribution":
            return self._render_attribution_markdown(record)
        if record.get("kind") == "strategy":
            return self._render_strategy_markdown(record)
        if record.get("kind") == "event":
            return self._render_event_markdown(record)
        return f"# {record.get('title')}\n\n（未知实验类型）\n"

    @staticmethod
    def _render_strategy_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        if result["strategy"]["id"] == "dca":
            return ExperimentService._render_dca_markdown(record)
        if result["strategy"]["id"] == "grid":
            return ExperimentService._render_grid_markdown(record)
        params = result.get("params") or {}
        metrics = result.get("metrics") or {}
        benchmark = result.get("benchmark_metrics") or {}
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(f"- 类型：策略回测（{record['id']}）")
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(
            f"- 策略：{result['strategy']['name']}（`{result['strategy']['id']}`）"
        )
        lines.append(
            f"- 数据版本：`{record.get('data_version')}`（{record.get('data_source')}"
            f"{' · 演示数据' if record.get('is_demo') else ''}）"
        )
        lines.append(
            f"- 样本：{result['start']} ~ {result['end']}，{result['n_periods']} 个调仓期（按调仓期估值，非每日盯市）"
        )
        lines.append(f"- 参数：{json.dumps(params, ensure_ascii=False)}")
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## 策略 vs 基准")
        lines.append("")
        lines.append("| 指标 | 策略 | 基准 |")
        lines.append("|---|---|---|")
        lines.append(f"| 基准 | — | {result.get('benchmark_label')} |")
        lines.append(
            f"| 累计收益 | {_pct(metrics.get('total_return'))} | {_pct(benchmark.get('total_return'))} |"
        )
        lines.append(
            f"| 年化收益 | {_pct(metrics.get('annualized_return'))} | {_pct(benchmark.get('annualized_return'))} |"
        )
        lines.append(
            f"| 年化波动 | {_pct(metrics.get('annualized_vol'))} | {_pct(benchmark.get('annualized_vol'))} |"
        )
        lines.append(
            f"| 夏普 | {_num(metrics.get('sharpe'))} | {_num(benchmark.get('sharpe'))} |"
        )
        lines.append(
            f"| 最大回撤 | {_pct(metrics.get('max_drawdown'))} | {_pct(benchmark.get('max_drawdown'))} |"
        )
        lines.append(
            f"| 胜率（调仓期） | {_pct(metrics.get('win_rate'), 0)} | {_pct(benchmark.get('win_rate'), 0)} |"
        )
        lines.append("")
        lines.append(
            f"- 成本前年化：{_pct(result.get('gross_annualized_return'))}；年化超额（策略 − 基准）：{_pct(result.get('excess_annualized'))}；"
            f"平均换手：{_pct(result.get('average_turnover'), 0)}；累计成本拖累：{_pct(result.get('cost_drag_total'))}"
        )
        lines.append("")
        lines.append("## 成本敏感性")
        lines.append("")
        lines.append("| 单边成本 (bps) | 累计收益 | 年化收益 | 年化波动 | 夏普 | 最大回撤 |")
        lines.append("|---|---|---|---|---|---|")
        sensitivity = result.get("cost_sensitivity") or {}
        for row in sensitivity.get("rows") or []:
            marker = "（当前）" if float(row["cost_bps"]) == float(sensitivity.get("base_cost_bps", -1)) else ""
            lines.append(
                f"| {row['cost_bps']:g}{marker} | {_pct(row.get('total_return'))} | {_pct(row.get('annualized_return'))} | "
                f"{_pct(row.get('annualized_vol'))} | {_num(row.get('sharpe'))} | {_pct(row.get('max_drawdown'))} |"
            )
        lines.append("")
        validation = result.get("validation") or {}
        if validation.get("available"):
            grid = validation.get("grid") or {}
            oos = validation.get("oos_summary") or {}
            lines.append("## 策略级滚动前推（参数选择）")
            lines.append("")
            lines.append(
                f"- 网格：回看 {'/'.join(str(v) for v in grid.get('lookbacks') or [])} 日 × 持有 "
                f"{'/'.join(str(v) for v in grid.get('hold_top') or [])} 只（{grid.get('tested_combos')} 组可用，{validation.get('folds')} 折，共评估 {validation.get('total_attempts')} 次）；"
                f"每折仅用该折开始前已实现调仓期选参，标准：{validation.get('selection_metric')}。"
            )
            lines.append(
                f"- 滚动样本外：{oos.get('periods')} 期，累计 {_pct(oos.get('total_return'))}，年化 {_pct(oos.get('annualized_return'))}"
                f"（基准买入持有 {_pct(oos.get('benchmark_annualized_return'))}，超额 {_pct(oos.get('excess_annualized'))}），"
                f"夏普 {_num(oos.get('sharpe'))}，最大回撤 {_pct(oos.get('max_drawdown'))}；成本前年化 {_pct(oos.get('gross_annualized_return'))}。"
            )
            fb = validation.get("full_sample_best")
            if fb:
                lines.append(
                    f"- 全样本最佳参数：回看 {fb.get('lookback')} 日 / 持有 {fb.get('hold_top')} 只，全样本年化 {_pct(fb.get('full_annualized_return'))}，"
                    f"同一批样本外调仓期年化 {_pct(fb.get('oos_annualized_return'))}（对照：滚动前推 {_pct(oos.get('annualized_return'))}）。"
                )
            lines.append("")
            lines.append("| 折 | 测试区间 | 训练期数 | 选中参数 | 训练期年化 | 样本外年化 | 样本外夏普 | 样本外最大回撤 | 基准年化 |")
            lines.append("|---|---|---|---|---|---|---|---|---|")
            for fold in validation.get("fold_details") or []:
                fold_oos = fold.get("oos_metrics") or {}
                fold_bench = fold.get("oos_benchmark_metrics") or {}
                chosen = (
                    f"回看 {fold.get('chosen_lookback')} / 持有 {fold.get('chosen_hold_top')}"
                    if fold.get("chosen_lookback") is not None
                    else "无可用参数"
                )
                lines.append(
                    f"| 第 {fold.get('fold')} 折 | {fold.get('test_start')} ~ {fold.get('test_end')} | {fold.get('train_periods')} | "
                    f"{chosen} | {_pct(fold.get('train_annualized_return'))} | {_pct(fold_oos.get('annualized_return'))} | "
                    f"{_num(fold_oos.get('sharpe'))} | {_pct(fold_oos.get('max_drawdown'))} | {_pct(fold_bench.get('annualized_return'))} |"
                )
            lines.append("")
            lines.append("### 参数选择警告")
            lines.append("")
            for warning in validation.get("warnings") or []:
                lines.append(f"- {warning}")
            lines.append("")
        lines.append("## 调仓期明细")
        lines.append("")
        strategy_id = result["strategy"]["id"]
        periods = result.get("periods") or []
        if strategy_id == "etf_momentum":
            lines.append("| 信号日 | 买入日 | 卖出日 | 持仓 | 成本前 | 成本后 | 换手 |")
            lines.append("|---|---|---|---|---|---|---|")
            for p in periods:
                holdings_text = (
                    "、".join(item["name"] for item in p.get("holdings") or []) if not p.get("cash") else "现金"
                )
                lines.append(
                    f"| {p.get('rebalance_date')} | {p.get('entry_date')} | {p.get('exit_date')} | {holdings_text} | "
                    f"{_pct(p.get('gross_return'))} | {_pct(p.get('net_return'))} | {_pct(p.get('turnover'), 0)} |"
                )
        elif strategy_id == "rebalance":
            lines.append("| 再平衡日 | 卖出估值日 | 成本前 | 成本后 | 换手 |")
            lines.append("|---|---|---|---|---|")
            for p in periods:
                lines.append(
                    f"| {p.get('rebalance_date')} | {p.get('exit_date')} | {_pct(p.get('gross_return'))} | "
                    f"{_pct(p.get('net_return'))} | {_pct(p.get('turnover'), 2)} |"
                )
        else:
            lines.append("| 信号日 | 买入日 | 卖出日 | 股票数 | RankIC | 成本前 | 成本后 | 换手 |")
            lines.append("|---|---|---|---|---|---|---|---|")
            for p in periods:
                lines.append(
                    f"| {p.get('rebalance_date')} | {p.get('entry_date')} | {p.get('exit_date')} | {p.get('n_holdings')} | "
                    f"{_num(p.get('rank_ic'), 3)} | {_pct(p.get('gross_return'))} | {_pct(p.get('net_return'))} | "
                    f"{_pct(p.get('turnover'), 0)} |"
                )
        lines.append("")
        lines.append("## 局限与注意事项")
        lines.append("")
        for item in result.get("caveats") or []:
            lines.append(f"- {item}")
        for item in result.get("notes") or []:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/strategies/run")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 历史模拟不代表未来表现，不构成投资建议。")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_event_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        dataset = result.get("dataset") or {}
        financials = result.get("financials") or None
        windows = result.get("windows") or []
        window_labels = [str(w.get("label")) for w in windows]
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(f"- 类型：事件研究（{record['id']}）")
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(
            f"- 事件类型：{result['event']['name']}（`{result['event']['id']}`）"
        )
        lines.append(
            f"- 数据集版本：`{dataset.get('dataset_id')}`（{dataset.get('source_label')}"
            f"{' · 演示数据' if dataset.get('is_demo') else ''}）"
        )
        lines.append(
            f"- 样本：{dataset.get('start')} ~ {dataset.get('end')}，{dataset.get('actual_size')} 只"
            f"（{dataset.get('size_basis')}）；有效事件 {result.get('n_events')} 个"
            f"（候选 {result.get('n_candidates')}，边界外跳过 {result.get('skipped_boundary')}，"
            f"缺数据跳过 {result.get('skipped_missing')}）"
        )
        if financials:
            lines.append(
                f"- PIT 财务版本：`{financials.get('dataset_id')}`（{financials.get('source_label')}"
                f"{' · 演示数据' if financials.get('is_demo') else ''}；按公告日 pub_date 对齐）"
            )
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## 事件窗统计（CAR = 窗口内每日异常收益之和）")
        lines.append("")
        lines.append("| 窗口 | 事件数 | 均值 | 中位数 | t 值（近似） | 胜率 | 均值 bps |")
        lines.append("|---|---|---|---|---|---|---|")
        for window in windows:
            lines.append(
                f"| {window.get('label')} | {window.get('n')} | {_pct(window.get('mean'))} | "
                f"{_pct(window.get('median'))} | {_num(window.get('t_stat'))} | "
                f"{_pct(window.get('win_rate'), 0)} | {_num(window.get('mean_car_bps'), 1)} |"
            )
        lines.append("")
        lines.append("## 逐日异常收益时间线（相对事件日）")
        lines.append("")
        timeline = result.get("timeline") or {}
        rel_days = timeline.get("relative_days") or []
        mean_ar_bps = timeline.get("mean_ar_bps") or []
        cum = timeline.get("cumulative_mean_ar") or []
        if rel_days:
            lines.append("| 相对日 | 平均 AR (bps) | 累计平均 CAR |")
            lines.append("|---|---|---|")
            for day, ar_bps, cum_value in zip(rel_days, mean_ar_bps, cum):
                lines.append(f"| {day:+d} | {_num(ar_bps, 1)} | {_pct(cum_value)} |")
            lines.append("")
        by_year = result.get("by_year") or []
        if by_year:
            header = " | ".join(f"{label} 均值（t）" for label in window_labels)
            lines.append("## 分年度稳健性")
            lines.append("")
            lines.append(f"| 年度 | 事件数 | {header} |")
            lines.append("|---|---|" + "---|" * len(window_labels))
            for row in by_year:
                cells = []
                for label in window_labels:
                    stat = (row.get("windows") or {}).get(label) or {}
                    cells.append(f"{_pct(stat.get('mean'))}（{_num(stat.get('t_stat'))}）")
                lines.append(f"| {row.get('year')} | {row.get('events')} | " + " | ".join(cells) + " |")
            lines.append("")
        by_group = result.get("by_group") or []
        if by_group:
            header = " | ".join(f"{label} 均值（t）" for label in window_labels)
            lines.append("## 分组对照")
            lines.append("")
            lines.append(f"| 分组 | 事件数 | {header} |")
            lines.append("|---|---|" + "---|" * len(window_labels))
            for row in by_group:
                cells = []
                for label in window_labels:
                    stat = (row.get("windows") or {}).get(label) or {}
                    cells.append(f"{_pct(stat.get('mean'))}（{_num(stat.get('t_stat'))}）")
                lines.append(f"| {row.get('group')} | {row.get('events')} | " + " | ".join(cells) + " |")
            lines.append("")
        sample = result.get("events_sample") or []
        if sample:
            lines.append(f"## 事件样本明细（最近 {min(15, len(sample))} / 共 {result.get('n_events')} 个）")
            lines.append("")
            lines.append(
                "| 事件日 | 公告日 | 标的 | 报告类型 | 归母净利同比 | "
                + " | ".join(f"CAR {label}" for label in window_labels)
                + " |"
            )
            lines.append("|---|---|---|---|---|" + "---|" * len(window_labels))
            for event in sample[:15]:
                cars = event.get("cars") or {}
                cells = " | ".join(_pct(cars.get(label)) for label in window_labels)
                lines.append(
                    f"| {event.get('event_date')} | {event.get('pub_date') or '—'} | "
                    f"{event.get('name')}（{event.get('symbol')}） | {event.get('report_type') or '—'} | "
                    f"{_pct(event.get('yoy_ni')) if event.get('yoy_ni') is not None else '—'} | {cells} |"
                )
            lines.append("")
        lines.append("## 局限与注意事项")
        lines.append("")
        for item in result.get("caveats") or []:
            lines.append(f"- {item}")
        for item in result.get("notes") or []:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/events/study")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 事件研究是历史描述性统计，不估计因果，不构成投资建议。")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_dca_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        params = result.get("params") or {}
        dca = result.get("dca") or {}
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(f"- 类型：策略回测·定期定额定投（{record['id']}）")
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(f"- 策略：{result['strategy']['name']}（`{result['strategy']['id']}`）")
        lines.append(
            f"- 标的：{params.get('dca_symbol_name', '')}（`{params.get('dca_symbol')}`）；"
            f"频率：每 {params.get('rebalance_days')} 个交易日；年限：{params.get('years')} 年；"
            f"单边成本：{params.get('cost_bps')} bps"
        )
        lines.append(
            f"- 数据版本：`{record.get('data_version')}`（{record.get('data_source')}"
            f"{' · 演示数据' if record.get('is_demo') else ''}）"
        )
        lines.append(
            f"- 样本：{result['start']} ~ {result['end']}（跨度约 {_num(dca.get('span_years'), 2)} 年），"
            f"共 {dca.get('buy_count')} 期定投（每期 1 单位金额）"
        )
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## 定投摘要")
        lines.append("")
        lines.append("| 指标 | 定投（每期 1 单位） | 一次性买入（首次定投日投入同总金额） |")
        lines.append("|---|---|---|")
        lines.append(f"| 累计投入 | {_num(dca.get('invested'), 2)} | {_num(dca.get('invested'), 2)} |")
        lines.append(
            f"| 期末市值（成本后） | {_num(dca.get('final_value'), 4)} | {_num(dca.get('lump_sum_final_value'), 4)} |"
        )
        lines.append(
            f"| 浮动盈亏 | {_num(dca.get('profit'), 4)} | {_num(dca.get('lump_sum_profit'), 4)} |"
        )
        lines.append(
            f"| 投入回报率（简单） | {_pct(dca.get('return_on_invested'))} | {_pct(dca.get('lump_sum_return_on_invested'))} |"
        )
        lines.append(
            f"| 年化（定投=资金加权 IRR；一次性=区间 CAGR） | {_pct(dca.get('irr_annualized'))} | {_pct(dca.get('lump_sum_annualized'))} |"
        )
        lines.append("")
        lines.append(
            f"- 底层 ETF：区间收益 {_pct(dca.get('underlying_total_return'))}（年化 {_pct(dca.get('underlying_annualized_return'))}），"
            f"区间最大回撤 {_pct(dca.get('underlying_max_drawdown'))}；"
            f"零成本定投 IRR 年化 {_pct(dca.get('zero_cost_irr_annualized'))}；累计成本 {_num(dca.get('cost_total'), 4)}。"
        )
        lines.append("")
        lines.append("## 成本敏感性（每次买入按单边 bps 计费）")
        lines.append("")
        lines.append("| 单边成本 (bps) | 期末市值 | 浮动盈亏 | 投入回报率 | IRR 年化 | 累计费用 | 一次性买入年化 |")
        lines.append("|---|---|---|---|---|---|---|")
        sensitivity = result.get("cost_sensitivity") or {}
        for row in sensitivity.get("rows") or []:
            marker = (
                "（当前）"
                if float(row["cost_bps"]) == float(sensitivity.get("base_cost_bps", -1))
                else ""
            )
            lines.append(
                f"| {row['cost_bps']:g}{marker} | {_num(row.get('final_value'), 4)} | {_num(row.get('profit'), 4)} | "
                f"{_pct(row.get('return_on_invested'))} | {_pct(row.get('irr_annualized'))} | "
                f"{_num(row.get('cost_total'), 4)} | {_pct(row.get('lump_sum_annualized'))} |"
            )
        lines.append("")
        lines.append("## 定投买入明细")
        lines.append("")
        lines.append("| 买入日 | 买入价 | 投入 | 费用 | 份额 | 累计份额 | 累计投入 | 该批至今收益 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for item in result.get("periods") or []:
            lines.append(
                f"| {item.get('rebalance_date')} | {_num(item.get('price'), 4)} | {_num(item.get('amount'), 2)} | "
                f"{_num(item.get('fee'), 4)} | {_num(item.get('units'), 4)} | {_num(item.get('cumulative_units'), 4)} | "
                f"{_num(item.get('cumulative_invested'), 2)} | {_pct(item.get('asset_return_to_end'))} |"
            )
        lines.append("")
        lines.append("## 局限与注意事项")
        lines.append("")
        for item in result.get("caveats") or []:
            lines.append(f"- {item}")
        for item in result.get("notes") or []:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/strategies/run")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 历史模拟不代表未来表现，不构成投资建议。")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_grid_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        params = result.get("params") or {}
        grid = result.get("grid") or {}
        metrics = result.get("metrics") or {}
        benchmark = result.get("benchmark_metrics") or {}
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(f"- 类型：策略回测·规则化网格（{record['id']}）")
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(f"- 策略：{result['strategy']['name']}（`{result['strategy']['id']}`）")
        lines.append(
            f"- 标的：{params.get('grid_symbol_name', '')}（`{params.get('grid_symbol')}`）；"
            f"步长 {params.get('grid_step_pct')}%；上下各 {params.get('grid_levels')} 格；"
            f"底仓 {_pct(params.get('base_fraction'), 0)}；单边成本 {params.get('cost_bps')} bps；年限 {params.get('years')} 年"
        )
        lines.append(
            f"- 数据版本：`{record.get('data_version')}`（{record.get('data_source')}"
            f"{' · 演示数据' if record.get('is_demo') else ''}）"
        )
        lines.append(
            f"- 样本：{result['start']} ~ {result['end']}（约 {_num(grid.get('span_years'), 2)} 年）；"
            f"参考价 {_num(grid.get('reference_price'), 4)}，网格区间约 {_num(grid.get('lower_bound'), 4)} ~ {_num(grid.get('upper_bound'), 4)}；"
            f"共 {grid.get('trade_count')} 笔网格成交（买 {grid.get('buy_count')} / 卖 {grid.get('sell_count')}）"
        )
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## 策略 vs 基准（每日收盘盯市）")
        lines.append("")
        lines.append("| 指标 | 网格策略 | 基准 |")
        lines.append("|---|---|---|")
        lines.append(f"| 基准 | — | {result.get('benchmark_label')} |")
        lines.append(
            f"| 累计收益 | {_pct(metrics.get('total_return'))} | {_pct(benchmark.get('total_return'))} |"
        )
        lines.append(
            f"| 年化收益 | {_pct(metrics.get('annualized_return'))} | {_pct(benchmark.get('annualized_return'))} |"
        )
        lines.append(
            f"| 年化波动 | {_pct(metrics.get('annualized_vol'))} | {_pct(benchmark.get('annualized_vol'))} |"
        )
        lines.append(
            f"| 夏普 | {_num(metrics.get('sharpe'))} | {_num(benchmark.get('sharpe'))} |"
        )
        lines.append(
            f"| 最大回撤 | {_pct(metrics.get('max_drawdown'))} | {_pct(benchmark.get('max_drawdown'))} |"
        )
        lines.append("")
        lines.append(
            f"- 零成本年化：{_pct(result.get('gross_annualized_return'))}；年化超额（网格 − 基准）：{_pct(result.get('excess_annualized'))}；"
            f"年化双边成交额/初始资金：{_num(result.get('average_turnover'), 2)} 倍；累计成本拖累：{_pct(result.get('cost_drag_total'))}"
        )
        lines.append(
            f"- 期末状态：份额 {_num(grid.get('final_units'), 4)}，现金 {_num(grid.get('final_cash'), 4)}，仓位 {_pct(grid.get('final_position_pct'), 0)}；"
            f"累计成交额 {_num(grid.get('total_traded_notional'), 4)}，累计费用 {_num(grid.get('total_fees'), 4)}；"
            f"收盘价越上界 {grid.get('out_of_range_high_days')} 天 / 越下界 {grid.get('out_of_range_low_days')} 天"
        )
        lines.append("")
        lines.append("## 成本敏感性")
        lines.append("")
        lines.append("| 单边成本 (bps) | 累计收益 | 年化收益 | 年化波动 | 夏普 | 最大回撤 | 成交笔数 |")
        lines.append("|---|---|---|---|---|---|---|")
        sensitivity = result.get("cost_sensitivity") or {}
        for row in sensitivity.get("rows") or []:
            marker = (
                "（当前）"
                if float(row["cost_bps"]) == float(sensitivity.get("base_cost_bps", -1))
                else ""
            )
            lines.append(
                f"| {row['cost_bps']:g}{marker} | {_pct(row.get('total_return'))} | {_pct(row.get('annualized_return'))} | "
                f"{_pct(row.get('annualized_vol'))} | {_num(row.get('sharpe'))} | {_pct(row.get('max_drawdown'))} | {row.get('trade_count', '—')} |"
            )
        lines.append("")
        lines.append("## 网格成交明细（每日开盘价执行，每日最多 1 格）")
        lines.append("")
        lines.append("| 日期 | 方向 | 成交价 | 份额 | 金额 | 费用 | 成交后份额 | 成交后现金 | 网格带 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for item in result.get("grid_trades") or []:
            side = "买入" if item.get("side") == "buy" else "卖出"
            lines.append(
                f"| {item.get('date')} | {side} | {_num(item.get('price'), 4)} | {_num(item.get('units'), 4)} | "
                f"{_num(item.get('notional'), 4)} | {_num(item.get('fee'), 4)} | {_num(item.get('units_after'), 4)} | "
                f"{_num(item.get('cash_after'), 4)} | {item.get('band_before')} → {item.get('band_after')} |"
            )
        lines.append("")
        lines.append("## 局限与注意事项")
        lines.append("")
        for item in result.get("caveats") or []:
            lines.append(f"- {item}")
        for item in result.get("notes") or []:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/strategies/run")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 历史模拟不代表未来表现，不构成投资建议。")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_factor_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        validation = result.get("validation") or {}
        holdout = validation.get("holdout") or {}
        walk_forward = validation.get("walk_forward") or {}
        summary = record["summary"]
        params = result["params"]
        dataset = result["dataset"]
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(
            f"- 类型：{'多因子合成' if result['factor']['id'] == 'composite' else '因子检验'}（{record['id']}）"
        )
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(
            f"- 数据集版本：`{dataset['dataset_id']}`（{dataset['source_label']}"
            f"{' · 演示数据' if dataset.get('is_demo') else ''}）"
        )
        lines.append(
            f"- 样本：{dataset['start']} ~ {dataset['end']}，{dataset['actual_size']} 只（{dataset['size_basis']}），"
            f"{result['n_periods']} 个调仓期（每 {params['rebalance_days']} 个交易日）"
        )
        composite = result.get("composite")
        if composite:
            if composite.get("weights_mode") == "ic":
                parts = "、".join(
                    f"{item['name']}（各期平均 {item['weight'] * 100:.1f}%）" for item in composite["components"]
                )
                weight_text = (
                    f"IC 加权（近 {composite.get('ic_lookback_periods')} 期已实现 RankIC 均值，"
                    f"≥{composite.get('min_ic_periods')} 期；负值截断为 0 后归一；预热期/全 ≤0 等权；权重随调仓期变化）"
                )
            else:
                parts = "、".join(
                    f"{item['name']}（{item['weight'] * 100:.1f}%）" for item in composite["components"]
                )
                weight_text = f"权重 {parts}"
            orth_text = (
                "已按顺序正交化（" + " → ".join(composite.get("orthogonalize_order") or []) + "）"
                if composite.get("orthogonalize")
                else "未正交化"
            )
            lines.append(
                f"- 参数：多因子合成 {parts}；{weight_text}；标准化 {composite['normalization']}；{orth_text}；最少有效因子数 {composite['min_factors']}；"
                f"分组 {params['groups']}；单边成本 {params['cost_bps']} bps；无风险利率 {params['risk_free_rate'] * 100:.1f}%"
            )
        else:
            lines.append(
                f"- 参数：因子 `{result['factor']['id']}`（{result['factor']['formula']}）；分组 {params['groups']}；"
                f"单边成本 {params['cost_bps']} bps；无风险利率 {params['risk_free_rate'] * 100:.1f}%"
            )
        neutralize = result.get("factor", {}).get("neutralize") or []
        if neutralize:
            lines.append(
                f"- 中性化：{result['factor'].get('neutralize_label') or '+'.join(neutralize)}"
                "（每日横截面 rank→z 后对市值/行业暴露做 OLS 取残差并重新标准化；详见局限）"
            )
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## 结果摘要（样本内全区间）")
        lines.append("")
        lines.append(
            f"- RankIC 均值 {_num(result['ic']['mean'], 4)}（{result['ic']['n_periods']} 期；标准差 {_num(result['ic']['std'], 4)}；"
            f"t={_num(result['ic']['t_stat'], 2)}；正值占比 {_pct(result['ic']['positive_ratio'], 0)}）"
        )
        lines.append(
            f"- 多空（成本后）年化 {_pct(result['long_short']['metrics_net']['annualized_return'])}"
            f"（成本前 {_pct(result['long_short']['metrics_gross']['annualized_return'])}；"
            f"最大回撤 {_pct(result['long_short']['metrics_net']['max_drawdown'])}）；"
            f"平均最高组换手 {_pct(result['turnover']['average_top'], 0)}"
        )
        lines.append("")
        lines.append("| 分组 | 年化收益（成本前） | 年化波动 | 夏普 | 最大回撤 | 胜率（期） |")
        lines.append("|---|---|---|---|---|---|")
        for group in result["groups"]["list"]:
            metrics = group["metrics"]
            lines.append(
                f"| {group['label']} | {_pct(metrics['annualized_return'])} | {_pct(metrics['annualized_vol'])} | "
                f"{_num(metrics['sharpe'])} | {_pct(metrics['max_drawdown'])} | {_pct(metrics['win_rate'], 0)} |"
            )
        lines.append("")
        lines.append("| 年度 | 期数 | IC 均值 | IC 正比例 | 最高组（前/后） | 多空（前/后） |")
        lines.append("|---|---|---|---|---|---|")
        for row in result["by_year"]:
            lines.append(
                f"| {row['year']} | {row['periods']} | {_num(row['ic_mean'], 4)} | {_pct(row['ic_positive_ratio'], 0)} | "
                f"{_pct(row['top_return_gross'])} / {_pct(row['top_return_net'])} | "
                f"{_pct(row['long_short_gross'])} / {_pct(row['long_short_net'])} |"
            )
        lines.append("")
        lines.append("## 样本外与参数台账")
        lines.append("")
        if holdout.get("available"):
            oos = holdout.get("oos_summary") or {}
            ins = holdout.get("is_summary") or {}
            lines.append(
                f"- 样本内外切分（{holdout.get('split_date')} 之后为样本外，占约 {_pct(holdout.get('oos_fraction'), 0)}）："
                f"尝试 {holdout.get('trial_count')} 组调仓周期，按样本内 ICIR 选出最佳 `{holdout.get('best_rebalance_days')}` 日。"
            )
            lines.append(
                f"- 样本内（最佳参数）：IC 均值 {_num(ins.get('ic_mean'), 4)}（t={_num(ins.get('ic_t'), 2)}），"
                f"多空成本后年化 {_pct(ins.get('ls_net_annualized'))}；"
            )
            lines.append(
                f"- 样本外：IC 均值 {_num(oos.get('ic_mean'), 4)}（t={_num(oos.get('ic_t'), 2)}），"
                f"多空成本后年化 {_pct(oos.get('ls_net_annualized'))}（{oos.get('periods', 0)} 期）。"
            )
        else:
            lines.append("- 样本内外切分：不可用（" + "；".join(holdout.get("warnings") or ["样本不足"]) + "）。")
        if walk_forward.get("available"):
            wf_oos = walk_forward.get("oos_aggregate") or {}
            lines.append(
                f"- 滚动前推（初始训练段 + {validation.get('walk_forward_folds')} 折样本外，共评估参数 "
                f"{walk_forward.get('total_attempts')} 次）："
                f"汇总样本外 IC 均值 {_num(wf_oos.get('ic_mean'), 4)}（t={_num(wf_oos.get('ic_t'), 2)}，"
                f"{wf_oos.get('periods', 0)} 期），多空成本后年化 {_pct(wf_oos.get('ls_net_annualized'))}。"
            )
            for fold in walk_forward.get("fold_details") or []:
                fold_oos = fold.get("oos_summary") or {}
                lines.append(
                    f"  - 第 {fold['fold']} 折：测试 {fold['test_start']} ~ {fold['test_end']}，"
                    f"选中 {fold.get('chosen_rebalance_days')} 日（训练分 {_num(fold.get('train_score'), 2)}），"
                    f"样本外 IC {_num(fold_oos.get('ic_mean'), 4)}，多空成本后 {_pct(fold_oos.get('ls_net_annualized'))}"
                )
        else:
            lines.append("- 滚动前推：不可用（" + str(walk_forward.get("message") or "样本不足") + "）。")
        warnings = validation.get("warnings") or []
        if warnings:
            lines.append("")
            lines.append("### 参数尝试与警告")
            lines.append("")
            for warning in warnings:
                lines.append(f"- {warning}")
        lines.append("")
        lines.append("## 局限与偏差")
        lines.append("")
        for item in result.get("caveats") or []:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/factors/composite" if "factors" in (record.get("request") or {}) else "POST /api/lab/factors/test")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 仅记录历史样本分析，不预测股价，不构成投资建议；结论请自行补充反例与局限。")
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _render_attribution_markdown(record: dict[str, Any]) -> str:
        result = record["result"]
        lines: list[str] = []
        lines.append(f"# {record['title']}")
        lines.append("")
        lines.append(f"- 类型：收益归因（{record['id']}）")
        lines.append(f"- 生成时间：{record['created_at']}")
        lines.append(
            f"- 样本：{result['start']} ~ {result['end']}（{result['trading_days']} 个共同交易日）"
            f"{' · 演示数据' if result.get('is_demo') else ''}"
        )
        lines.append(
            f"- 基准：{result['benchmark']['name']}（{result['benchmark']['symbol']}）；"
            f"无风险利率 {result['risk_free_rate'] * 100:.1f}%；价格口径 {result['price_adjust']}；"
            f"滚动窗口 {result['rolling']['window']} 日"
        )
        if record.get("note"):
            lines.append(f"- 备注：{record['note']}")
        lines.append("")
        lines.append("## CAPM 归因结果")
        lines.append("")
        lines.append(
            "| 标的 | 年化收益 | 年化波动 | 夏普 | 索提诺 | 最大回撤 | Beta | 年化 Alpha | α t 值 | 显著性(近似) | R² | 跟踪误差 | 信息比率 |"
        )
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for item in result["metrics"]:
            lines.append(
                f"| {item['name']}（{item['symbol']}） | {_pct(item['annualized_return'])} | {_pct(item['annualized_vol'])} | "
                f"{_num(item['sharpe'])} | {_num(item['sortino'])} | {_pct(item['max_drawdown'])} | "
                f"{_num(item['beta'], 3)} | {_pct(item['alpha_annual'])} | {_num(item['alpha_t'], 2)} | "
                f"{'显著' if item['alpha_significant'] else '不显著'} | {_num(item['r_squared'], 3)} | "
                f"{_pct(item['tracking_error'])} | {_num(item['information_ratio'])} |"
            )
        lines.append("")
        lines.append("## 分年度收益")
        lines.append("")
        years = result["annual_returns"]["years"]
        header = "| 年度 | " + " | ".join(item["name"] for item in result["metrics"]) + f" | 基准 {result['benchmark']['name']} |"
        lines.append(header)
        lines.append("|---|" + "---|" * (len(result["metrics"]) + 1))
        for index, year in enumerate(years):
            cells = [year]
            for item in result["metrics"]:
                row = next(
                    (r for r in result["annual_returns"]["by_symbol"].get(item["symbol"], []) if r["year"] == year),
                    None,
                )
                cells.append(_pct(row["return"] if row else None))
            cells.append(_pct(result["annual_returns"]["benchmark"][index]))
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
        lines.append("## 局限与注意事项")
        lines.append("")
        for note in result.get("notes") or []:
            lines.append(f"- {note}")
        lines.append("")
        lines.append("## 复现")
        lines.append("")
        lines.append("```http")
        lines.append("POST /api/lab/attribution")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(record.get("request") or {}, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        lines.append(f"> 档案 JSON：`data/experiments/{record['id']}.json`；本文件由软件自动生成。")
        lines.append("> 仅记录历史样本分析，不预测股价，不构成投资建议。")
        lines.append("")
        return "\n".join(lines)
