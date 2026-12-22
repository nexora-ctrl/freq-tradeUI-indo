"""Risk Manager: hak veto mutlak (fail-closed) terhadap setiap entry baru."""

from dataclasses import dataclass
from typing import Optional, Tuple

from aquila.config import AquilaParams, DEFAULT_PARAMS


@dataclass
class PortfolioSnapshot:
    open_trades_count: int
    used_margin: float
    equity: float
    daily_pnl_fraction: float = 0.0     # misal -0.021 berarti rugi 2,1% hari ini
    drawdown_fraction: float = 0.0      # misal 0.08 berarti drawdown 8% dari peak
    cluster_count: int = 0
    candle_age_seconds: float = 0.0
    risk_state_status: str = "VALID"    # "VALID" | "INVALID" | "UNKNOWN"
    gross_exposure: float = 0.0
    net_exposure: float = 0.0
    projected_gross_exposure: Optional[float] = None
    projected_net_exposure: Optional[float] = None
    estimated_open_risk: float = 0.0


def evaluate_entry_veto(
    snapshot: PortfolioSnapshot,
    params: AquilaParams = DEFAULT_PARAMS,
) -> Tuple[bool, str]:
    """Mengembalikan (approved, reason). Jika gagal / unknown -> fail-closed."""
    if snapshot.risk_state_status != "VALID":
        return False, f"FAIL_CLOSED_RISK_STATE_{snapshot.risk_state_status}"

    if snapshot.equity <= 0:
        return False, "FAIL_CLOSED_INVALID_EQUITY"

    if snapshot.candle_age_seconds > params.max_candle_age_seconds:
        return False, f"DATA_STALE ({snapshot.candle_age_seconds:.0f}s)"

    if snapshot.drawdown_fraction >= params.trading_halt_drawdown:
        return False, f"TRADING_HALT_DRAWDOWN ({snapshot.drawdown_fraction*100:.2f}%)"

    if snapshot.daily_pnl_fraction <= -params.daily_loss_limit:
        return False, f"DAILY_LOSS_LIMIT ({snapshot.daily_pnl_fraction*100:.2f}%)"

    if snapshot.open_trades_count >= params.max_open_trades:
        return False, f"MAX_OPEN_TRADES ({snapshot.open_trades_count}/{params.max_open_trades})"

    if snapshot.cluster_count >= params.max_positions_per_cluster:
        return False, f"CLUSTER_LIMIT ({snapshot.cluster_count}/{params.max_positions_per_cluster})"

    margin_cap = snapshot.equity * params.margin_allocation_cap
    if snapshot.used_margin >= margin_cap:
        return False, f"MARGIN_CAP_REACHED ({snapshot.used_margin:.2f}/{margin_cap:.2f})"

    # Gerbang eksposur gross & net directional (menggunakan proyeksi jika tersedia)
    gross_to_check = (
        snapshot.projected_gross_exposure
        if snapshot.projected_gross_exposure is not None
        else snapshot.gross_exposure
    )
    gross_cap = snapshot.equity * params.max_gross_exposure_mult
    if gross_to_check > gross_cap:
        return False, f"GROSS_EXPOSURE_LIMIT ({gross_to_check:.2f}/{gross_cap:.2f})"

    net_to_check = (
        snapshot.projected_net_exposure
        if snapshot.projected_net_exposure is not None
        else snapshot.net_exposure
    )
    net_cap = snapshot.equity * params.max_net_exposure_mult
    if abs(net_to_check) > net_cap:
        return False, f"NET_EXPOSURE_LIMIT ({abs(net_to_check):.2f}/{net_cap:.2f})"

    open_risk_cap = snapshot.equity * params.max_open_risk_fraction
    if snapshot.estimated_open_risk > open_risk_cap:
        return False, f"OPEN_RISK_LIMIT ({snapshot.estimated_open_risk:.2f}/{open_risk_cap:.2f})"

    return True, "APPROVED"
