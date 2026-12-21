"""Pemetaan cluster korelasi pair universe AQUILA."""

from typing import Iterable

from aquila.config import PAIR_CLUSTERS


def get_cluster(pair: str, clusters=PAIR_CLUSTERS) -> str:
    for name, members in clusters.items():
        if pair in members:
            return name
    return "other"


def count_open_in_cluster(pair: str, open_pairs: Iterable[str], clusters=PAIR_CLUSTERS) -> int:
    target = get_cluster(pair, clusters)
    return sum(1 for p in open_pairs if get_cluster(p, clusters) == target)
