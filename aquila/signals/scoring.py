"""Scoring Engine: menghitung skor Long dan Short secara terpisah (0-100)."""

import numpy as np
import pandas as pd

from aquila.config import AquilaParams, DEFAULT_PARAMS


def compute_scores(df: pd.DataFrame, params: AquilaParams = DEFAULT_PARAMS) -> pd.DataFrame:
    """Menghasilkan kolom `score_long` dan `score_short` dalam rentang 0-100."""
    # Regime 1D
    reg_col = df.get("regime_1d", pd.Series("range", index=df.index))
    reg_long = np.where(reg_col == "bull", 1.0, np.where(reg_col == "range", 0.35, 0.0))
    reg_short = np.where(reg_col == "bear", 1.0, np.where(reg_col == "range", 0.35, 0.0))

    # Trend 4H
    tr_col = df.get("trend_4h", pd.Series("neutral", index=df.index))
    tr_long = np.where(tr_col == "up", 1.0, np.where(tr_col == "neutral", 0.3, 0.0))
    tr_short = np.where(tr_col == "down", 1.0, np.where(tr_col == "neutral", 0.3, 0.0))

    # Momentum 15M
    mom_col = df.get("momentum_15m", pd.Series("neutral", index=df.index))
    mom_long = np.where(mom_col == "bullish", 1.0, np.where(mom_col == "neutral", 0.25, 0.0))
    mom_short = np.where(mom_col == "bearish", 1.0, np.where(mom_col == "neutral", 0.25, 0.0))

    # Struktur 5M (posisi harga vs EMA fast/slow + konfirmasi KAMA)
    kama_col = df["kama"] if "kama" in df.columns else df["ema_fast"]
    kama_rising = kama_col > kama_col.shift(1)
    kama_falling = kama_col < kama_col.shift(1)
    struct_long = (
        (df["close"] > df["ema_fast"]).astype(float) * 0.4
        + (df["ema_fast"] > df["ema_slow"]).astype(float) * 0.3
        + ((df["close"] > kama_col) & kama_rising).astype(float) * 0.3
    )
    struct_short = (
        (df["close"] < df["ema_fast"]).astype(float) * 0.4
        + (df["ema_fast"] < df["ema_slow"]).astype(float) * 0.3
        + ((df["close"] < kama_col) & kama_falling).astype(float) * 0.3
    )

    # Volume / flow
    vol_score = np.clip((df["vol_ratio"].fillna(0) - 0.5) / 1.5, 0.0, 1.0)

    # Candlestick confirmation
    cs_long = (
        df.get("cs_bull_rejection", pd.Series(False, index=df.index)).astype(float) * 0.5
        + df.get("cs_bull_expansion", pd.Series(False, index=df.index)).astype(float) * 0.5
    )
    cs_short = (
        df.get("cs_bear_rejection", pd.Series(False, index=df.index)).astype(float) * 0.5
        + df.get("cs_bear_expansion", pd.Series(False, index=df.index)).astype(float) * 0.5
    )

    # Volatility quality (tidak terlalu mati & tidak ekstrem)
    atr_pct = df["atr_pct"].fillna(0)
    volq = np.where((atr_pct >= 0.002) & (atr_pct <= 0.04), 1.0, np.where(atr_pct < 0.002, 0.3, 0.1))

    # Relative strength vs BTC (jika kolom btc_roc_15m tersedia), fallback ke RSI 5M
    if "btc_roc_15m" in df.columns and "roc_15m" in df.columns:
        rs_diff = (df["roc_15m"] - df["btc_roc_15m"]).fillna(0.0)
        rel_long = np.clip(0.5 + rs_diff / 4.0, 0.0, 1.0)
        rel_short = np.clip(0.5 - rs_diff / 4.0, 0.0, 1.0)
    else:
        rsi = df["rsi"].fillna(50)
        rel_long = np.where((rsi >= 45) & (rsi <= 68), 1.0, np.where(rsi < 45, 0.4, 0.1))
        rel_short = np.where((rsi >= 32) & (rsi <= 55), 1.0, np.where(rsi > 55, 0.4, 0.1))

    long_raw = (
        reg_long * params.weight_regime
        + tr_long * params.weight_trend
        + mom_long * params.weight_momentum
        + struct_long * params.weight_structure
        + vol_score * params.weight_volume
        + cs_long * params.weight_candlestick
        + volq * params.weight_volatility
        + rel_long * params.weight_relative
    )
    short_raw = (
        reg_short * params.weight_regime
        + tr_short * params.weight_trend
        + mom_short * params.weight_momentum
        + struct_short * params.weight_structure
        + vol_score * params.weight_volume
        + cs_short * params.weight_candlestick
        + volq * params.weight_volatility
        + rel_short * params.weight_relative
    )

    # Penalti jika regime extreme_volatility (mode proteksi)
    protection = np.where(reg_col == "extreme_volatility", 0.0, 1.0)
    df["score_long"] = np.round(np.clip(long_raw * 100.0 * protection, 0.0, 100.0), 2)
    df["score_short"] = np.round(np.clip(short_raw * 100.0 * protection, 0.0, 100.0), 2)
    return df
