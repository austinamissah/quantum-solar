# Why level 3 helps `cz` more than RZZ on the real day: exploratory result

**Exploratory and post hoc, not scored.** Compilation only, 52-qubit real day,
reps=1, seeds 0 to 4, Qiskit 2.6.3.
[Plan](../plans/real-day-level3-reversal.md); `scripts/real_day_level3_reversal.py`.

## Verdict: none of the plan's five outcomes occurred

The counts fit the hypothesis on every seed. Medians over 5 seeds, each column on its
own; "implied merges" is half the gap between the `cz` count and 2 × 1,228 + 3 × swaps.

| | swaps | `cz` basis | RZZ basis | implied merges |
|---|---:|---:|---:|---:|
| heavy-hex, level 1 | 1377 | 6587 | 5359 | 0 |
| heavy-hex, level 3 | 1301 | 4520 | 5131 | 924 |
| square, level 1 | 1036 | 5564 | 4336 | 0 |
| square, level 3 | 990 | 4828 | 4198 | 293 |

The RZZ arm ends above `cz` when merges exceed half the interactions, 614: they are
768 to 1018 on heavy-hex and 282 to 340 on the square lattice.

1. Level-1 swap counts are the implied ones on every seed.
2. Level-3 swap counts are the same in both bases on every seed.
3. From one routed circuit at level 3 on heavy-hex, the RZZ basis is 308 to 808
   gates above `cz`.
4. The RZZ count is interactions plus 3 per swap, exactly, at both levels.
5. The square lattice fits the same accounting, with RZZ below `cz` on every seed.

## What this does not show

- **The merges were inferred, not counted.** The run shows an even `cz` deficit that
  the RZZ basis lacks; no merged block was identified.
- **The hypothesis was fitted to these counts** and checked on the same circuit and
  seeds. Agreement shows consistency, not a prediction that came true.
- **Why the square lattice merges less** is still open.
- **One circuit, 5 seeds, one transpiler version, counts only.** One `rzz` is still
  counted as one `cz`, and nothing here bears on fidelity.
