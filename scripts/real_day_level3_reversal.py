"""Exploratory, post hoc: where the real day's level-3 gate counts come from.

Registered in docs/plans/real-day-level3-reversal.md as an exploratory plan with no
prediction. Compilation only; nothing is executed and no QPU is involved.

The gate-count study compiled the 52-qubit real day in one call per arm. Here each
compilation is split in two, route and then translate-and-optimize, so that the
routed circuit can be inspected and handed to the other basis:

  guard  every committed per-seed count is reproduced through the split path with
         both halves in the same basis; any difference stops the run before a
         single new number is read
  (a)    swaps and two-qubit interactions in the circuit as it leaves routing
  (b)    heavy-hex: each basis's second half applied to the other basis's routed
         circuit, so routing is fixed and only the basis differs
  (c)    the same on the square lattice

    python scripts/real_day_level3_reversal.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gate_count_study as study  # noqa: E402

PLAN = ROOT / "docs" / "plans" / "real-day-level3-reversal.md"
COMMITTED = ROOT / "docs" / "results" / "gate_count_study.json"
OUT = ROOT / "docs" / "results" / "real_day_level3_reversal.json"

CIRCUIT = "T24/cp5band (real day)"
REPS = 1
FRONT = ("init", "layout", "routing")          # the first half: up to a routed circuit
OTHER = {"cz": "fractional", "fractional": "cz"}


def require_registered() -> str:
    out = subprocess.run(
        ("git", "-C", str(ROOT), "log", "--format=%H", "-1", "--", str(PLAN)),
        capture_output=True, text=True).stdout.strip()
    if not out:
        raise SystemExit("REFUSING TO RUN: the plan is not committed.")
    if subprocess.run(("git", "-C", str(ROOT), "status", "--porcelain", "--", str(PLAN)),
                      capture_output=True, text=True).stdout.strip():
        raise SystemExit("REFUSING TO RUN: the plan has uncommitted edits.")
    return out


def halves(coupling_map, basis, level: int, seed: int):
    """The preset pass manager for one arm, cut after routing into two managers."""
    from qiskit.transpiler import StagedPassManager
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

    pm = generate_preset_pass_manager(
        optimization_level=level, coupling_map=coupling_map,
        basis_gates=list(basis), seed_transpiler=seed,
    )
    if tuple(pm.stages[:len(FRONT)]) != FRONT:
        raise RuntimeError(f"unexpected stage order: {pm.stages}")

    def part(names):
        stages = {}
        for name in names:
            for attr in (f"pre_{name}", name, f"post_{name}"):
                if getattr(pm, attr, None) is not None:
                    stages[attr] = getattr(pm, attr)
        return StagedPassManager(stages=list(names), **stages)

    return part(FRONT), part(tuple(pm.stages[len(FRONT):]))


def two_qubit_ops(circuit) -> dict[str, int]:
    ops: dict[str, int] = {}
    for inst in circuit.data:
        if inst.operation.num_qubits >= 2:
            ops[inst.operation.name] = ops.get(inst.operation.name, 0) + 1
    return dict(sorted(ops.items()))


def final_count(circuit, basis) -> tuple[int, dict[str, int]]:
    """Two-qubit gate count of a finished compilation, with the study's own checks."""
    ops = circuit.count_ops()
    stray = [g for g, n in ops.items()
             if g not in basis and g not in ("measure", "barrier") and n]
    if stray:
        raise RuntimeError(f"gates outside the basis survived: {stray}")
    total = sum(ops.get(g, 0) for g in study.TWO_QUBIT)
    if total != circuit.num_nonlocal_gates():
        raise RuntimeError("two-qubit tally disagrees with num_nonlocal_gates()")
    return int(total), {g: int(ops.get(g, 0)) for g in study.TWO_QUBIT}


def main() -> None:
    import qiskit
    import qiskit_ibm_runtime

    plan_commit = require_registered()
    committed = json.loads(COMMITTED.read_text())
    seeds = committed["real_seeds"]

    name, problem, encoding, _, _ = next(c for c in study.circuits() if c[0] == CIRCUIT)
    circuit, qubits, interactions = study.ansatz(problem, encoding, REPS)
    assert (qubits, interactions) == (committed["circuits"][name]["qubits"],
                                      committed["circuits"][name]["couplings"])
    maps = study.coupling_maps()
    start = time.time()

    # --- the split path, both halves in the same basis ---------------------------
    routed, same = {}, {}
    for topology, cmap in maps.items():
        for basis_name, basis in study.BASES.items():
            for level in study.LEVELS:
                for seed in seeds:
                    key = (topology, basis_name, level, seed)
                    front, back = halves(cmap, basis, level, seed)
                    routed[key] = front.run(circuit)
                    same[key] = final_count(back.run(routed[key]), basis)

    # --- the guard: nothing below is read unless every seed reproduces -----------
    mismatches = []
    for (topology, basis_name, level, seed), (count, _) in same.items():
        cell = committed["cells"][f"{name}|reps{REPS}|{topology}|{basis_name}|o{level}"]
        want = cell["gates"]["counts"][seeds.index(seed)]
        if count != want:
            mismatches.append(f"{topology}/{basis_name} level {level} seed {seed}: "
                              f"split path {count}, committed {want}")
    if mismatches:
        print(f"qiskit {qiskit.__version__} (committed counts: {committed['qiskit']})")
        print("\n".join(mismatches))
        raise SystemExit(
            f"STOPPED: {len(mismatches)} of {len(same)} seeds differ through the split "
            "path. The split has changed the compilation; nothing else was read.")
    print(f"guard passed: all {len(same)} committed per-seed counts reproduce through "
          "the split path")

    # --- (a) what routing left behind --------------------------------------------
    cells = {}
    for key, circ in routed.items():
        topology, basis_name, level, seed = key
        ops = two_qubit_ops(circ)
        count, split = same[key]
        cells["|".join(map(str, key))] = {
            "routed_two_qubit_ops": ops,
            "swaps": ops.get("swap", 0),
            "interactions": sum(n for g, n in ops.items() if g != "swap"),
            "same_basis": {"gates": count, "by_gate": split},
        }

    # --- (b), (c) the other basis's second half on this routed circuit -----------
    for key, circ in routed.items():
        topology, basis_name, level, seed = key
        other = OTHER[basis_name]
        # A fresh second half, so no pass manager is run twice.
        _, back = halves(maps[topology], study.BASES[other], level, seed)
        count, split = final_count(back.run(circ), study.BASES[other])
        cells["|".join(map(str, key))]["other_basis"] = {
            "basis": other, "gates": count, "by_gate": split}

    OUT.write_text(json.dumps({
        "plan_commit": plan_commit,
        "qiskit": qiskit.__version__,
        "qiskit_ibm_runtime": qiskit_ibm_runtime.__version__,
        "circuit": name, "reps": REPS, "qubits": qubits, "interactions": interactions,
        "seeds": seeds, "levels": list(study.LEVELS),
        "key": "topology|routing basis|level|seed",
        "guard": {"checked": len(same), "mismatches": 0},
        "cells": cells,
    }, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
