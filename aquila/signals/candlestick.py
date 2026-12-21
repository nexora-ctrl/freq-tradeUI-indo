"""Candlestick taxonomy kontekstual (hanya konfirmasi, bukan sinyal mandiri)."""

import pandas as pd


def add_candlestick_flags(df: pd.DataFrame) -> pd.DataFrame:
    body = (df["close"] - df["open"]).abs()
    rng = (df["high"] - df["low"]).replace(0, 1e-12)
    upper_wick = df["high"] - df[["open", "close"]].max(axis=1)
    lower_wick = df[["open", "close"]].min(axis=1) - df["low"]

    bull = df["close"] > df["open"]
    bear = df["close"] < df["open"]

    # Reversal / trap (ekor panjang sebagai indikasi liquidity sweep / penolakan)
    df["cs_bull_rejection"] = (lower_wick >= body * 1.5) & (lower_wick / rng >= 0.45)
    df["cs_bear_rejection"] = (upper_wick >= body * 1.5) & (upper_wick / rng >= 0.45)

    # Momentum / expansion
    df["cs_bull_expansion"] = bull & ((body / rng) >= 0.65)
    df["cs_bear_expansion"] = bear & ((body / rng) >= 0.65)

    # Indecision
    df["cs_indecision"] = (body / rng) <= 0.15
    return df
