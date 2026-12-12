from __future__ import annotations

import webbrowser
from decimal import Decimal
from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from tabulate import tabulate

from nautilus_trader.analysis import TearsheetCustomChart
from nautilus_trader.analysis import TearsheetRunInfoChart
from nautilus_trader.analysis import TearsheetStatsTableChart
from nautilus_trader.analysis import create_tearsheet
from nautilus_trader.analysis import register_tearsheet_chart
from nautilus_trader.analysis.tearsheet import _render_run_info
from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.config import TearsheetConfig
from nautilus_trader.model import InstrumentId

from methodica.common.sample_split import period_label
from methodica.core.forecast_statistics import forecast_statistics
from nautilus_bridge.analyzer.statistics import TRADING_DAYS_PER_YEAR
from nautilus_bridge.analyzer.statistics import HoldingPeriod
from nautilus_bridge.analyzer.statistics import Turnover


def stats_order(trading_days_per_year: int = TRADING_DAYS_PER_YEAR) -> list[str]:
    return [
        f"Sharpe Ratio (Realized, {trading_days_per_year} days)",
        f"Sortino Ratio ({trading_days_per_year} days)",
        "Average (Return)",
        f"Returns Volatility ({trading_days_per_year} days)",
        Turnover.NAME,
        HoldingPeriod.NAME,
        "Profit Factor",
        "Average Win (Return)",
        "Average Loss (Return)",
        "Tail Ratio",
        "Returns Skewness",
        "Returns Kurtosis",
        "Long Ratio",
        "Risk Return Ratio",
    ]


ORDERED_STATS_CHART = "ordered_stats"
RUN_INFO_CHART = "run_info_with_alpha"
TABLE_STYLE = {
    "header_font_size": 15,
    "header_height": 30,
    "cells_font_size": 14,
    "cells_height": 26,
}


def ordered_stats(
    stats_returns: dict[str, Any],
    stats_general: dict[str, Any],
    forecast_stats: dict[str, float],
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> dict[str, Any]:
    """Statistics in stats_order with forecast_stats after the realized Sharpe, then any others."""
    stats = {**stats_returns, **stats_general, **forecast_stats}
    order = stats_order(trading_days_per_year)
    sharpe = f"Sharpe Ratio ({trading_days_per_year} days)"
    if sharpe in stats:
        stats[order[0]] = stats.pop(sharpe)
    order = [order[0], *forecast_stats, *order[1:]]
    ordered = {name: stats.pop(name) for name in order if name in stats}
    return {**ordered, **stats}


def render_metrics(
    stats: dict[str, Any], trading_days_per_year: int = TRADING_DAYS_PER_YEAR
) -> None:
    missing = [name for name in stats_order(trading_days_per_year) if name not in stats]
    if missing:
        print(f"Statistics missing from this result: {', '.join(missing)}")
    print(
        tabulate(
            stats.items(),
            headers=["Metric", "Value"],
            tablefmt="fancy_grid",
            floatfmt=".4f",
        )
    )


def _render_ordered_stats_table(
    fig: go.Figure,
    row: int,
    col: int,
    stats_returns: dict[str, Any],
    stats_general: dict[str, Any],
    theme_config: dict[str, Any],
    forecast_stats: dict[str, float],
    trading_days_per_year: int,
    **_kwargs: Any,
) -> None:
    stats = ordered_stats(stats_returns, stats_general, forecast_stats, trading_days_per_year)
    colors = theme_config["colors"]
    row_colors = [
        colors["table_row_even"] if i % 2 == 0 else colors["table_row_odd"]
        for i in range(len(stats))
    ]
    fig.add_trace(
        go.Table(
            header={
                "values": ["<b>Metric</b>", "<b>Value</b>"],
                "fill_color": colors["primary"],
                "font": {"color": "white"},
                "align": "left",
            },
            cells={
                "values": [list(stats), [f"{value:.4f}" for value in stats.values()]],
                "fill_color": [row_colors, row_colors],
                "align": "left",
                "font": {"color": colors["table_text"]},
            },
            **TABLE_STYLE,
        ),
        row=row,
        col=col,
    )


def _render_run_info_with_alpha(
    fig: go.Figure,
    row: int,
    col: int,
    theme_config: dict[str, Any],
    alpha_name: str,
    run_info: dict[str, Any],
    account_info: dict[str, Any],
    **kwargs: Any,
) -> None:
    _render_run_info(
        fig=fig,
        row=row,
        col=col,
        theme_config=theme_config,
        run_info={
            "Alpha": alpha_name,
            **{name: value.replace("_", ",") for name, value in run_info.items()},
        },
        account_info={name: f"{Decimal(value):,}" for name, value in account_info.items()},
        **kwargs,
    )
    fig.data[-1].update(**TABLE_STYLE)


register_tearsheet_chart(
    name=ORDERED_STATS_CHART,
    subplot_type="table",
    title="Performance Statistics",
    renderer=_render_ordered_stats_table,
)
register_tearsheet_chart(
    name=RUN_INFO_CHART,
    subplot_type="table",
    title="Run Information",
    renderer=_render_run_info_with_alpha,
)


def tearsheet_charts(
    forecast_stats: dict[str, float], alpha_name: str, trading_days_per_year: int
) -> list:
    custom_charts = {
        TearsheetStatsTableChart: TearsheetCustomChart(
            chart=ORDERED_STATS_CHART,
            args={"forecast_stats": forecast_stats, "trading_days_per_year": trading_days_per_year},
        ),
        TearsheetRunInfoChart: TearsheetCustomChart(
            chart=RUN_INFO_CHART, args={"alpha_name": alpha_name}
        ),
    }
    return [custom_charts.get(type(chart), chart) for chart in TearsheetConfig().charts]


def render_tearsheet(html: str) -> None:
    page = html.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, _format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    webbrowser.open(f"http://127.0.0.1:{server.server_port}")
    server.handle_request()
    server.server_close()


def analyze(
    result: BacktestResult,
    engine: BacktestEngine,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    forecast: pd.Series,
    close: pd.Series,
    instrument_id: InstrumentId,
    bars_per_day: int,
    cost_per_unit: float | pd.Series,
    alpha: str,
    horizon_bars: int = 1,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
    show_tearsheet: bool = False,
) -> None:
    in_period = (close.index >= start.value) & (close.index <= end.value)
    if isinstance(cost_per_unit, pd.Series):
        cost_per_unit = cost_per_unit[in_period]
    forecast_stats = forecast_statistics(
        forecast[in_period],
        close[in_period],
        bars_per_day,
        engine.cache.instrument(instrument_id).multiplier.as_double(),
        cost_per_unit,
        horizon_bars=horizon_bars,
        trading_days_per_year=trading_days_per_year,
    )

    tearsheet_config = TearsheetConfig(
        theme="nautilus_dark",
        charts=tearsheet_charts(forecast_stats, Path(alpha).stem, trading_days_per_year),
    )

    print(f"Period: {period_label(start, end)}")
    stats = ordered_stats(
        result.stats_returns, result.stats_general, forecast_stats, trading_days_per_year
    )
    render_metrics(stats, trading_days_per_year)

    if show_tearsheet:
        tearsheet = create_tearsheet(engine=engine, output_path=None, config=tearsheet_config)
        render_tearsheet(tearsheet)
