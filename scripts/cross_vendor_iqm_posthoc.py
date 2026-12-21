"""Post hoc check on IQM Emerald's main arm. Registered nowhere; no QPU, no network.

Step zero's 000111 cannot tell the order of the three bits within each half. This asks
which of the 36 orders fits the ideal best in each replicate, which of them the
operation list that was sent reproduces, and what IQM scores under the best one. An
order ``(1, 2, 0, 4, 5, 3)`` reads recorded bits 1, 2, 0 as bits 0, 1, 2, and so on.
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_vendor_analysis as analysis  # noqa: E402
import cross_vendor_run as run  # noqa: E402
import experiment_hardware as eh  # noqa: E402
from cross_vendor_tuna9_posthoc import simulate  # noqa: E402
from hardware_fractional_analysis import welch_interval  # noqa: E402

RECORDED = (0, 1, 2, 3, 4, 5)
ORDERS = [a + tuple(3 + k for k in b) for a in itertools.permutations(range(3))
          for b in itertools.permutations(range(3))]


def reread(p: np.ndarray, order) -> np.ndarray:
    """``p`` with recorded bit ``order[k]`` read as bit ``k``."""
    x = np.arange(p.size)
    return p[sum(((x >> k) & 1) << j for k, j in enumerate(order))]


def sent_distribution(wire: dict) -> np.ndarray:
    """The operation list under standard definitions: R(a, b) = Rz(b) Rx(a) Rz(-b)."""
    ops = []
    for op in wire["ops"]:
        qubits = tuple(op["qubits"])
        if op["name"] == "r":
            angle, axis = op["params"]
            ops += [("Rz", -axis, qubits, None), ("Rx", angle, qubits, None), ("Rz", axis, qubits, None)]
        else:
            ops.append(("CZ" if op["name"] == "cz" else "measure", None, qubits, op.get("clbit")))
    return simulate(ops)


def check() -> dict:
    ideal = analysis.ideals()["registered"]
    unit = eh.tv_distance(ideal, np.full(ideal.size, 1 / ideal.size))
    tables = analysis.load()
    scores = {arm: np.array([[eh.tv_distance(ideal, reread(analysis.probabilities(c), order)) / unit
                              for order in ORDERS] for c in tables[arm]])
              for arm in ("IQM Emerald", "ibm_kingston registered")}
    iqm, ibm = scores["IQM Emerald"], scores["ibm_kingston registered"][:, ORDERS.index(RECORDED)]
    best = int(iqm.mean(axis=0).argmin())
    mean, low, high = analysis.t_interval(iqm[:, best])
    gap = tuple(map(float, welch_interval(iqm[:, best], ibm, level=analysis.PAIR_LEVEL)))
    sent = sent_distribution(run.iqm_pin()["circuit"])
    return {"by_replicate": [ORDERS[i] for i in iqm.argmin(axis=1)],
            "ibm_by_replicate": [ORDERS[i] for i in scores["ibm_kingston registered"].argmin(axis=1)],
            "scores": iqm, "order": ORDERS[best], "tvd": (mean, low, high), "gap": gap,
            "floor_verdict": analysis.floor_verdict(low, high, analysis.floors({"r": ideal})["r"]),
            "pair_verdict": analysis.pair_verdict(*gap[1:]),
            "sent": {order: eh.tv_distance(ideal, reread(sent, order)) for order in ORDERS}}


if __name__ == "__main__":
    found = check()
    for n, (order, row) in enumerate(zip(found["by_replicate"], found["scores"]), start=1):
        print(f"replicate {n:>2}: best {order} {row.min():.3f}; recorded {row[ORDERS.index(RECORDED)]:.3f}")
    print("IBM registered, best by replicate:", found["ibm_by_replicate"])
    print("mean by order:", sorted((round(float(m), 4), o) for m, o in zip(found["scores"].mean(axis=0), ORDERS))[:3])
    print("sent list, raw TVD to the ideal:", sorted((d, o) for o, d in found["sent"].items())[:3])
    print(json.dumps({k: found[k] for k in ("order", "tvd", "gap", "floor_verdict", "pair_verdict")}))
