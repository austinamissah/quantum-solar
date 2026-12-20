# Pre-registration: does compiling to native RZZ lower device degradation? (T3/cp3)

**Status: DRAFT, not registered.** Nothing has been run, no dry run has been made
against `ibm_fez`, and the prediction below is a proposal for the author to adopt,
change or reject. It becomes a registration only by a later commit that says so.

Follows [`gate-count-study.md`](gate-count-study.md) and its
[result](../results/gate-count-study.md).

## Purpose

The gate-count study found that a native `RZZ` basis removes 22.0% of the two-qubit
gates of `T3/cp3` at reps=1 (median 50 → 39 on heavy-hex connectivity, level 3). That
is a compile-only count. Whether fewer gates of a *different kind* means less
degradation on the device has not been measured here: an `RZZ(θ)` is not a `cz`, and
nothing in this repository says their error rates match.

## Circuits: one job, twenty circuits

| arm | basis | 2Q gates | replicates | shots each |
|---|---|---:|---:|---:|
| A | `cz` | 46 on `ibm_fez` in every prior run | 10 | 4,096 |
| B | `cz` + `rzz` | about 36 expected; set by the dry run | 10 | 4,096 |

- **One circuit, two compilations.** `T3/cp3`, seed 0, α = 0.021, reps=1, with the
  angles already recorded for that arm in `docs/results/hardware_params_depth.json`.
  No new tuning, so no selection step.
- **Same physical qubits.** Arm B is compiled with arm A's layout, so the arms differ
  in the basis and in whatever routing that basis then needs, and in nothing else.
- **Interleaved order** A, B, A, B, … fixed before submission, so drift inside the job
  falls on both arms alike.
- **Backend pinned to `ibm_fez`**, `optimization_level=3`, no mitigation, no twirling.
- Estimated QPU time comes from the dry run. The spread run's twelve circuits used
  48.0 seconds, so this is expected to be of that order.

## The statistic

Normalized TVD per replicate, `TVD(ideal, hardware) / TVD(ideal, uniform)`, as in the
three encoding runs. Both arms implement the same unitary, so they share one ideal
distribution and the statistic is directly comparable. **Gap = mean(A) − mean(B)**,
positive when RZZ degrades less, with a Welch 95% interval over the ten replicates
per arm. All ten of each arm enter; a job that returns fewer gives no verdict.

Reported, not gating: hardware optimal mass and feasible mass per arm.

## The prediction (proposed)

**RZZ degrades less: gap > 0.** For size, the ten `cp3` replicates of the spread run
averaged 0.2750 at 46 gates, which is 0.70% per gate if every gate costs the same.
At 36 gates that rate gives 0.223, a predicted gap of **+0.052**. The assumption
doing the work is that an `RZZ` costs what a `cz` costs. The per-gate model has
already failed three forward predictions here, each time by predicting more damage
than occurred.

## Threshold and verdicts

The spread run measured a replicate sd of 0.02496 for this circuit at 4,096 shots.
With ten per arm the gap's standard error is 0.0112 and its 95% half-width about
0.0235. A true gap of 0.033 is detected four times in five; the predicted 0.052
almost always.

| verdict | condition |
|---|---|
| **RZZ BETTER** | interval entirely above 0 |
| **RZZ WORSE** | interval entirely below 0 |
| **UNRESOLVED** | interval contains 0; reported with the half-width achieved |

All three are reachable at n = 10 per arm. The prediction is **held** on RZZ BETTER
and **falsified** on either of the others.

## To settle at the dry run, before this is registered

- That `ibm_fez` offers fractional gates on this account, and that one job can carry
  both a `cz`-only and an `rzz` compilation.
- Arm B's actual gate count and depth, and the QPU estimate.
- That every `RZZ` angle in arm B lies in the range the device accepts.

## What this run cannot measure

One instance, one encoding, one depth, one device, one job. A within-job gap says
nothing about run-to-run stability, and nothing here bears on the 13-qubit or
52-qubit circuits, where the gate-count study found the RZZ saving shrinks and then
reverses.
