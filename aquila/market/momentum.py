"""Momentum Engine (15M): bullish, bearish, neutral."""

import numpy as np
import pandas as pd


def classify_momentum(df: pd.DataFrame) -> pd.Series:
    cond_bull = (df["macd_hist"] > 0) & (df["rsi"] >= 50) & (df["roc"] > 0)
    cond_bear = (df["macd_hist"] < 0) & (df["rsi"] <= 50) & (df["roc"] < 0)
    return pd.Series(
        np.select([cond_bull, cond_bear], ["bullish", "bearish"], default="neutral"),
        index=df.index,
    )
