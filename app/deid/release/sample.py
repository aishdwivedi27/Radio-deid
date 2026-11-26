"""Re-identification sample: a random 50-100 finalised records of one modality (SPEC §13.7). TR-REID-01.

The sample itself must pass G8, so it is drawn by group: groups are visited in random order and from each
one at least k patients are taken (all of a patient's records together), never a smaller part. The result
may be smaller than ``size`` when the groups run out; the gate then refuses it (fewer than 50).
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from app.deid.release.gate import REID_MAX
from app.deid.release.suppression import group_key

Row = Mapping[str, Any]


def draw(rows: Sequence[Row], k: int, size: int, rng: random.Random) -> list[Row]:
    groups: dict[tuple[str, ...], dict[str, list[Row]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[group_key(row)][str(row["patient_code"])].append(row)
    keys = sorted(groups)
    rng.shuffle(keys)
    chosen: list[Row] = []
    for key in keys:
        room = size - len(chosen)
        if room <= 0:
            break
        patients = sorted(groups[key])
        rng.shuffle(patients)
        take: list[Row] = []
        n_patients = 0
        for p in patients:
            if n_patients >= k and len(take) + len(groups[key][p]) > room:
                break
            take.extend(groups[key][p])
            n_patients += 1
        if n_patients >= k and len(chosen) + len(take) <= REID_MAX:
            chosen.extend(take)
    return chosen
