"""Trend Engine (4H): up, down, neutral."""

import numpy as np
import pandas as pd


def classify_trend(df: pd.DataFrame) -> pd.Series:
    cond_up = (df["ema_fast"] > df["ema_slow"]) & (df["close"] > df["ema_fast"])
    cond_down = (df["ema_fast"] < df["ema_slow"]) & (df["close"] < df["ema_fast"])
    return pd.Series(
        np.select([cond_up, cond_down], ["up", "down"], default="neutral"),
        index=df.index,
    )
