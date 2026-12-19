# What do a square lattice and native RZZ gates do to the gate count? Results

**Pre-registered:** [`../plans/gate-count-study.md`](../plans/gate-count-study.md),
committed at `cd4ee94` **before any target circuit was compiled**. Compilation only:
no simulator, **no QPU**. 1,320 transpilations, about 30 seconds. Qiskit 2.6.3,
`qiskit-ibm-runtime` 0.53.0. Data: [`gate_count_study.json`](gate_count_study.json).

Every count is a **median over 20 transpiler seeds** of the two-qubit gates left after
compiling against a coupling map and a basis-gate list, with no error data. The
baseline is heavy-hex connectivity with `cz`; the other three arms change the
topology, the basis, or both.

## Verdict: both directional predictions FALSIFIED; the rule returns WITHIN FLOWN RANGE

All three are on `T6/cp3band` at reps=1.

| | prediction | measured | outcome |
|---|---|---|---|
| **P1** | native RZZ on heavy-hex removes at least 20% at level 3 | **6.3%** (277 → 259.5) | **falsified** |
| **P2** | a square lattice with `cz` removes at least 15% at level 3 | **13.0%** (277 → 241) | **falsified** |
| **rule** | free-plan arm at level 1 against 290 | **271.5** | **WITHIN FLOWN RANGE** |

**P1 missed by a factor of three, and the published benchmark was the better guide.**
Sharma and Lau (arXiv:2607.11637) report about 4% from fractional gates; the plan
argued these circuits would do far better because they are less routing-dominated.
At the level the prediction was registered on, they do not.

## The result

Level 3, reps=1. Percentages are against the heavy-hex `cz` column of the same row.

| circuit | qubits | heavy-hex `cz` | heavy-hex RZZ | square `cz` | square RZZ |
|---|---:|---:|---:|---:|---:|
| T3/exact | 10 | 111 | 92 (−17.1%) | 89.5 (−19.4%) | 65 (−41.4%) |
| T3/cp3 | 6 | 50 | 39 (−22.0%) | 45 (−10.0%) | 30 (−40.0%) |
| T4/cp3band | 9 | 125.5 | 109 (−13.1%) | 107 (−14.7%) | 79 (−37.1%) |
| **T6/cp3band** | **13** | **277** | **259.5 (−6.3%)** | **241 (−13.0%)** | **192 (−30.7%)** |
| T24/cp5band (real day) | 52 | 4520 | 5131 (+13.5%) | 4828 (+6.8%) | 4198 (−7.1%) |

Level 1, reps=1, the level the hardware runs to date used:

| circuit | heavy-hex `cz` | heavy-hex RZZ | square `cz` | square RZZ |
|---|---:|---:|---:|---:|
| T3/exact | 127 | 98 (−22.8%) | 103 (−18.9%) | 74 (−41.7%) |
| T3/cp3 | 55.5 | 40.5 (−27.0%) | 48 (−13.5%) | 33 (−40.5%) |
| T4/cp3band | 158 | 124 (−21.5%) | 119 (−24.7%) | 85 (−46.2%) |
| **T6/cp3band** | **343.5** | **271.5 (−21.0%)** | **270 (−21.4%)** | **198 (−42.4%)** |
| T24/cp5band (real day) | 6587 | 5359 (−18.6%) | 5564 (−15.5%) | 4336 (−34.2%) |

Level 3, reps=2:

| circuit | heavy-hex `cz` | heavy-hex RZZ | square `cz` | square RZZ |
|---|---:|---:|---:|---:|
| T3/exact | 251.5 | 211 (−16.1%) | 194 (−22.9%) | 143.5 (−42.9%) |
| T3/cp3 | 111 | 87 (−21.6%) | 90.5 (−18.5%) | 63 (−43.2%) |
| T4/cp3band | 271 | 234.5 (−13.5%) | 220.5 (−18.6%) | 170 (−37.3%) |
| T6/cp3band | 598.5 | 549 (−8.3%) | 500.5 (−16.4%) | 402 (−32.8%) |

The baseline arm lands on the published `FakeFez` figures for the 6-slot circuit to
within its own seed range: 343.5 and 277 here against 348 and 269 in
[`slack-free-encoding.md`](slack-free-encoding.md).

## What the tables say

**The fractional-gate saving depends on the optimization level, and that is why P1
failed.** On `T6/cp3band` native RZZ removes 21.0% at level 1 and 6.3% at level 3.
The two fractional columns barely differ (271.5 and 259.5); what moves is the `cz`
baseline, which level 3 takes from 343.5 to 277. Level 3 already recovers most of
what a native ZZ rotation would have saved. The plan's arithmetic, 72 rotations out
of 269 gates, allowed for only some of that having happened. The prediction was
registered at level 3 because that is what the submission script uses.

**The saving shrinks as the circuit grows, and at the real day it reverses.** At
level 3 native RZZ removes 22.0% of `T3/cp3`, 13.1% of `T4/cp3band`, 6.3% of
`T6/cp3band`, and on the 52-qubit real day it **adds 13.5%**. On that circuit the
square lattice with `cz` is also above the heavy-hex baseline, by 6.8%. Neither
reversal is explained here. The real day ran on 5 seeds rather than 20, and at level
1 the same two arms are 18.6% and 15.5% below the baseline, so the reversals are
specific to level 3.

Per-seed counts on the real day at level 3, reps=1:

| seed | heavy-hex `cz` | heavy-hex RZZ | square `cz` |
|---:|---:|---:|---:|
| 0 | 4520 | 5140 | 4822 |
| 1 | 4293 | 5101 | 4593 |
| 2 | 4312 | 5056 | 4889 |
| 3 | 4681 | 5131 | 4828 |
| 4 | 4886 | 5194 | 4850 |

The heavy-hex RZZ reversal is not one seed moving a median: that arm is above the
`cz` baseline on all 5 seeds, and its smallest count, 5056, is above the baseline's
largest, 4886. The square lattice with `cz` is above the baseline on 4 of 5 seeds.
Both reversals remain unexplained.

**Topology and basis compound.** The square lattice with native RZZ removes 30.7% of
the 6-slot circuit at level 3 and 42.4% at level 1. At level 1 that is the sum of
the two separate effects, to within 0.1 points on every row. At level 3 it is more
than their sum on every row: 30.7% against 6.3% plus 13.0% for the 6-slot circuit.

**The free-plan arm is inside the flown range, narrowly and only in count.** All 20
seeds of the heavy-hex RZZ arm at level 1 fall between 252 and 288, so every one is
at or below 290. At level 3 the same arm gives 259.5.

## What this does not show

- **WITHIN FLOWN RANGE is not a case for submitting the 6-slot circuit.** The
  circuit that flew at 290 gates returned almost no usable signal, and the best
  free-plan count here, 259.5, is 10.5% below it. Whether the 6-slot circuit's ideal
  output carries a measurable signal is a separate gate that this study does not
  open.
- **One `rzz` is counted as one `cz`.** Their error rates on a device are separate
  calibrations. A count that falls by 6% says nothing about fidelity if the native
  gate is noisier than the one it replaces.
- **The square-lattice columns are a connectivity counterfactual.** No Nighthawk
  calibration data enters, and that family was not found on the Open Plan.
- **The real day stays far out of reach in every arm.** Its smallest median is 4198
  two-qubit gates, more than fourteen times the largest count flown.
- **Two connectivity snapshots and one transpiler version.** The level-3 reversals
  on the real day in particular may not survive another version.

## Where a hardware run would have something to measure

Not at six slots. The circuits that have already produced signal are the small ones,
and that is where native RZZ takes the most: `T3/cp3` goes from 50 to 39 two-qubit
gates at reps=1 and from 111 to 87 at reps=2, level 3 in both cases. A same-job
comparison of those two compilations of one circuit, with the angles shared, would
test the second caveat above directly: whether 22% fewer gates is 22% less
degradation when the gates are of a different kind.
