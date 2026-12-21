"""Reconciliation: membandingkan state posisi lokal Freqtrade vs posisi aktual exchange."""

from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple


@dataclass
class ReconciliationResult:
    ok: bool
    missing_on_exchange: List[str]
    missing_locally: List[str]
    side_mismatches: List[str]
    reason: str


def reconcile_positions(
    local_positions: Iterable[Tuple[str, bool]],
    exchange_positions: Iterable[Tuple[str, bool]],
) -> ReconciliationResult:
    """
    local_positions / exchange_positions: iterable of (pair, is_short).
    Fail-closed jika ditemukan ketidakcocokan pair atau arah posisi.
    """
    local_map: Dict[str, bool] = {pair: bool(is_short) for pair, is_short in local_positions}
    exch_map: Dict[str, bool] = {pair: bool(is_short) for pair, is_short in exchange_positions}

    missing_on_exchange = sorted(p for p in local_map if p not in exch_map)
    missing_locally = sorted(p for p in exch_map if p not in local_map)
    side_mismatches = sorted(
        p for p in local_map if p in exch_map and local_map[p] != exch_map[p]
    )

    ok = not (missing_on_exchange or missing_locally or side_mismatches)
    if ok:
        reason = "RECONCILED_OK"
    else:
        parts = []
        if missing_on_exchange:
            parts.append(f"missing_on_exchange={missing_on_exchange}")
        if missing_locally:
            parts.append(f"missing_locally={missing_locally}")
        if side_mismatches:
            parts.append(f"side_mismatches={side_mismatches}")
        reason = "RECONCILIATION_MISMATCH: " + "; ".join(parts)

    return ReconciliationResult(
        ok=ok,
        missing_on_exchange=missing_on_exchange,
        missing_locally=missing_locally,
        side_mismatches=side_mismatches,
        reason=reason,
    )
