# Pre-registration: does compiling to native RZZ lower device degradation? (T3/cp3)

**Status: REGISTERED 2026-12-20, not yet submitted.** The circuit numbers are from a
dry run against `ibm_kingston` that compiled and sent nothing, recorded in
[`hardware_fractional_dryrun.json`](../results/hardware_fractional_dryrun.json).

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
- **Run with** `scripts/experiment_hardware.py submit --plan fractional`, which
  compiles and prints this table and submits only with `--yes-spend-qpu`.

**`ibm_marrakesh` is not included.** It is not offered to this account on the Open
Plan, which lists `ibm_kingston` and `ibm_fez` only, so there is no cross-device run.

## The statistic

Normalized TVD per replicate, `TVD(ideal, hardware) / TVD(ideal, uniform)`, as in the
three encoding runs. The two arms of a pair share one ideal distribution. **Gap =
mean(A) − mean(B)**, positive when RZZ degrades less, with a Welch 95% interval over
the replicates. Every replicate enters; a job that returns fewer gives no verdict.

**The primary comparison is the reps=2 pair.** The reps=1 pair is reported with its
own interval and gates nothing. Optimal and feasible mass are reported per arm.

**One secondary analysis, named now and gating nothing.** A per-gate rate `k` for
`ibm_kingston` is fitted by least squares to `1 − (1 − k)^g` over the two `cz` arm
means (g = 46 and 109). Each RZZ arm is then reported as above or below what that
rate predicts at its own gate count (35 and 83).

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
not as "RZZ worse". **The row is scored on the first job alone:** a replication
that returns a different verdict does not rescore it, and is recorded in the same
row as not reproduced.

Simulating the rule with the replicate spread measured on `ibm_fez` (device sd
0.01743), RZZ BETTER is returned in over 99% of runs if reported-error is right, 97%
if the device spread is 1.4 times larger, and 81% if it is twice as large; with no
true gap it is returned 2.6% of the time. At ten replicates per arm the first figure
is 85%, and the reps=1 pair as flown returns it 11% of the time, which is why that
pair is not the primary. All three verdicts are reachable. The simulation is
`scripts/hardware_fractional_power.py`, seeded.

## What this run cannot measure

One instance, one encoding, one device, one job. No earlier run here was on
`ibm_kingston`, so nothing compares across devices, and the spread assumed above was
measured on `ibm_fez` at reps=1. A within-job gap says nothing about run-to-run
stability, and nothing here bears on the 13-qubit or 52-qubit circuits, where the RZZ
saving shrinks and then reverses.

A positive gap shows that compiling with fractional gates helps net. By itself it
does not show that one `rzz` is as clean as one `cz`, because the arms differ in
gate count and depth.

> **Amended 2026-12-20, before submission.** The six qubits are pinned to the ones
> in the dry-run record instead of being chosen again on the day, and `submit`
> refuses if the day's compilation differs from that record in layout, gate counts
> or depth. Reported errors are not compared; they move with every calibration.

> **Run 2026-12-20.** Job `dcjnbccs3rfc73bba0pg`;
> [result](../results/hardware-run-fractional.md).

> **Amended 2026-12-20, before the replication.** The replication re-sends the first
> job's seventy circuits instead of recompiling. After `ibm_kingston` recalibrated,
> compiling on the same six qubits no longer gave the registered table (the RZZ arms
> came out at 26 `rzz` + 9 `cz` and 41 + 42, with different depths), and `submit`
> refused. The circuits were fetched from IBM's record of the job, match the
> registered gate counts, depths and qubits, and are saved in
> [`hardware_fractional_circuits.qpy`](../results/hardware_fractional_circuits.qpy).
