"""Kalkulasi Gross/Net Directional Exposure dan PnL/Drawdown portofolio."""

from dataclasses import dataclass
from typing import Iterable, Tuple


@dataclass
class ExposureSummary:
    long_notional: float
    short_notional: float
    gross_exposure: float
    net_exposure: float


def compute_exposure(positions: Iterable[Tuple[bool, float]]) -> ExposureSummary:
    """
    positions: iterable berisi (is_short, notional_usd).
    """
    long_not = 0.0
    short_not = 0.0
    for is_short, notional in positions:
        n = max(0.0, float(notional or 0.0))
        if is_short:
            short_not += n
        else:
            long_not += n
    return ExposureSummary(
        long_notional=round(long_not, 4),
        short_notional=round(short_not, 4),
        gross_exposure=round(long_not + short_not, 4),
        net_exposure=round(long_not - short_not, 4),
    )


def compute_daily_pnl_and_drawdown(
    closed_pnl_abs: Iterable[float],
    daily_closed_pnl_abs: Iterable[float],
    reference_equity: float,
) -> Tuple[float, float]:
    """
    Mengembalikan (daily_pnl_fraction, drawdown_fraction) berdasarkan histori trade tertutup.
    - daily_pnl_fraction: negatif jika hari ini rugi (misal -0.02 = -2%).
    - drawdown_fraction: positif jika equity turun dari peak (misal 0.08 = 8%).
    """
    if reference_equity <= 0:
        return 0.0, 0.0

    daily_sum = sum(float(x or 0.0) for x in daily_closed_pnl_abs)
    daily_pnl_frac = daily_sum / reference_equity

    equity = reference_equity
    peak = reference_equity
    for p in closed_pnl_abs:
        equity += float(p or 0.0)
        if equity > peak:
            peak = equity
    dd_frac = max(0.0, (peak - equity) / peak) if peak > 0 else 0.0
    return round(daily_pnl_frac, 6), round(dd_frac, 6)
