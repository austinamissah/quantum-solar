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


def check_seed_table(doc: str) -> None:
    """The real day's level-3 per-seed rows, and the sentences that summarize them."""
    real = "T24/cp5band (real day)"
    arms = (ARMS[0], ARMS[1], ARMS[2])
    lead_in = "Per-seed counts on the real day at level 3, reps=1:"
    assert lead_in in doc, "the per-seed table's lead-in is gone"
    lines = doc[doc.index(lead_in):].splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| seed"))
    header = [c.strip() for c in lines[start].strip().strip("|").split("|")]
    assert header == ["seed", "heavy-hex `cz`", "heavy-hex RZZ", "square `cz`"]
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append([int(c) for c in line.strip().strip("|").split("|")])
    per_arm = [counts(real, 1, t, b, 3) for t, b in arms]
    assert rows == [[seed, *(c[i] for c in per_arm)]
                    for i, seed in enumerate(DATA["real_seeds"])], (
        "per-seed rows are not the stored counts, seed for seed")

    base, rzz, square = per_arm
    flat = flatten(doc)
    m = re.search(r"that arm is above the `cz` baseline on all (\d+) seeds, and its smallest "
                  r"count, (\d+), is above the baseline's largest, (\d+)", flat)
    assert m, "the per-seed RZZ sentence is gone"
    assert [int(g) for g in m.groups()] == [len(base), min(rzz), max(base)]
    assert min(rzz) > max(base), "the sentence says the arms do not overlap; they do"
    m = re.search(r"The square lattice with `cz` is above the baseline on (\d+) of (\d+) seeds",
                  flat)
    assert m, "the per-seed square-lattice sentence is gone"
    assert [int(g) for g in m.groups()] == [sum(s > b for s, b in zip(square, base)), len(base)]


#: The sentences that bound the result. Each is asserted whole.
CAVEATS = (
    "WITHIN FLOWN RANGE is not a case for submitting the 6-slot circuit.",
    "One `rzz` is counted as one `cz`.",
    "The square-lattice columns are a connectivity counterfactual.",
    "The real day stays far out of reach in every arm.",
    "Neither reversal is explained here.",
    "Both reversals remain unexplained.",
)


def check_caveats(doc: str) -> None:
    flat = flatten(doc)
    for sentence in CAVEATS:
        assert sentence in flat, f"caveat dropped: {sentence!r}"


CHECKS = (check_tables, check_verdicts, check_prose, check_seed_table, check_caveats)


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


#: Where the older "No encoding makes it submittable" sentence points at this study,
#: and the link the file uses to reach the write-up. The README carried a second copy
#: until it was cut down to link to LESSONS section 2.
POINTERS = {
    "docs/LESSONS.md": "(results/gate-count-study.md)",
}


def check_pointer(text: str, link: str) -> None:
    """The free-plan figure restated beside the sentence, with its level and its bound."""
    flat = flatten(text)
    assert "No encoding makes it submittable" in flat, "the sentence the pointer follows is gone"
    tail = flat[flat.index("No encoding makes it submittable"):]
    _, _, flown = plan_thresholds()
    free = med(PRIMARY, 1, "heavy_hex", "fractional", 1)
    m = re.search(r"holds for encodings\..{0,200}?fractional-gate arm.{0,80}?median of "
                  r"\*{0,2}([\d.]+)\*{0,2} two-qubit gates at `optimization_level=(\d)`.{0,60}?"
                  r"under (\d+) but still not a case for submitting", tail)
    assert m, "the pointer no longer states the count, its level and the bound"
    assert (float(m.group(1)), int(m.group(2)), int(m.group(3))) == (free, 1, flown)
    assert free <= flown, "'under' no longer describes the count"
    assert link in tail[m.end():m.end() + 250], "the pointer lost its link to the write-up"


@pytest.mark.parametrize("relative", POINTERS)
def test_the_submittable_sentence_points_here(relative):
    text = (ROOT / relative).read_text()
    check_pointer(text, POINTERS[relative])
    for old, new in (("271.5", "261.5"), ("`optimization_level=1`, ", "`optimization_level=3`, "),
                     ("but still not a case for", "and so a case for"),
                     ("gate-count-study.md", "gate-count.md")):
        # Mutate inside the pointer only: other passages quote these strings too.
        start = text.index("holds for encodings.")
        head, body = text[:start], text[start:start + 700]
        pattern = r"\s+".join(re.escape(word) for word in old.split(" "))
        mutated, hits = re.subn(pattern, new, body)
        assert hits, f"{relative}: {old!r} is not in the pointer"
        with pytest.raises(AssertionError):
            check_pointer(head + mutated + text[start + 700:], POINTERS[relative])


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
    ("a per-seed count moved", check_seed_table, "| 2 | 4312 | 5056 | 4889 |",
     "| 2 | 4312 | 5046 | 4889 |"),
    ("per-seed rows reordered", check_seed_table,
     "| 0 | 4520 | 5140 | 4822 |\n| 1 | 4293 | 5101 | 4593 |",
     "| 0 | 4293 | 5101 | 4593 |\n| 1 | 4520 | 5140 | 4822 |"),
    ("square-lattice seed tally inflated", check_seed_table, "on 4 of 5 seeds", "on 5 of 5 seeds"),
    ("per-seed reversal claimed explained", check_caveats,
     "Both reversals remain unexplained.", ""),
]


@pytest.mark.parametrize("label,check,old,new", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_each_guard_fires_on_its_mutation(label, check, old, new):
    assert DOC.count(old) == 1, f"{label}: the text to mutate is not present exactly once"
    with pytest.raises(AssertionError):
        check(DOC.replace(old, new))


# --- the exploratory follow-up on the real day ---------------------------------

REVERSAL_DOC = (ROOT / "docs" / "results" / "real-day-level3-reversal.md").read_text()
REVERSAL = json.loads((ROOT / "docs" / "results" / "real_day_level3_reversal.json").read_text())
REVERSAL_ROWS = {"heavy-hex, level 1": ("heavy_hex", 1), "heavy-hex, level 3": ("heavy_hex", 3),
                 "square, level 1": ("square", 1), "square, level 3": ("square", 3)}


def reversal_seeds(topology: str, level: int) -> list[tuple[int, int, int, float]]:
    """Per seed: swaps, `cz` count, RZZ count from the same routed circuit, implied merges."""
    out = []
    for seed in REVERSAL["seeds"]:
        cell = REVERSAL["cells"][f"{topology}|cz|{level}|{seed}"]
        assert cell["other_basis"]["basis"] == "fractional"
        swaps, cz, rzz = cell["swaps"], cell["same_basis"]["gates"], cell["other_basis"]["gates"]
        out.append((swaps, cz, rzz, (2 * REVERSAL["interactions"] + 3 * swaps - cz) / 2))
    return out


def check_reversal(doc: str) -> None:
    """The write-up's one table and its prose figures, recomputed from the run's output."""
    flat = flatten(doc)
    interactions = REVERSAL["interactions"]
    assert interactions == DATA["circuits"]["T24/cp5band (real day)"]["couplings"]
    assert f"2 × {interactions:,} + 3 × swaps" in flat and REVERSAL["qiskit"] in flat

    lines = doc.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| | swaps"))
    rows = {}
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows[cells[0]] = [float(c) for c in cells[1:]]
    assert set(rows) == set(REVERSAL_ROWS), "the table's rows are not the four arms"
    for label, (topology, level) in REVERSAL_ROWS.items():
        columns = list(zip(*reversal_seeds(topology, level)))
        assert rows[label] == [float(median(c)) for c in columns], f"{label}: not the medians"

    heavy, square = reversal_seeds("heavy_hex", 3), reversal_seeds("square", 3)
    m = re.search(r"half the interactions, (\d+): they are (\d+) to (\d+) on heavy-hex and "
                  r"(\d+) to (\d+) on the square lattice", flat)
    assert m, "the merge-range sentence is gone"
    merges = [[s[3] for s in arm] for arm in (heavy, square)]
    assert [int(g) for g in m.groups()] == [
        interactions // 2, min(merges[0]), max(merges[0]), min(merges[1]), max(merges[1])]
    m = re.search(r"the RZZ basis is (\d+) to (\d+) gates above `cz`", flat)
    gaps = [rzz - cz for _, cz, rzz, _ in heavy]
    assert m and [int(g) for g in m.groups()] == [min(gaps), max(gaps)], "outcome 3's range"

    # The five outcomes, each as the data has it; the verdict line stands on all five.
    none_occurred = (
        all(s[3] == 0 for t in ("heavy_hex", "square") for s in reversal_seeds(t, 1))
        and all(REVERSAL["cells"][f"{t}|cz|{lvl}|{seed}"]["swaps"]
                == REVERSAL["cells"][f"{t}|fractional|{lvl}|{seed}"]["swaps"]
                for t in ("heavy_hex", "square") for lvl in (1, 3) for seed in REVERSAL["seeds"])
        and min(gaps) > 0
        and all(rzz == interactions + 3 * swaps for t in ("heavy_hex", "square")
                for lvl in (1, 3) for swaps, _, rzz, _ in reversal_seeds(t, lvl))
        and all(rzz < cz and 0 <= m_ <= interactions for _, cz, rzz, m_ in square))
    assert ("## Verdict: none of the plan's five outcomes occurred" in doc) == none_occurred
    assert REVERSAL["guard"] == {"checked": 40, "mismatches": 0}
    for caveat in ("The merges were inferred, not counted.",
                   "The hypothesis was fitted to these counts",
                   "Exploratory and post hoc, not scored."):
        assert caveat in flat, f"caveat dropped: {caveat!r}"


def test_reversal_write_up_matches_its_data():
    check_reversal(REVERSAL_DOC)
    # The same-basis counts in the new file are the committed study's, seed for seed.
    for key, cell in REVERSAL["cells"].items():
        topology, basis, level, seed = key.split("|")
        assert cell["same_basis"]["gates"] == counts(
            "T24/cp5band (real day)", 1, topology, basis, int(level))[int(seed)]


@pytest.mark.parametrize("old,new", [
    ("| heavy-hex, level 3 | 1301 | 4520 | 5131 | 924 |", "| heavy-hex, level 3 | 1301 | 4520 | 5131 | 1024 |"),
    ("| square, level 3 | 990 |", "| square, level 3 | 980 |"),
    ("768 to 1018 on heavy-hex", "868 to 1018 on heavy-hex"),
    ("308 to 808", "408 to 808"),
    ("none of the plan's five outcomes occurred", "outcome 3 of the plan's five occurred"),
    ("**The merges were inferred, not counted.**", ""),
])
def test_reversal_guard_fires_on_its_mutation(old, new):
    assert REVERSAL_DOC.count(old) == 1, f"{old!r} is not present exactly once"
    with pytest.raises(AssertionError):
        check_reversal(REVERSAL_DOC.replace(old, new))
