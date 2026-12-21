"""Conflict Filter: menolak sinyal yang bertentangan atau terlalu lemah."""

import numpy as np
import pandas as pd

from aquila.config import AquilaParams, DEFAULT_PARAMS


def resolve_signal_side(df: pd.DataFrame, params: AquilaParams = DEFAULT_PARAMS) -> pd.Series:
    """Mengembalikan 'long', 'short', atau 'no_trade' untuk setiap baris candle."""
    sl = df["score_long"]
    ss = df["score_short"]
    diff = (sl - ss).abs()

    valid_long = (sl >= params.score_entry_threshold) & (sl > ss) & (diff >= params.score_conflict_margin)
    valid_short = (ss >= params.score_entry_threshold) & (ss > sl) & (diff >= params.score_conflict_margin)

    return pd.Series(
        np.select([valid_long, valid_short], ["long", "short"], default="no_trade"),
        index=df.index,
    )
