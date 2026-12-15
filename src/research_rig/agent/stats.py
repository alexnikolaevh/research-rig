"""Pure statistical functions. Input: pandas Series/DataFrames of prices. Output: JSON-safe dicts."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st
from statsmodels.tsa.stattools import adfuller

PERIODS = {"1d": 252, "30m": 252 * 13, "5m": 252 * 78, "1m": 252 * 390}


def _r(x: float, n: int = 4) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def log_returns(close: pd.Series) -> pd.Series:
    return np.log(close).diff().dropna()


def max_drawdown(close: pd.Series) -> dict:
    dd = close / close.cummax() - 1
    trough = dd.idxmin()
    peak = close.loc[:trough].idxmax()
    return {"max_drawdown": _r(dd.min()), "peak": str(peak), "trough": str(trough)}


def performance(close: pd.Series, interval: str = "1d", rf: float = 0.0) -> dict:
    r = log_returns(close)
    ppy = PERIODS[interval]
    years = len(r) / ppy
    total = close.iloc[-1] / close.iloc[0] - 1
    ann_vol = r.std() * np.sqrt(ppy)
    ann_ret = (1 + total) ** (1 / years) - 1 if years > 0 else np.nan
    downside = r[r < 0].std() * np.sqrt(ppy)
    return {
        "observations": len(r),
        "start": str(close.index[0]), "end": str(close.index[-1]),
        "total_return": _r(total), "annualized_return": _r(ann_ret),
        "annualized_volatility": _r(ann_vol),
        "sharpe": _r((ann_ret - rf) / ann_vol if ann_vol else np.nan, 3),
        "sortino": _r((ann_ret - rf) / downside if downside else np.nan, 3),
        **max_drawdown(close),
        "skew": _r(st.skew(r)), "excess_kurtosis": _r(st.kurtosis(r)),
        "best_period": _r(r.max()), "worst_period": _r(r.min()),
        "pct_positive": _r((r > 0).mean()),
    }


def distribution_tests(close: pd.Series) -> dict:
    r = log_returns(close)
    jb = st.jarque_bera(r)
    adf_p = adfuller(close.values, autolag="AIC", result_object=False)[1]
    adf_r = adfuller(r.values, autolag="AIC", result_object=False)[1]
    lag1 = r.autocorr(lag=1)
    return {
        "jarque_bera_p": _r(jb.pvalue, 6), "returns_look_normal": bool(jb.pvalue > 0.05),
        "adf_p_prices": _r(adf_p, 6), "adf_p_returns": _r(adf_r, 6),
        "prices_stationary": bool(adf_p < 0.05), "returns_stationary": bool(adf_r < 0.05),
        "lag1_autocorr": _r(lag1),
        "var_95": _r(np.percentile(r, 5)), "cvar_95": _r(r[r <= np.percentile(r, 5)].mean()),
    }


def correlation(closes: pd.DataFrame) -> dict:
    r = np.log(closes).diff().dropna()
    return {"observations": len(r), "matrix": r.corr().round(3).to_dict()}


def regression(y_close: pd.Series, x_close: pd.Series, interval: str = "1d") -> dict:
    df = pd.concat([log_returns(y_close), log_returns(x_close)], axis=1, join="inner").dropna()
    res = st.linregress(df.iloc[:, 1], df.iloc[:, 0])
    return {
        "observations": len(df),
        "beta": _r(res.slope), "beta_stderr": _r(res.stderr),
        "alpha_per_period": _r(res.intercept, 6),
        "alpha_annualized": _r(res.intercept * PERIODS[interval]),
        "r_squared": _r(res.rvalue**2), "p_value_beta": _r(res.pvalue, 6),
    }


def rolling_volatility(close: pd.Series, window: int = 21, interval: str = "1d") -> dict:
    vol = log_returns(close).rolling(window).std().dropna() * np.sqrt(PERIODS[interval])
    if vol.empty:
        return {"error": f"need more than {window} observations"}
    cur = vol.iloc[-1]
    return {
        "window": window, "current": _r(cur), "mean": _r(vol.mean()),
        "min": _r(vol.min()), "max": _r(vol.max()),
        "current_percentile": _r(st.percentileofscore(vol, cur) / 100),
    }
