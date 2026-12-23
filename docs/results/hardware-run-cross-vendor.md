# One circuit on four vendors' machines. Results

**Verdict: IQM Emerald, Rigetti Cepheus-1-108Q and Quantum Inspire Tuna-9 all WORSE THAN IBM.** On this
circuit, on these days, each degraded more than `ibm_kingston`. No machine reached the perfect-machine floor.

| machine | circuit (2Q gates) | normalized TVD, 95% interval | floor | against IBM, 99% interval | verdicts |
|---|---|---:|---:|---:|---|
| `ibm_kingston` | registered (35) | 0.317 [0.301, 0.334] | 0.221 | | ABOVE FLOOR |
| `ibm_kingston` | rounded (35) | 0.311 [0.295, 0.327] | 0.223 | | ABOVE FLOOR |
| IQM Emerald | registered (42) | 0.563 [0.531, 0.595] | 0.221 | +0.246 [+0.198, +0.293] | ABOVE FLOOR, WORSE THAN IBM |
| Rigetti Cepheus-1-108Q through Open Quantum | registered (30 as sent) | 1.115 [1.098, 1.133] | 0.221 | +0.798 [+0.767, +0.828] | ABOVE FLOOR, WORSE THAN IBM |
| QI Tuna-9 | rounded (43) | 1.304 [1.269, 1.339] | 0.223 | +0.993 [+0.941, +1.044] | ABOVE FLOOR, WORSE THAN IBM |

Lower is better; 1.0 is uniform noise. The circuit is `T3/cp3` at reps=1 on six qubits, ten replicates
of 998 shots per row, on 2026-12-21, Rigetti's on 2026-12-22. Open Quantum compiles Rigetti's circuit and
does not return what ran, so its gate count is the file's. Tuna-9 rounds angles to 5°, so it is compared with IBM running
the same rounded circuit; the rounding itself moved IBM by −0.006, which its interval cannot tell from zero.

**Pre-registered:** [`../plans/hardware-run-cross-vendor.md`](../plans/hardware-run-cross-vendor.md), with
dated amendments before the main runs. Rigetti's arm carried the one prediction, WORSE THAN IBM: **held**.
Analysis: `scripts/cross_vendor_analysis.py`; counts and job IDs: `cross_vendor_ibm_main.json`,
`cross_vendor_direct_main.json`, `cross_vendor_main.json`.

**The secondaries agree on the order**, IBM, IQM, Rigetti, Tuna-9: linear cross-entropy 0.907, 0.751, 0.462
and −0.193, Hellinger fidelity 0.969, 0.914, 0.684 and 0.614. On mass in the ideal's eight likeliest states IQM is
nearly level with IBM, 0.301 against 0.306.

**What limits these results.**
- **Tuna-9's cause is not established.** It scored worse than uniform noise in all ten replicates. Post
  hoc circuits point to a reversed rotation sign. A perfect machine with that sign reversed would score
  1.70, and the reversed circuit with noise fits the counts where the intended one does not, though far
  from fully (the plan's note of 2026-12-23). To do: resend with every `Rz` negated.
- **Rigetti scored worse than uniform noise too,** in all ten replicates. Post hoc, the registered bit
  order fits best of all 720 (1.094 on the pooled counts), so the order is not the cause; five of the six
  qubits read 1 less often than the ideal. That lean toward 0 would by itself score 1.18 (the plan's note of
  2026-12-23); whether it is decay during the circuit or readout is not established. The platform chose
  the qubits, a day after IBM's arm.
- **IQM's bit order within each half was not tested directly.** Post hoc, the best-fitting order gives
  0.522, and both verdicts stand.
- **One circuit, one day, one calibration per machine.** The second-day runs have not been made. This
  ranks no vendor in general.
- **Cost.** IBM's arm took 8 QPU seconds and Tuna-9's was free. IQM billed 83.25 credits against 30, of
  which 67.50 for one replicate; whether that is correct is a question with IQM. Rigetti's ten tasks took 10
  of Open Quantum's 25 free credits.

**Not run:** AQT IBEX Q1 and IonQ Forte-1, through Open Quantum. Where each stands,
and all six machines side by side: [`../VENDORS.md`](../VENDORS.md).
