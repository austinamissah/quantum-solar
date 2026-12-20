"""Analysis of the fractional-gates hardware run, as registered. No QPU, no network.

Implements ``docs/plans/hardware-run-fractional.md``: counts file -> normalized TVD
per replicate -> gap = mean(cz) - mean(rzz) with a Welch 95% interval -> verdict on
the reps=2 pair, plus the one secondary analysis the plan names (a per-gate rate
fitted to the two cz arms). The Welch rule here is the one the power simulation
uses, so the rule that was sized is the rule that scores.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy import optimize, stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiment_hardware as eh  # noqa: E402

PRIMARY_REPS = 2
ARM = {"cz": "A", "cz+rzz": "B"}


def welch_interval(a, b, *, level: float = 0.95, axis: int = -1):
    """(gap, low, high) for mean(a) - mean(b), unequal variances. Vectorized."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    na, nb = a.shape[axis], b.shape[axis]
    va, vb = a.var(axis=axis, ddof=1) / na, b.var(axis=axis, ddof=1) / nb
    gap, se = a.mean(axis=axis) - b.mean(axis=axis), np.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (na - 1) + vb ** 2 / (nb - 1))
    half = stats.t.ppf(0.5 + level / 2, df) * se
    return gap, gap - half, gap + half


def verdict(low: float, high: float) -> str:
    """The registered rule on the primary interval."""
    if low > 0:
        return "RZZ BETTER"
    if high < 0:
        return "RZZ WORSE"
    return "UNRESOLVED"


#: How each verdict scores the prediction, and how the write-up words it.
SCORING = {"RZZ BETTER": ("held", "RZZ better"),
           "RZZ WORSE": ("falsified", "RZZ worse"),
           "UNRESOLVED": ("falsified", "no detectable difference")}


def per_gate_rate(gates, means) -> float:
    """Least-squares k for 1 - (1 - k)^g over the given arm means."""
    gates, means = np.asarray(gates, float), np.asarray(means, float)
    loss = lambda k: float(((1 - (1 - k) ** gates - means) ** 2).sum())  # noqa: E731
    return float(optimize.minimize_scalar(loss, bounds=(0.0, 0.5), method="bounded",
                                          options={"xatol": 1e-12}).x)


def _references(result) -> dict:
    problem, qubo, _ = eh.build_from_record(result)
    ideal = np.asarray(eh.exact_distribution(qubo, result["params"], result["reps"]))
    opt_mask, feas_mask = eh.basis_masks(problem, qubo)
    uniform = np.full(ideal.size, 1.0 / ideal.size)
    return {"ideal": ideal, "opt": opt_mask, "feas": feas_mask,
            "denominator": eh.tv_distance(ideal, uniform)}


def analyze(counts_file: dict, params: list[dict]) -> dict:
    """Everything the plan says the write-up reports, from one counts file."""
    angles = {r["reps"]: r["params"] for r in params if r.get("replicate", 1) == 1}
    refs, arms = {}, {}
    for result in counts_file["results"]:
        reps = result["reps"]
        if reps not in refs:
            refs[reps] = _references({**result, "params": angles[reps]})
        ref = refs[reps]
        probs = eh.counts_to_probs(result["counts"], result["m"])
        arm = arms.setdefault((reps, result["basis"]), {
            "two_qubit_gates": result["two_qubit_gates"], "depth": result["depth"],
            "tvd": [], "optimal_mass": [], "feasibility": []})
        arm["tvd"].append(eh.tv_distance(ref["ideal"], probs) / ref["denominator"])
        metrics = eh.scalar_metrics(probs, ref["opt"], ref["feas"])
        arm["optimal_mass"].append(metrics["optimal_mass"])
        arm["feasibility"].append(metrics["feasibility"])

    # Every replicate enters; a job that returned fewer gives no verdict.
    expected = {(reps, basis): n for reps, n in eh.FRACTIONAL_REPLICATES.items()
                for basis in eh.FRACTIONAL_BASES}
    returned = {key: len(arm["tvd"]) for key, arm in arms.items()}
    complete = returned == expected

    pairs = {}
    for reps in sorted(eh.FRACTIONAL_REPLICATES, reverse=True):
        if (reps, "cz") in arms and (reps, "cz+rzz") in arms:
            gap, low, high = welch_interval(arms[reps, "cz"]["tvd"], arms[reps, "cz+rzz"]["tvd"])
            pairs[reps] = {"gap": float(gap), "low": float(low), "high": float(high)}

    out = {"complete": complete, "returned": {f"reps{r}_{b}": n for (r, b), n in returned.items()},
           "pairs": pairs, "verdict": None, "scored": None, "wording": None,
           "arms": {f"reps{r}_{b}": {
               "arm": ARM[b], "two_qubit_gates": a["two_qubit_gates"], "depth": a["depth"],
               "n": len(a["tvd"]), "tvd_mean": float(np.mean(a["tvd"])),
               "tvd_sd": float(np.std(a["tvd"], ddof=1)) if len(a["tvd"]) > 1 else None,
               "optimal_mass": float(np.mean(a["optimal_mass"])),
               "feasibility": float(np.mean(a["feasibility"])),
               "tvd": [float(x) for x in a["tvd"]]} for (r, b), a in sorted(arms.items())}}
    if complete:
        primary = pairs[PRIMARY_REPS]
        out["verdict"] = verdict(primary["low"], primary["high"])
        out["scored"], out["wording"] = SCORING[out["verdict"]]
        cz = [arms[r, "cz"] for r in sorted(eh.FRACTIONAL_REPLICATES)]
        k = per_gate_rate([a["two_qubit_gates"] for a in cz], [np.mean(a["tvd"]) for a in cz])
        out["secondary"] = {"per_gate_rate": k, "rzz": {}}
        for reps in sorted(eh.FRACTIONAL_REPLICATES):
            arm = arms[reps, "cz+rzz"]
            predicted, observed = 1 - (1 - k) ** arm["two_qubit_gates"], float(np.mean(arm["tvd"]))
            out["secondary"]["rzz"][f"reps{reps}"] = {
                "two_qubit_gates": arm["two_qubit_gates"], "predicted": float(predicted),
                "observed": observed, "side": "below" if observed < predicted else "above"}
    return out


POST_HOC = ("tvd", "cross_entropy", "hellinger", "top8", "feasible", "energy")


def post_hoc_measures(counts_file: dict, params: list[dict]) -> dict:
    """Five further measures per arm, replicate means. Post hoc: none was registered.

    - ``cross_entropy``: linear cross-entropy fidelity, (D·Σ p·q − 1) / (D·Σ p² − 1),
      which is 1 for the ideal distribution p and 0 for uniform;
    - ``hellinger``: Hellinger fidelity, (Σ √(p·q))²;
    - ``top8``: measured mass on the ideal's eight likeliest states;
    - ``feasible``: measured mass on feasible states;
    - ``energy``: mean QUBO energy, lower being better.
    ``tvd`` is the registered statistic, repeated for comparison.
    """
    angles = {r["reps"]: r["params"] for r in params if r.get("replicate", 1) == 1}
    refs, arms = {}, {}
    for result in counts_file["results"]:
        reps = result["reps"]
        if reps not in refs:
            record = {**result, "params": angles[reps]}
            problem, qubo, _ = eh.build_from_record(record)
            refs[reps] = {**_references(record), "energy": eh.qubo_energy_diagonal(qubo)}
            refs[reps]["top"] = np.argsort(refs[reps]["ideal"])[-8:]
        ref, q = refs[reps], eh.counts_to_probs(result["counts"], result["m"])
        p, dim = ref["ideal"], ref["ideal"].size
        arms.setdefault((reps, result["basis"]), []).append((
            eh.tv_distance(p, q) / ref["denominator"],
            (dim * (p * q).sum() - 1) / (dim * (p ** 2).sum() - 1),
            np.sqrt(p * q).sum() ** 2,
            q[ref["top"]].sum(), q[ref["feas"]].sum(), (q * ref["energy"]).sum()))
    return {f"reps{reps}_{basis}": dict(zip(POST_HOC, map(float, np.mean(rows, axis=0))))
            for (reps, basis), rows in sorted(arms.items())}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default="fractional",
                        choices=("fractional", "fractional-replication"))
    cfg = eh.PLANS[parser.parse_args().plan]
    counts_file = json.loads(cfg["counts"].read_text())
    result = analyze(counts_file, json.loads(cfg["params"].read_text()))
    print(f"backend {counts_file['backend']}, jobs {counts_file['job_ids']}, "
          f"QPU seconds {counts_file['actual_qpu_seconds']}")
    for name, arm in result["arms"].items():
        print(f"{name:<14} arm {arm['arm']} 2Q={arm['two_qubit_gates']:>3} n={arm['n']:>2} "
              f"TVD {arm['tvd_mean']:.4f} (sd {arm['tvd_sd']:.4f}) "
              f"optimal {arm['optimal_mass']:.4f} feasible {arm['feasibility']:.4f}")
    import hardware_fractional_power as power  # here, not at the top: it imports this module
    for reps, pair in result["pairs"].items():
        inside = [e for e in ("per-gate", "reported-error")
                  if pair["low"] <= power.simulate(reps, e)["gap"] <= pair["high"]]
        tag = "PRIMARY" if reps == PRIMARY_REPS else "secondary"
        print(f"reps={reps} {tag}: gap {pair['gap']:+.4f}, 95% [{pair['low']:+.4f}, "
              f"{pair['high']:+.4f}]; named estimates inside: {inside or 'neither'}")
    if not result["complete"]:
        print(f"NO VERDICT: replicates returned {result['returned']}")
        return
    print(f"VERDICT: {result['verdict']} -> prediction {result['scored']} "
          f"(reported as \"{result['wording']}\")")
    for name, row in post_hoc_measures(counts_file, json.loads(cfg["params"].read_text())).items():
        print(f"post hoc {name:<14} " + " ".join(f"{k} {v:.4f}" for k, v in row.items()))
    sec = result["secondary"]
    print(f"secondary: cz per-gate rate {sec['per_gate_rate']:.4%}")
    for name, r in sec["rzz"].items():
        print(f"  rzz {name}: observed {r['observed']:.4f}, {r['side']} the "
              f"{r['predicted']:.4f} predicted at {r['two_qubit_gates']} gates")


if __name__ == "__main__":
    main()
