"""Regenerate the web real-day schedule figures (docs/figures/web/schedule_real_day*).

Renders one Golden, CO day per **seasonal bucket** -- summer/winter x
weekday/weekend -- with non-technical framing and blog-readable fonts, reusing
quantum_solar.plotting.plot_schedule.

Inputs are assembled the same way ``annual.annual_from_inputs`` assembles them,
so the three of them cannot disagree on season or day type: the day index picks
the PVWatts generation day, and ``data.calendar`` derives the price month, the
weekday/weekend URDB schedule, and the load bucket from that *same* index. (The
previous hand-written snapshot predated that fix and labeled a June solar day
with a July price.) Everything is read from the committed annual snapshot and the
committed ResStock profiles; the optimal schedule is recomputed with the exact DP
solver. No network, no experiments re-run.

``schedule_real_day.json`` is now an *output*: it records exactly the four
instances that were plotted, so the figures are reproducible from it.

Like the mass-ratio web figure, this writes to docs/figures/web/ (curated),
separate from the experiment/demo outputs.

    python scripts/make_real_schedule_figure.py

Each day is also drawn a second time as ``*_narrow.png``, the same chart laid out
for a phone-width column.

Caption suggestion (for the blog post):
  One real summer weekday for a Colorado home in Golden, CO. Top: the time-of-use
  electricity price (red), the household's electricity use (blue), and its rooftop
  solar output (orange). Bottom: the cost-optimal battery plan our solver found,
  charging (green) during cheap off-peak hours and discharging (red) into the
  shaded 5-9pm peak-price window, with the resulting battery level overlaid. Every
  input is real: NREL PVWatts solar, Xcel Energy's Colorado time-of-use tariff (via
  URDB), and an NREL ResStock household load profile.

  (Corrected 2026-08-06: this caption previously read "charging when power is cheap
  or solar is plentiful". That was wrong twice over. The plan charges at hours 0, 1,
  2 and 21 -- all after dark, with no solar at all -- and under v1's net metering
  the optimal plan provably does not depend on solar or load in the first place,
  only on the price curve. See `_battery_plan_ignores_solar_and_load` in
  schedule_real_day.json.)

  About the lone green bar just after the peak: the plan deliberately drains the
  battery during the 5-9pm peak, selling at $0.381/kWh what it can replace at
  $0.139/kWh. Because the model requires the battery to end the day at its
  starting level, it must buy those kWh back at the first cheap hour after the
  peak. The post-peak cheap hours are all equally priced, so the solver picked one
  of several tied-optimal placements for that refill: its exact hour is arbitrary,
  its existence is forced by the end-of-day constraint.
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import json  # noqa: E402

import numpy as np  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quantum_solar import BatteryProblem, dp_solve, optima_census  # noqa: E402
from quantum_solar.data import load_profile  # noqa: E402
from quantum_solar.data.calendar import (  # noqa: E402
    day_of_month,
    day_to_month,
    day_type,
    is_federal_holiday,
    is_weekend,
)
from quantum_solar.data.nrel import build_instance, price_to_slots, to_slots  # noqa: E402
from quantum_solar.plotting import plot_schedule  # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "docs" / "figures" / "web"
SNAPSHOT = Path(__file__).resolve().parent.parent / "docs" / "figures" / "annual_golden_co.json"
DATA = WEB / "schedule_real_day.json"

PEAK_START, PEAK_END = 17, 21  # 5-9pm on-peak window
MID_LO, MID_HI = 10, 20        # "mid-month" window, by day-of-month

# One representative day per seasonal bucket. Summer is Jun-Sep (the RE-TOU
# tariff season); the month is a target and pick_day resolves it to a real
# AMY-2018 calendar day of the right weekday/weekend type.
BUCKETS = (
    ("summer_weekday", 6, "weekday", "A summer weekday"),
    ("summer_weekend", 6, "weekend", "A summer weekend day"),
    ("winter_weekday", 0, "weekday", "A winter weekday"),
    ("winter_weekend", 0, "weekend", "A winter weekend day"),
)


_GENERATION: np.ndarray | None = None  # set in main(); read by pick_day


def pick_day(month: int, wanted: str) -> int:
    """A representative AMY-2018 day: mid-month, right day type, not a holiday.

    Two deliberate choices, both to keep the figure representative rather than
    incidental:

    * **Federal holidays are skipped.** A tariff holiday bills off-peak while its
      load still comes from the weekday aggregate, so it is neither a typical
      weekday nor a typical weekend. The federal list is a superset of the days
      that matter here apart from Cabrini Day, which is never mid-month.
      Skipping is general, not a patch for one date: the first January
      weekday is Jan 1, and the third Monday is MLK Day, so a naive "first
      matching day" rule hits a holiday twice in the same month.
    * **Mid-month, and typical within it.** The first matching day of a month sits
      at a season boundary where generation is least typical of the month it
      labels. But "closest to the 15th" alone is not enough either: in this
      snapshot it selects a July day at the **3rd percentile** of July generation
      (16.1 kWh against a 23.2 kWh median) -- a heavily overcast day, which is a
      misleading thing to publish as "a summer day". So the pick is the day whose
      total generation is nearest the **median** of its mid-month window. Median,
      not maximum: the goal is a typical day, not a flattering one.
    """
    window = [d for d in range(365)
              if day_to_month(d) == month
              and day_type(d) == wanted
              and not is_federal_holiday(d)
              and MID_LO <= day_of_month(d) <= MID_HI]
    if not window:
        raise ValueError(f"no non-holiday mid-month {wanted} in month {month}")
    totals = {d: float(to_slots(_GENERATION, d, 24).sum()) for d in window}
    target = float(np.median(list(totals.values())))
    return min(window, key=lambda d: (abs(totals[d] - target), d))  # ties -> earlier


def build_bucket(snap, day: int):
    """Assemble one day exactly as the annual loop does (season-coherent by construction)."""
    month, weekend = day_to_month(day), is_weekend(day)
    generation = to_slots(np.asarray(snap["generation"], dtype=float), day, 24)
    prices = snap["price_weekend"] if weekend else snap["price_weekday"]
    price = price_to_slots(np.asarray(prices[month], dtype=float), 24)
    load = to_slots(load_profile(month, day_type(day)), day=0, num_slots=24)
    return build_instance(generation, load, price,
                          capacity=float(snap["capacity"]),
                          charge_energy=float(snap["charge_energy"]))


def summarize_schedule(problem, solution):
    """The plan itself, what it saves, and how much of it is actually determined.

    The saving is measured against **idling the same battery** (``energy`` with an
    all-zero action vector), i.e. the same house, same solar, battery present but
    never moved. So it isolates the battery's contribution and excludes solar's.

    On the freedom fields, see :class:`~quantum_solar.OptimaCensus`: ``dp_solve``
    returns one schedule out of many that tie, so the specific hours below are only
    meaningful where ``forced_hours`` says they are.
    """
    charge, discharge = problem.decode(solution.x)
    soc = problem.soc_trajectory(charge, discharge)
    idle_bill = float(problem.energy(np.zeros(2 * problem.num_slots, dtype=np.int8)))
    optimal_bill = float(solution.true_energy)
    census = optima_census(problem)
    forced = census.forced()
    free = [j for j, a in enumerate(census.slot_actions) if len(a) > 1]
    return {
        "charge_hours": [int(h) for h in np.flatnonzero(charge)],
        "discharge_hours": [int(h) for h in np.flatnonzero(discharge)],
        # S_1..S_T: the level at the *end* of each hour. The level before hour 0 is
        # the bucket's `initial_soc`, and the terminal constraint forces S_T back to
        # it -- so this list alone never shows the starting level.
        "soc_end_of_hour": [round(float(v), 6) for v in soc],
        "optimal_bill": round(optimal_bill, 4),
        "idle_bill": round(idle_bill, 4),
        "saving": round(idle_bill - optimal_bill, 4),
        "n_optima": census.n_optima,
        "n_minimal_optima": census.n_minimal,
        "min_actions": census.min_actions,
        "slot_actions": [list(a) for a in census.slot_actions],
        "forced_hours": {str(h): a for h, a in sorted(forced.items())},
        "free_hours": free,
        "unique": census.n_minimal == 1,
    }


CAPACITY_SWEEP = (2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0)   # kWh, at SWEEP_RATE
RATE_SWEEP = (0.5, 1.0, 2.0, 2.5, 5.0)                          # kW, at SWEEP_CAPACITY
SWEEP_RATE, SWEEP_CAPACITY = 2.0, 10.0


def sensitivity(problem):
    """How the saving responds to battery size and power rating.

    The other face of the forced-discharge result: because every optimal plan
    discharges through all of the peak window and nothing else is forced, the only
    energy that earns anything is what can be pushed out during that window. So the
    saving is::

        saving = min(capacity, rate * peak_hours) * price_spread

    which rises linearly in capacity until ``rate * peak_hours`` binds and is flat
    after. That is the number worth knowing before buying: vendors quote kWh, but
    the binding quantity is the smaller of kWh and rate x window.

    Every point is re-solved with ``dp_solve``, not evaluated from the formula --
    the formula is then checked against the solver, so a mismatch is visible rather
    than assumed away.

    Swept rates are restricted to ones that divide the capacity. Off-grid pairs
    are rejected outright by ``require_soc_on_grid`` (the SoC grid has step
    ``rate``, so e.g. 10 kWh at 3 kW has no exact representation), and the
    quantized points are genuinely non-monotonic -- 10 kWh at 4 kW delivers less
    than at 2.5 kW. That is a v1 discretization artifact, not a property of
    batteries, so it is kept out of a figure meant to inform a purchase.
    """
    spread = float(problem.price.max() - problem.price.min())
    peak_hours = int((problem.price > problem.price.min() + 1e-9).sum())
    idle_x = np.zeros(2 * problem.num_slots, dtype=np.int8)

    def point(capacity, rate):
        # Start half full, snapped onto the rate grid. The saving is independent of
        # the starting level except at the extremes -- a battery starting full
        # cannot charge before the peak and must refill within the 3 post-peak
        # hours, which binds instead. Half full is clear of that.
        soc = round((capacity / 2) / rate) * rate
        p = BatteryProblem(load=problem.load, generation=problem.generation,
                           price=problem.price, capacity=capacity,
                           charge_energy=rate, discharge_energy=rate, initial_soc=soc)
        saving = float(p.energy(idle_x)) - float(dp_solve(p).true_energy)
        predicted = min(capacity, rate * peak_hours) * spread
        return {"capacity": capacity, "rate": rate,
                "saving": round(saving, 4), "predicted": round(predicted, 4),
                "matches_rule": bool(abs(saving - predicted) < 5e-4)}

    return {
        "_rule": "saving = min(capacity_kWh, rate_kW * peak_hours) * price_spread",
        "peak_hours": peak_hours,
        "price_spread": round(spread, 6),
        "useful_capacity_kwh": round(SWEEP_RATE * peak_hours, 4),
        "at_rate_kw": SWEEP_RATE,
        "by_capacity": [point(c, SWEEP_RATE) for c in CAPACITY_SWEEP],
        "at_capacity_kwh": SWEEP_CAPACITY,
        "by_rate": [point(SWEEP_CAPACITY, r) for r in RATE_SWEEP],
    }


def render(problem, solution, headline, out_path, narrow=False):
    """Draw one day. ``narrow`` lays the same chart out for a phone-width column:
    a 3.6 in figure with wrapped titles, so its labels stay readable at ~300 px."""
    def pick(wide, phone):
        return phone if narrow else wide
    br = "\n" if narrow else " "
    charge, _ = problem.decode(solution.x)
    e = problem.charge_energy
    has_peak = float(problem.price.max() - problem.price.min()) > 1e-9

    fig = plot_schedule(problem, solution)  # reuse the plotting module
    ax_top, ax_bot, ax_energy, ax_soc = fig.axes[0], fig.axes[1], fig.axes[2], fig.axes[3]

    # State the problem, then the answer. The old top title named the day but never
    # said what was being decided or why anyone would care.
    zero = np.zeros(problem.num_slots, dtype=np.int8)
    idle_bill = float(problem.grid_cost(zero, zero))
    ratio = float(problem.price.max() / problem.price.min())

    fig.suptitle(f"When should a home battery{br}charge and discharge?",
                 fontsize=pick(17, 11.5), y=pick(0.995, 0.99))
    if has_peak:
        ax_top.set_title(
            f"Electricity costs {ratio:.1f}x more from 5pm to 9pm{br}than overnight. "
            f"{headline}, Golden CO.", fontsize=pick(13, 9), pad=pick(10, 6))
        ax_bot.set_title(
            # Escaped: two bare dollar signs in one string make matplotlib read
            # everything between them as mathtext and italicise it.
            f"Buy cheap, sell into the peak:{br}bill \\${solution.true_energy:.2f} "
            f"for the day instead of \\${idle_bill:.2f}",
            fontsize=pick(14, 9.5), pad=pick(10, 6))
    else:
        ax_top.set_title(
            f"One flat price all day, so there is nothing{br}to arbitrage. "
            f"{headline}, Golden CO.", fontsize=pick(13, 9), pad=pick(10, 6))
        ax_bot.set_title(
            f"Doing nothing is optimal: bill ${solution.true_energy:.2f} either way",
            fontsize=pick(14, 9.5), pad=pick(10, 6))
    label = pick(12, 8.5)
    ax_top.set_ylabel("electricity price ($/kWh)", fontsize=label, color="C3")
    ax_energy.set_ylabel("energy (kWh)", fontsize=label)
    ax_bot.set_ylabel("battery action (kWh)", fontsize=label)
    ax_soc.set_ylabel("battery level (kWh)", fontsize=label)
    ax_bot.set_xlabel("hour of day", fontsize=label)

    # A flat tariff would otherwise be auto-scaled to a ~$0.01 window, making a
    # constant price read as structure. Pin the axis so flat looks flat.
    if not has_peak:
        ax_top.set_ylim(0.0, float(problem.price.max()) * 1.7)
        ax_bot.text(
            12, pick(0.55, 1.38) * e,
            pick("Flat off-peak price all day: no arbitrage to capture,\nso the battery stays idle",
                 "Flat off-peak price all day:\nno arbitrage to capture,\nso the battery stays idle"),
            ha="center", va="center", fontsize=pick(11, 8.5), color="0.15",
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="0.6", alpha=0.95))

    # Mark the 5-9pm peak-price window on both panels (weekends are flat: no peak).
    if has_peak:
        for ax in (ax_top, ax_bot):
            ax.axvspan(PEAK_START, PEAK_END, color="0.6", alpha=0.15, zorder=0)
        y0, y1 = ax_top.get_ylim()
        ax_top.text((PEAK_START + PEAK_END) / 2, y0 + 0.28 * (y1 - y0), "5-9pm peak price",
                    ha="center", va="center", fontsize=pick(10, 8), color="0.2",
                    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="0.6", alpha=0.9))

    # Convey charge/discharge meaning through a legend on the bottom panel.
    ax_bot.legend(
        handles=[Patch(fc="C2", label="charge (buy)"),
                 Patch(fc="C3", label="discharge (use/sell)")],
        loc="lower left", fontsize=pick(9.5, 8), framealpha=0.9)

    # Give the battery-level (SoC) line the lower ~60% of the panel so the top is
    # clear for the refill annotation (presentation only; the data is unchanged).
    ax_soc.set_ylim(-0.5, 1.7 * problem.capacity)
    ax_bot.set_ylim(-1.3 * e, 1.55 * e)

    # Annotate the post-peak refill bar, in the now-clear top area directly above it.
    refill = next((i for i in range(len(charge)) if charge[i] and i >= PEAK_END), None)
    if has_peak and refill is not None:
        bar_x = refill + 0.5
        ax_bot.annotate(
            pick("refill for tomorrow\n(day must end where it started)",
                 "refill for tomorrow\n(day must end\nwhere it started)"),
            xy=(bar_x, 1.02 * e), xytext=(bar_x, pick(1.32, 1.58) * e),
            ha="right", va="center", fontsize=pick(9.5, 8), color="0.15",
            arrowprops=dict(arrowstyle="->", color="0.3", lw=1.3),
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="0.6", alpha=0.95))

    for ax in (ax_top, ax_bot, ax_energy, ax_soc):
        ax.tick_params(labelsize=pick(10, 8))
    legend = ax_energy.get_legend()
    if legend is not None:
        for text in legend.get_texts():
            text.set_fontsize(pick(10, 8))
    if narrow:
        for ax in (ax_top, ax_energy, ax_soc):
            for line in ax.get_lines():
                line.set_markersize(3)
                line.set_linewidth(1.2)
        ax_bot.set_ylim(-1.3 * e, 2.1 * e)  # three-line refill note needs the headroom
        fig.set_size_inches(3.6, 6.0)
        fig.subplots_adjust(left=0.17, right=0.85, top=0.855, bottom=0.075, hspace=0.33)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=200)  # 3.6 * 200 = 720 px wide, shown at about 300
        return

    # Explicit margins so nothing clips at the committed pixel size (no bbox_inches).
    fig.set_size_inches(9.6, 6.9)
    fig.subplots_adjust(left=0.10, right=0.90, top=0.86, bottom=0.09, hspace=0.40)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=119)  # 9.6 * 119 = 1142 px wide


def main():
    global _GENERATION
    snap = json.loads(SNAPSHOT.read_text())
    _GENERATION = np.asarray(snap["generation"], dtype=float)
    record = {
        "_source": "Generated by scripts/make_real_schedule_figure.py from "
                   "docs/figures/annual_golden_co.json and the committed ResStock "
                   "profiles. Season, day type, price month, and load bucket all "
                   "derive from the same day index (see data/calendar.py, AMY 2018).",
        "_reading_the_schedule": (
            "charge_hours/discharge_hours are ONE tied-optimal schedule, not the "
            "answer: dp_solve's tie-break is fixed (minimum cost, then fewest "
            "battery actions, then idle before charge before discharge), so the "
            "plan is reproducible rather than canonical. Read forced_hours for the "
            "part that is actually determined -- every minimal-cost plan agrees "
            "there -- and free_hours for the part that is not. n_minimal_optima "
            "counts the tied plans that also use the fewest battery actions; "
            "n_optima counts all tied plans, which in a lossless model includes "
            "unlimited cost-free cycling and is therefore much larger and much "
            "less informative (on a flat-price day it counts every feasible "
            "schedule)."
        ),
        "_sizing_rule": (
            "See the `sensitivity` block, computed on the summer weekday. It is "
            "the other face of forced_hours: every optimal plan discharges through "
            "the whole 5-9pm window and nothing else is forced, so the only energy "
            "that earns anything is what the power rating can push out during that "
            "window. saving = min(capacity_kWh, rate_kW * peak_hours) * spread. "
            "The tested 10 kWh / 2 kW battery can deliver only 8 kWh across 4 peak "
            "hours, so 2 kWh of it never moves and the saving is flat above 8 kWh. "
            "Before buying: vendors quote kWh, but the binding number is the "
            "smaller of kWh and rate x window. Same v1 caveats as everything else "
            "here -- round-trip losses would shrink both the delivered energy and "
            "the effective spread, and an export price below the import price "
            "would lower the ceiling this rule computes."
        ),
        "_battery_plan_ignores_solar_and_load": (
            "MODEL PROPERTY, NOT A REAL-WORLD RULE. Under v1's net metering the "
            "buy and sell price are equal, so the bill separates into a household "
            "term price@(load-generation) and a battery term price@e*(c-d). The "
            "first does not involve the battery, so the optimal plan depends only "
            "on the PRICE curve -- it is provably unchanged by zero solar, 3x "
            "solar, flat load or random load (only the bill moves). Corrected "
            "2026-08-07: this note used to say round-trip losses would restore the "
            "coupling. They do not. Losses are now modeled and only rescale the "
            "battery term's coefficients, so the plan is identical at a 0.90 round "
            "trip. ONLY an export price below the import price breaks the "
            "separation, by making which price applies depend on the sign of the "
            "household's net. It is not publishable as advice."
        ),
        "location": snap["location"], "system_kw": snap["system_kw"],
        "capacity": snap["capacity"], "charge_energy": snap["charge_energy"],
        "buckets": {},
    }
    for name, month, wanted, headline in BUCKETS:
        day = pick_day(month, wanted)
        problem = build_bucket(snap, day)
        solution = dp_solve(problem)
        out = WEB / ("schedule_real_day.png" if name == "summer_weekday"
                     else f"schedule_real_day_{name}.png")
        render(problem, solution, headline, out)
        render(problem, solution, headline, out.with_name(out.stem + "_narrow.png"), narrow=True)
        record["buckets"][name] = {
            "day": day, "month": day_to_month(day), "day_type": day_type(day),
            "generation": [round(float(v), 6) for v in problem.generation],
            "load": [round(float(v), 6) for v in problem.load],
            "price": [round(float(v), 6) for v in problem.price],
            "initial_soc": float(problem.initial_soc),
            "net_bill": round(float(solution.true_energy), 4),
            "feasible": bool(solution.feasible),
            **summarize_schedule(problem, solution),
        }
        if name == "summer_weekday":
            record["sensitivity"] = sensitivity(problem)
        s = record["buckets"][name]
        print(f"wrote {out.name:<38} day={day:>3} ({day_type(day):>7}) "
              f"net bill ${solution.true_energy:>6.2f}  feasible={solution.feasible}")
        print(f"     saves ${s['saving']:>5.2f} vs idle  "
              f"charge={s['charge_hours']} discharge={s['discharge_hours']}  "
              f"{s['n_minimal_optima']:,} minimal optima "
              f"({s['min_actions']} actions, {len(s['forced_hours'])} forced hours)")
    DATA.write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {DATA.name} with {len(record['buckets'])} buckets")


if __name__ == "__main__":
    main()
