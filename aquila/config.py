"""Parameter Register AQUILA v0.1 (baseline terpusat dari spesifikasi PDF)."""

from dataclasses import dataclass, field
from typing import Dict, List


# Baseline Pair Universe: BTC + 15 Altcoin USDT-M Futures (4 cluster x 4 pair)
PAIR_CLUSTERS: Dict[str, List[str]] = {
    "btc_beta_major": [
        "BTC/USDT:USDT",
        "ETH/USDT:USDT",
        "SOL/USDT:USDT",
        "BNB/USDT:USDT",
    ],
    "layer1": [
        "AVAX/USDT:USDT",
        "SUI/USDT:USDT",
        "ADA/USDT:USDT",
        "NEAR/USDT:USDT",
    ],
    "payments_legacy": [
        "XRP/USDT:USDT",
        "LTC/USDT:USDT",
        "DOT/USDT:USDT",
        "TRX/USDT:USDT",
    ],
    "defi_infra_highbeta": [
        "LINK/USDT:USDT",
        "UNI/USDT:USDT",
        "ARB/USDT:USDT",
        "DOGE/USDT:USDT",
    ],
}

PAIR_UNIVERSE: List[str] = [p for pairs in PAIR_CLUSTERS.values() for p in pairs]


@dataclass(frozen=True)
class AquilaParams:
    # Modal & risiko dasar
    reference_equity_usd: float = 500.0
    risk_per_trade: float = 0.0025          # 0,25% equity = $1,25 pada $500
    margin_allocation_cap: float = 0.20     # 20% equity = $100 hard cap
    max_open_trades: int = 10
    max_leverage: float = 3.0               # Maksimum 3x, bisa lebih rendah

    # Batas proteksi portofolio (disetujui sebagai baseline dry-run)
    daily_loss_limit: float = 0.02          # 2% daily loss halt
    drawdown_warning: float = 0.05          # 5% warning
    trading_halt_drawdown: float = 0.08     # 8% trading halt
    max_positions_per_cluster: int = 4      # Maks 4 posisi per cluster korelasi
    max_gross_exposure_mult: float = 0.60   # Maks gross notional = 60% equity (20% margin x 3x lev)
    max_net_exposure_mult: float = 0.45     # Maks |net notional| = 45% equity (batas konsentrasi arah)
    max_open_risk_fraction: float = 0.025   # Maks total risiko posisi terbuka = 2,5% equity

    # ATR Stop Distance & biaya
    atr_period: int = 14
    atr_stop_multiplier: float = 2.2        # Stop distance = 2.2 x ATR
    min_stop_fraction: float = 0.01         # Minimum 1,0% agar tidak tersapu noise 5m
    max_stop_fraction: float = 0.05         # Maksimum 5,0%
    fee_slippage_buffer: float = 0.0015     # Estimasi fee + slippage round-trip (0,15%)

    # Dynamic sizing berbasis MinNotional (+1% per langkah)
    default_min_notional: float = 5.0
    score_entry_threshold: float = 74.0     # Skor ketat agar kurangi overtrading & fee drag
    score_conflict_margin: float = 12.0     # Selisih min antara skor Long & Short
    max_score_steps: int = 200              # Maks +200% di atas MinNotional (dibatasi risk cap)

    # Bobot scoring ternormalisasi (total = 1.00, sesuai rentang PDF bag. 6.3)
    weight_regime: float = 0.12
    weight_trend: float = 0.18
    weight_momentum: float = 0.18
    weight_structure: float = 0.14
    weight_volume: float = 0.12
    weight_candlestick: float = 0.10
    weight_volatility: float = 0.08
    weight_relative: float = 0.08

    # Guard & kesegaran data (detik)
    max_candle_age_seconds: int = 900       # 15 menit (fail-closed jika data stale)
    min_volume_ratio: float = 0.6           # Filter likuiditas/volume minimum
    max_spread_pct: float = 0.0015          # Maksimum spread bid-ask 0,15% (filter likuiditas)

    # Audit log
    audit_log_path: str = "user_data/logs/aquila_audit.jsonl"
    clusters: Dict[str, List[str]] = field(default_factory=lambda: PAIR_CLUSTERS)


DEFAULT_PARAMS = AquilaParams()
