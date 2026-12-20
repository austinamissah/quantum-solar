# Pre-registration: does compiling to native RZZ lower device degradation? (T3/cp3)

**Status: DRAFT, not registered.** Nothing has been submitted. The circuit numbers are
from a dry run against `ibm_kingston` on 2026-12-19 that compiled and sent nothing.
The prediction is a proposal for the author to adopt, change or reject; this becomes
a registration only by a later commit that says so.

Follows [`gate-count-study.md`](gate-count-study.md) and its
[result](../results/gate-count-study.md).

## Purpose

The gate-count study found that a native `RZZ` basis removes about a fifth of the
two-qubit gates of `T3/cp3`. That is a compile-only count. Whether fewer gates of a
*different kind* means less degradation on a device has not been measured here.

## Circuits: one job, twenty circuits, `ibm_kingston`

Dry run, `optimization_level=3`, `seed_transpiler=1234`, fractional gates enabled:

| arm | basis | 2Q gates | depth | replicates | shots each |
|---|---|---:|---:|---:|---:|
| A | `cz` | 46 | 120 | 10 | 4,096 |
| B | `cz` + `rzz` | 35 (23 `rzz`, 12 `cz`) | 72 | 10 | 4,096 |

- **One circuit, two compilations.** `T3/cp3`, seed 0, α = 0.021, reps=1, with the
  angles recorded for that arm in `docs/results/hardware_params_depth.json`. No new
  tuning, so no selection step. Both compilations reproduce the ideal distribution
  to 3e-15.
- **Same physical qubits:** 143, 142, 136, 144, 123, 122. Arm B is compiled on arm
  A's layout.
- **Arm B adds `rzz` only.** Enabling fractional gates also offers `rx(θ)`; it is
  left out, so the arms differ in the two-qubit basis and nothing else.
- **RZZ angles are folded into [0, π/2]** with `FoldRzzAngle`; all 23 are then in
  range (0.218 to 1.571). Unfolded, some are negative and the device rejects them.
- **Interleaved order** A, B, A, B, … fixed before submission.
- **Backend pinned**, no mitigation, no twirling. Coarse estimate **55 QPU seconds**.
- Over 20 transpiler seeds the counts are 46 to 53 (median 46) and 34 to 41 (median 35).

**`ibm_marrakesh` is not included.** It is not offered to this account on the Open
Plan, which lists `ibm_kingston` and `ibm_fez` only, so there is no cross-device run.

## The statistic

Normalized TVD per replicate, `TVD(ideal, hardware) / TVD(ideal, uniform)`, as in the
three encoding runs. Both arms share one ideal distribution, so it is directly
comparable. **Gap = mean(A) − mean(B)**, positive when RZZ degrades less, with a
Welch 95% interval over the ten replicates per arm. All ten of each arm enter; a job
that returns fewer gives no verdict.

Reported, not gating: hardware optimal mass and feasible mass per arm.

## The prediction (proposed)

**RZZ degrades less: gap > 0.** Two estimates of its size disagree, and the choice
between them is the author's:

| basis for the estimate | arm A | arm B | gap |
|---|---:|---:|---:|
| `ibm_fez` spread run: 0.2750 at 46 gates, so 0.70% per gate, every gate alike | 0.275 | 0.217 | **+0.058** |
| `ibm_kingston` reported two-qubit errors on these qubits, multiplied out | 0.052 | 0.039 | **+0.013** |

The first carries everything a gate drags with it (idle time, readout, crosstalk) but
was measured on another device. The second is this device and these qubits but
counts two-qubit error alone, although arm B is also 40% shallower. The per-gate
model has failed three forward predictions here, each time by predicting more damage
than occurred.

## Threshold and verdicts

On `ibm_fez` the replicate sd for this circuit was 0.02496 at 4,096 shots. If
`ibm_kingston` is similar, the gap's standard error is 0.0112 and its 95% half-width
about 0.0235: +0.058 is detected almost always, +0.013 about one time in five.

| verdict | condition |
|---|---|
| **RZZ BETTER** | interval entirely above 0 |
| **RZZ WORSE** | interval entirely below 0 |
| **UNRESOLVED** | interval contains 0; reported with the half-width achieved |

All three are reachable at n = 10 per arm. The prediction is **held** on RZZ BETTER
and **falsified** on either of the others.

## What this run cannot measure

One instance, one encoding, one depth, one device, one job. No earlier run here was
on `ibm_kingston`, so nothing compares across devices. A within-job gap says nothing
about run-to-run stability, and nothing here bears on the 13-qubit or 52-qubit
circuits, where the RZZ saving shrinks and then reverses.
