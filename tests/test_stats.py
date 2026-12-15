from datetime import datetime, timezone

import pandas as pd

from research_rig.agent import stats
from research_rig.providers.mock import MockProvider


async def _closes(sym: str, start="2022-01-01", end="2024-01-01") -> pd.Series:
    bars = await MockProvider().price_history(
        sym, "1d", datetime.fromisoformat(start).replace(tzinfo=timezone.utc),
        datetime.fromisoformat(end).replace(tzinfo=timezone.utc),
    )
    return pd.Series([b.close for b in bars], index=[b.ts for b in bars], name=sym)


async def test_mock_is_deterministic_across_overlapping_ranges():
    a = await _closes("AAPL", "2022-01-01", "2024-01-01")
    b = await _closes("AAPL", "2023-01-01", "2024-01-01")
    assert abs(a.loc[b.index[0]] - b.iloc[0]) < 1e-9


async def test_stats_outputs_are_sane():
    aapl, spy = await _closes("AAPL"), await _closes("SPY")
    perf = stats.performance(aapl)
    assert perf["observations"] > 400
    assert -1 < perf["max_drawdown"] <= 0
    assert perf["annualized_volatility"] > 0
    assert stats.regression(aapl, spy)["r_squared"] < 0.1  # independent random walks
    assert stats.correlation(pd.concat([aapl, spy], axis=1))["matrix"]["AAPL"]["AAPL"] == 1.0
    assert 0 <= stats.rolling_volatility(aapl)["current_percentile"] <= 1
    assert "adf_p_returns" in stats.distribution_tests(aapl)
