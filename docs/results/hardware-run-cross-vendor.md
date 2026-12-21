# One circuit on three vendors' machines. Results

**Verdict: IQM Emerald and Quantum Inspire Tuna-9 both WORSE THAN IBM.** On this circuit, on this
day, each degraded more than `ibm_kingston`. No machine reached the perfect-machine floor.

| machine | circuit (2Q gates) | normalized TVD, 95% interval | floor | against IBM, 99% interval | verdicts |
|---|---|---:|---:|---:|---|
| `ibm_kingston` | registered (35) | 0.317 [0.301, 0.334] | 0.221 | | ABOVE FLOOR |
| `ibm_kingston` | rounded (35) | 0.311 [0.295, 0.327] | 0.223 | | ABOVE FLOOR |
| IQM Emerald | registered (42) | 0.563 [0.531, 0.595] | 0.221 | +0.246 [+0.198, +0.293] | ABOVE FLOOR, WORSE THAN IBM |
| QI Tuna-9 | rounded (43) | 1.304 [1.269, 1.339] | 0.223 | +0.993 [+0.941, +1.044] | ABOVE FLOOR, WORSE THAN IBM |

Lower is better; 1.0 is uniform noise. The circuit is `T3/cp3` at reps=1 on six qubits, ten replicates
of 998 shots per row, all on 2026-12-21. Tuna-9 rounds angles to 5°, so it is compared with IBM running
the same rounded circuit; the rounding itself moved IBM by −0.006, which its interval cannot tell from zero.

**Pre-registered:** [`../plans/hardware-run-cross-vendor.md`](../plans/hardware-run-cross-vendor.md), with
dated amendments before the main runs. None of these arms carried a prediction. Analysis:
`scripts/cross_vendor_analysis.py`; counts and job IDs: `cross_vendor_ibm_main.json`,
`cross_vendor_direct_main.json`.

**The secondaries agree on the order**, IBM, then IQM, then Tuna-9: linear cross-entropy 0.907, 0.751 and
−0.193, Hellinger fidelity 0.969, 0.914 and 0.614. On mass in the ideal's eight likeliest states IQM is
nearly level with IBM, 0.301 against 0.306.

**What limits these results.**
- **Tuna-9's cause is not established.** It scored worse than uniform noise in all ten replicates. Post
  hoc circuits point to a reversed rotation sign, which alone does not explain the counts.
- **IQM's bit order within each half was not tested directly.** Post hoc, the best-fitting order gives
  0.522, and both verdicts stand.
- **One circuit, one day, one calibration per machine.** The second-day runs have not been made. This
  ranks no vendor in general.
- **Cost.** IBM's arm took 8 QPU seconds and Tuna-9's was free. IQM billed 83.25 credits against 30, of
  which 67.50 for one replicate; whether that is correct is a question with IQM.

**Not run:** Rigetti Cepheus-1-108Q, AQT IBEX Q1 and IonQ Forte-1, the arms that would carry
predictions. Six test jobs failed on Open Quantum; each arm runs only if a control job succeeds by 2027-01-15.
