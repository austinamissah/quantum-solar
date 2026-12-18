# Pre-registration: what do a square lattice and native RZZ gates do to the gate count?

**Status:** registered, not yet run. **Compilation only: no simulator, no QPU.**
Written **2026-12-18**.

[`LESSONS.md`](../LESSONS.md) §2 records that the binding hardware resource here is
the transpiled two-qubit gate count, not the qubit count: the 6-slot circuit needs
**348** gates at `optimization_level=1` against **290** for the largest circuit ever
flown, which returned almost no usable signal. Every count in this repository so far
was compiled for one device family, heavy-hex connectivity with `cz` as the only
two-qubit gate.

Two things changed on IBM hardware during 2026:

- **A square-lattice family.** Nighthawk r2 (`ibm_phoenix`, announced 2026-08-31):
  120 qubits, 218 couplers, most qubits with four neighbors, against three on
  heavy-hex. Source: <https://www.ibm.com/quantum/blog/nighthawk-r2>.
- **Fractional gates on the heavy-hex family.** `RZZ(θ)` and `RX(θ)` as native
  instructions, so a ZZ rotation is one two-qubit gate instead of two `cz`. The angle
  is restricted to `0 < θ ≤ π/2`. Source:
  <https://quantum.cloud.ibm.com/docs/en/guides/fractional-gates>.

QAOA's cost layer is nothing but ZZ rotations, one per QUBO coupling, so both changes
act on exactly the term that dominates these circuits. This study measures how much.

## What is already known, disclosed before registration

- **Published counts for the same circuits**, compiled against the `FakeFez` backend
  with its error data
  ([`slack-free-encoding.md`](../results/slack-free-encoding.md)): `T3/exact` 133 and
  111, `T3/cp3` 54 and 50, `T4/cp3band` 149 and 125, `T6/cp3band` 348 and 269, at
  levels 1 and 3, all at reps=1.
- **Qubits and couplings**, from building the QUBOs: `T3/exact` 10 and 29, `T3/cp3`
  6 and 15, `T4/cp3band` 9 and 34, `T6/cp3band` 13 and 72, and the real 24-slot day
  under `cp5band` 52 and 1,228. So the 6-slot circuit has 72 ZZ rotations per layer,
  which is 144 `cz` before any routing; the rest of the published 269 is routing and
  whatever the optimizer could not cancel.
- **One published benchmark of the same two changes** on other problems (Sharma and
  Lau, arXiv:2607.11637, appendix on compilation counterfactuals): a median
  two-qubit reduction of about **4%** from fractional gates on a Heron surrogate and
  about **20%** from a square-lattice surrogate, over twelve QAOA-family circuits
  with a median near 31,000 two-qubit gates. Those figures come from a summary of
  the appendix and were not checked against its table.
- **A smoke test of the script** on a circuit that is not a target: the 2-slot
  instance with no SoC encoding, 4 qubits and 6 couplings, one seed at level 3. It
  gave 18 two-qubit gates with `cz` and 12 with fractional gates, on both
  topologies. The 24-slot compile was timed with its count unread.

No target circuit was compiled in any arm before this file was committed.

## Design, fixed here

**Circuits.** The four in the published table, on the same instance family
(`capacity=3`, `charge_energy=1`, `initial_soc=1`, instance seed 0, default
weights): `T3/exact`, `T3/cp3`, `T4/cp3band`, `T6/cp3band`, each at **reps 1 and 2**.
Plus the real 24-slot summer weekday under `cp5band`, the published 52-qubit
encoding, at reps=1.

**Arms.** A 2 × 2 that changes one thing per axis:

| | `cz` basis | fractional basis |
|---|---|---|
| **heavy-hex** (`FakeFez` coupling map, 156 qubits) | the baseline | free-plan arm |
| **square** (`FakePhoenix` coupling map, 120 qubits) | topology alone | both |

`cz` basis is `cz, rz, sx, x`. Fractional basis adds `rzz` and `rx`.

**Compiled against connectivity only.** `generate_preset_pass_manager` receives a
coupling map and a basis-gate list, and no error data. A backend's calibration
snapshot steers layout toward its better qubits, and the two snapshots differ, so
passing the backends themselves would change two things at once. The price is that
these counts are not the ones a submission would see, and the baseline arm is not
expected to reproduce the published `FakeFez` figures exactly.

**Transpiler seeds 0 to 19**, `optimization_level` 1 and 3. The summary statistic is
the **median over the 20 seeds**; minimum and maximum are reported beside it. The
real day uses seeds 0 to 4.

**Metric.** Two-qubit gate count, `cz` plus `rzz`, cross-checked against
`num_nonlocal_gates()`. Two-qubit depth is recorded and not used in any prediction.
The count does not depend on the QAOA angles: the circuits are compiled with their
parameters unbound, and folding an `rzz` angle into the allowed range uses
single-qubit gates only, per IBM's guide.

## Predictions

All three are on **`T6/cp3band` at reps=1**, the circuit this project has been unable
to submit. Reductions are `1 − median(arm) / median(heavy-hex, cz)` at level 3, the
level the submission script uses.

**P1: native RZZ on heavy-hex removes at least 20% of the two-qubit gates.**
Reasoning: 72 of the baseline's gates are second halves of ZZ rotations, and against
the published 269 that is 27%; some of that will already have been absorbed where a
rotation sits next to a SWAP on the same pair. This is well above the 4% the
benchmark reports, on the argument that its circuits are routing-dominated and these
are not.

*Falsified if* the reduction is below 20%.

**P2: a square lattice with `cz` removes at least 15% of the two-qubit gates.**
Reasoning: the saving can only come from routing, and the benchmark's 20% is from
circuits with far more of it.

*Falsified if* the reduction is below 15%.

**Decision rule: is the free-plan arm inside the range already flown?** Heavy-hex
with fractional gates is the arm reachable on the Open Plan. Its median count for
`T6/cp3band` reps=1 at **level 1** is compared with **290**, the largest count flown
and itself a level-1 figure.

| median at level 1 | verdict |
|---|---|
| ≤ 290 | **WITHIN FLOWN RANGE** |
| > 290 | **OUTSIDE** |

## What no outcome here can show

- **That any circuit is worth submitting.** WITHIN FLOWN RANGE means only that the
  count is no larger than one that has run. Circuit D ran at 290 and produced almost
  no usable signal, and [`LESSONS.md`](../LESSONS.md) §3 is about a metric that was
  unmeasurable because the *ideal* circuit carried no signal. A hardware run needs
  its own measurability gate.
- **That a fractional gate costs what a `cz` costs.** The count treats one `rzz` as
  one `cz`. Their error rates on a real device are separate calibrations, and the
  per-gate degradation rate fitted here was fitted on `cz` circuits.
- **What the square lattice does on a device.** No Nighthawk calibration data enters,
  and that family was not found on the Open Plan.
- **Anything beyond two fake-backend connectivity snapshots** and one transpiler
  version, recorded in the output.

The other circuits, the reps=2 column, level 1 outside the decision rule, and the
real day are reported as measurements and carry no prediction.
