"""Checkpoint encodings at unequal charge and discharge rates: exploratory.

`docs/results/slack-free-encoding.md` records that unbanded ``checkpoint(3)``
permits only the idle schedule at 2.0 kWh in / 1.5 kWh out. This script measures
what the banded form does there. For each rate pair it solves ten synthetic
24-slot days exactly under every sound spacing, banded and unbanded, and records
the share of the battery's value each encoding loses against ``dp_solve``.

Exact classical computation only: no simulator, no QPU. Exploratory and post hoc;
no prediction was registered.

    python scripts/asymmetric_checkpoint_study.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quantum_solar import Encoding, default_weights, dp_solve, synthetic_instance  # noqa: E402
from quantum_solar.encodings import (  # noqa: E402
    checkpoint_excursion,
    max_sound_spacing,
    soc_steps,
)
from quantum_solar.qubo_search import qubo_min_exact  # noqa: E402

OUT = ROOT / "docs" / "results" / "asymmetric_checkpoint.json"

NUM_SLOTS = 24
CAPACITY = 10.0
SEEDS = list(range(10))
#: (charge kWh, discharge kWh, initial SoC kWh). The first is the equal-rate control.
RATES = [
    (2.0, 2.0, 4.0),
    (2.0, 1.5, 4.0),
    (1.5, 2.0, 4.0),
    (2.0, 1.25, 5.0),
    (2.0, 1.0, 4.0),
    (1.0, 2.0, 4.0),
]


def instance(seed: int, charge: float, discharge: float, initial: float):
    return synthetic_instance(
        NUM_SLOTS, seed=seed, capacity=CAPACITY,
        charge_energy=charge, discharge_energy=discharge, initial_soc=initial,
    )


def value_lost(problem, encoding) -> tuple[float, bool]:
    """Share of the battery's value the encoding's exact optimum gives up."""
    idle = np.zeros(problem.num_slots, dtype=np.int8)
    baseline = problem.grid_cost(idle, idle)
    best = dp_solve(problem).true_energy
    found = qubo_min_exact(problem, default_weights(problem), encoding)
    value = baseline - best
    lost = 0.0 if value < 1e-12 else (found.true_energy - best) / value
    return float(lost), bool(found.feasible)


def main() -> None:
    cells = []
    for charge, discharge, initial in RATES:
        first = instance(0, charge, discharge, initial)
        exact_qubits = 2 * NUM_SLOTS + Encoding.EXACT.aux_bits(first)
        for spacing in range(1, max_sound_spacing(first) + 1):
            for banded in (False, True):
                encoding = Encoding.checkpoint(spacing, banded=banded)
                results = [value_lost(instance(s, charge, discharge, initial), encoding)
                           for s in SEEDS]
                lost = [r[0] for r in results]
                cells.append({
                    "charge": charge, "discharge": discharge, "initial_soc": initial,
                    "steps": list(soc_steps(first)),
                    "exact_qubits": exact_qubits,
                    "spacing": spacing, "banded": banded,
                    "excursion": checkpoint_excursion(first, spacing),
                    "qubits": 2 * NUM_SLOTS + encoding.aux_bits(first),
                    "lost": lost,
                    "median_lost": float(np.median(lost)),
                    "max_lost": float(max(lost)),
                    "infeasible": sum(not r[1] for r in results),
                })
                c = cells[-1]
                print(f"{charge}/{discharge} cp{spacing}{'band' if banded else '':4s} "
                      f"qubits {c['qubits']:3d} of {exact_qubits}  median lost "
                      f"{100 * c['median_lost']:5.1f}%  infeasible {c['infeasible']}/10",
                      flush=True)
    OUT.write_text(json.dumps({
        "num_slots": NUM_SLOTS, "capacity": CAPACITY, "seeds": SEEDS, "cells": cells,
    }, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
