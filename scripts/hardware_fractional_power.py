"""Power of the fractional-gates plan's decision rule, by simulation. No QPU, no network.

Backs the figures in ``docs/plans/hardware-run-fractional.md``: how often the
registered rule returns RZZ BETTER under each named estimate, and the gap each
estimate predicts at 4,096 shots.

The model is deliberately small. Each replicate is the ideal distribution mixed
with uniform at an infidelity ``eps``, sampled at the plan's shot count; ``eps``
gets a per-replicate normal jitter with the device standard deviation measured in
the ``ibm_fez`` spread run. The two estimates differ only in ``eps``:

- per-gate: 0.2750 at 46 two-qubit gates on ``ibm_fez``, every gate alike;
- reported-error: ``ibm_kingston``'s reported two-qubit errors multiplied out, as
  recorded by the dry run in ``docs/results/hardware_fractional_dryrun.json``.

Seeded, so every figure it prints is reproducible to the digit.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiment_hardware as eh  # noqa: E402

SEED = 20261220
TRIALS = 4000
SHOTS = eh.SHOTS
DEVICE_SD = 0.01743            # sigma_device, docs/results/hardware-run-spread.md
FEZ_TVD, FEZ_GATES = 0.2750, 46
PER_GATE = 1.0 - (1.0 - FEZ_TVD) ** (1.0 / FEZ_GATES)
DRYRUN = eh.PLANS["fractional"]["dryrun"]
PARAMS = eh.PLANS["fractional"]["params"]


def arms() -> dict:
    """(reps, basis) -> gate count and reported-error infidelity, from the dry run."""
    return {(a["reps"], a["basis"]): a for a in json.loads(DRYRUN.read_text())["arms"]}


def ideal(reps: int) -> np.ndarray:
    record = next(r for r in json.loads(PARAMS.read_text())
                  if r["reps"] == reps and r.get("replicate", 1) == 1)
    _, qubo, _ = eh.build_from_record(record)
    return np.asarray(eh.exact_distribution(qubo, record["params"], reps))


def infidelities(reps: int, estimate: str) -> tuple[float, float]:
    """(eps of the cz arm, eps of the rzz arm) under one named estimate."""
    a, b = arms()[reps, "cz"], arms()[reps, "cz+rzz"]
    if estimate == "per-gate":
        return (1 - (1 - PER_GATE) ** a["two_qubit_gates"],
                1 - (1 - PER_GATE) ** b["two_qubit_gates"])
    if estimate == "reported-error":
        return a["two_qubit_infidelity"], b["two_qubit_infidelity"]
    if estimate == "no gap":
        return a["two_qubit_infidelity"], a["two_qubit_infidelity"]
    raise ValueError(estimate)


def _replicates(rng, dist, eps, n, sd, trials):
    uniform = np.full(dist.size, 1.0 / dist.size)
    e = np.clip(eps + rng.normal(0.0, sd, size=(trials, n)), 0.0, 1.0)[..., None]
    p = (1 - e) * dist + e * uniform
    counts = rng.multinomial(SHOTS, p.reshape(-1, dist.size)).reshape(trials, n, -1)
    return 0.5 * np.abs(counts / SHOTS - dist).sum(-1) / (0.5 * np.abs(dist - uniform).sum())


def simulate(reps: int, estimate: str, *, n: int | None = None, sd_factor: float = 1.0,
             trials: int = TRIALS, seed: int = SEED) -> dict:
    """Run the registered rule ``trials`` times; return verdict rates and the mean gap."""
    n = eh.FRACTIONAL_REPLICATES[reps] if n is None else n
    rng = np.random.default_rng(seed)
    dist = ideal(reps)
    eps_a, eps_b = infidelities(reps, estimate)
    a = _replicates(rng, dist, eps_a, n, DEVICE_SD * sd_factor, trials)
    b = _replicates(rng, dist, eps_b, n, DEVICE_SD * sd_factor, trials)
    t, p = stats.ttest_ind(a, b, axis=1, equal_var=False)
    # A two-sided Welch test at 0.05 is the 95% interval excluding zero.
    return {"better": float(np.mean((p < 0.05) & (t > 0))),
            "worse": float(np.mean((p < 0.05) & (t < 0))),
            "gap": float((a.mean(1) - b.mean(1)).mean())}


def main() -> None:
    for estimate in ("per-gate", "reported-error"):
        for reps in (2, 1):
            r = simulate(reps, estimate)
            print(f"{estimate:<15} reps={reps} n={eh.FRACTIONAL_REPLICATES[reps]:>2}: "
                  f"expected gap {r['gap']:+.3f}, RZZ BETTER {r['better']:.1%}")
    for factor in (1.0, 1.4, 2.0):
        r = simulate(2, "reported-error", sd_factor=factor)
        print(f"reported-error  reps=2, device sd x{factor}: RZZ BETTER {r['better']:.1%}")
    r = simulate(2, "no gap")
    print(f"no gap          reps=2: RZZ BETTER {r['better']:.1%}, RZZ WORSE {r['worse']:.1%}")
    r = simulate(2, "reported-error", n=10)
    print(f"reported-error  reps=2, n=10: RZZ BETTER {r['better']:.1%}")


if __name__ == "__main__":
    main()
