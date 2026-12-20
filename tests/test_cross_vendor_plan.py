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
    assert f"{mean:.2f}" == "0.22"


def test_the_table_rows_are_the_replicates_prices_and_power():
    rows = re.findall(r"\| (\d) \| `?([^|`]+)`? \| [^|]+\| (\d+) × 1,000 \| \$([\d.]+) \| ([^|]+) \|",
                      PLAN.read_text())
    assert [r[1] for r in rows] == list(power.REPLICATES)
    assert [int(r[0]) for r in rows] == [1, 1, 1, 2, 3]
    for _, machine, n, price, cell in rows:
        assert int(n) == power.REPLICATES[machine]
        assert float(price) == power.cost(machine)
        assert cell.strip() == (f"{pct(power.power_above_floor(0.10, int(n)))} / "
                                f"{pct(power.power_above_floor(0.15, int(n)))}")
    assert power.SHOTS == 1000


def test_the_total_is_under_the_cap_with_the_second_day():
    assert f"**${power.total_cost():.2f}, plus step zero.**" in FLAT
    assert power.total_cost() + 10 < power.CAP == 500 and "hard cap of **$500**" in FLAT
    assert "`ibm_kingston`, IQM Emerald and Rigetti run again on another day" in FLAT
    assert f"${power.PER_TASK} a task plus the per-shot rate" in FLAT


def test_the_comparison_power_figures():
    ten, five = power.power_pair(0.10, 10, 0.20, 10), power.power_pair(0.10, 5, 0.20, 10)
    halved = power.power_pair(0.10, 10, 0.20, 10, shots=500)
    assert (f"separates {ten:.0%} of the time at ten replicates and {five:.0%} at IonQ's five; "
            f"ten IonQ replicates of 500 shots, same price, give {halved:.0%}") in FLAT
    assert halved < five, "five replicates of 1,000 shots is the better IonQ design"
    assert power.cost("IonQ Forte-1", 10, 500) == pytest.approx(power.cost("IonQ Forte-1"), abs=1.0)
    assert power.PAIR_LEVEL == 0.9875 and "98.75% level (four comparisons)" in FLAT
    assert power.power_pair(0.20, 10, 0.20, 10) < 0.0125 * 1.5   # false positives at the level


def test_the_simulation_is_seeded():
    assert power.power_pair(0.10, 5, 0.20, 10) == power.power_pair(0.10, 5, 0.20, 10)
    assert power.power_pair(0.10, 5, 0.20, 10) != power.power_pair(0.10, 5, 0.20, 10, seed=1)


def test_the_draft_is_short_and_says_what_it_is():
    assert len(PLAN.read_text().splitlines()) <= 45
    assert "**Status: DRAFT, not registered.**" in FLAT
    for sentence in ("It ranks no vendor in general.", "deciding no verdict",
                     "none where that estimate is within 0.05 of IBM's",
                     "re-sends the saved reps=1 `cz` + `rzz` circuit",
                     "registered angles",
                     "AQT and IonQ credits are bought only after each passes step zero",
                     "refuses one the balance cannot cover",
                     "at most ten jobs active (the Public limit)",
                     "no evidence of which device ran is flagged for a decision",
                     "the account holds 25 free ones",
                     "openquantum.com/citation"):
        assert sentence in FLAT, sentence
