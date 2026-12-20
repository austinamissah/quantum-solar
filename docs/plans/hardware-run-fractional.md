# Pre-registration: does compiling to native RZZ lower device degradation? (T3/cp3)

**Status: DRAFT, not registered.** Nothing has been submitted. The circuit numbers are
from a dry run against `ibm_kingston` on 2026-12-19 that compiled and sent nothing.
This becomes a registration only by a later commit that says so.

Follows [`gate-count-study.md`](gate-count-study.md) and its
[result](../results/gate-count-study.md).

## Purpose

The gate-count study found that a native `RZZ` basis removes about a fifth of the
two-qubit gates of `T3/cp3`. That is a compile-only count. Whether fewer gates of a
*different kind* means less degradation on a device has not been measured here.

## Circuits: one job, seventy circuits, `ibm_kingston`

Dry run, `optimization_level=3`, `seed_transpiler=1234`, fractional gates enabled:

| pair | arm | basis | 2Q gates | depth | replicates | shots each |
|---|---|---|---:|---:|---:|---:|
| **reps=2, PRIMARY** | A | `cz` | 109 | 243 | 25 | 4,096 |
| **reps=2, PRIMARY** | B | `cz` + `rzz` | 83 (38 `rzz`, 45 `cz`) | 149 | 25 | 4,096 |
| reps=1, secondary | A | `cz` | 46 | 120 | 10 | 4,096 |
| reps=1, secondary | B | `cz` + `rzz` | 35 (23 `rzz`, 12 `cz`) | 72 | 10 | 4,096 |

- **Two circuits, two compilations each.** `T3/cp3`, seed 0, α = 0.021, at reps 1 and
  2, with the angles recorded in `docs/results/hardware_params_depth.json`. No new
  tuning, so no selection step.
- **Same physical qubits throughout:** 143, 142, 136, 144, 123, 122. Every circuit is
  compiled on the reps=1 `cz` arm's layout.
- **Arm B adds `rzz` only.** Enabling fractional gates also offers `rx(θ)`; it is
  left out, so the arms differ in the two-qubit basis and nothing else.
- **RZZ angles are folded into [0, π/2]** with `FoldRzzAngle`; unfolded, some are
  negative and the device rejects them.
- **Interleaved order** A, B, A, B, … within each pair, fixed before submission.
- **Backend pinned**, no mitigation, no twirling. Coarse estimate **236 QPU seconds**,
  so a replication fits in the same 28-day Open Plan allowance of 600, all of which
  was unused on 2026-12-20. If the first job uses more than 300 QPU seconds, the
  replication is submitted unchanged once the allowance allows it, and until then
  the first job is reported as one job's result.

**`ibm_marrakesh` is not included.** It is not offered to this account on the Open
Plan, which lists `ibm_kingston` and `ibm_fez` only, so there is no cross-device run.

## The statistic

Normalized TVD per replicate, `TVD(ideal, hardware) / TVD(ideal, uniform)`, as in the
three encoding runs. The two arms of a pair share one ideal distribution. **Gap =
mean(A) − mean(B)**, positive when RZZ degrades less, with a Welch 95% interval over
the replicates. Every replicate enters; a job that returns fewer gives no verdict.

**The primary comparison is the reps=2 pair.** The reps=1 pair is reported with its
own interval and gates nothing. Optimal and feasible mass are reported per arm.

## The prediction

**RZZ degrades less: the reps=2 gap is positive.** Direction only. No size is
registered, but the result will be compared with two named estimates:

| estimate | what it assumes | reps=2 gap | reps=1 gap |
|---|---|---:|---:|
| **per-gate** | 0.70% per two-qubit gate, from the `ibm_fez` spread run (0.2750 at 46 gates), every gate alike | +0.092 | +0.053 |
| **reported-error** | `ibm_kingston`'s reported two-qubit errors on these qubits, multiplied out, and nothing else | +0.025 | +0.005 |

These are the gaps the statistic is expected to show at 4,096 shots, which is less
than the underlying difference (+0.031 and +0.013 for reported-error) because sampling
noise puts a floor under TVD. The write-up states which estimate, if either, lies
inside the achieved interval at each depth.

## Verdicts and scoring

| verdict | condition on the reps=2 interval | prediction scored |
|---|---|---|
| **RZZ BETTER** | entirely above 0 | **held** |
| **RZZ WORSE** | entirely below 0 | **falsified** |
| **UNRESOLVED** | contains 0 | **falsified** |

**UNRESOLVED counts against the prediction** because the run is sized to see the
smaller estimate. The write-up reports that outcome as "no detectable difference",
not as "RZZ worse". Simulating this rule with the replicate spread measured on
`ibm_fez` (device sd 0.01743), RZZ BETTER is returned in over 99% of runs if reported-error
is right, 97% if the device spread is 1.4 times larger, and 82% if it is twice as
large; with no true gap it is returned 2.5% of the time. At ten replicates per arm
the same figure was 83%, and the reps=1 pair alone would return it about one time in
five, which is why that pair is not the primary. All three verdicts are reachable.

## What this run cannot measure

One instance, one encoding, one device, one job. No earlier run here was on
`ibm_kingston`, so nothing compares across devices, and the spread assumed above was
measured on `ibm_fez` at reps=1. A within-job gap says nothing about run-to-run
stability, and nothing here bears on the 13-qubit or 52-qubit circuits, where the RZZ
saving shrinks and then reverses.
