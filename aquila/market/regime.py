"""Regime Engine (1D): bull, bear, range, extreme_volatility."""

import numpy as np
import pandas as pd


def classify_regime(df: pd.DataFrame, extreme_atr_pct: float = 0.08) -> pd.Series:
    """Klasifikasi market regime menggunakan indikator 1D yang sudah tertutup."""
    cond_extreme = df["atr_pct"] >= extreme_atr_pct
    cond_bull = (df["close"] > df["ema_slow"]) & (df["ema_fast"] > df["ema_slow"]) & (df["adx"] >= 20)
    cond_bear = (df["close"] < df["ema_slow"]) & (df["ema_fast"] < df["ema_slow"]) & (df["adx"] >= 20)

    return pd.Series(
        np.select(
            [cond_extreme, cond_bull, cond_bear],
            ["extreme_volatility", "bull", "bear"],
            default="range",
        ),
        index=df.index,
    )
