"""Gates on `docs/PREDICTIONS.md` and `docs/DECISIONS.md`.

A ledger that can go stale is worth less than no ledger, so these checks are about
drift rather than about the contents being pleasant. Three things can rot here and
each has a check: a plan can be added and never scored, a linked write-up can be
renamed out from under a row, and the falsified count can drift from the prose that
states it -- which is what happened to the test count this repository already
records (`docs/LESSONS.md` section 7).

Two counts are pinned because they count different things and are easy to conflate.
Four *write-ups* headline a falsification in a verdict line, which is what
`docs/FINDINGS.md` and the README report.
Eight *predictions* are scored falsified in the ledger: `hardware-run-encoding.md`
carries two whose headings name the noise model rather than the prediction, and
`hardware-run.md`'s H1 met its own stated refutation condition. Asserting either
number alone would let the other drift.

Every count check is written as a function over text, and every one has a mutation
beside it that perturbs the document and requires the function to raise. A guard
that has never been broken has shown nothing, and one that silently matches nothing
looks identical to one that passes -- so each mutation asserts its target string is
present before changing it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from _markdown import flatten, markdown_table

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PLANS = DOCS / "plans"
RESULTS = DOCS / "results"

PREDICTIONS = DOCS / "PREDICTIONS.md"
DECISIONS = DOCS / "DECISIONS.md"
FINDINGS = DOCS / "FINDINGS.md"

PRED_TEXT = PREDICTIONS.read_text()
DEC_TEXT = DECISIONS.read_text()
FINDINGS_TEXT = FINDINGS.read_text()

#: `[label](target)` -- the ledgers carry every reference as a link so a rename
#: breaks a test rather than a reader.
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

VERDICTS = {"held", "falsified", "rule verdict", "not run"}
WORDS = {"four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "thirteen": 13, "fourteen": 14, "fifteen": 15, "twenty-six": 26, "twenty-nine": 29,
         "sixteen": 16, "thirty": 30, "seventeen": 17, "thirty-one": 31}
#: The sentence under the process figure. It sat in the README until the figure and
#: its paragraph moved into the ledger itself.
README_SENTENCE = re.compile(
    r"(\w[\w-]*) predictions were registered across (\w+) pre-registrations before the "
    r"runs they describe; (\w+) were falsified and (\w+) resolved by a decision rule")


def parse_rows(text: str) -> list[dict]:
    """One dict per scored prediction: its plan, its verdict, its result link."""
    rows = []
    for cells in markdown_table(text, "what was predicted")[1]:
        plan, result = LINK.search(cells[0]), LINK.search(cells[4])
        assert plan and result, f"a row is missing a link: {cells[0]!r} / {cells[4]!r}"
        rows.append({"plan": plan.group(2), "predicted": cells[1],
                     "happened": cells[2], "verdict": cells[3].strip("*_ "),
                     "result": result.group(2)})
    return rows


def tally(rows: list[dict]) -> dict[str, int]:
    counts = {v: 0 for v in VERDICTS}
    for row in rows:
        counts[row["verdict"]] += 1
    return counts


ROWS = parse_rows(PRED_TEXT)

#: Verdict words that belong to the table of predictions and to nothing else.
PREDICTION_VERDICT = re.compile(r"\b(held|falsified|rule verdicts?|not run)\b", re.I)
EXPLORATORY_LINE = re.compile(r"^Exploratory, not scored: (.+)$", re.M)


def parse_exploratory(text: str) -> list[dict]:
    """Plans on the "Exploratory, not scored" line: each a plan link and a result link."""
    line = EXPLORATORY_LINE.search(text)
    assert line, "the 'Exploratory, not scored' line is gone"
    assert not PREDICTION_VERDICT.search(line.group(1)), (
        f"the exploratory line carries a prediction verdict: {line.group(1)!r}")
    links = LINK.findall(line.group(1))
    plans = [target for _, target in links if target.startswith("plans/")]
    results = [target for _, target in links if not target.startswith("plans/")]
    assert plans and len(plans) == len(results), "each exploratory plan links one result"
    return [{"plan": p, "result": r} for p, r in zip(plans, results)]


EXPLORATORY = parse_exploratory(PRED_TEXT)


def check_one_place_per_plan(pred_text: str, plan_files: set[str]) -> None:
    """Every plan file is scored in the table or listed as exploratory, never both."""
    scored = {Path(r["plan"]).name for r in parse_rows(pred_text)}
    exploratory = {Path(r["plan"]).name for r in parse_exploratory(pred_text)}
    both = scored & exploratory
    assert not both, f"plans both scored and listed as exploratory: {sorted(both)}"
    missing = plan_files - scored - exploratory
    assert not missing, f"plans neither scored nor listed: {sorted(missing)}"
    extra = (scored | exploratory) - plan_files
    assert not extra, f"entries naming no plan file: {sorted(extra)}"


def writeups_headlining_a_falsification(results: Path = RESULTS) -> list[Path]:
    """Write-ups whose own text carries the verdict word, as the prose counts them.

    The literal uppercase token, which these documents use only in a verdict line;
    `scripts/make_process_figure.py` uses the same rule as a cross-check against the
    ledger. The generated provenance table makes no claims and is excluded there and
    here.
    """
    return [p for p in sorted(results.glob("*.md"))
            if p.name != "hardware-jobs.md" and "FALSIFIED" in p.read_text()]


# --- the three checks that carry the file, as functions over text -------------

def check_header_tally(pred_text: str) -> None:
    """The ledger's own summary line against the rows underneath it."""
    rows = parse_rows(pred_text)
    counts = tally(rows)
    stated = re.search(
        r"\*\*Counts: (\d+) predictions .*? (\d+) held, (\d+) falsified, "
        r"(\d+) rule verdicts, (\d+) not run\.\*\*", flatten(pred_text))
    assert stated, "the header no longer states its counts in the pinned form"
    assert int(stated.group(1)) == len(rows), "header total is not the row count"
    assert int(stated.group(2)) == counts["held"], "header 'held' is not the row count"
    assert int(stated.group(3)) == counts["falsified"], "header 'falsified' is not the row count"
    assert int(stated.group(4)) == counts["rule verdict"], "header 'rule verdict' is not the row count"
    assert int(stated.group(5)) == counts["not run"], "header 'not run' is not the row count"


def check_prose_agrees(pred_text: str, findings_text: str, results: Path = RESULTS) -> None:
    """The ledger against every count stated in prose elsewhere in the repository."""
    flat = flatten(findings_text)
    assert "Five write-ups report a registered prediction falsified" in flat, (
        "FINDINGS.md no longer states the write-up count in the pinned form")
    assert len(writeups_headlining_a_falsification(results)) == 5, (
        "the number of write-ups headlining a falsification is not five")

    stated = re.search(r"scores all \*\*(\d+)\*\* registered predictions, "
                       r"\*\*(\d+)\*\* of them falsified", flat)
    assert stated, "FINDINGS.md no longer states the per-prediction counts"
    rows = parse_rows(pred_text)
    assert int(stated.group(1)) == len(rows), "prose total is not the row count"
    assert int(stated.group(2)) == tally(rows)["falsified"], (
        "prose falsified count is not the row count")


def check_logbook_size(dec_text: str) -> None:
    rows = markdown_table(dec_text, "alternative rejected")[1]
    assert 0 < len(rows) <= 10, f"{len(rows)} rows; the cap is ten"
    header = re.search(r"\b(\w+) forks in this project's record", flatten(dec_text), re.I)
    assert header, "the header no longer states how many forks it lists"
    assert WORDS[header.group(1).lower()] == len(rows), "header count is not the row count"


# --- coverage, links, vocabulary ----------------------------------------------

def test_there_are_rows_to_check():
    """Guard the guard: a parser that matched nothing would pass every test below."""
    assert len(ROWS) >= 20, f"parsed only {len(ROWS)} rows; the table did not parse"
    assert len({Path(row["plan"]).name for row in ROWS}) == 17
    assert len(EXPLORATORY) == 1
    assert len(list(PLANS.glob("*.md"))) == 17 + 1


def test_every_plan_file_is_scored():
    """No plan may be quietly left out, including one that was never run.

    At least one row rather than exactly one: eight of the plans register more than
    one prediction, and several split held from falsified within a single plan. One
    row per plan would force those to a single verdict, which is the softening this
    ledger exists to prevent.

    Exploratory plans register no prediction: they are listed on one line under the
    table instead, so the rule is one place or the other, never both and never neither.
    """
    check_one_place_per_plan(PRED_TEXT, PLAN_FILES)


PLAN_FILES = {p.name for p in PLANS.glob("*.md")}
EXPLORATORY_TEXT = "Exploratory, not scored: [real-day-level3-reversal]"


def test_the_one_place_guard_catches_a_plan_in_neither_and_in_both():
    assert PRED_TEXT.count(EXPLORATORY_TEXT) == 1, "the exploratory line moved; this tests nothing"
    with pytest.raises(AssertionError, match="neither scored nor listed"):
        check_one_place_per_plan(PRED_TEXT, PLAN_FILES | {"unlisted-plan.md"})
    doubled = PRED_TEXT.replace("(plans/real-day-level3-reversal.md)", "(plans/gate-count-study.md)")
    with pytest.raises(AssertionError, match="both scored and listed"):
        check_one_place_per_plan(doubled, PLAN_FILES)


@pytest.mark.parametrize("verdict", ["held", "**falsified**", "*rule verdict*", "not run"])
def test_the_exploratory_line_cannot_carry_a_verdict(verdict):
    assert PRED_TEXT.count(EXPLORATORY_TEXT) == 1, "the exploratory line moved; this tests nothing"
    with pytest.raises(AssertionError, match="carries a prediction verdict"):
        parse_exploratory(PRED_TEXT.replace(
            EXPLORATORY_TEXT, f"Exploratory, not scored: {verdict} [real-day-level3-reversal]"))


def test_exploratory_plans_link_real_files_and_leave_the_counts_alone():
    for entry in EXPLORATORY:
        assert (DOCS / entry["plan"]).is_file(), f"no such plan: {entry['plan']}"
        assert (DOCS / entry["result"]).is_file(), f"no such result: {entry['result']}"
        assert "Exploratory and post hoc." in flatten((DOCS / entry["plan"]).read_text())
    assert "**Counts: 31 predictions — 15 held, 10 falsified, 6 rule verdicts, 0 not run.**" in PRED_TEXT


def test_every_row_names_a_real_plan_and_a_real_result():
    for row in ROWS:
        assert (DOCS / row["plan"]).is_file(), f"no such plan: {row['plan']}"
        assert (DOCS / row["result"]).resolve().is_file(), f"no such result: {row['result']}"


def test_every_verdict_is_one_of_the_four_values():
    for row in ROWS:
        assert row["verdict"] in VERDICTS, f"unknown verdict {row['verdict']!r}"


def test_the_softened_falsification_is_still_scored_as_one():
    """H1 is the row most likely to drift back to the wording its write-up uses.

    Its plan states the refutation condition, the run met it, and the notebook first
    recorded it as "partially supported at best", since corrected in place. The
    ledger scores it falsified and quotes the softer phrasing in the outcome column
    rather than in the verdict.
    """
    h1 = [r for r in ROWS if r["plan"].endswith("hardware-run.md")
          and "H1" in r["predicted"]]
    assert len(h1) == 1, "the H1 row is missing or duplicated"
    assert h1[0]["verdict"] == "falsified"
    assert "partially supported at best" in h1[0]["happened"]


# --- the counts, with mutations -----------------------------------------------

def test_the_header_tally_matches_the_rows():
    check_header_tally(PRED_TEXT)


def test_the_header_tally_guard_catches_a_perturbed_count():
    """Guard the guard: move one count in the header and the check must fail."""
    original = "10 falsified"
    assert original in PRED_TEXT, "the header phrasing moved; this mutation tests nothing"
    with pytest.raises(AssertionError, match="header 'falsified'"):
        check_header_tally(PRED_TEXT.replace(original, "9 falsified"))


def test_the_header_tally_guard_catches_a_flipped_verdict():
    """The nastier mutation: a verdict flips and the header is left alone."""
    original = "| **falsified** | [basin-structure.md](results/basin-structure.md) |"
    assert original in PRED_TEXT, "the basin row moved; this mutation tests nothing"
    flipped = PRED_TEXT.replace(
        original, "| **held** | [basin-structure.md](results/basin-structure.md) |", 1)
    with pytest.raises(AssertionError, match="header 'held'|header 'falsified'"):
        check_header_tally(flipped)


def test_findings_and_the_ledger_agree_on_both_counts():
    check_prose_agrees(PRED_TEXT, FINDINGS_TEXT)


def test_the_prose_guard_catches_a_perturbed_prediction_count():
    original = "registered predictions, **10** of"
    assert original in FINDINGS_TEXT, "the FINDINGS sentence moved; this tests nothing"
    with pytest.raises(AssertionError, match="prose falsified count"):
        check_prose_agrees(PRED_TEXT, FINDINGS_TEXT.replace(
            original, "registered predictions, **6** of"))


def check_readme_agrees(pred_text: str, readme_text: str) -> None:
    """The sentence under the process figure, against the ledger rows.

    It now lives in PREDICTIONS.md beside the figure, moved from the README with this
    check. It used to read "Fourteen predictions were registered", which counted plan
    files; it sits directly under a figure that counts predictions, so it is the
    restatement most likely to drift back.
    """
    m = README_SENTENCE.search(flatten(readme_text))
    assert m, "README no longer states the prediction counts in the pinned form"
    rows = parse_rows(pred_text)
    counts = tally(rows)
    plans = {Path(r["plan"]).name for r in rows}
    assert WORDS[m.group(1).lower()] == len(rows), "README total is not the row count"
    assert WORDS[m.group(2).lower()] == len(plans), "README plan count is not the ledger's"
    assert WORDS[m.group(3).lower()] == counts["falsified"], "README falsified is not the row count"
    assert WORDS[m.group(4).lower()] == counts["rule verdict"], "README rule count is not the row count"


def test_the_readme_sentence_agrees_with_the_ledger():
    check_readme_agrees(PRED_TEXT, PRED_TEXT)


def test_the_readme_guard_catches_a_perturbed_count():
    original = "ten were falsified"
    assert original in PRED_TEXT, "the sentence moved; this mutation tests nothing"
    with pytest.raises(AssertionError, match="README falsified"):
        check_readme_agrees(PRED_TEXT, PRED_TEXT.replace(original, "four were falsified"))


def test_the_prose_guard_catches_a_perturbed_writeup_count(tmp_path):
    """Add a write-up that headlines a falsification and the five must stop matching."""
    fake = tmp_path / "results"
    fake.mkdir()
    for src in RESULTS.glob("*.md"):
        (fake / src.name).write_text(src.read_text())
    assert len(writeups_headlining_a_falsification(fake)) == 5
    (fake / "invented-study.md").write_text("# Invented\n\nVerdict: FALSIFIED.\n")
    with pytest.raises(AssertionError, match="is not five"):
        check_prose_agrees(PRED_TEXT, FINDINGS_TEXT, fake)


def test_every_headlining_writeup_has_a_falsified_row():
    """The looser count cannot exceed the stricter one without the ledger noticing.

    A write-up that says FALSIFIED and has no falsified row in the ledger means the
    ledger missed a falsification, which is the one direction of drift that would
    make this file worse than nothing.
    """
    linked = {Path(row["result"]).name for row in ROWS if row["verdict"] == "falsified"}
    for writeup in writeups_headlining_a_falsification():
        assert writeup.name in linked, (
            f"{writeup.name} headlines a falsification with no falsified row")


def test_the_falsified_rows_land_where_their_writeups_report_them():
    """Which document each falsification belongs to, not just how many there are."""
    expected = {
        "basin-structure.md": 1,
        "basin-structure-reps2.md": 1,
        "gate-count-study.md": 2,
        "hardware-run-depth.md": 2,
        "hardware-run-depth-replication.md": 1,
        "hardware-run-encoding.md": 2,
        "experiment_hardware.ipynb": 1,
    }
    actual: dict[str, int] = {}
    for row in ROWS:
        if row["verdict"] == "falsified":
            name = Path(row["result"]).name
            actual[name] = actual.get(name, 0) + 1
    assert actual == expected


def test_no_row_is_not_run_and_the_cross_vendor_row_follows_the_spending_ledger():
    """All seventeen ran; the declined experiment never reached a plan file.

    The cross-vendor row is tied to the spending ledger: its one prediction is Rigetti's,
    so a main-run job on another Open Quantum arm fails this until the row is revisited.
    """
    assert not [r for r in ROWS if r["verdict"] == "not run"]
    row = next(r for r in ROWS if Path(r["plan"]).name == "hardware-run-cross-vendor.md")
    spending = RESULTS / "cross_vendor_ledger.json"
    entries = json.loads(spending.read_text())
    main = {e["machine"] for e in entries
            if e["stage"] not in {"step-zero", "control", "direct-step-zero", "direct-diagnostic"}}
    assert main == {"ibm_kingston", "QI Tuna-9", "IQM Emerald", "Rigetti Cepheus-1-108Q"}, (
        "a main-run job on another arm is recorded: revisit the row")
    done = json.loads((RESULTS / "cross_vendor_analysis.json").read_text())["against_ibm"]
    pair = done["Rigetti Cepheus-1-108Q through Open Quantum"]
    assert (pair["predicted"], pair["verdict"], pair["prediction"]) == ("WORSE THAN IBM", "WORSE THAN IBM", "held")
    assert row["verdict"] == "held"
    assert (f"Rigetti's ran 2026-12-22 at {pair['gap']:+.3f} [{pair['low']:+.3f}, {pair['high']:+.3f}] against IBM, "
            "WORSE THAN IBM") in flatten(PRED_TEXT)
    assert "`ibm_kingston`, Tuna-9 and IQM Emerald main arms ran 2026-12-21 and carry no prediction" in flatten(PRED_TEXT)
    assert "AQT's and IonQ's arms have no prediction and have not run" in flatten(PRED_TEXT)
    assert "REGISTERED 2026-12-20. Step zero through Open Quantum resumed 2026-12-21 and Rigetti has passed" in flatten(
        (DOCS / row["plan"]).read_text())
    assert "No row is *not run*: all seventeen pre-registrations ran" in flatten(PRED_TEXT)
    assert "DECISIONS.md" in PRED_TEXT


def test_the_job_totals_and_write_up_count_are_current():
    import sys
    sys.path.insert(0, str(DOCS.parent / "scripts"))
    import hardware_jobs
    import make_process_figure as figure

    index = hardware_jobs.build()
    assert hardware_jobs.OUT.read_text() == index, "rerun scripts/hardware_jobs.py --write"
    totals = re.search(r"\*\*(\d+ jobs, .*? seconds of QPU time)", index)[1]
    assert f"**On IBM, in total: {totals}**" in flatten((DOCS.parent / "README.md").read_text())
    writeups = [p for p in RESULTS.glob("*.md") if p.name not in figure.GENERATED]
    assert (len(figure.SELF_CORRECTING), len(writeups)) == (8, 19)
    assert "Eight of nineteen write-ups carry a correction or a retraction" in flatten(PRED_TEXT)


# --- the decisions logbook ----------------------------------------------------

DEC_ROWS = markdown_table(DEC_TEXT, "alternative rejected")[1]


def test_the_logbook_stays_selective_and_counts_itself():
    check_logbook_size(DEC_TEXT)


def test_the_logbook_guard_catches_a_perturbed_count():
    original = "Nine forks in this project's record"
    assert original in DEC_TEXT, "the header phrasing moved; this mutation tests nothing"
    with pytest.raises(AssertionError, match="header count"):
        check_logbook_size(DEC_TEXT.replace(original, "Eight forks in this project's record"))


def test_every_decision_row_is_complete():
    """The load-bearing columns are the alternative and the cost; neither may be thin."""
    for cells in DEC_ROWS:
        date, decision, alternative, cost, _ = cells
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", date), f"bad date: {date!r}"
        assert len(decision) > 20, f"decision too thin to be checkable: {cells}"
        assert len(alternative) > 20, f"no real alternative recorded: {cells}"
        assert len(cost) > 20, f"cost too thin to be specific: {cells}"
        assert cost.strip().lower() not in {"time", "effort"}, f"unspecific cost: {cost!r}"


def test_every_decision_links_somewhere_real():
    for cells in DEC_ROWS:
        target = LINK.search(cells[4])
        assert target, f"a decision row has no link: {cells[4]!r}"
        assert (DOCS / target.group(2)).resolve().is_file(), target.group(2)


@pytest.mark.parametrize("path", [PREDICTIONS, DECISIONS], ids=lambda p: p.name)
def test_the_ledgers_are_notes_rather_than_instructions(path):
    """Public documentation here describes; standing instructions live elsewhere."""
    flat = flatten(path.read_text()).lower()
    for phrase in ("do not ", "always ", "keep it that way", "you should"):
        assert phrase not in flat, f"{path.name} reads as an instruction: {phrase!r}"
