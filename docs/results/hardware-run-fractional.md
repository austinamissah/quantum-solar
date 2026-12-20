# Does compiling to native RZZ lower device degradation? Results

**Verdict: RZZ BETTER. The prediction held.** On `ibm_kingston`, compiling `T3/cp3`
with native `rzz` lowered normalized TVD at both depths, and the primary interval
excludes zero.

| pair | `cz` arm (2Q gates) | `cz` + `rzz` arm (2Q gates) | gap | Welch 95% interval | named estimate inside |
|---|---:|---:|---:|---|---|
| **reps=2, primary**, n=25 | 0.2498 (109) | 0.2151 (83) | **+0.0347** | [+0.0265, +0.0429] | neither |
| reps=1, secondary, n=10 | 0.2416 (46) | 0.2267 (35) | +0.0149 | [+0.0008, +0.0289] | reported-error |

**Pre-registered:** [`../plans/hardware-run-fractional.md`](../plans/hardware-run-fractional.md),
registered at `d17af3f` and amended at `c2f1956`, both before submission. One job,
`dcjnbccs3rfc73bba0pg`, seventy circuits of 4,096 shots on qubits 143, 142, 136, 144,
123, 122, **79 QPU seconds**. The day's compilation matched the registered table.
Analysis: `scripts/hardware_fractional_analysis.py`.

**Against the named estimates.** At reps=2 the reported-error estimate (+0.025) lies
just below the interval and the per-gate estimate (+0.092) far above it. At reps=1
reported-error (+0.005) is inside and per-gate (+0.053) above. Optimal mass was
slightly higher with RZZ at both depths (0.0737 against 0.0671, and 0.0496 against
0.0421); feasible mass was level (0.3984 against 0.4005, and 0.2721 against 0.2695).

**The secondary fit is uninformative.** The plan named one secondary analysis: fit a
per-gate rate to the two `cz` arms and place each RZZ arm against it. The fit gives
**0.33%** per gate, but its model does not describe the arms it was fitted to: it
puts them at 0.141 and 0.302, and they measured 0.2416 and 0.2498. Read literally,
the reps=1 RZZ arm is above its prediction (0.2267 against 0.109) and the reps=2 arm
below (0.2151 against 0.240). Neither placement means anything, and no other model
was substituted.

**One observation, post hoc and not registered.** The `cz` arm barely moved between
46 and 109 gates, 0.2416 to 0.2498, where the per-gate estimate expected about 0.53
at 109. Nothing was run to explain it.

**What this does not show.** A positive gap shows that compiling with fractional
gates helped net. It does not show that one `rzz` is as clean as one `cz`, because
the arms differ in gate count and depth. One instance, one encoding, one device:
nothing here bears on the 13-qubit or 52-qubit circuits.

**Replication, 2026-12-20: reproduced.** Job `dck0sccf4m3s73cfhch0` re-sent the same
seventy circuits after two recalibrations, **79 QPU seconds**. RZZ BETTER again:
reps=2 gap **+0.0682** [+0.0613, +0.0751], reps=1 gap +0.0552 [+0.0345, +0.0759].
The direction reproduced; the size did not, since the two reps=2 intervals do not
overlap. Here the `cz` arm did rise with gate count, 0.2754 to 0.3092.

**Post hoc: which arm is better at reps=2 depends on the measure.** In both jobs TVD and
Hellinger fidelity (0.9676 against 0.9617, then 0.9648 against 0.9541) favor RZZ, while linear
cross-entropy fidelity (0.855 against 0.893, then 0.886 against 0.936) and mass on the ideal's
eight likeliest states (0.469 against 0.492, then 0.480 against 0.506) favor `cz`, as does mean
energy narrowly. At reps=1 every measure favors RZZ. The registered verdict is unchanged.
