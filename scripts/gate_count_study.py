"""Compile-only gate counts across two topologies and two native gate sets.

The binding hardware resource in this project is the transpiled two-qubit gate
count (docs/LESSONS.md, section 2). Two things changed on IBM hardware in 2026
that bear on it: a square-lattice processor family with four neighbors per qubit,
and native fractional ``RZZ(theta)`` gates on the heavy-hex family. This script
transpiles the same QAOA circuits against both coupling maps, with and without
``rzz`` in the basis, and counts what comes out. Nothing is executed and no QPU
time is used.

The arms differ in exactly one thing each. Circuits are compiled against a
coupling map and a basis-gate list only, with no error data, so a layout cannot
move because one snapshot's calibration differs from another's.

Registered in docs/plans/gate-count-study.md; the script refuses to run against
an uncommitted or edited plan.

    python scripts/gate_count_study.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quantum_solar import (  # noqa: E402
    BatteryProblem,
    Encoding,
    build_qubo,
    default_weights,
    qubo_to_ising,
    synthetic_instance,
)

RESULTS = ROOT / "docs" / "results"
PLAN = ROOT / "docs" / "plans" / "gate-count-study.md"
SNAPSHOT = ROOT / "docs" / "figures" / "web" / "schedule_real_day.json"
OUT = RESULTS / "gate_count_study.json"

# --- Fixed by the pre-registration -------------------------------------------
# Instance family: the one scripts/encoding_study.py and the hardware runs use.
CAPACITY, CHARGE_ENERGY, INITIAL_SOC = 3.0, 1.0, 1.0
INSTANCE_SEED = 0
SPACING = 3
REAL_SPACING = 5       # cp5band: the published 52-qubit encoding of the real day

CZ_BASIS = ("cz", "rz", "sx", "x")
FRACTIONAL_BASIS = ("cz", "rzz", "rx", "rz", "sx", "x")
TWO_QUBIT = ("cz", "rzz")

TOPOLOGIES = ("heavy_hex", "square")
BASES = {"cz": CZ_BASIS, "fractional": FRACTIONAL_BASIS}
LEVELS = (1, 3)
SEEDS = tuple(range(20))
REPS = (1, 2)

# The real 24-slot day is reported, not predicted, on fewer seeds and one depth.
REAL_SEEDS = tuple(range(5))
REAL_REPS = (1,)

PRIMARY = "T6/cp3band"
P1_FLOOR = 0.20          # fractional gates on heavy-hex, level 3
P2_FLOOR = 0.15          # square lattice with CZ, level 3
FLOWN_MAX = 290          # largest two-qubit count flown, at level 1


def require_registered() -> str:
    if not PLAN.exists():
        raise SystemExit(f"REFUSING TO RUN: {PLAN.relative_to(ROOT)} does not exist.")
    out = subprocess.run(
        ("git", "-C", str(ROOT), "log", "--format=%H", "-1", "--", str(PLAN)),
        capture_output=True, text=True).stdout.strip()
    if not out:
        raise SystemExit(
            "REFUSING TO RUN: the pre-registration is not committed. A criterion "
            "chosen after the data is not a criterion."
        )
    if subprocess.run(("git", "-C", str(ROOT), "status", "--porcelain", "--", str(PLAN)),
                      capture_output=True, text=True).stdout.strip():
        raise SystemExit("REFUSING TO RUN: the pre-registration has uncommitted edits.")
    return out


def synthetic(t: int) -> BatteryProblem:
    return synthetic_instance(
        t, seed=INSTANCE_SEED, capacity=CAPACITY, charge_energy=CHARGE_ENERGY,
        discharge_energy=CHARGE_ENERGY, initial_soc=INITIAL_SOC,
    )


def real_day() -> BatteryProblem:
    """The 24-slot Golden CO summer weekday, from the committed snapshot."""
    snap = json.loads(SNAPSHOT.read_text())
    bucket = snap["buckets"]["summer_weekday"]
    return BatteryProblem(
        generation=np.array(bucket["generation"], dtype=float),
        load=np.array(bucket["load"], dtype=float),
        price=np.array(bucket["price"], dtype=float),
        capacity=float(snap["capacity"]),
        charge_energy=float(snap["charge_energy"]),
        discharge_energy=float(snap["charge_energy"]),
        initial_soc=float(bucket["initial_soc"]),
    )


def circuits() -> list[tuple[str, BatteryProblem, object, tuple[int, ...], tuple[int, ...]]]:
    """(name, problem, encoding, reps, transpiler seeds) for every circuit compiled."""
    banded = Encoding.checkpoint(SPACING, banded=True)
    return [
        ("T3/exact", synthetic(3), Encoding.EXACT, REPS, SEEDS),
        ("T3/cp3", synthetic(3), Encoding.checkpoint(SPACING), REPS, SEEDS),
        ("T4/cp3band", synthetic(4), banded, REPS, SEEDS),
        ("T6/cp3band", synthetic(6), banded, REPS, SEEDS),
        ("T24/cp5band (real day)", real_day(),
         Encoding.checkpoint(REAL_SPACING, banded=True), REAL_REPS, REAL_SEEDS),
    ]


def coupling_maps() -> dict[str, object]:
    """Connectivity only, read off the two fake-backend snapshots."""
    from qiskit_ibm_runtime.fake_provider import FakeFez, FakePhoenix

    return {"heavy_hex": FakeFez().coupling_map, "square": FakePhoenix().coupling_map}


def ansatz(problem: BatteryProblem, encoding, reps: int):
    from qiskit.circuit.library import QAOAAnsatz

    qubo = build_qubo(problem, default_weights(problem), encoding)
    couplings = int(np.count_nonzero(np.triu(np.abs(qubo.Q), k=1) > 1e-12))
    hamiltonian, _ = qubo_to_ising(qubo)
    return QAOAAnsatz(cost_operator=hamiltonian, reps=reps), qubo.num_vars, couplings


def compile_once(circuit, coupling_map, basis, level: int, seed: int) -> tuple[int, int]:
    """Two-qubit gate count and two-qubit depth of one transpilation."""
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

    pm = generate_preset_pass_manager(
        optimization_level=level, coupling_map=coupling_map,
        basis_gates=list(basis), seed_transpiler=seed,
    )
    out = pm.run(circuit)
    ops = out.count_ops()
    stray = [g for g, n in ops.items()
             if g not in basis and g not in ("measure", "barrier") and n]
    if stray:
        raise RuntimeError(f"gates outside the basis survived transpilation: {stray}")
    two_qubit = sum(ops.get(g, 0) for g in TWO_QUBIT)
    if two_qubit != out.num_nonlocal_gates():
        raise RuntimeError("two-qubit tally disagrees with num_nonlocal_gates()")
    depth = out.depth(lambda inst: inst.operation.num_qubits == 2)
    return int(two_qubit), int(depth)


def summarize(counts: list[int]) -> dict:
    return {"median": float(np.median(counts)), "min": int(min(counts)),
            "max": int(max(counts)), "counts": counts}


def verdicts(cells: dict) -> dict:
    """Score the registered predictions from the stored medians."""
    def med(topology: str, basis: str, level: int) -> float:
        return cells[f"{PRIMARY}|reps1|{topology}|{basis}|o{level}"]["gates"]["median"]

    base = med("heavy_hex", "cz", 3)
    p1 = 1.0 - med("heavy_hex", "fractional", 3) / base
    p2 = 1.0 - med("square", "cz", 3) / base
    free_arm = med("heavy_hex", "fractional", 1)
    return {
        "P1": {"reduction": p1, "floor": P1_FLOOR,
               "verdict": "held" if p1 >= P1_FLOOR else "falsified"},
        "P2": {"reduction": p2, "floor": P2_FLOOR,
               "verdict": "held" if p2 >= P2_FLOOR else "falsified"},
        "rule": {"median_o1": free_arm, "threshold": FLOWN_MAX,
                 "verdict": "WITHIN FLOWN RANGE" if free_arm <= FLOWN_MAX else "OUTSIDE"},
    }


def main() -> None:
    commit = require_registered()
    import qiskit
    import qiskit_ibm_runtime

    maps = coupling_maps()
    cells: dict[str, dict] = {}
    meta: dict[str, dict] = {}
    start = time.time()
    for name, problem, encoding, reps_list, seeds in circuits():
        for reps in reps_list:
            circuit, qubits, couplings = ansatz(problem, encoding, reps)
            meta[name] = {"qubits": qubits, "couplings": couplings}
            for topology in TOPOLOGIES:
                for basis_name, basis in BASES.items():
                    for level in LEVELS:
                        runs = [compile_once(circuit, maps[topology], basis, level, s)
                                for s in seeds]
                        key = f"{name}|reps{reps}|{topology}|{basis_name}|o{level}"
                        cells[key] = {
                            "gates": summarize([g for g, _ in runs]),
                            "depth_2q": summarize([d for _, d in runs]),
                        }
                        print(f"{key:<52} 2Q median {cells[key]['gates']['median']:>8.1f} "
                              f"[{cells[key]['gates']['min']}, {cells[key]['gates']['max']}]"
                              f"   ({time.time() - start:.0f}s)", flush=True)

    result = {
        "plan_commit": commit,
        "qiskit": qiskit.__version__,
        "qiskit_ibm_runtime": qiskit_ibm_runtime.__version__,
        "coupling_maps": {"heavy_hex": "FakeFez (156 qubits)",
                          "square": "FakePhoenix (120 qubits)"},
        "bases": {k: list(v) for k, v in BASES.items()},
        "seeds": list(SEEDS), "real_seeds": list(REAL_SEEDS),
        "circuits": meta,
        "cells": cells,
        "verdicts": verdicts(cells),
    }
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result["verdicts"], indent=1))
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
