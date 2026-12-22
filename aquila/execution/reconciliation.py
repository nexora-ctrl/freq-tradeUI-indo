"""Reconciliation: membandingkan state posisi lokal Freqtrade vs posisi aktual exchange."""

from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple


def normalize_symbol(symbol: str) -> str:
    """Normalisasi simbol pair Freqtrade/CCXT/Binance agar perbandingan konsisten.

    Contoh:
        'BTC/USDT:USDT' -> 'BTCUSDT'
        'BTC/USDT'      -> 'BTCUSDT'
        'btc-usdt'      -> 'BTCUSDT'
    """
    if not symbol:
        return ""
    s = str(symbol).strip().upper()
    if ":" in s:
        s = s.split(":", 1)[0]
    for ch in ("/", "-", "_", " "):
        s = s.replace(ch, "")
    return s


@dataclass
class ReconciliationResult:
    ok: bool
    status: str  # "MATCHED" | "MISMATCHED" | "UNAVAILABLE"
    missing_on_exchange: List[str]
    missing_locally: List[str]
    side_mismatches: List[str]
    reason: str


def reconciliation_unavailable(reason: str) -> ReconciliationResult:
    """Hasil fail-closed ketika data posisi exchange tidak tersedia atau gagal dibaca."""
    return ReconciliationResult(
        ok=False,
        status="UNAVAILABLE",
        missing_on_exchange=[],
        missing_locally=[],
        side_mismatches=[],
        reason=f"RECONCILIATION_UNAVAILABLE: {reason}",
    )


def reconcile_positions(
    local_positions: Iterable[Tuple[str, bool]],
    exchange_positions: Iterable[Tuple[str, bool]],
) -> ReconciliationResult:
    """
    local_positions / exchange_positions: iterable of (pair, is_short).
    Fail-closed jika ditemukan ketidakcocokan pair atau arah posisi.
    """
    local_map: Dict[str, bool] = {}
    for pair, is_short in local_positions:
        key = normalize_symbol(pair)
        if not key:
            continue
        if key in local_map and local_map[key] != bool(is_short):
            return ReconciliationResult(
                ok=False,
                status="MISMATCHED",
                missing_on_exchange=[],
                missing_locally=[],
                side_mismatches=[key],
                reason=f"RECONCILIATION_MISMATCH: local_side_conflict={key}",
            )
        local_map[key] = bool(is_short)

    exch_map: Dict[str, bool] = {}
    for pair, is_short in exchange_positions:
        key = normalize_symbol(pair)
        if not key:
            continue
        if key in exch_map and exch_map[key] != bool(is_short):
            return ReconciliationResult(
                ok=False,
                status="MISMATCHED",
                missing_on_exchange=[],
                missing_locally=[],
                side_mismatches=[key],
                reason=f"RECONCILIATION_MISMATCH: exchange_side_conflict={key}",
            )
        exch_map[key] = bool(is_short)

    missing_on_exchange = sorted(p for p in local_map if p not in exch_map)
    missing_locally = sorted(p for p in exch_map if p not in local_map)
    side_mismatches = sorted(
        p for p in local_map if p in exch_map and local_map[p] != exch_map[p]
    )

    ok = not (missing_on_exchange or missing_locally or side_mismatches)
    if ok:
        status = "MATCHED"
        reason = "RECONCILED_OK"
    else:
        status = "MISMATCHED"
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
        status=status,
        missing_on_exchange=missing_on_exchange,
        missing_locally=missing_locally,
        side_mismatches=side_mismatches,
        reason=reason,
    )
