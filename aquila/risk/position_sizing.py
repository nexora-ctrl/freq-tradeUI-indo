"""Dynamic Position Sizing berbasis risk budget & minimum notional exchange."""

from dataclasses import dataclass
from typing import Optional

from aquila.config import AquilaParams, DEFAULT_PARAMS


@dataclass
class SizingResult:
    approved: bool
    stake_margin: float
    notional: float
    leverage: float
    risk_budget: float
    stop_fraction: float
    reason: str
    score_steps: int = 0


def score_to_steps(score: float, params: AquilaParams = DEFAULT_PARAMS) -> int:
    """Memetakan kualitas peluang (score >= threshold) ke kelipatan 1% MinNotional."""
    if score < params.score_entry_threshold:
        return 0
    span = max(1.0, 100.0 - params.score_entry_threshold)
    ratio = min(1.0, (score - params.score_entry_threshold) / span)
    return int(round(ratio * params.max_score_steps))


def calculate_position_size(
    equity: float,
    stop_fraction: float,
    score: float,
    min_notional: Optional[float] = None,
    used_margin: float = 0.0,
    available_wallet: Optional[float] = None,
    max_stake_from_ft: Optional[float] = None,
    params: AquilaParams = DEFAULT_PARAMS,
) -> SizingResult:
    """
    Menghitung ukuran posisi sesuai spesifikasi PDF AQUILA v0.1 bag. 7.2 - 7.3:
    - RiskBudget = equity * risk_per_trade (0,25%)
    - RiskCapNotional = RiskBudget / (stop_fraction + fee_slippage_buffer)
    - RawNotional = MinNotional * (1 + n * 0.01)
    - FinalNotional = min(RawNotional, RiskCapNotional, PortfolioCapNotional, ExchangeCap)
    - Jika MinNotional melampaui RiskCapNotional atau PortfolioCapNotional -> SKIP/REJECT.
    """
    if equity <= 0 or stop_fraction <= 0:
        return SizingResult(False, 0.0, 0.0, 1.0, 0.0, stop_fraction, "INVALID_EQUITY_OR_STOP")

    min_not = float(min_notional) if (min_notional and min_notional > 0) else params.default_min_notional
    risk_budget = equity * params.risk_per_trade
    effective_stop = stop_fraction + params.fee_slippage_buffer
    risk_cap_notional = risk_budget / effective_stop

    # Margin cap 20% equity (hard cap seluruh posisi)
    total_margin_cap = equity * params.margin_allocation_cap
    remaining_margin = max(0.0, total_margin_cap - max(0.0, used_margin))
    if available_wallet is not None:
        remaining_margin = min(remaining_margin, max(0.0, available_wallet))
    if max_stake_from_ft is not None and max_stake_from_ft > 0:
        remaining_margin = min(remaining_margin, max_stake_from_ft)

    leverage = min(params.max_leverage, 3.0)
    portfolio_cap_notional = remaining_margin * leverage

    # Aturan penolakan PDF: dilarang menaikkan risiko hanya demi memenuhi MinNotional
    if min_not > risk_cap_notional:
        return SizingResult(
            False, 0.0, 0.0, leverage, risk_budget, stop_fraction,
            f"MIN_NOTIONAL_EXCEEDS_RISK_CAP ({min_not:.2f} > {risk_cap_notional:.2f})",
        )
    if min_not > portfolio_cap_notional:
        return SizingResult(
            False, 0.0, 0.0, leverage, risk_budget, stop_fraction,
            f"MIN_NOTIONAL_EXCEEDS_MARGIN_CAP ({min_not:.2f} > {portfolio_cap_notional:.2f})",
        )

    steps = score_to_steps(score, params)
    raw_notional = min_not * (1.0 + steps * 0.01)
    final_notional = min(raw_notional, risk_cap_notional, portfolio_cap_notional)

    if final_notional < min_not:
        return SizingResult(
            False, 0.0, 0.0, leverage, risk_budget, stop_fraction,
            "FINAL_NOTIONAL_BELOW_MIN",
        )

    # Pilih leverage terendah yang masih cukup untuk notional vs remaining_margin (maks 3x)
    stake_margin = final_notional / leverage
    return SizingResult(
        approved=True,
        stake_margin=round(stake_margin, 4),
        notional=round(final_notional, 4),
        leverage=leverage,
        risk_budget=round(risk_budget, 4),
        stop_fraction=round(stop_fraction, 6),
        reason="APPROVED",
        score_steps=steps,
    )
