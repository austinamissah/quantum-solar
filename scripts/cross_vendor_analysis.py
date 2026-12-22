"""Analysis of the cross-vendor main run, as registered. No QPU, no network.

Implements the verdicts of ``docs/plans/hardware-run-cross-vendor.md`` and its
amendments: counts -> normalized TVD per replicate, each against the ideal of the
circuit the machine was asked to run -> a 95% t interval against that circuit's
perfect-machine floor -> a Welch interval at the 99% level against the IBM arm that
ran the same circuit. The secondaries (linear cross-entropy, Hellinger fidelity,
top-eight mass) are reported and gate nothing.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_vendor_power as plan  # noqa: E402
import cross_vendor_run as run  # noqa: E402
import experiment_hardware as eh  # noqa: E402
from hardware_fractional_analysis import welch_interval  # noqa: E402

QUBITS = 6
FLOOR_LEVEL = 0.95
PAIR_LEVEL = plan.AMENDED_PAIR_LEVEL
OUT = run.RESULTS / "cross_vendor_analysis.json"
#: Each arm: the circuit it ran, the replicates below which it is INCOMPLETE, and the
#: IBM arm it is compared with (the one that ran the same circuit).
ARMS = {
    "ibm_kingston registered": {"circuit": "registered", "needs": 10, "against": None},
    "ibm_kingston rounded": {"circuit": "rounded", "needs": 10, "against": None},
    "QI Tuna-9": {"circuit": "rounded", "needs": 10, "against": "ibm_kingston rounded"},
    "IQM Emerald": {"circuit": "registered", "needs": 5, "against": "ibm_kingston registered"},
    "Rigetti Cepheus-1-108Q through Open Quantum": {
        "circuit": "registered", "needs": 10, "against": "ibm_kingston registered",
        "predicted": "WORSE THAN IBM"},       # the plan's amendment of 2026-12-22
}


def ideals() -> dict:
    return {"registered": np.asarray(plan.IDEAL),
            "rounded": run.outcome_probabilities(run.rounded_circuit())}


def floors(ideal: dict) -> dict:
    """The perfect machine's mean normalized TVD at the plan's shots, per circuit."""
    return {name: plan.floor(ideal=p)[0] for name, p in ideal.items()}


def probabilities(counts: dict) -> np.ndarray:
    """Counts keyed by six-bit strings, bit 0 written last, as a probability vector."""
    if any(len(key.replace(" ", "")) != QUBITS for key in counts):
        raise ValueError("an outcome is not six bits")
    return eh.counts_to_probs(counts, QUBITS)


def measures(q: np.ndarray, p: np.ndarray) -> dict:
    """The primary and the three secondaries of measured ``q`` against ideal ``p``."""
    dim, uniform = p.size, np.full(p.size, 1.0 / p.size)
    return {"tvd": eh.tv_distance(p, q) / eh.tv_distance(p, uniform),
            "cross_entropy": float((dim * (p * q).sum() - 1) / (dim * (p ** 2).sum() - 1)),
            "hellinger": float(np.sqrt(p * q).sum() ** 2),
            "top8": float(q[np.argsort(p)[-8:]].sum())}


def t_interval(values, level: float = FLOOR_LEVEL) -> tuple:
    """(mean, low, high) of the mean of ``values``."""
    x = np.asarray(values, float)
    half = stats.t.ppf(0.5 + level / 2, x.size - 1) * x.std(ddof=1) / np.sqrt(x.size)
    return float(x.mean()), float(x.mean() - half), float(x.mean() + half)


def floor_verdict(low: float, high: float, floor: float) -> str:
    """The registered rule. An interval wholly below the floor has no registered word."""
    if low <= floor <= high:
        return "AT FLOOR"
    return "ABOVE FLOOR" if low > floor else "BELOW FLOOR (no registered verdict)"


def pair_verdict(low: float, high: float) -> str:
    """On mean(machine) - mean(IBM): lower normalized TVD is the better machine."""
    if high < 0:
        return "BETTER THAN IBM"
    return "WORSE THAN IBM" if low > 0 else "NO DETECTABLE DIFFERENCE"


def analyze(replicates: dict) -> dict:
    """``replicates``: arm name -> list of counts tables. Arms with none are not run."""
    ideal = ideals()
    floor = floors(ideal)
    arms, scores = {}, {}
    for name, spec in ARMS.items():
        tables = replicates.get(name) or []
        if not tables:
            arms[name] = {"circuit": spec["circuit"], "n": 0, "verdict": "not run"}
            continue
        rows = [measures(probabilities(counts), ideal[spec["circuit"]]) for counts in tables]
        scores[name] = [row["tvd"] for row in rows]
        arm = {"circuit": spec["circuit"], "n": len(rows), "floor": floor[spec["circuit"]],
               "shots": sorted({sum(counts.values()) for counts in tables}),
               "tvd": scores[name],
               "secondaries": {key: float(np.mean([row[key] for row in rows]))
                               for key in ("cross_entropy", "hellinger", "top8")}}
        if len(rows) >= 2:
            arm["mean"], arm["low"], arm["high"] = t_interval(scores[name])
            arm["sd"] = float(np.std(scores[name], ddof=1))
        arm["verdict"] = ("INCOMPLETE" if len(rows) < spec["needs"] else
                          floor_verdict(arm["low"], arm["high"], arm["floor"]))
        arms[name] = arm
    pairs = {}
    for name, spec in ARMS.items():
        other = spec["against"]
        if other is None:
            continue
        if name not in scores or other not in scores:
            pairs[name] = {"against": other, "verdict": "not run",
                           **({"predicted": spec["predicted"]} if "predicted" in spec else {})}
            continue
        gap, low, high = map(float, welch_interval(scores[name], scores[other], level=PAIR_LEVEL))
        short = len(scores[name]) < spec["needs"] or len(scores[other]) < ARMS[other]["needs"]
        pairs[name] = {"against": other, "gap": gap, "low": low, "high": high, "level": PAIR_LEVEL,
                       "verdict": "INCOMPLETE" if short else pair_verdict(low, high)}
        if "predicted" in spec:
            pairs[name]["predicted"] = spec["predicted"]
            if not short:
                pairs[name]["prediction"] = "held" if pairs[name]["verdict"] == spec["predicted"] else "falsified"
    rounding = None
    if all(arm in scores for arm in ("ibm_kingston rounded", "ibm_kingston registered")):
        gap, low, high = map(float, welch_interval(scores["ibm_kingston rounded"],
                                                   scores["ibm_kingston registered"], level=PAIR_LEVEL))
        rounding = {"gap": gap, "low": low, "high": high, "level": PAIR_LEVEL,
                    "note": "IBM rounded minus IBM registered, each against its own ideal; "
                            "reported side by side, no verdict"}
    return {"floors": floor, "floor_level": FLOOR_LEVEL, "pair_level": PAIR_LEVEL,
            "arms": arms, "against_ibm": pairs, "rounding_on_ibm": rounding}


def load() -> dict:
    """The counts the collect steps wrote, by arm, in replicate order."""
    replicates = {}
    if run.IBM_COUNTS.exists():
        for result in sorted(json.loads(run.IBM_COUNTS.read_text())["results"],
                             key=lambda r: r["position"]):
            replicates.setdefault(f"ibm_kingston {result['arm']}", []).append(result["counts"])
    direct = run.RESULTS / "cross_vendor_direct_main.json"
    if direct.exists():
        for job in sorted(json.loads(direct.read_text())["jobs"], key=lambda j: j["replicate"]):
            if job.get("counts"):
                replicates.setdefault(job["machine"], []).append(job["counts"])
    through = run.RESULTS / "cross_vendor_main.json"
    if through.exists():
        for machine, tables in run.open_quantum_replicates(json.loads(through.read_text())["jobs"]).items():
            replicates[f"{machine} through Open Quantum"] = tables
    return replicates


def main() -> None:
    result = analyze(load())
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    for name, arm in result["arms"].items():
        if "mean" not in arm:
            print(f"{name:<24} {arm['verdict']}")
            continue
        print(f"{name:<24} n={arm['n']:>2} TVD {arm['mean']:.4f} [{arm['low']:.4f}, {arm['high']:.4f}] "
              f"floor {arm['floor']:.4f}  {arm['verdict']}")
    for name, pair in result["against_ibm"].items():
        if "gap" not in pair:
            print(f"{name} against {pair['against']}: {pair['verdict']}")
            continue
        print(f"{name} against {pair['against']}: gap {pair['gap']:+.4f} "
              f"[{pair['low']:+.4f}, {pair['high']:+.4f}] at {pair['level']:.0%}  {pair['verdict']}")
    if result["rounding_on_ibm"]:
        r = result["rounding_on_ibm"]
        print(f"IBM rounded minus registered: {r['gap']:+.4f} [{r['low']:+.4f}, {r['high']:+.4f}], no verdict")
    for name, arm in result["arms"].items():
        if "secondaries" in arm:
            s = arm["secondaries"]
            print(f"{name:<24} cross-entropy {s['cross_entropy']:.3f}  Hellinger {s['hellinger']:.3f}  "
                  f"top-eight {s['top8']:.3f}")
    print(f"wrote {OUT.name}")


if __name__ == "__main__":
    main()
