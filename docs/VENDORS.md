# Six machines from five vendors, at a glance

**Verdict: four machines have a scored result, and on this circuit, on these days, `ibm_kingston` degraded
least. AQT's and IonQ's, reached through Open Quantum, have no score yet.** State on 2026-12-23.

**Reading the table.** Normalized TVD is how far a machine's measured outcomes sit from the ideal ones: 0
is an exact match. Lower is better; 1.0 is uniform noise and 0.221 a perfect machine at this shot count,
from sampling alone.

| machine | reached through | status | normalized TVD | against IBM | cost | what stood out |
|---|---|---|---:|---|---|---|
| `ibm_kingston` | IBM Open Plan | ran | 0.317 | | free, 8 QPU seconds | compiles onto its own best qubits |
| IQM Emerald | IQM Resonance | ran | 0.563 | WORSE THAN IBM | 83.25 credits billed against 30 free | runs the circuit as sent; billed by the second |
| Tuna-9 | Quantum Inspire | ran | 1.304 | WORSE THAN IBM | free | rounds angles to 5°; worse than uniform noise, cause not established |
| Rigetti Cepheus-1-108Q | Open Quantum | ran | 1.115 | WORSE THAN IBM | 12 of 25 free credits | worse than uniform noise; its prediction held |
| IonQ Forte Enterprise | Open Quantum | known-answer test passed | | | 5 of 25 free credits | stands in for Forte-1, in maintenance |
| AQT IBEX Q1 | Open Quantum | no job completed | | | none | its one test job failed; not accepting jobs since |

"Ran" is ten replicates of 998 shots of one six-qubit circuit on 2026-12-21, Rigetti's on 2026-12-22.
`ibm_fez` ran this project's earlier experiments, not this comparison, so it has no row. Scores, intervals and limits:
[`results/hardware-run-cross-vendor.md`](results/hardware-run-cross-vendor.md). Plan and dated amendments:
[`plans/hardware-run-cross-vendor.md`](plans/hardware-run-cross-vendor.md). **One circuit, one day
and one calibration per machine: this ranks no vendor in general.**

**The platforms, as they were to use.**
- **IBM, direct.** Free on the Open Plan, with an account from <https://quantum.cloud.ibm.com>. The compiler
  picks qubits across the whole device, and error mitigation was switched off explicitly.
- **IQM Resonance.** 30 free credits with an account from <https://resonance.meetiqm.com>. It sends a
  circuit as given, with no routing, so the qubits were chosen here from its calibration data, and
  mitigation was set off explicitly. One replicate ran 90 seconds and cost 67.50 credits, more than the
  free allowance; whether the bill is correct is a question with IQM.
- **Quantum Inspire.** Free, with an account from <https://www.quantum-inspire.com>; no routing and no
  mitigation option. Its server rounds every rotation angle to 5°, so Tuna-9 is compared with IBM running
  the same rounded circuit. Its known-answer test was right on 20 of 20 shots, yet the main arm scored
  worse than noise in every replicate.
- **Open Quantum.** One account, from <https://www.openquantum.com>, one OpenQASM file and a quote in
  credits before each job, for four vendors; 25 free credits. An outage at one of its providers failed seven test jobs on four machines on
  2026-12-20, each refunded, and support explained it the next day. Since then a Bell-pair control on
  Rigetti returned 00 or 11 on 18 of 20 shots, and its known-answer test was right on 16 of 20. A job returns counts, a calibration snapshot and a signed
  proof, not the circuit as executed or the qubits used. Rigetti's and IonQ's counts come keyed with qubit 0 first.

**Repeating it.** `python scripts/cross_vendor_analysis.py` rebuilds every score from the committed counts,
with no account. A new run uses the accounts above: IBM's saved once with `QiskitRuntimeService.save_account`,
IQM's token in `~/.iqm.env` (`IQM_TOKEN`), Quantum Inspire's from `qi login`, and Open Quantum's key in
`~/.openquantum.env` (`OPENQUANTUM_CLIENT_ID`, `OPENQUANTUM_CLIENT_SECRET`). `iqm-client` and
`qiskit-quantuminspire` sit in their own environments, `.venv-iqm` and `.venv-qi`.
`python scripts/cross_vendor_run.py --help` lists the stages; each prints its plan and sends nothing
without `--yes-submit` or `--yes-spend-money`.

**Not yet done.** IonQ's known-answer test was right on 100 of 100 shots; its arm is not open. The plan prices its five scored runs at
$241.32, more than the free credits cover, and that cost is why they have not been sent. Rigetti's arm was registered
with its prediction (estimate 0.579 against IBM's 0.110) before it ran. AQT's arm and IQM's route through Open Quantum are closed. No second-day run has been made.

**To find out.** Why two machines scored worse than noise. Post hoc fits point to a reversed `Rz` sign on
Tuna-9 and a lean toward 0 on Rigetti's machine; neither is established. The test for Tuna-9 is the same
circuit with every `Rz` negated, which should then score below 1.0
([the plan's note of 2026-12-23](plans/hardware-run-cross-vendor.md)). The circuit, the known-answer test
and the scoring are already written, so a new machine is one more row.
