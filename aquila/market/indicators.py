"""Kalkulasi indikator vectorized tanpa modifikasi core Freqtrade."""

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    up_move = df["high"].diff()
    down_move = -df["low"].diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    atr_s = atr(df, period).replace(0, np.nan)
    plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean() / atr_s
    minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / period, adjust=False).mean() / atr_s
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan))
    return dx.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    line = ema(series, fast) - ema(series, slow)
    sig = ema(line, signal)
    hist = line - sig
    return line, sig, hist


def roc(series: pd.Series, period: int = 10) -> pd.Series:
    return (series / series.shift(period).replace(0, np.nan) - 1.0) * 100.0


def kama(series: pd.Series, period: int = 10, fast: int = 2, slow: int = 30) -> pd.Series:
    """Kaufman Adaptive Moving Average (vectorized)."""
    change = (series - series.shift(period)).abs()
    volatility = series.diff().abs().rolling(period, min_periods=period).sum().replace(0, np.nan)
    er = (change / volatility).fillna(0.0).clip(0.0, 1.0)
    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2

    values = series.to_numpy(dtype=float)
    sc_vals = sc.to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    if len(values) > period:
        out[period - 1] = values[period - 1]
        for i in range(period, len(values)):
            prev = out[i - 1]
            if np.isnan(prev):
                out[i] = values[i]
            elif np.isnan(values[i]):
                out[i] = prev
            else:
                out[i] = prev + sc_vals[i] * (values[i] - prev)
    return pd.Series(out, index=series.index)


def add_core_features(df: pd.DataFrame, atr_period: int = 14) -> pd.DataFrame:
    df["ema_fast"] = ema(df["close"], 20)
    df["ema_slow"] = ema(df["close"], 50)
    df["ema_trend"] = ema(df["close"], 200)
    df["kama"] = kama(df["close"], 10)
    df["rsi"] = rsi(df["close"], 14)
    df["atr"] = atr(df, atr_period)
    df["atr_pct"] = df["atr"] / df["close"].replace(0, np.nan)
    df["adx"] = adx(df, 14)
    df["roc"] = roc(df["close"], 10)
    df["macd"], df["macd_signal"], df["macd_hist"] = macd(df["close"])
    vol_ma = df["volume"].rolling(20, min_periods=1).mean().replace(0, np.nan)
    df["vol_ratio"] = df["volume"] / vol_ma
    return df
