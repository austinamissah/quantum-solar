"""Post hoc checks on Tuna-9's main arm. Registered nowhere; no QPU, no network.

Tuna-9 scored worse than uniform noise. This asks three things of the counts and the
cQASM that was sent: (a) is the text sent the rounded circuit, under standard gate
definitions; (b) does a bit order, a rotation sign or an angle scale explain the
counts; (c) how well does a model with one stray ``Rz`` phase per coupler and qubit
after each ``CZ`` fit, beside a control with as many phases at random places. Every
distance is a normalized TVD against the pooled counts, in the plan's unit. The
simulator below is written out here so the check does not lean on the code that
built the circuit.
"""
from __future__ import annotations

import itertools
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import optimize

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_vendor_run as run  # noqa: E402

OUT = run.RESULTS / "cross_vendor_tuna9_posthoc.json"
COUNTS = run.RESULTS / "cross_vendor_direct_main.json"
SEED, STARTS, CONTROLS = 20261221, 24, 5
SCALES = (0.5, 1.0, 2.0)
GATE = re.compile(r"^(Rx|Ry|Rz)\(([-0-9.e]+)\) q\[(\d+)\]$")
CZ = re.compile(r"^CZ q\[(\d+)\], q\[(\d+)\]$")
MEASURE = re.compile(r"^b\[(\d+)\] = measure q\[(\d+)\]$")


def parse(cqasm: str) -> list:
    """The operations of a cQASM text: (name, angle or None, qubits, clbit or None)."""
    ops = []
    for line in filter(None, map(str.strip, cqasm.splitlines())):
        if line.startswith(("version", "qubit", "bit")):
            continue
        if found := GATE.match(line):
            ops.append((found[1], float(found[2]), (int(found[3]),), None))
        elif found := CZ.match(line):
            ops.append(("CZ", None, (int(found[1]), int(found[2])), None))
        elif found := MEASURE.match(line):
            ops.append(("measure", None, (int(found[2]),), int(found[1])))
        else:
            raise ValueError(f"not understood: {line}")
    return ops


def rotation(name: str, angle: float) -> np.ndarray:
    """The standard definitions: exp(-i angle/2 P) for P = X, Y, Z."""
    c, s = np.cos(angle / 2), np.sin(angle / 2)
    if name == "Rx":
        return np.array([[c, -1j * s], [-1j * s, c]])
    if name == "Ry":
        return np.array([[c, -s], [s, c]], dtype=complex)
    return np.array([[np.exp(-0.5j * angle), 0], [0, np.exp(0.5j * angle)]])


def simulate(ops: list, *, sign=None, scale=None, stray=None) -> np.ndarray:
    """Outcome probabilities over the classical bits, bit 0 the lowest.

    ``sign`` and ``scale`` map a rotation's name to a factor on its angle. ``stray``
    takes the index of a ``CZ`` among the ``CZ`` gates and returns the two ``Rz``
    angles applied after it, one per operand.
    """
    used = sorted({q for _, _, qubits, _ in ops for q in qubits})
    at, n = {q: i for i, q in enumerate(used)}, len(used)
    state = np.zeros((2,) * n, dtype=complex)
    state[(0,) * n] = 1.0

    def one(matrix, qubit):
        nonlocal state
        axis = n - 1 - at[qubit]
        state = np.moveaxis(np.tensordot(matrix, state, axes=(1, axis)), 0, axis)

    measured, seen = {}, 0
    for name, angle, qubits, clbit in ops:
        if name == "measure":
            measured[clbit] = at[qubits[0]]
        elif name == "CZ":
            a, b = (n - 1 - at[q] for q in qubits)
            index = [slice(None)] * n
            index[a], index[b] = 1, 1
            state[tuple(index)] *= -1
            if stray is not None:
                for qubit, phase in zip(qubits, stray(seen, qubits)):
                    one(rotation("Rz", phase), qubit)
            seen += 1
        else:
            one(rotation(name, angle * (sign or {}).get(name, 1) * (scale or {}).get(name, 1)), qubits[0])
    weights = np.abs(state.reshape(-1)) ** 2
    out = np.zeros(2 ** len(measured))
    for basis, weight in enumerate(weights):
        out[sum(((basis >> measured[k]) & 1) << k for k in measured)] += weight
    return out


def reorder(p: np.ndarray, order) -> np.ndarray:
    """``p`` with bit k of each outcome moved to bit ``order[k]``."""
    out = np.zeros_like(p)
    for i, weight in enumerate(p):
        out[sum(((i >> k) & 1) << order[k] for k in range(len(order)))] += weight
    return out


def coupler_groups(ops: list) -> tuple:
    """For each ``CZ`` in turn, the (coupler, qubit) of each operand; and the 12 keys."""
    each = [tuple((tuple(sorted(qubits)), q) for q in qubits) for name, _, qubits, _ in ops if name == "CZ"]
    return each, sorted({key for pair in each for key in pair})


def random_groups(ops: list, rng) -> tuple:
    """The control: as many phases, each ``CZ`` given one of six groups at random."""
    count = sum(name == "CZ" for name, _, _, _ in ops)
    groups = rng.permutation(np.arange(count) % 6)
    return [((int(g), 0), (int(g), 1)) for g in groups], sorted((g, s) for g in range(6) for s in (0, 1))


def single_places(ops: list, rng, phases: int = 12) -> tuple:
    """A second control: as many phases, each at one place drawn at random after a ``CZ``."""
    count = sum(name == "CZ" for name, _, _, _ in ops)
    chosen = {divmod(int(i), 2): k for k, i in enumerate(rng.choice(2 * count, size=phases, replace=False))}
    return [tuple(chosen.get((k, s)) for s in (0, 1)) for k in range(count)], list(range(phases))


def fit(ops: list, measured: np.ndarray, each: list, keys: list, rng, unit: float, starts=STARTS) -> dict:
    """Least normalized TVD over the phases, from several starts; a smooth loss leads."""
    slot = {key: i for i, key in enumerate(keys)}

    def model(phases):
        return simulate(ops, stray=lambda k, _q: [0.0 if key is None else phases[slot[key]]
                                                  for key in each[k]])

    def smooth(phases):
        return 1.0 - float(np.sqrt(model(phases) * measured).sum()) ** 2

    def distance(phases):
        return 0.5 * float(np.abs(model(phases) - measured).sum()) / unit

    best = None
    for _ in range(starts):
        found = optimize.minimize(smooth, rng.uniform(-np.pi, np.pi, len(keys)), method="L-BFGS-B")
        if best is None or distance(found.x) < distance(best):
            best = found.x
    polished = optimize.minimize(distance, best, method="Powell", options={"xtol": 1e-4, "ftol": 1e-6})
    phases = polished.x if polished.fun < distance(best) else best
    wrapped = (np.asarray(phases) + np.pi) % (2 * np.pi) - np.pi
    return {"tvd": distance(phases),
            "phases_degrees": {(f"{key[0]}:{key[1]}" if isinstance(key, tuple) else str(key)): float(np.degrees(v))
                               for key, v in zip(keys, wrapped)}}


def main() -> None:
    cqasm = json.loads(run.PINNED.read_text())["tuna9"]["cqasm"]
    ops = parse(cqasm)
    ideal = run.outcome_probabilities(run.rounded_circuit())
    unit = 0.5 * float(np.abs(ideal - 1 / ideal.size).sum())
    jobs = json.loads(COUNTS.read_text())["jobs"]
    measured = np.zeros(64)
    for job in jobs:
        for key, n in job["counts"].items():
            measured[int(key, 2)] += n
    shots = int(measured.sum())
    measured /= shots

    def tvd(p, q=measured):
        return 0.5 * float(np.abs(p - q).sum()) / unit

    sent = simulate(ops)
    result = {"shots_pooled": shots, "replicates": len(jobs), "unit": "normalized TVD against the pooled counts",
              "a_cqasm_against_rounded_ideal_raw_tvd": 0.5 * float(np.abs(sent - ideal).sum()),
              "as_sent": tvd(sent), "uniform": tvd(np.full(64, 1 / 64))}
    # (b) bit order, rotation sign, angle scale: each alone, then all together
    orders = list(itertools.permutations(range(6)))
    signs = [dict(zip(("Rx", "Ry", "Rz"), s)) for s in itertools.product((1, -1), repeat=3)]
    scales = [dict(zip(("Rx", "Ry", "Rz"), s)) for s in itertools.product(SCALES, repeat=3)]
    by_order = min((tvd(reorder(sent, o)), o) for o in orders)
    by_sign = min((tvd(simulate(ops, sign=s)), tuple(s.values())) for s in signs)
    by_scale = min((tvd(simulate(ops, scale=s)), tuple(s.values())) for s in scales)
    together = min((tvd(reorder(model, o)), o, tuple(s.values()), tuple(c.values()))
                   for s in signs for c in scales for model in [simulate(ops, sign=s, scale=c)]
                   for o in orders)
    result["b"] = {"bit_orders_tried": len(orders), "best_bit_order": by_order[0],
                   "sign_patterns_tried": len(signs), "best_sign": by_sign[0],
                   "scale_patterns_tried": len(scales), "scales": SCALES, "best_scale": by_scale[0],
                   "combinations_tried": len(orders) * len(signs) * len(scales), "best_combination": together[0],
                   "best_combination_is": {"order": together[1], "sign": together[2], "scale": together[3]}}
    # (c) twelve stray phases by coupler and qubit, and the control
    rng = np.random.default_rng(SEED)
    each, keys = coupler_groups(ops)
    result["c"] = {"phases": len(keys), "couplers": sorted({str(k[0]) for k in keys}),
                   **fit(ops, measured, each, keys, rng, unit)}
    controls = [fit(ops, measured, *random_groups(ops, rng), rng, unit)["tvd"] for _ in range(CONTROLS)]
    result["c"]["control"] = {"draws": CONTROLS, "tvd": controls, "median": float(np.median(controls)),
                              "what": "each CZ given one of six groups at random; a phase per group and operand"}
    singles = [fit(ops, measured, *single_places(ops, rng), rng, unit)["tvd"] for _ in range(CONTROLS)]
    result["c"]["control_single_places"] = {
        "draws": CONTROLS, "tvd": singles, "median": float(np.median(singles)),
        "what": "twelve phases, each applied once, after a CZ operand drawn at random"}
    result["settings"] = {"seed": SEED, "starts": STARTS}
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "settings"}, indent=1))


if __name__ == "__main__":
    main()
