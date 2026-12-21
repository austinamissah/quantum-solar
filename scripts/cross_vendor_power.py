"""Power of the cross-vendor plan's two rules, by simulation. No QPU, no network, no money.

Backs the figures in ``docs/plans/hardware-run-cross-vendor.md``. The model is the
fractional plan's: a replicate is the ideal distribution mixed with uniform at a
noise fraction ``eps``, sampled at the plan's shot count, with the per-replicate
device jitter measured on ``ibm_fez``. Seeded, so every figure is reproducible.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiment_hardware as eh  # noqa: E402
import hardware_fractional_power as fractional  # noqa: E402
from hardware_fractional_analysis import welch_interval  # noqa: E402

SEED = 20261221
TRIALS = 20000
SHOTS = 998          # per replicate, on every machine
#: IonQ debiases by default at 500 shots or more and offers no switch here, so each IonQ
#: replicate is two tasks of 499 shots, pooled. Every other replicate is one task.
TASKS_PER_REPLICATE = {"IonQ Forte-1": 2}
REPLICATES = {"ibm_kingston": 10, "IQM Emerald": 10, "Rigetti Cepheus-1-108Q": 10,
              "AQT IBEX Q1": 10, "IonQ Forte-1": 5}
#: Open Quantum Public list, read 2026-12-20: dollars per task and per shot.
PER_TASK = 0.18
PER_SHOT = {"ibm_kingston": 0.0, "IQM Emerald": 0.00096, "Rigetti Cepheus-1-108Q": 0.000255,
            "AQT IBEX Q1": 0.0141, "IonQ Forte-1": 0.048}
SECOND_DAY = ("ibm_kingston", "IQM Emerald", "Rigetti Cepheus-1-108Q")
CAP = 500.0
PAIR_LEVEL = 1 - 0.05 / 4
#: The amendment of 2026-12-20 adds a fifth comparison against IBM.
AMENDED_PAIR_LEVEL = 1 - 0.05 / 5      # four comparisons against ibm_kingston
DEVICE_SD = fractional.DEVICE_SD
IDEAL = fractional.ideal(1)
UNIFORM = np.full(IDEAL.size, 1.0 / IDEAL.size)


def replicates(rng, eps, n, shots=SHOTS, trials=TRIALS):
    """Normalized TVD of ``trials`` simulated runs of ``n`` replicates."""
    e = np.clip(eps + rng.normal(0.0, DEVICE_SD, size=(trials, n)), 0.0, 1.0)[..., None]
    p = (1 - e) * IDEAL + e * UNIFORM
    counts = rng.multinomial(shots, p.reshape(-1, IDEAL.size)).reshape(trials, n, -1)
    return 0.5 * np.abs(counts / shots - IDEAL).sum(-1) / eh.tv_distance(IDEAL, UNIFORM)


def floor(shots=SHOTS, seed=SEED, ideal=None) -> tuple[float, float]:
    """(mean, sd per replicate) of normalized TVD for a perfect machine.

    ``ideal`` is the registered circuit's distribution unless another is given: the
    amendment's rounded circuit has its own.
    """
    ideal = IDEAL if ideal is None else np.asarray(ideal)
    rng = np.random.default_rng(seed)
    p = np.broadcast_to(ideal, (200000, ideal.size))
    x = 0.5 * np.abs(rng.multinomial(shots, p) / shots - ideal).sum(-1) / eh.tv_distance(ideal, UNIFORM)
    return float(x.mean()), float(x.std(ddof=1))


def power_above_floor(eps, n, shots=SHOTS, seed=SEED) -> float:
    """How often the 95% t interval lies wholly above the perfect-machine value."""
    x = replicates(np.random.default_rng(seed), eps, n, shots)
    low = x.mean(1) - stats.t.ppf(0.975, n - 1) * x.std(1, ddof=1) / np.sqrt(n)
    return float(np.mean(low > floor(shots, seed)[0]))


def power_pair(eps, n, eps_ibm, n_ibm, *, level=PAIR_LEVEL, shots=SHOTS, seed=SEED) -> float:
    """How often a machine's Welch interval against ibm_kingston excludes zero."""
    rng = np.random.default_rng(seed)
    _, low, high = welch_interval(replicates(rng, eps, n, shots),
                                  replicates(rng, eps_ibm, n_ibm, shots), level=level)
    return float(np.mean((low > 0) | (high < 0)))


def cost(machine, replicates_=None, shots=SHOTS) -> float:
    if PER_SHOT[machine] == 0.0:
        return 0.0
    n = REPLICATES[machine] if replicates_ is None else replicates_
    tasks = TASKS_PER_REPLICATE.get(machine, 1)
    return round(n * (tasks * PER_TASK + shots * PER_SHOT[machine]), 2)


def total_cost() -> float:
    return round(sum(cost(m) for m in REPLICATES) + sum(cost(m) for m in SECOND_DAY), 2)


def reported_error_estimate(two_qubit_error: float, gates: float, readout_error: float,
                            qubits: int = 6) -> float:
    """The fractional plan's reported-error estimate, with readout: an expected ε.

    1 - (1 - e2)^g (1 - er)^n: the chance that at least one of ``gates`` two-qubit
    gates or one of ``qubits`` readouts fails, every failure taken as uniform noise.
    The plan's 0.05 threshold is a difference in this number.
    """
    return 1.0 - (1.0 - two_qubit_error) ** gates * (1.0 - readout_error) ** qubits


def main() -> None:
    mean, sd = floor()
    print(f"perfect machine at {SHOTS} shots: {mean:.4f} (sd {sd:.4f} a replicate)")
    for n in (10, 5):
        print(f"above floor, n={n}: " + ", ".join(
            f"eps {e}: {power_above_floor(e, n):.1%}" for e in (0.0, 0.10, 0.15)))
    for label, n in (("ten replicates", 10), ("IonQ, five", 5)):
        print(f"against IBM at eps 0.20, {label}, eps 0.10: "
              f"{power_pair(0.10, n, 0.20, 10):.1%} at 98.75%, "
              f"{power_pair(0.10, n, 0.20, 10, level=0.995):.1%} at 99.5%; "
              f"no difference: {power_pair(0.20, n, 0.20, 10):.1%}")
    print(f"IonQ as 10 x {SHOTS // 2} shots, IBM 10 x {SHOTS // 2}: "
          f"{power_pair(0.10, 10, 0.20, 10, shots=SHOTS // 2):.1%}")
    for m in REPLICATES:
        print(f"{m:<24} {REPLICATES[m]:>2} x {SHOTS}: ${cost(m):.2f}")
    print(f"total with the second day ({', '.join(SECOND_DAY)}): ${total_cost():.2f} of ${CAP:.0f}")


if __name__ == "__main__":
    main()
