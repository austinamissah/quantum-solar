# Pre-registration: one circuit on five machines from five vendors (T3/cp3, reps=1)

**Status: REGISTERED 2026-12-20. Step-zero test tasks were sent and step zero is paused (see the dated
note); the main run has not started.** Prices: Open Quantum Public list, 2026-12-20. **Circuit:**
`T3/cp3`, seed 0, α = 0.021, reps=1, registered angles, six qubits. The IBM arm re-sends the saved reps=1
`cz` + `rzz` circuit of the fractional run.

| order | machine | through | replicates × shots | price | above floor at ε 0.10 / 0.15 | separates from IBM (ε 0.20) at ε 0.10, four comparisons |
|---:|---|---|---:|---:|---|---:|
| 1 | `ibm_kingston` | IBM Open Plan | 10 × 998 | $0 | 86% / over 99% | |
| 1 | IQM Emerald | Open Quantum | 10 × 998 | $11.38 | 86% / over 99% | 92% |
| 1 | Rigetti Cepheus-1-108Q | Open Quantum | 10 × 998 | $4.34 | 86% / over 99% | 92% |
| 2 | AQT IBEX Q1 | Open Quantum | 10 × 998 | $142.52 | 86% / over 99% | 92% |
| 3 | IonQ Forte-1 | Open Quantum | 5 × 998 | $241.32 | 42% / 88% | 67% |

**What is sent:** one OpenQASM file, identical for the four Open Quantum machines, with default options;
its SHA-256 goes in the amendment below. **IonQ:** debiasing starts at 500 shots and cannot be switched
off here, so each IonQ replicate is two tasks of 499 shots, pooled. Forte Enterprise, same price, replaces
Forte-1 only if Forte-1 is not accepting jobs when the IonQ stage starts; every replicate then uses that
one machine, and the record says which. **Money:** with the second day, **$415.28, plus step zero.**
Billing is in credits (25 free ones held), so step zero measures what a task deducts. Free credits first;
AQT and IonQ credits are bought only after each passes step zero. Per task, `scripts/cross_vendor_run.py`
reads balance and quote, refuses one the balance cannot cover or that passes a hard cap of **$500**, keeps
to ten active jobs (the Public limit), and spends only with `--yes-spend-money`.

**Step zero, on every platform first, $5.83 at list.** A known-answer circuit (X on qubits 0 and 2 of six;
20 shots, 100 on IonQ, its minimum) fixes the bit order and records what a task deducts and all the job
returns; a machine with no evidence of which device ran is flagged for a decision. **Known now:** a job
returns results, maybe a calibration file, and a signed proof; no executed circuit, no vendor job ID. Its
only options are `shots` and `disable_qubit_rewiring`, so mitigation is whatever the platform applies and
cannot be confirmed. Results are labeled "run through Open Quantum Public Compute".

**Primary: normalized TVD at 998 shots**, beside the perfect-machine value, **0.2206** (sd 0.0240 a
replicate); ε is the uniform-noise fraction. **Secondaries, gating nothing:** linear cross-entropy and
Hellinger fidelity, top-eight mass; cost and queue time are recorded. **Verdicts, on the primary alone,
with the sentence each licenses.** Per machine, 95% t interval: **AT FLOOR** (contains 0.2206),
"indistinguishable from a perfect machine at 998 shots", or **ABOVE FLOOR**, "measurably worse than a
perfect machine". Each machine against `ibm_kingston`, Welch interval at the 98.75% level: **BETTER** or
**WORSE THAN IBM** if it excludes zero, "on this circuit, on these days, X degraded less (more) than
`ibm_kingston`"; else **NO DETECTABLE DIFFERENCE**. Too few replicates: **INCOMPLETE**.

**Predictions, direction only, a dated amendment after step zero, before any main run:** one per machine
against IBM. The estimate is the fractional plan's reported-error figure with readout, ε̂ = 1 − (1 − e₂)^g
(1 − e_r)^6; no prediction where it is within 0.05 of IBM's, in that unit. g is ours, not the vendor's: a
local compile to each published native gate and connectivity (20 seeds, level 3, median). e₂ and e_r: step
zero's calibration file, else the vendor's published figure, with source and date. **Day yardstick,
deciding no verdict:** IBM, IQM and Rigetti run again another day, the shift reported beside the vendor
gaps. **Cannot show:** one circuit, one or two days per machine, five repeats on IonQ. It ranks no vendor
in general. **Credit:** Kuhn, R., Armbruster, O., & Wold, B. (2026). Open Quantum: An open infrastructure
layer for quantum computing [Preprint]. Zenodo. https://doi.org/10.5281/zenodo.22103261

**Note, 2026-12-20, step zero: three deviations.** (1) A script fault sent IonQ's step-zero task to
Forte-1 while it was in maintenance: availability was read from a record that does not carry it. The
job was canceled and refunded, the check now reads the backend list and refuses when it is silent, and
the task went to Forte Enterprise, as the rule above gives. (2) The platform rejects a circuit with idle
qubits, so the known-answer circuit carries an identity gate on the four idle ones. (3) The queue is named
"Standard Queue"; the script accepts only that or "Standard", at a price increase of zero.
Six tasks then failed with "Edge component failed" on three machines, including Open Quantum's own Bell
example sent as a control; step zero is paused pending their reply.

**Amendment, 2026-12-20, before any main-arm data.** (1) **Main run, free and direct:** `ibm_kingston`,
IQM Emerald through IQM Resonance (replacing its Open Quantum route) and Quantum Inspire Tuna-9, ten
replicates of 998 shots each. (2) **The Open Quantum arms** stay registered and paused; each runs only if
a control job succeeds there by 2027-01-15; otherwise not run. (3) **The rounded circuit.** Quantum
Inspire's server rounds x, y and z rotation angles to the nearest 5°. All 27 rotation angles of the
registered circuit are off that grid, so no decomposition avoids it. The rounded circuit is the registered
one with those angles rounded: its ideal lies 0.0605 in normalized TVD from the registered ideal and its
floor is 0.2227. Each machine is scored against the ideal of the circuit it was asked to run. (4) **Like
for like:** `ibm_kingston` also runs the rounded circuit, ten replicates, in one job with its registered
arm, the circuits alternating. Tuna-9 is compared with that arm, IQM with IBM's registered-circuit arm,
and IBM's two scores are reported side by side as what the rounding itself changes. Five comparisons, so
the level is 99%: ε 0.10 separates from IBM's 0.20 in 90% of runs at ten replicates, 63% at five. (5)
**Circuits sent**, each pinned by SHA-256 in the amendment after step zero. IBM registered: the saved
circuit, 35 two-qubit gates (23 `rzz`, 12 `cz`). IBM rounded: compiled 2026-12-20 on the same qubits with
the same settings, 35 (26 `rzz`, 9 `cz`), SHA-256
`560827214bf4b9d086217f77ad560245588c054995d3d9954a616ba86b554193`. Tuna-9: Q0, Q1, Q2, Q4, Q6, Q8, not Q3
or Q7; 43 `cz` (fewest of 20 seeds; median 45), translated gate by gate so every rotation stays a multiple
of 5°; the platform does no routing, so 43 is what runs. IQM: 20 seeds at level 3 against the calibration
read at step zero; the candidate sent is the one with the lowest estimate by the registered formula, taken
over each used coupler's and qubit's own figures (ties: fewest `cz`), and that estimate is IQM's in the
prediction. Its client sends a circuit as given, with no routing. (6) Tuna-9 is INCOMPLETE without ten
replicates by 2027-01-15. IQM credits are undefined: step zero measures what a small job deducts; IQM runs
as many replicates, up to ten, as free credits cover; under five is INCOMPLETE. (7) **Step zero on both:**
the chain circuit (expecting 000111), smallest allowed shots; bit order, what returns, the vendor's job
ID. (8) **Mitigation:** IBM none; IQM set explicitly to heralding none, dynamical decoupling off, no
active reset; Quantum Inspire has no option. (9) **Prediction**, in that amendment: IQM against IBM; none
for Tuna-9. **Day yardstick:** `ibm_kingston` and IQM run a second day, credits permitting.
