# quantum-solar

[![tests](https://github.com/austinamissah/quantum-solar/actions/workflows/tests.yml/badge.svg)](https://github.com/austinamissah/quantum-solar/actions/workflows/tests.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.22105805.svg)](https://doi.org/10.5281/zenodo.22105805)

I wanted to know when a home battery should charge and discharge, and what that is worth.
For a home in Golden, Colorado the answer is $438 a year under Xcel's Colorado RE-TOU rates in
effect through December 2026, and that number has a closed form: 8 kWh of peak-hour
discharge, times each season's peak/off-peak price spread, summed over the year's 251
non-holiday weekdays. I built an exact classical optimizer to confirm it on all 365 days.

Scheduling is often named as a problem quantum computers should be good at, so the second
question was how today's machines do on this one. It is small enough to solve exactly, so
every quantum result is graded against an answer already known to be correct. On free
plans and free credits I ran it on IBM's hardware, then compared one circuit across
vendors ([six machines, four with a score](docs/VENDORS.md)). The answer is not yet: the encoding of
the problem is correct (proved sound, and checked against exhaustive enumeration at 2 to 4
slots and the exact DP at every size), but the 6-slot circuit needs 348 two-qubit gates,
and at 290 almost no signal survived. What the work found along the way is under
[Results](#results), and each prediction was written down before its run
([docs/PREDICTIONS.md](docs/PREDICTIONS.md)).

**New to quantum computing, or here to learn rather than to use the code?** Start
with [docs/LESSONS.md](docs/LESSONS.md), which assumes no knowledge of this repo.

## Example schedule

One real summer weekday for a 5 kW PV + 10 kWh battery home in Golden, Colorado.
Every input is real and season-coherent: NREL PVWatts solar, Xcel's Colorado RE-TOU
time-of-use price, and an NREL ResStock household load profile. The battery drains through the whole 5–9pm peak, selling
at $0.381/kWh what it buys back at $0.139/kWh, and returns to its starting level by
midnight. The day's bill is **$0.36 against $2.29** with the battery sitting idle —
**$1.93 saved**.

![Cost-optimal battery schedule for a real Colorado summer weekday](docs/figures/web/schedule_real_day.png)

**Read the peak window, not the individual bars.** Only the four discharge hours
are forced: **2,448 minimal-cost plans tie** on this day. The lone green bar just
after the peak is forced in kind but not in placement: the day must end where it
started, and every post-peak hour is priced the same. **Charging follows the
price, not the solar**: under net metering the plan depends on the price curve
alone, and this is not advice to "charge on surplus solar". The tie-break, the
derivation and the one assumption that breaks it are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
*Regenerate with `python scripts/make_real_schedule_figure.py`.*

## Results

**The annual bill**, for a 5 kW PV + 10 kWh battery in Golden, CO on the Xcel
RE-TOU tariff, all 365 days solved exactly:

| Counterfactual | Annual bill |
| --- | --- |
| No system (`price × load`) | **$1734.55** |
| Solar only (battery idle, `price × (load − generation)`) | **$764.56** |
| Solar + optimal battery | **$326.22** |

- **Solar saves ≈ $969.99/yr**, a figure that rests on net metering: at a quarter
  of retail export credit it falls to **$635.43/yr**.
- **The battery alone saves ≈ $438.34/yr**, lossless and net-metered; at a
  realistic **0.90 AC round trip** it is **$388.86/yr**. The two legs move in
  opposite directions under a worse export credit, so they are never summed.
- **Rate is the axis that pays**:
  `saving = min(capacity_kWh, rate_kW × peak_hours) × price_spread`.
- **It does not pay back.** At a 0.90 round trip a ~$11,500 install pays back in
  **~30 years** against a ~10-year warranty, **[24.2, 29.6] years** across the
  export-credit range. Backup and resilience are not priced here.

The sweeps, the tariff snapshot and its caveats are in
[`docs/results/capacity-rate-sensitivity.md`](docs/results/capacity-rate-sensitivity.md).

**The quantum findings.** Three things have to be right before QAOA works on a
constrained problem: the **encoding** has to be sound, the **penalty weight** has to be scaled,
and the rule that **selects a tuning** has to track what is actually wanted. Each
failure is invisible in the metric one would naturally watch.
[`docs/FINDINGS.md`](docs/FINDINGS.md) says which of the three is new and which are
rediscoveries: the **soundness guarantee** on the checkpoint encoding is the part
that appears not to exist elsewhere, and the penalty-weight and selection rules are
**known ideas** whose cost is measured here. The penalty weight, the most
self-contained of the three, is [`docs/LESSONS.md`](docs/LESSONS.md) §1. This is
not a claim of quantum advantage: `dp_solve` returns the exact optimum for these
instances in microseconds.

**On hardware.** On July 11, 2026 the four smallest tuned circuits ran on `ibm_fez`. The
total-variation distance from the ideal simulation rose from 0.12 to 0.46 as the transpiled
two-qubit gate count grew from 37 to 290, and only the smallest circuit kept a signal clearly
above random guessing. Gate count, not qubit count, is the binding resource
([`docs/LESSONS.md`](docs/LESSONS.md) §2). Later pre-registered runs each answered one question:
does the slack-free encoding degrade less than the exact one (yes, and it replicated); how much
does one circuit vary from run to run (a 10-replicate spread); does a second QAOA layer help net
of noise (yes, replicated); does compiling to native RZZ gates beat `cz` (yes on the registered
measure, replicated; at two layers other measures disagree). The same circuit then ran on IQM's, Rigetti's
and Quantum Inspire's machines, and all three degraded more than IBM's
([six machines at a glance](docs/VENDORS.md)). Each is written up in
`docs/results/`. **On IBM, in total: 10 jobs, 193 circuits, 1,158,648 shots, 331 seconds of QPU time**,
every one listed in [`docs/results/hardware-jobs.md`](docs/results/hardware-jobs.md).

## Installation

Requires Python 3.12 or newer.

```bash
git clone https://github.com/austinamissah/quantum-solar.git
cd quantum-solar
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # qiskit, qiskit-aer, numpy, scipy, matplotlib, jupyter, pytest
pip install -e . --no-deps        # install the quantum_solar package (src layout)
pytest -m "not slow"              # fast unit tests; plain `pytest` adds the slow QAOA runs
```

The exact classical solvers need only **numpy**; qiskit loads on first use of
`QAOASolver` or `qubo_to_ising`. CI runs the fast suite on every push and pull
request, and the full suite weekly.

## Run the demo

```bash
python -m quantum_solar
```

**No network, no API key, no notebook**: it runs on committed data and prints one
real Colorado day's plan, the 365-day savings split, the sizing rule and payback:

```
  hour       0  3  6  9  12 15 18 21
  price      ▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁████▁▁▁   $0.139 … $0.381/kWh
  plan       CCC··············DDDDC··   C charge · D discharge · · idle
  level      ▅▇███████████████▇▅▄▂▄▄▄   0 … 10 kWh

  bill $0.36   ·   idle battery $2.29   ·   battery saves $1.93
```

```bash
python -m quantum_solar --round-trip 0.90 --export-ratio 0.25   # realistic, not the defaults
python -m quantum_solar --capacity 20 --rate 5                  # sizing
python -m quantum_solar --day 17 --day-only                     # a winter weekday
python -m quantum_solar --quantum                               # QAOA vs the exact solvers
```

Every figure is recomputed exactly (~2.5 s for the full run, ~0.1 s with
`--day-only`), and `tests/test_cli.py` pins the dollar figures against the table
above. For the quantum half and the plots, `jupyter lab notebooks/demo.ipynb`; its
real-data cells need an `NREL_API_KEY`.

## Documentation

- [`docs/FINDINGS.md`](docs/FINDINGS.md) — **what is actually new here and what is
  not**, positioned against the published literature, with the test behind every
  number. Read this before citing anything.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — how the pipeline fits together,
  the invariants that are easy to break, data provenance, the simulator, hardware
  submission, open items, and conventions. Start here before changing anything.
- [`docs/LESSONS.md`](docs/LESSONS.md) — a standalone field report on what went
  wrong in this project and what each mistake cost. Readable on its own.
- [`docs/VENDORS.md`](docs/VENDORS.md) — **the vendor comparison**: one circuit on six
  machines from five vendors, in one table, with how each platform was to use.
- [`docs/PREDICTIONS.md`](docs/PREDICTIONS.md) — every registered prediction in one
  table, with what the run returned and whether it held, and the process figure.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — the forks where a cheaper or more
  flattering option was available, and what taking the other one cost.
- `docs/plans/` — pre-registrations, written before the runs they describe.
  `docs/results/` — the corresponding write-ups, including the retractions.

## Citation

Each release is archived on Zenodo under the concept DOI
[`10.5281/zenodo.22105805`](https://doi.org/10.5281/zenodo.22105805), with the
metadata in `CITATION.cff`.

> Amissah, A. (2026). *quantum-solar: an exactly-solved battery-scheduling instance
> for QAOA method work, with a slack-free encoding* (v1.0.2). Zenodo.
> https://doi.org/10.5281/zenodo.22105805

## How this work gets made

Built with help from an AI assistant, Claude Code: it wrote and debugged much of the
code, ran the prior-art searches, and helped draft the docs. The experiments, the
registered predictions, the claims and their strength, and any errors are mine.
Working method: https://amissah.net/about#how-its-made
