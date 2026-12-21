"""IBM Quantum hardware run for the battery-scheduling QAOA circuits.

Three deliberately separated stages:

  (a) optimize  — simulator-only re-optimization of QAOA parameters for the target
                  instances; saves angles to docs/results/hardware_params.json.
                  No network.
  (b) submit    — rebuilds the tuned circuits, transpiles for the selected backend,
                  and runs ONLY SamplerV2 sampling (no optimization on hardware).
                  Dry-run by default; actually spends QPU only with --yes-spend-qpu.
                  Saves counts + actual QPU seconds to docs/results/hardware_counts.json.
  (c) analysis  — compare exact (statevector) vs ideal-simulated vs hardware
                  distributions (see notebooks/experiment_hardware.ipynb). The
                  helpers live here; the notebook renders them.

Targets: primary T=2 and T=3 (seed 0, reps 1 & 2) — where the scaling sweep showed
real probability concentration, so device noise is measurable against a success
signal. A 22-qubit T=6 case is an OPTIONAL, explicitly labeled stretch sample
(--include-stretch): ideal QAOA already fails there, so hardware-vs-ideal
attribution is impossible.

qiskit-ibm-runtime is imported lazily (only in the submit stage), so stages (a)/(c)
and the tests run without it installed.

CLI:
  python scripts/experiment_hardware.py optimize [--include-stretch]
  python scripts/experiment_hardware.py submit [--backend NAME] [--include-stretch] [--yes-spend-qpu]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from qiskit.circuit.library import QAOAAnsatz

from quantum_solar import (
    Encoding,
    PenaltyWeights,
    QAOASolver,
    build_qubo,
    default_weights,
    dp_solve,
    qubo_to_ising,
    synthetic_instance,
)
from quantum_solar.brute_force import enumerate_bitstrings
from quantum_solar.statevector import assert_matches_qiskit, qaoa_probabilities

# Must match the scaling sweep so the instances are identical.
CAPACITY = 3.0
CHARGE_ENERGY = 1.0
INITIAL_SOC = 1.0
QAOA_SEED = 1234
SHOTS = 4096
N_STARTS = 5
MAXITER = 200

PRIMARY_TARGETS = [
    {"T": 2, "seed": 0, "reps": 1},
    {"T": 2, "seed": 0, "reps": 2},
    {"T": 3, "seed": 0, "reps": 1},
    {"T": 3, "seed": 0, "reps": 2},
]
STRETCH_TARGETS = [{"T": 6, "seed": 0, "reps": 1}]

# SoC-bound encodings a target may name. Stored as a string in the params file so
# the record stays JSON and stage (c) can rebuild the exact circuit that ran.
ENCODINGS = {
    "exact": Encoding.EXACT,
    "checkpoint3": Encoding.checkpoint(3),
}

# Pre-registered in docs/plans/hardware-run-encoding.md: does the slack-free
# encoding reduce *device* degradation, or only simulated gate count? Same
# instance, same optimum, same depth -- the encoding is the only variable.
#
#   alpha = 0.021 for BOTH arms. alpha* = span/penalty = 0.0209 is a property of
#     the problem, not the encoding, so one weight serves both.
#   shots are per-target and unequal ON PURPOSE: TVD's shot-noise floor grows
#     with Hilbert-space dimension, so equal shots would hand the 6-qubit circuit
#     an artificial advantage. 4,096 / 65,536 equalises the floor at ~0.042.
#   mitigated targets are the EXPLORATORY arm and gate nothing.
_SF = {"T": 3, "seed": 0, "reps": 1, "alpha": 0.021}
SLACKFREE_TARGETS = [
    {**_SF, "encoding": "exact", "shots": 65536, "mitigated": False},
    {**_SF, "encoding": "checkpoint3", "shots": 4096, "mitigated": False},
    {**_SF, "encoding": "exact", "shots": 65536, "mitigated": True},
    {**_SF, "encoding": "checkpoint3", "shots": 4096, "mitigated": True},
]

# Pre-registered in docs/plans/hardware-run-encoding-replication.md. Three
# circuits in ONE job so they share a calibration snapshot. exact@default is the
# identical circuit July ran, so it is simultaneously the weight contrast and a
# direct drift probe against July's measured k.
# Order is load-bearing: the PRIMARY comparison is the first-listed pair
# (replicate 1), fixed here so it cannot be chosen after seeing which pair is more
# favorable. Replicate 2 is a VARIANCE ESTIMATE and is never pooled into the gap.
REPLICATION_TARGETS = [
    {"T": 3, "seed": 0, "reps": 1, "encoding": "checkpoint3", "alpha": 0.021, "shots": 4096, "replicate": 1},
    {"T": 3, "seed": 0, "reps": 1, "encoding": "exact", "alpha": 0.021, "shots": 65536, "replicate": 1},
    {"T": 3, "seed": 0, "reps": 1, "encoding": "exact", "alpha": 1.0, "shots": 65536},
    {"T": 3, "seed": 0, "reps": 1, "encoding": "checkpoint3", "alpha": 0.021, "shots": 4096, "replicate": 2},
    {"T": 3, "seed": 0, "reps": 1, "encoding": "exact", "alpha": 0.021, "shots": 65536, "replicate": 2},
]

# Pre-registered in docs/plans/hardware-run-spread.md. Two purposes: a
# properly-powered within-job spread estimate on the cp3 arm (10 replicates -- at 5,
# the RESOLVED verdict is unreachable even at zero device variance), and a
# third independent between-run gap measurement. Order is load-bearing -- the
# PRIMARY gap is replicate 1 of each arm, listed first, fixed before submission.
SPREAD_TARGETS = [
    {"T": 3, "seed": 0, "reps": 1, "encoding": "checkpoint3", "alpha": 0.021, "shots": 4096, "replicate": 1},
    {"T": 3, "seed": 0, "reps": 1, "encoding": "exact", "alpha": 0.021, "shots": 65536, "replicate": 1},
] + [
    {"T": 3, "seed": 0, "reps": 1, "encoding": "checkpoint3", "alpha": 0.021, "shots": 4096, "replicate": r}
    for r in (2, 3, 4, 5, 6, 7, 8, 9, 10)
] + [
    {"T": 3, "seed": 0, "reps": 1, "encoding": "exact", "alpha": 0.021, "shots": 65536, "replicate": 2},
]

# Pre-registered in docs/plans/hardware-run-depth.md. T3/cp3 is the first circuit
# that fits BOTH depths inside the coherence budget, so it is the only candidate
# that can answer H1 -- does depth help, net of noise? T=4 and T=6 were ruled out
# for precisely this reason: a circuit that can only run one depth cannot answer a
# question about depth.
#
#   both depths in ONE job, so they share a calibration snapshot. Between-run
#     variance is bounded by nothing here (n=3), so comparing this reps=2 circuit
#     against July's or August's reps=1 numbers would confound depth with drift.
#     The reps=1 arm is re-run for that reason, not for want of prior measurements.
#   EQUAL shots on both arms, unlike the encoding plans. There the arms differed
#     in qubit count, so the TVD shot-noise floor differed and unequal shots
#     equalised it. Here both arms are the same encoding on the same 6 qubits, so
#     the floor is already identical and unequal shots would introduce the bias
#     that unequal shots exist to remove.
#   alpha = 0.021 on both, matching every prior cp3 arm.
# Order is load-bearing: the PRIMARY comparison is replicate 1 of each depth,
# listed first, fixed here before submission. Replicate 2 of each is a variance
# estimate and is NEVER pooled into the primary comparison.
_DEPTH = {"T": 3, "seed": 0, "encoding": "checkpoint3", "alpha": 0.021, "shots": 4096}
DEPTH_TARGETS = [
    {**_DEPTH, "reps": 1, "replicate": 1},
    {**_DEPTH, "reps": 2, "replicate": 1},
    {**_DEPTH, "reps": 1, "replicate": 2},
    {**_DEPTH, "reps": 2, "replicate": 2},
]

# --- fractional plan: cz against native RZZ, same circuit, same qubits -------------
# Pre-registered in docs/plans/hardware-run-fractional.md. The two circuits are the
# depth plan's own (T3/cp3 at reps 1 and 2, angles from hardware_params_depth.json);
# each is compiled twice, once to cz and once with rzz added, on one layout.
# Order is load-bearing and fixed here: the PRIMARY reps=2 pair first, arms
# interleaved A, B, A, B so drift inside the job falls on both alike, then the
# secondary reps=1 pair the same way.
FRACTIONAL_BASES = ("cz", "cz+rzz")
FRACTIONAL_REPLICATES = {2: 25, 1: 10}     # reps -> replicates per arm


def expand_fractional(records):
    """The 70 submission records, in order, from the depth plan's two circuits."""
    by_reps = {r["reps"]: r for r in records if r.get("replicate", 1) == 1}
    out = []
    for reps, n in FRACTIONAL_REPLICATES.items():
        for replicate in range(1, n + 1):
            for basis in FRACTIONAL_BASES:
                out.append({**by_reps[reps], "basis": basis, "replicate": replicate})
    return out


RESULTS_DIR = Path(__file__).resolve().parent.parent / "docs" / "results"
# hardware_params.json / hardware_counts.json are the provenance record of the
# 2026-07-11 run and are NEVER written by the slackfree plan.
PLANS = {
    "july": {
        "targets": PRIMARY_TARGETS,
        "params": RESULTS_DIR / "hardware_params.json",
        "counts": RESULTS_DIR / "hardware_counts.json",
    },
    "spread": {
        "targets": SPREAD_TARGETS,
        "params": RESULTS_DIR / "hardware_params_spread.json",
        "counts": RESULTS_DIR / "hardware_counts_spread.json",
        "backend": "ibm_fez",
    },
    "replication": {
        "targets": REPLICATION_TARGETS,
        "params": RESULTS_DIR / "hardware_params_replication.json",
        "counts": RESULTS_DIR / "hardware_counts_replication.json",
        "backend": "ibm_fez",
    },
    "depth": {
        "targets": DEPTH_TARGETS,
        "params": RESULTS_DIR / "hardware_params_depth.json",
        "counts": RESULTS_DIR / "hardware_counts_depth.json",
        # Pinned for the same reason as slackfree: the reps=1 arm's prior numbers
        # are ibm_fez numbers and per-device error rates do not transfer across
        # Heron devices. Unavailable => fail, never substitute.
        "backend": "ibm_fez",
    },
    "depth-replication": {
        # Pre-registered in docs/plans/hardware-run-depth-replication.md.
        # **params points at the depth run's own file on purpose.** A replication
        # of a between-run question must fly the IDENTICAL circuits: re-tuning
        # would make new angles a second variable alongside the calibration
        # window, and the whole point is that the window is the only thing that
        # changed. Nothing here calls `optimize`; the guard on that path would
        # refuse to overwrite the file anyway, which is the behavior wanted.
        "targets": DEPTH_TARGETS,
        "params": RESULTS_DIR / "hardware_params_depth.json",
        "counts": RESULTS_DIR / "hardware_counts_depth_replication.json",
        "backend": "ibm_fez",
    },
    "fractional": {
        # params is the depth run's file, read and never written: no new tuning.
        "targets": DEPTH_TARGETS,
        "params": RESULTS_DIR / "hardware_params_depth.json",
        "counts": RESULTS_DIR / "hardware_counts_fractional.json",
        "dryrun": RESULTS_DIR / "hardware_fractional_dryrun.json",
        "circuits": RESULTS_DIR / "hardware_fractional_circuits.qpy",
        "expand": expand_fractional,
        "fractional": True,
        # No earlier run was on this device; it is pinned so the replication flies
        # the same one. Unavailable => fail, never substitute.
        "backend": "ibm_kingston",
    },
    "fractional-replication": {
        # The replication the fractional plan provides for: the same circuits on
        # the same registered qubits, checked against the same dry-run record.
        # It differs in its counts file and in re-sending instead of compiling.
        "targets": DEPTH_TARGETS,
        "params": RESULTS_DIR / "hardware_params_depth.json",
        "counts": RESULTS_DIR / "hardware_counts_fractional_replication.json",
        "dryrun": RESULTS_DIR / "hardware_fractional_dryrun.json",
        "circuits": RESULTS_DIR / "hardware_fractional_circuits.qpy",
        # Re-sends the first job's circuits instead of compiling: at level 3 the
        # compiler follows the calibration, so a recompilation on another day is
        # a different circuit even on the same qubits.
        "resend": True,
        "expand": expand_fractional,
        "fractional": True,
        "backend": "ibm_kingston",
    },
    "slackfree": {
        "targets": SLACKFREE_TARGETS,
        "params": RESULTS_DIR / "hardware_params_slackfree.json",
        "counts": RESULTS_DIR / "hardware_counts_slackfree.json",
        # Pinned in the PLAN, not just at the command line. The quantitative
        # prediction is calibrated on July's ibm_fez circuits and per-device error
        # rates do not transfer across Heron devices, so the baseline holds only
        # if the device is held fixed. Unavailable => fail, never substitute.
        "backend": "ibm_fez",
    },
}
PARAMS_PATH = PLANS["july"]["params"]   # back-compat for stage (c) / the notebook
COUNTS_PATH = PLANS["july"]["counts"]


def target_label(t) -> str:
    """Stable label: encoding, weight, depth, mitigation. Weight is in the label
    because a plan may run the same encoding at two weights as its whole point."""
    enc, alpha = t.get("encoding", "exact"), t.get("alpha", 1.0)
    wtag = "default" if alpha == 1.0 else f"a{alpha:g}"
    tag = "_mit" if t.get("mitigated") else ""
    rep = f"_r{t['replicate']}" if t.get("replicate") else ""
    basis = {"cz": "_cz", "cz+rzz": "_rzz"}.get(t.get("basis"), "")
    return f"T{t['T']}_{enc}_{wtag}_reps{t['reps']}{basis}{rep}{tag}"


# --- shared circuit/instance construction ------------------------------------

def build_from_record(r):
    """``build_target`` for a target/params record, applying per-record defaults."""
    return build_target(r["T"], r["seed"], r["reps"],
                        encoding=r.get("encoding", "exact"), alpha=r.get("alpha", 1.0))


def build_target(T, seed, reps, encoding="exact", alpha=1.0):
    """Rebuild the instance, QUBO, cost Hamiltonian, and (measurement-free) ansatz.

    ``encoding`` names a key of :data:`ENCODINGS`; ``alpha`` scales all three
    penalties. Both default to what the July run used (exact encoding, unscaled
    ``default_weights``), so existing callers are unaffected.
    """
    problem = synthetic_instance(T, seed=seed, capacity=CAPACITY,
                                 charge_energy=CHARGE_ENERGY, initial_soc=INITIAL_SOC)
    base = default_weights(problem)
    weights = base if alpha == 1.0 else PenaltyWeights(
        alpha * base.mutual_exclusion, alpha * base.soc_bounds, alpha * base.terminal)
    qubo = build_qubo(problem, weights, ENCODINGS[encoding])
    hamiltonian, _ = qubo_to_ising(qubo)
    ansatz = QAOAAnsatz(cost_operator=hamiltonian, reps=reps)
    return problem, qubo, ansatz


def qubo_energy_diagonal(qubo):
    """QUBO energies of every basis state (index i -> bit j = qubit j)."""
    X = enumerate_bitstrings(qubo.num_vars).astype(float)
    return np.einsum("bi,ij,bj->b", X, qubo.Q, X) + qubo.offset


def basis_masks(problem, qubo):
    """Boolean masks over basis states (index i -> bit j = qubit j): optimal, feasible."""
    energies = qubo_energy_diagonal(qubo)
    opt_mask = np.isclose(energies, energies.min(), atol=1e-6)
    feas_mask = np.array([problem.is_feasible(x)
                          for x in enumerate_bitstrings(qubo.num_vars)])
    return opt_mask, feas_mask


def exact_distribution(qubo, params, reps):
    """Noiseless statevector probabilities of the tuned circuit (indexed by basis int).

    Computed with the NumPy statevector, NOT `Statevector(QAOAAnsatz(...))`: the
    latter matrix-exponentiates the un-decomposed cost layer and dies with
    MemoryError from m=14 up. That ceiling is *below* this script's own stretch
    target — T=6 is m=22 — so the Qiskit path could not evaluate the targets this
    script defines. See quantum_solar.statevector.

    A constant shift of the cost diagonal is a global phase, so the QUBO energies
    serve directly as the cost diagonal in place of the Ising ones.
    """
    return qaoa_probabilities(qubo_energy_diagonal(qubo), params, reps)


# --- stage (c) analysis helpers ----------------------------------------------

def tv_distance(p, q):
    """Total variation distance between two probability vectors."""
    return 0.5 * float(np.abs(np.asarray(p) - np.asarray(q)).sum())


def counts_to_probs(counts, m):
    """Convert a Qiskit counts dict to a probability vector indexed by basis int."""
    probs = np.zeros(2 ** m)
    total = sum(counts.values())
    for key, n in counts.items():
        probs[int(key.replace(" ", ""), 2)] += n / total
    return probs


def scalar_metrics(probs, opt_mask, feas_mask):
    """Optimal-state mass and feasibility rate of a distribution."""
    probs = np.asarray(probs)
    return {
        "optimal_mass": float(probs[opt_mask].sum()),
        "feasibility": float(probs[feas_mask].sum()),
    }


def ideal_sim_for_record(ansatz, record, *, seed=QAOA_SEED):
    """Ideal-sim counts at the record's OWN shot count.

    Use this, not ``ideal_sim_counts``, whenever a plan uses unequal shots. The
    slack-free plan deliberately runs 4,096 / 65,536 to equalise the TVD
    shot-noise floor across dimensions; sampling the reference at the module
    default instead would leave the reference carrying a 4,096-shot floor while
    the hardware side carries a 65,536-shot one, re-inflating exactly the
    asymmetry the unequal shots exist to remove. (Observed: it put the 10-qubit
    circuit's floor at 0.164 instead of 0.043 and inflated its TVD by 35%.)
    """
    return ideal_sim_counts(ansatz, record["params"],
                            shots=int(record.get("shots", SHOTS)), seed=seed)


def ideal_sim_counts(ansatz, params, *, shots=SHOTS, seed=QAOA_SEED):
    """Aer SamplerV2 counts for the tuned circuit (shot noise, no device noise)."""
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_aer import AerSimulator
    from qiskit_aer.primitives import SamplerV2

    qc = ansatz.assign_parameters(list(params))
    qc.measure_all()
    backend = AerSimulator(seed_simulator=seed)
    isa = generate_preset_pass_manager(optimization_level=1, backend=backend).run(qc)
    sampler = SamplerV2(options={"backend_options": {"seed_simulator": seed}})
    return sampler.run([(isa,)], shots=shots).result()[0].data.meas.get_counts()


# --- stage (a): simulator re-optimization ------------------------------------

def validate_statevector(t=2, seed=0, reps_values=(1, 2)):
    """Cross-check the NumPy statevector against Qiskit's, and raise if it drifts.

    Runs at T=2 (m=6), where the Qiskit reference is still cheap; the NumPy path
    is size-independent in its logic, so agreement here validates it at every
    target size. Gates the reported ideal metrics rather than annotating them.
    """
    _, qubo, _ = build_target(t, seed, max(reps_values))
    hamiltonian, _ = qubo_to_ising(qubo)
    rng = np.random.default_rng(0)
    worst = max(assert_matches_qiskit(hamiltonian, rng.uniform(0.0, np.pi, 2 * r), r)
                for r in reps_values)
    print(f"statevector self-check: NumPy vs Qiskit agree to {worst:.1e}", flush=True)


def _tune_on_feasible_mass(problem, qubo, reps, *, n_starts, shots, seed, maxiter):
    """Leg 3's rule: keep the restart with the most feasible mass, not the lowest <H>.

    The pool is **one** ``QAOASolver`` run's restarts, i.e. exactly the candidates
    the default rule chose between. That matters: an earlier version of this drew
    n_starts *independent* single-start solves instead, which is a different and
    worse pool, and it made the head-to-head against lowest-<H> incomparable
    because the two rules were then ranking different candidate sets.

    Mass is the exact (noiseless) statevector feasible mass, the same quantity
    ``rules()`` in ``scripts/selection_rule_study.py`` calls ``feasible_mass``.
    ``max`` returns the first maximal element, so ties break to the earliest
    restart, as the plan states.
    """
    result = QAOASolver(reps=reps, n_starts=n_starts, shots=shots, seed=seed,
                        maxiter=maxiter).solve(problem, qubo)
    opt_mask, feas_mask = basis_masks(problem, qubo)
    energies = np.array([qubo.energy(x) for x in enumerate_bitstrings(qubo.num_vars)])
    pool = []
    for i, (params, _fun) in enumerate(result.restarts):
        probs = exact_distribution(qubo, params, reps)
        metrics = scalar_metrics(probs, opt_mask, feas_mask)
        pool.append({
            "restart": i,
            "params": params,
            "H": float(np.dot(probs, energies)),
            "optimal_mass": metrics["optimal_mass"],
            "feasible_mass": metrics["feasibility"],
        })
    best = max(pool, key=lambda c: c["feasible_mass"])
    return best["params"], pool


def optimize_params(targets, *, seed=QAOA_SEED, n_starts=N_STARTS, shots=SHOTS,
                    maxiter=MAXITER, select="lowest_H"):
    """Re-optimize QAOA angles on the simulator; return one record per target.

    Reference metrics (ideal_opt_mass, ideal_feasibility) are the EXACT statevector
    values of the tuned circuit — the same 'exact' distribution stage (c) uses.
    """
    validate_statevector()
    records = []
    tuned = {}  # (T, seed, reps, encoding, alpha) -> params; mitigation arms reuse
    candidates = {}  # same key -> the full restart pool, when selecting on mass
    for tgt in targets:
        T, s, reps = tgt["T"], tgt["seed"], tgt["reps"]
        encoding, alpha = tgt.get("encoding", "exact"), tgt.get("alpha", 1.0)
        problem, qubo, _ = build_target(T, s, reps, encoding=encoding, alpha=alpha)
        key = (T, s, reps, encoding, alpha)
        if key not in tuned:
            # Mitigation is a sampling-time option, not a circuit change, so a
            # mitigated target reuses its unmitigated twin's angles rather than
            # re-tuning to a different local optimum and confounding the pair.
            if select == "feasible_mass":
                tuned[key], candidates[key] = _tune_on_feasible_mass(
                    problem, qubo, reps, n_starts=n_starts, shots=shots,
                    seed=seed, maxiter=maxiter)
            else:
                result = QAOASolver(reps=reps, n_starts=n_starts, shots=shots, seed=seed,
                                    maxiter=maxiter).solve(problem, qubo)
                tuned[key] = [float(x) for x in result.optimal_params]
        params = tuned[key]

        probs = exact_distribution(qubo, params, reps)
        opt_mask, feas_mask = basis_masks(problem, qubo)
        metrics = scalar_metrics(probs, opt_mask, feas_mask)
        records.append({
            "T": T, "seed": s, "reps": reps, "m": qubo.num_vars,
            "encoding": encoding, "alpha": alpha,
            "shots": int(tgt.get("shots", shots)),
            # Recorded because it is not a free knob: the reps=2 landscape is
            # multi-modal (15 basins at alpha* against 1 at reps=1), so a restart
            # budget that is ample for the shallow arm can under-tune the deep one.
            # A params file that does not say how hard it looked is not provenance.
            "n_starts": int(n_starts),
            # Which rule picked these angles, and (when it was not the default)
            # every candidate it chose between. Leg 3 says the two rules disagree
            # exactly where the decision is made, so a record that keeps only the
            # winner cannot show whether they disagreed here.
            "selection": select,
            "candidates": candidates.get(key),
            "mitigated": bool(tgt.get("mitigated", False)),
            "replicate": tgt.get("replicate"),
            "params": params,
            "dp_cost": float(dp_solve(problem).true_energy),
            "ideal_opt_mass": metrics["optimal_mass"],
            "ideal_feasibility": metrics["feasibility"],
            "stretch": bool(tgt.get("stretch", False)),
        })
    return records


def run_optimize(include_stretch=False, plan="july", overwrite=False,
                 n_starts=N_STARTS, select="lowest_H"):
    cfg = PLANS[plan]
    params_path = cfg["params"]
    # Refuse to clobber ANY existing params file, not just the July one. Tuned
    # angles are the provenance record of what a run actually executed; if the
    # file is gone, the counts beside it can no longer be reproduced. The guard
    # is on existence, deliberately, so it cannot be defeated by pointing a new
    # plan at the wrong filename.
    if params_path.exists() and not overwrite:
        raise SystemExit(
            f"refusing to overwrite {params_path} — it is the provenance record "
            f"for a run that already happened. Move or delete it deliberately, or "
            f"pass --overwrite if you are certain."
        )
    targets = list(cfg["targets"])
    if include_stretch:
        targets += [dict(t, stretch=True) for t in STRETCH_TARGETS]
    records = optimize_params(targets, n_starts=n_starts, select=select)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    params_path.write_text(json.dumps(records, indent=2))
    for r in records:
        print(f"{target_label(r):<24} m={r['m']} "
              f"ideal_opt_mass={r['ideal_opt_mass']:.4f} "
              f"ideal_feasibility={r['ideal_feasibility']:.4f}", flush=True)
    print(f"wrote {len(records)} records -> {params_path}", flush=True)


# --- stage (b): submit (sampling only; QPU-gated) ----------------------------

def _coarse_qpu_seconds(n_circuits, shots, depths):
    """Deliberately coarse order-of-magnitude estimate — NOT a quote.

    Actual QPU seconds are recorded post-run from job metadata. ``shots`` may be
    a scalar or a per-circuit sequence; the slack-free plan uses unequal shots by
    design, so a single figure would misestimate it badly.
    """
    if np.isscalar(shots):
        shots = [shots] * n_circuits
    if len(depths) != n_circuits or len(shots) != n_circuits:
        raise ValueError("shots/depths must align with n_circuits")
    return float(sum(2.0 + sh * d * 2e-6 for sh, d in zip(shots, depths)))


def _calibration_snapshot(backend):
    """Median 2-qubit and readout error at submission time.

    Pinning the device removes inter-device variation but NOT temporal drift, and
    the prediction bands were measured on one device on one day. Recording this
    makes drift measurable after the fact instead of merely acknowledged.
    """
    try:
        props = backend.properties()
        if props is None:
            return None
        two_q = [g.parameters[0].value for g in props.gates
                 if len(g.qubits) == 2 and g.parameters
                 and g.parameters[0].name == "gate_error"]
        readout = [props.readout_error(q) for q in range(backend.num_qubits)]
        return {
            "median_2q_gate_error": float(np.median(two_q)) if two_q else None,
            "median_readout_error": float(np.median(readout)) if readout else None,
            "last_update_date": str(getattr(props, "last_update_date", None)),
        }
    except Exception as exc:  # never block a run on a diagnostic
        return {"error": repr(exc)}


def _select_backend(service, min_num_qubits):
    """Least-busy operational Heron device with enough qubits; fall back to any.

    Prefers IBM Heron-family processors; if none is available, falls back to the
    least-busy operational (non-simulator) backend with enough qubits so backend
    selection never hard-fails.
    """
    def is_heron(b):
        try:
            return b.configuration().processor_type.get("family") == "Heron"
        except Exception:
            return False

    try:
        return service.least_busy(operational=True, simulator=False,
                                  min_num_qubits=min_num_qubits, filters=is_heron)
    except Exception:
        return service.least_busy(operational=True, simulator=False,
                                  min_num_qubits=min_num_qubits)


def settled_qpu_seconds(job, *, wait=120.0, poll=5.0):
    """Billed QPU seconds once IBM has posted them, or None if it never does.

    ``job.usage()`` answers 0 for a short while after a job finishes, before the
    charge is posted; the fractional run recorded 0.0 for a 79-second job that
    way. The usage block of the job's metrics carries a status, so this waits for
    ``complete`` and returns None, never a zero, if that does not arrive.
    """
    deadline = time.monotonic() + wait
    while True:
        try:
            usage = job.metrics().get("usage", {})
            if usage.get("status") == "complete":
                return float(usage["qpu_charge_time_seconds"])
        except Exception:  # never lose a finished run to a diagnostic
            pass
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll)


def run_refresh_usage(plan):
    """Rewrite a counts file's QPU seconds from IBM's job record. Spends nothing.

    Retrieves each recorded job again and refuses unless its counts are identical
    to the committed ones, so the only field this can change is the usage.
    """
    from qiskit_ibm_runtime import QiskitRuntimeService

    path = PLANS[plan]["counts"]
    out = json.loads(path.read_text())
    service = QiskitRuntimeService()
    fresh, total = [], 0.0
    for job_id in out["job_ids"]:
        job = service.job(job_id)
        fresh += [pub.data.meas.get_counts() for pub in job.result()]
        used = settled_qpu_seconds(job)
        if used is None:
            raise SystemExit(f"REFUSING: IBM has not posted usage for {job_id}.")
        total += used
    # One job per mitigation setting, unmitigated first: the order run_submit used.
    order = sorted(range(len(out["results"])), key=lambda i: out["results"][i]["mitigated"])
    recorded = [out["results"][i]["counts"] for i in order]
    if fresh != recorded:
        raise SystemExit(f"REFUSING: {path.name} does not match a fresh retrieval of "
                         f"{out['job_ids']}; nothing written.")
    print(f"{len(fresh)} circuits identical to a fresh retrieval of {out['job_ids']}")
    print(f"actual QPU seconds: {out['actual_qpu_seconds']} -> {total}")
    out["actual_qpu_seconds"] = total
    path.write_text(json.dumps(out, indent=2))


_FRACTIONAL_KEEP = ("cz", "rz", "sx", "x", "id", "delay", "measure", "reset")


def _two_qubit_infidelity(circuit, target):
    """1 - product of (1 - reported error) over the circuit's two-qubit gates."""
    errors = [target[i.operation.name][tuple(circuit.find_bit(q).index for q in i.qubits)].error
              for i in circuit.data if i.operation.num_qubits == 2]
    return 1.0 - float(np.prod([1.0 - e for e in errors]))


_REGISTERED_FIELDS = ("reps", "basis", "two_qubit_gates", "rzz", "cz", "depth")


def fractional_mismatches(layout, summary, registered):
    """Where the day's compilation differs from the registered dry-run record.

    Compares the layout and, per arm, the gate counts and depth. The reported
    infidelity is left out on purpose: it moves with every calibration and is not
    part of what was registered. An empty list means the circuits are the
    registered ones.
    """
    problems = []
    if list(layout) != list(registered["layout"]):
        problems.append(f"layout {list(layout)} != registered {registered['layout']}")
    want = {(a["reps"], a["basis"]): a for a in registered["arms"]}
    got = {(a["reps"], a["basis"]): a for a in summary}
    if set(got) != set(want):
        problems.append(f"arms {sorted(got)} != registered {sorted(want)}")
    for key in sorted(set(got) & set(want)):
        for field in _REGISTERED_FIELDS:
            if got[key][field] != want[key][field]:
                problems.append(f"reps={key[0]} {key[1]}: {field} {got[key][field]} "
                                f"!= registered {want[key][field]}")
    return problems


def circuit_summary(circuit) -> dict:
    """Gate counts, depth and the physical qubits one compiled circuit touches.

    The qubits are a sorted set, not a layout: a circuit fetched back from a job
    carries no layout, and routing leaves each logical qubit somewhere else among
    the same six by the time it is measured.
    """
    ops = circuit.count_ops()
    qubits = {circuit.find_bit(q).index for inst in circuit.data
              if inst.operation.name != "barrier" for q in inst.qubits}
    return {"two_qubit_gates": circuit.num_nonlocal_gates(), "rzz": int(ops.get("rzz", 0)),
            "cz": int(ops.get("cz", 0)), "depth": circuit.depth(),
            "qubits": sorted(qubits)}


def saved_circuit_mismatches(circuits, records, registered):
    """Where saved circuits differ from the registered record, in submission order."""
    if len(circuits) != len(records):
        return [f"{len(circuits)} saved circuits for {len(records)} records"]
    want = {(a["reps"], a["basis"]): a for a in registered["arms"]}
    problems = []
    for i, (circuit, record) in enumerate(zip(circuits, records)):
        got, arm = circuit_summary(circuit), want[record["reps"], record["basis"]]
        if got["qubits"] != sorted(registered["layout"]):
            problems.append(f"circuit {i}: qubits {got['qubits']}")
        for field in ("two_qubit_gates", "rzz", "cz", "depth"):
            if got[field] != arm[field]:
                problems.append(f"circuit {i} (reps={record['reps']} {record['basis']}): "
                                f"{field} {got[field]} != registered {arm[field]}")
    return problems


def load_circuits(path):
    from qiskit import qpy
    with open(path, "rb") as handle:
        return qpy.load(handle)


def save_circuits(circuits, path):
    from qiskit import qpy
    with open(path, "wb") as handle:
        qpy.dump(list(circuits), handle)


def compile_fractional(records, backend, layout=None, circuit=None):
    """Compile each (reps, basis) once, all on one layout.

    ``layout`` is the registered six qubits; ``None`` lets the compiler choose on
    the reps=1 cz arm, which is how the dry-run record was first made. ``circuit``,
    a measured logical circuit, is compiled in place of the one each record builds:
    the cross-vendor plan's rounded arm goes through these same settings that way.

    The arms of a pair differ in the two-qubit basis and nothing else: arm B's
    target is arm A's plus ``rzz``. Enabling fractional gates also offers
    ``rx(theta)``, which is left out of both. ``FoldRzzAngle`` is applied by hand
    because a custom Target bypasses the runtime's own translation plugin, and
    unfolded the compiler emits negative RZZ angles that the device rejects.
    """
    from qiskit.transpiler import PassManager, Target
    from qiskit.transpiler.passes import Optimize1qGatesDecomposition
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_ibm_runtime.transpiler.passes import FoldRzzAngle

    full = backend.target

    def restricted(names):
        target = Target(num_qubits=full.num_qubits, dt=full.dt)
        for name in names:
            target.add_instruction(full.operation_from_name(name), dict(full[name]), name=name)
        return target

    targets = {"cz": restricted(_FRACTIONAL_KEEP),
               "cz+rzz": restricted(_FRACTIONAL_KEEP + ("rzz",))}
    compiled = {}
    keys = sorted({(r["reps"], r["basis"]) for r in records},
                  key=lambda k: (k[0], FRACTIONAL_BASES.index(k[1])))   # reps=1 cz first
    for reps, basis in keys:
        record = next(r for r in records if (r["reps"], r["basis"]) == (reps, basis))
        if circuit is None:
            _, _, ansatz = build_from_record(record)
            qc = ansatz.assign_parameters(record["params"])
            qc.measure_all()
        else:
            qc = circuit
        isa = generate_preset_pass_manager(
            optimization_level=3, target=targets[basis], seed_transpiler=QAOA_SEED,
            initial_layout=layout).run(qc)
        if layout is None:
            layout = isa.layout.initial_index_layout(filter_ancillas=True)
        if basis == "cz+rzz":
            kept = isa.layout
            isa = PassManager([FoldRzzAngle(),
                               Optimize1qGatesDecomposition(target=targets[basis])]).run(isa)
            isa._layout = kept
            angles = [float(i.operation.params[0]) for i in isa.data
                      if i.operation.name == "rzz"]
            if not all(0.0 <= a <= np.pi / 2 + 1e-9 for a in angles):
                raise SystemExit("an RZZ angle is outside [0, pi/2] after folding; not submitting")
        if isa.layout.initial_index_layout(filter_ancillas=True) != layout:
            raise SystemExit(f"reps={reps} {basis} did not keep the pinned layout; not submitting")
        compiled[reps, basis] = isa
    summary = [{"reps": reps, "basis": basis,
                "two_qubit_gates": c.num_nonlocal_gates(),
                "rzz": int(c.count_ops().get("rzz", 0)), "cz": int(c.count_ops().get("cz", 0)),
                "depth": c.depth(),
                "two_qubit_infidelity": _two_qubit_infidelity(c, full)}
               for (reps, basis), c in compiled.items()]
    return compiled, layout, summary


def run_submit(*, backend_name=None, include_stretch=False, yes_spend_qpu=False,
               shots=SHOTS, plan="july"):
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

    cfg = PLANS[plan]
    params_path, counts_path = cfg["params"], cfg["counts"]
    if not params_path.exists():
        raise SystemExit(f"{params_path} not found — run `optimize --plan {plan}` first")
    records = json.loads(params_path.read_text())
    if not include_stretch:
        records = [r for r in records if not r.get("stretch")]
    elif not any(r.get("stretch") for r in records):
        print("WARNING: --include-stretch requested but the params file has no "
              "stretch record; run `optimize --include-stretch` first.", flush=True)
    if not records:
        raise SystemExit("no targets to submit (run `optimize` first)")
    if cfg.get("expand"):
        records = cfg["expand"](records)

    # Bare service: saved default account in ~/.qiskit. No legacy channel.
    service = QiskitRuntimeService()
    max_m = max(r["m"] for r in records)
    pinned = cfg.get("backend")
    if backend_name and pinned and backend_name != pinned:
        print(f"WARNING: --backend {backend_name} overrides the plan's pinned "
              f"{pinned}. The prediction is calibrated on {pinned}; per-device "
              f"error rates do not transfer across Heron devices.", flush=True)
    chosen = backend_name or pinned
    if chosen:
        # Deliberately no fallback: a silent substitution would break exactly the
        # calibration assumption the pin exists to protect.
        try:
            backend = (service.backend(chosen, use_fractional_gates=True)
                       if cfg.get("fractional") else service.backend(chosen))
        except Exception as exc:
            raise SystemExit(
                f"pinned backend {chosen!r} is unavailable ({exc}). This plan does "
                f"not substitute another device — its prediction is calibrated on "
                f"{chosen}. Wait for it, or amend the plan deliberately."
            ) from exc
        if not backend.status().operational:
            raise SystemExit(f"pinned backend {chosen!r} is not operational; not substituting.")
    else:
        backend = _select_backend(service, max_m)
    # optimization_level=3, not 1: on identical circuits this cuts transpiled
    # 2-qubit gates 8-18% (July's four circuits: 37/77/124/290 -> 33/71/109/237)
    # at no cost. Device-noise TVD tracks 2-qubit gate count monotonically (July:
    # 0.119/0.203/0.383/0.459), so fewer gates is strictly better here.
    pass_manager = generate_preset_pass_manager(optimization_level=3, backend=backend,
                                                seed_transpiler=QAOA_SEED)

    # Transpile once per distinct CIRCUIT and reuse. Mitigation is a sampler
    # option, not a circuit change, so a mitigated target must run the identical
    # transpiled circuit as its unmitigated twin -- otherwise routing
    # stochasticity is folded into the mitigation comparison. (Observed: the same
    # circuit transpiled to 113 and 98 two-qubit gates on consecutive calls.)
    transpiled = {}
    circuits, labels, shot_counts = [], [], []
    fractional_summary = fractional_layout = None
    resent = None
    if cfg.get("resend"):
        registered = json.loads(cfg["dryrun"].read_text())
        resent = load_circuits(cfg["circuits"])
        problems = saved_circuit_mismatches(resent, records, registered)
        if problems:
            raise SystemExit("REFUSING: the saved circuits are not the registered ones:\n  "
                             + "\n  ".join(problems[:12]))
        fractional_layout = registered["layout"]
        print(f"re-sending {len(resent)} saved circuits from {cfg['circuits'].name}; "
              f"nothing is compiled")
    elif cfg.get("fractional"):
        # The qubits are the registered ones, never chosen again on the day: the
        # compiler's choice follows the calibration, and a different six would be
        # a different experiment from the one the plan describes.
        registered = (json.loads(cfg["dryrun"].read_text())
                      if cfg["dryrun"].exists() else None)
        by_arm, fractional_layout, fractional_summary = compile_fractional(
            records, backend, layout=registered and registered["layout"])
        if registered is not None:
            problems = fractional_mismatches(fractional_layout, fractional_summary, registered)
            if problems:
                raise SystemExit(
                    "REFUSING: today's compilation is not the registered one "
                    f"({cfg['dryrun'].name}):\n  " + "\n  ".join(problems))
        for r in records:
            key = (r["T"], r["seed"], r["reps"], r.get("encoding", "exact"),
                   r.get("alpha", 1.0), r["basis"])
            transpiled[key] = by_arm[r["reps"], r["basis"]]
    for position, r in enumerate(records):
        if resent is not None:
            circuits.append(resent[position])
            labels.append(target_label(r))
            shot_counts.append(int(r.get("shots", shots)))
            continue
        key = (r["T"], r["seed"], r["reps"], r.get("encoding", "exact"), r.get("alpha", 1.0))
        if cfg.get("fractional"):
            key += (r["basis"],)
        if key not in transpiled:
            _, _, ansatz = build_from_record(r)
            qc = ansatz.assign_parameters(r["params"])
            qc.measure_all()
            transpiled[key] = pass_manager.run(qc)
        circuits.append(transpiled[key])
        labels.append(target_label(r))
        shot_counts.append(int(r.get("shots", shots)))

    depths = [c.depth() for c in circuits]
    two_qubit_gates = [c.num_nonlocal_gates() for c in circuits]
    # Mitigation is a Sampler-level option, not per-PUB, so each setting is its
    # own job. The exploratory arm therefore never shares a job with the primary.
    groups = sorted({bool(r.get("mitigated", False)) for r in records})

    print("=== pre-submission summary ===")
    print(f"plan            : {plan}")
    print(f"backend         : {backend.name}"
          + ("  (PINNED by plan)" if cfg.get("backend") == backend.name else ""))
    print(f"jobs            : {len(groups)}"
          + ("  (unmitigated / mitigated)" if len(groups) > 1 else ""))
    print(f"circuits        : {len(circuits)}")
    print(f"{'label':<24} {'m':>3} {'shots':>7} {'2Q':>5} {'depth':>6} {'mitigated':>10}")
    for r, lab, sh, g2, d in zip(records, labels, shot_counts, two_qubit_gates, depths):
        print(f"{lab:<24} {r['m']:>3} {sh:>7} {g2:>5} {d:>6} "
              f"{str(bool(r.get('mitigated', False))):>10}")
    print(f"est. QPU seconds: ~{_coarse_qpu_seconds(len(circuits), shot_counts, depths):.1f}"
          f"  (COARSE)")

    if fractional_summary is not None:
        print(f"layout          : {fractional_layout}")
        dryrun_path = cfg["dryrun"]
        if not dryrun_path.exists():
            # Written once and never overwritten: the plan's power figures are
            # computed from these reported errors, which change with every
            # calibration, so a later dry run must not move them.
            dryrun_path.write_text(json.dumps({
                "plan": plan, "backend": backend.name,
                "date": time.strftime("%Y-%m-%d", time.gmtime()),
                "layout": fractional_layout,
                "coarse_qpu_seconds": _coarse_qpu_seconds(len(circuits), shot_counts, depths),
                "arms": fractional_summary,
            }, indent=2) + "\n")
            # The compiled circuits go with the record: gate counts alone cannot
            # rebuild them once the device recalibrates.
            save_circuits(circuits, cfg["circuits"])
            print(f"wrote dry-run record -> {dryrun_path} and circuits -> {cfg['circuits']}")

    if cfg.get("fractional") and registered is None and yes_spend_qpu:
        raise SystemExit("REFUSING: no registered dry-run record existed before this "
                         "call, so there was nothing to check the circuits against.")
    if not yes_spend_qpu:
        print("DRY RUN — no QPU spent. Pass --yes-spend-qpu to submit.", flush=True)
        return
    # Same guard as the params file: counts are the provenance record of a run
    # that spent QPU and cannot be regenerated. Refuse rather than clobber.
    if counts_path.exists():
        raise SystemExit(
            f"refusing to overwrite {counts_path} — it is the record of a run that "
            f"already spent QPU and cannot be reproduced. Move or delete it deliberately."
        )

    results, job_ids, actual = [None] * len(records), [], 0.0
    for mitigated in groups:
        idx = [i for i, r in enumerate(records) if bool(r.get("mitigated", False)) is mitigated]
        sampler = SamplerV2(mode=backend)
        if mitigated:
            sampler.options.dynamical_decoupling.enable = True
            sampler.options.dynamical_decoupling.sequence_type = "XY4"
            sampler.options.twirling.enable_measure = True
        job = sampler.run([(circuits[i], None, shot_counts[i]) for i in idx])
        print(f"submitted job {job.job_id()} (mitigated={mitigated}) to {backend.name}; "
              f"waiting...", flush=True)
        res = job.result()
        job_ids.append(job.job_id())
        for slot, i in enumerate(idx):
            results[i] = res[slot].data.meas.get_counts()
        used = settled_qpu_seconds(job)
        actual = None if used is None or actual is None else actual + used

    out = {
        "plan": plan,
        "backend": backend.name,
        "backend_calibration": _calibration_snapshot(backend),
        "job_ids": job_ids,
        "actual_qpu_seconds": actual,
        **({"layout": fractional_layout} if fractional_layout is not None else {}),
        "results": [
            {**{k: records[i][k] for k in ("T", "seed", "reps", "m") if k in records[i]},
             "label": labels[i],
             "encoding": records[i].get("encoding", "exact"),
             "alpha": records[i].get("alpha", 1.0),
             "mitigated": bool(records[i].get("mitigated", False)),
             **({"basis": records[i]["basis"], "replicate": records[i]["replicate"]}
                if "basis" in records[i] else {}),
             "shots": shot_counts[i],
             "two_qubit_gates": two_qubit_gates[i],
             "depth": depths[i],
             "counts": results[i]}
            for i in range(len(records))
        ],
    }
    counts_path.write_text(json.dumps(out, indent=2))
    print(f"actual QPU seconds: {actual}; wrote -> {counts_path}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)

    p_opt = sub.add_parser("optimize", help="stage (a): simulator re-optimization")
    p_opt.add_argument("--include-stretch", action="store_true")
    p_opt.add_argument("--plan", default="july", choices=sorted(PLANS))
    p_opt.add_argument("--overwrite", action="store_true",
                       help="allow clobbering an existing params file (provenance record)")
    p_opt.add_argument("--n-starts", type=int, default=N_STARTS,
                       help=f"multi-start budget per tuning (default {N_STARTS})")
    p_opt.add_argument("--select", default="lowest_H",
                       choices=("lowest_H", "feasible_mass"),
                       help="restart selection rule (default lowest_H, QAOASolver's own)")

    p_sub = sub.add_parser("submit", help="stage (b): sample on hardware (QPU-gated)")
    p_sub.add_argument("--backend", default=None)
    p_sub.add_argument("--include-stretch", action="store_true")
    p_sub.add_argument("--yes-spend-qpu", action="store_true")
    p_sub.add_argument("--plan", default="july", choices=sorted(PLANS))

    p_use = sub.add_parser("refresh-usage",
                           help="rewrite a counts file's QPU seconds from IBM's job record")
    p_use.add_argument("--plan", required=True, choices=sorted(PLANS))

    args = parser.parse_args()
    if args.stage == "refresh-usage":
        return run_refresh_usage(args.plan)
    if args.stage == "optimize":
        run_optimize(include_stretch=args.include_stretch, plan=args.plan,
                     overwrite=args.overwrite, n_starts=args.n_starts,
                     select=args.select)
    elif args.stage == "submit":
        run_submit(backend_name=args.backend, include_stretch=args.include_stretch,
                   yes_spend_qpu=args.yes_spend_qpu, plan=args.plan)


if __name__ == "__main__":
    main()
