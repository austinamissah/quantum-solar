"""The cross-vendor plan's figures against the seeded simulation it cites. No network."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cross_vendor_power as power  # noqa: E402

PLAN = ROOT / "docs" / "plans" / "hardware-run-cross-vendor.md"
FLAT = " ".join(PLAN.read_text().split())


def pct(x: float) -> str:
    return "over 99%" if x > 0.995 else f"{x:.0%}"


def test_the_floor_is_the_simulated_perfect_machine():
    mean, sd = power.floor()
    assert f"**{mean:.4f}** (sd {sd:.4f} a replicate)" in FLAT
    assert f"{mean:.2f}" == "0.22" and f"(contains {mean:.4f})" in FLAT


def test_the_table_rows_are_the_replicates_prices_and_power():
    rows = re.findall(r"\| (\d) \| `?([^|`]+)`? \| [^|]+\| (\d+) × 998 \| \$([\d.]+) \| ([^|]+) \|([^|]*)\|",
                      PLAN.read_text())
    assert [r[1] for r in rows] == list(power.REPLICATES)
    assert [int(r[0]) for r in rows] == [1, 1, 1, 2, 3]
    for _, machine, n, price, cell, against_ibm in rows:
        assert int(n) == power.REPLICATES[machine]
        assert float(price) == power.cost(machine)
        assert cell.strip() == (f"{pct(power.power_above_floor(0.10, int(n)))} / "
                                f"{pct(power.power_above_floor(0.15, int(n)))}")
        want = "" if machine == "ibm_kingston" else f"{power.power_pair(0.10, int(n), 0.20, 10):.0%}"
        assert against_ibm.strip() == want
    assert power.SHOTS == 998 and "normalized TVD at 998 shots" in FLAT
    assert "separates from IBM (ε 0.20) at ε 0.10, four comparisons" in PLAN.read_text()


def test_the_total_is_under_the_cap_with_the_second_day():
    assert f"with the second day, **${power.total_cost():.2f}, plus step zero.**" in FLAT
    assert power.total_cost() + 10 < power.CAP == 500 and "hard cap of **$500**" in FLAT
    assert "IBM, IQM and Rigetti run again another day" in FLAT
    assert "(25 free ones held)" in FLAT


def test_the_comparison_design_choices_hold_in_the_simulation():
    """Not quoted in the plan any more, but the reasons for two of its choices."""
    five = power.power_pair(0.10, 5, 0.20, 10)
    assert power.power_pair(0.10, 10, 0.20, 10, shots=499) < five          # 5 x 998 beats 10 x 499
    assert power.power_pair(0.10, 5, 0.20, 10, level=0.995) < five        # four comparisons beat ten
    assert power.cost("IonQ Forte-1") == round(5 * (2 * 0.18 + 998 * 0.048), 2) == 241.32
    assert power.PAIR_LEVEL == 0.9875 and "Welch interval at the 98.75% level" in FLAT
    assert power.power_pair(0.20, 10, 0.20, 10) < 0.0125 * 1.5   # false positives at the level


def test_the_simulation_is_seeded():
    assert power.power_pair(0.10, 5, 0.20, 10) == power.power_pair(0.10, 5, 0.20, 10)
    assert power.power_pair(0.10, 5, 0.20, 10) != power.power_pair(0.10, 5, 0.20, 10, seed=1)


def test_the_draft_is_short_and_says_what_it_is():
    import json
    import cross_vendor_run as run

    registered, _, notes = PLAN.read_text().partition("\n**Note, 2026-12-20, step zero")
    assert len(registered.splitlines()) <= 50 and len(notes.splitlines()) <= 9
    for deviation in ("sent IonQ's step-zero task to Forte-1 while it was in maintenance",
                      "canceled and refunded", "identity gate on the four idle ones",
                      'only that or "Standard", at a price increase of zero',
                      'Six tasks then failed with "Edge component failed" on three machines',
                      "step zero is paused pending their reply"):
        assert deviation in FLAT, deviation
    assert ("**Status: REGISTERED 2026-12-20. Step-zero test tasks were sent and step zero is paused "
            "(see the dated note); the main run has not started.**") in FLAT
    for sentence in (
        "It ranks no vendor in general.", "deciding no verdict",
        "no prediction where it is within 0.05 of IBM's, in that unit",
        "ε̂ = 1 − (1 − e₂)^g (1 − e_r)^6",
        "one OpenQASM file, identical for the four Open Quantum machines, with default options",
        "its SHA-256 goes in the amendment",
        "each IonQ replicate is two tasks of 499 shots, pooled",
        "every replicate then uses that one machine, and the record says which",
        "re-sends the saved reps=1 `cz` + `rzz` circuit", "registered angles",
        "AQT and IonQ credits are bought only after each passes step zero",
        "refuses one the balance cannot cover", "keeps to ten active jobs (the Public limit)",
        "no evidence of which device ran is flagged for a decision", "(25 free ones held)",
        "replaces Forte-1 only if Forte-1 is not accepting jobs when the IonQ stage starts",
        "g is ours, not the vendor's",
        "(20 seeds, level 3, median)", "no executed circuit, no vendor job ID",
        "mitigation is whatever the platform applies and cannot be confirmed",
        f'Results are labeled "{run.PROVENANCE}"',
        "step zero's calibration file, else the vendor's published figure, with source and date",
        "Kuhn, R., Armbruster, O., & Wold, B. (2026). Open Quantum: An open infrastructure layer "
        "for quantum computing [Preprint]. Zenodo. https://doi.org/10.5281/zenodo.22103261",
    ):
        assert sentence in FLAT, sentence
    # the facts the plan states about the platform, against the saved snapshot and the script
    targets = json.loads(run.TARGETS.read_text())["machines"]
    assert {tuple(m["configuration_options"]) for m in targets.values()} == {
        ("disable_qubit_rewiring", "shots")} and "`shots` and `disable_qubit_rewiring`" in FLAT
    step_zero = run.run_stage("step-zero", None, quote=False, yes_spend_money=False)
    assert f"${sum(t['list_price'] for t in step_zero):.2f} at list" in FLAT
    assert {t["machine"]: t["shots"] for t in step_zero}["IonQ Forte-1"] == 100
    assert "20 shots, 100 on IonQ, its minimum" in FLAT


def test_the_pinned_estimate_is_the_stated_formula():
    assert power.reported_error_estimate(0.0, 43, 0.0) == 0.0
    assert power.reported_error_estimate(0.005, 43, 0.02) == pytest.approx(
        1 - 0.995 ** 43 * 0.98 ** 6)
    # with no readout term it is the fractional plan's product over two-qubit gates
    assert power.reported_error_estimate(0.002, 35, 0.0) == pytest.approx(1 - 0.998 ** 35)

