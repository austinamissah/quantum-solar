"""`docs/results/gate-count-study.md` against the counts that produced it.

Every median in the three tables, every percentage beside one, the verdict table
and the prose figures are recomputed from the raw per-seed counts in
`gate_count_study.json`. The stored medians and the stored verdicts are not trusted:
both are re-derived here, with the thresholds read from the plan rather than from the
script or the write-up.

The checks are functions over text so the mutations at the bottom can run them
against an edited copy. Each mutation first asserts that the text it changes is
present, because a replacement that matches nothing leaves the document intact and
reports the guard as working.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import median

import pytest

from _markdown import MINUS, flatten

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "results" / "gate-count-study.md").read_text()
PLAN = (ROOT / "docs" / "plans" / "gate-count-study.md").read_text()
SCRIPT = (ROOT / "scripts" / "gate_count_study.py").read_text()
DATA = json.loads((ROOT / "docs" / "results" / "gate_count_study.json").read_text())

PRIMARY = "T6/cp3band"
ARMS = (("heavy_hex", "cz"), ("heavy_hex", "fractional"), ("square", "cz"),
        ("square", "fractional"))
#: Lead-in sentence of each table, and the (level, reps) cell it reports.
TABLES = {
    "Level 3, reps=1.": (3, 1),
    "Level 1, reps=1,": (1, 1),
    "Level 3, reps=2:": (3, 2),
}


def counts(circuit: str, reps: int, topology: str, basis: str, level: int) -> list[int]:
    return DATA["cells"][f"{circuit}|reps{reps}|{topology}|{basis}|o{level}"]["gates"]["counts"]


def med(circuit: str, reps: int, topology: str, basis: str, level: int) -> float:
    """Recomputed from the raw counts, not read from the stored summary."""
    return float(median(counts(circuit, reps, topology, basis, level)))


def table_after(text: str, lead_in: str) -> list[list[str]]:
    """Body rows of the first table following ``lead_in``."""
    assert lead_in in text, f"lead-in {lead_in!r} is gone; the table cannot be located"
    lines = text[text.index(lead_in):].splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| circuit"))
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append([c.strip().replace("*", "") for c in line.strip().strip("|").split("|")])
    return rows


def parse_cell(cell: str) -> tuple[float, float | None]:
    """``259.5 (−6.3%)`` -> (259.5, -6.3); a bare ``277`` -> (277.0, None)."""
    m = re.fullmatch(r"([\d.]+)(?: \(([+%s])([\d.]+)%%\))?" % MINUS, cell)
    assert m, f"unparseable cell {cell!r}"
    value = float(m.group(1))
    if m.group(2) is None:
        return value, None
    return value, (-1 if m.group(2) == MINUS else 1) * float(m.group(3))


def plan_thresholds() -> tuple[float, float, int]:
    flat = flatten(PLAN)
    p1 = re.search(r"P1: native RZZ on heavy-hex removes at least (\d+)%", flat)
    p2 = re.search(r"P2: a square lattice with `cz` removes at least (\d+)%", flat)
    rule = re.search(r"is compared with \*\*(\d+)\*\*", flat)
    assert p1 and p2 and rule, "the plan no longer states its thresholds in the pinned form"
    return int(p1.group(1)) / 100, int(p2.group(1)) / 100, int(rule.group(1))


# --- the checks, as functions over the write-up's text -------------------------

def check_tables(doc: str) -> None:
    seen = 0
    for lead_in, (level, reps) in TABLES.items():
        rows = table_after(doc, lead_in)
        expected = [c for c in DATA["circuits"] if f"{c}|reps{reps}|heavy_hex|cz|o{level}"
                    in DATA["cells"]]
        assert [r[0] for r in rows] == expected, f"{lead_in} rows are not the compiled circuits"
        for row in rows:
            circuit, cells = row[0], row[1:]
            if len(cells) == 5:  # the first table also carries qubits
                assert int(cells[0]) == DATA["circuits"][circuit]["qubits"], (
                    f"{circuit}: qubit count is not the QUBO's")
                cells = cells[1:]
            base = med(circuit, reps, "heavy_hex", "cz", level)
            for (topology, basis), cell in zip(ARMS, cells, strict=True):
                value, percent = parse_cell(cell)
                truth = med(circuit, reps, topology, basis, level)
                where = f"{circuit} reps={reps} level {level} {topology}/{basis}"
                assert value == truth, f"{where}: printed {value}, counts give {truth}"
                if (topology, basis) == ARMS[0]:
                    assert percent is None, f"{where}: the baseline carries no percentage"
                else:
                    assert percent == round(100 * (truth / base - 1), 1), (
                        f"{where}: printed {percent}%, counts give "
                        f"{100 * (truth / base - 1):.2f}%")
                seen += 1
    assert seen == 56, f"checked {seen} cells; three tables of 5, 5 and 4 rows hold 56"


def check_verdicts(doc: str) -> None:
    """Outcome words re-derived from the counts and the plan's own thresholds."""
    p1_floor, p2_floor, flown = plan_thresholds()
    base = med(PRIMARY, 1, "heavy_hex", "cz", 3)
    p1 = 1 - med(PRIMARY, 1, "heavy_hex", "fractional", 3) / base
    p2 = 1 - med(PRIMARY, 1, "square", "cz", 3) / base
    free = med(PRIMARY, 1, "heavy_hex", "fractional", 1)

    rows = {}
    for line in doc.splitlines():
        m = re.match(r"\| \*\*(P1|P2|rule)\*\* \|", line)
        if m:
            rows[m.group(1)] = [c.strip() for c in line.strip().strip("|").split("|")]
    assert set(rows) == {"P1", "P2", "rule"}, "the verdict table lost a row"

    for name, reduction, floor in (("P1", p1, p1_floor), ("P2", p2, p2_floor)):
        printed = re.search(r"\*\*([\d.]+)%\*\*", rows[name][2])
        assert printed and float(printed.group(1)) == round(100 * reduction, 1), (
            f"{name}: printed reduction is not {100 * reduction:.2f}%")
        assert f"at least {floor:.0%}" in rows[name][1], f"{name}: floor is not the plan's"
        outcome = "held" if reduction >= floor else "falsified"
        assert rows[name][3] == f"**{outcome}**", (
            f"{name}: outcome column says {rows[name][3]}, the counts say {outcome}")

    assert f"**{free:g}**" in rows["rule"][2], "rule: printed median is not the counts'"
    assert str(flown) in rows["rule"][1], "rule: threshold is not the plan's"
    outcome = "WITHIN FLOWN RANGE" if free <= flown else "OUTSIDE"
    assert rows["rule"][3] == f"**{outcome}**", "rule: verdict is not what the counts give"

    stored = DATA["verdicts"]
    assert (stored["P1"]["verdict"], stored["P2"]["verdict"], stored["rule"]["verdict"]) == (
        "held" if p1 >= p1_floor else "falsified",
        "held" if p2 >= p2_floor else "falsified", outcome), "stored verdicts disagree"

    heading = re.search(r"^## Verdict: (.+)$", doc, re.M)
    assert heading, "the verdict heading is gone"
    both_failed = p1 < p1_floor and p2 < p2_floor
    assert ("both directional predictions FALSIFIED" in heading.group(1)) == both_failed
    assert outcome in heading.group(1), "the heading's rule verdict is not the counts'"


def check_prose(doc: str) -> None:
    flat = flatten(doc)
    free = counts(PRIMARY, 1, "heavy_hex", "fractional", 1)
    _, _, flown = plan_thresholds()

    m = re.search(r"All (\d+) seeds of the heavy-hex RZZ arm at level 1 fall between "
                  r"(\d+) and (\d+), so every one is at or below (\d+)", flat)
    assert m, "the seed-range sentence is gone"
    assert [int(g) for g in m.groups()] == [len(free), min(free), max(free), flown]
    assert max(free) <= flown, "the sentence says every seed is inside; one is not"

    total = sum(len(c["gates"]["counts"]) for c in DATA["cells"].values())
    m = re.search(r"([\d,]+) transpilations", flat)
    assert m and int(m.group(1).replace(",", "")) == total, "transpilation count is wrong"

    m = re.search(r"\*\*median over (\d+) transpiler seeds\*\*", flat)
    assert m and int(m.group(1)) == len(DATA["seeds"]), "seed count is not the run's"

    best_free = med(PRIMARY, 1, "heavy_hex", "fractional", 3)
    m = re.search(r"best free-plan count here, ([\d.]+), is ([\d.]+)% below it", flat)
    assert m and float(m.group(1)) == best_free, "best free-plan count is not the level-3 median"
    assert float(m.group(2)) == round(100 * (1 - best_free / flown), 1)

    real = "T24/cp5band (real day)"
    smallest = min(med(real, 1, t, b, lvl) for t, b in ARMS for lvl in (1, 3))
    m = re.search(r"Its smallest median is (\d+) two-qubit gates, more than fourteen times", flat)
    assert m and float(m.group(1)) == smallest, "real day's smallest median is wrong"
    assert 14 < smallest / flown < 15, "'more than fourteen times' no longer describes it"

    for value in (DATA["qiskit"], DATA["qiskit_ibm_runtime"], DATA["plan_commit"][:7]):
        assert value in flat, f"{value} is in the data and not in the write-up"


#: The sentences that bound the result. Each is asserted whole.
CAVEATS = (
    "WITHIN FLOWN RANGE is not a case for submitting the 6-slot circuit.",
    "One `rzz` is counted as one `cz`.",
    "The square-lattice columns are a connectivity counterfactual.",
    "The real day stays far out of reach in every arm.",
    "Neither reversal is explained here.",
)


def check_caveats(doc: str) -> None:
    flat = flatten(doc)
    for sentence in CAVEATS:
        assert sentence in flat, f"caveat dropped: {sentence!r}"


CHECKS = (check_tables, check_verdicts, check_prose, check_caveats)


@pytest.mark.parametrize("check", CHECKS, ids=lambda f: f.__name__)
def test_write_up_matches_its_data(check):
    check(DOC)


def test_script_constants_are_the_plans():
    """The thresholds the script scores with, against the plan that fixed them."""
    p1_floor, p2_floor, flown = plan_thresholds()

    def constant(name: str) -> float:
        m = re.search(rf"^{name} = ([\d.]+)", SCRIPT, re.M)
        assert m, f"{name} is no longer a module constant"
        return float(m.group(1))

    assert constant("P1_FLOOR") == p1_floor
    assert constant("P2_FLOOR") == p2_floor
    assert constant("FLOWN_MAX") == flown
    assert "SEEDS = tuple(range(20))" in SCRIPT and DATA["seeds"] == list(range(20))
    assert "Transpiler seeds 0 to 19" in flatten(PLAN)


def test_the_plan_still_registers_what_was_scored():
    flat = flatten(PLAN)
    assert "*Falsified if* the reduction is below 20%." in flat
    assert "*Falsified if* the reduction is below 15%." in flat
    assert "`T6/cp3band` at reps=1" in flat


# --- mutations: each breaks one thing a check claims to protect ----------------

MUTATIONS = [
    ("a median moved", check_tables, "| **259.5 (−6.3%)** |", "| **249.5 (−6.3%)** |"),
    ("a percentage moved", check_tables, "92 (−17.1%)", "92 (−19.1%)"),
    ("a sign flipped", check_tables, "5131 (+13.5%)", "5131 (−13.5%)"),
    ("a qubit count moved", check_tables, "| **T6/cp3band** | **13** |", "| **T6/cp3band** | **12** |"),
    ("P1 flipped to held", check_verdicts,
     "| **6.3%** (277 → 259.5) | **falsified** |", "| **6.3%** (277 → 259.5) | **held** |"),
    ("P2 flipped to held", check_verdicts,
     "| **13.0%** (277 → 241) | **falsified** |", "| **13.0%** (277 → 241) | **held** |"),
    ("rule flipped", check_verdicts, "| **271.5** | **WITHIN FLOWN RANGE** |",
     "| **271.5** | **OUTSIDE** |"),
    ("heading softened", check_verdicts, "both directional predictions FALSIFIED",
     "both directional predictions held"),
    ("seed range widened", check_prose, "fall between 252 and 288", "fall between 252 and 280"),
    ("free-plan margin inflated", check_prose, "is 10.5% below it", "is 20.5% below it"),
    ("submission caveat dropped", check_caveats,
     "**WITHIN FLOWN RANGE is not a case for submitting the 6-slot circuit.**", ""),
    ("gate-kind caveat dropped", check_caveats, "**One `rzz` is counted as one `cz`.**", ""),
    ("unexplained reversal claimed explained", check_caveats,
     "Neither\nreversal is explained here.", ""),
]


@pytest.mark.parametrize("label,check,old,new", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_each_guard_fires_on_its_mutation(label, check, old, new):
    assert DOC.count(old) == 1, f"{label}: the text to mutate is not present exactly once"
    with pytest.raises(AssertionError):
        check(DOC.replace(old, new))
