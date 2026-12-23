"""Post hoc: why Rigetti's and Tuna-9's main arms scored worse than uniform noise.

Registered nowhere; no QPU, no network; decides no verdict. Two explanations are put
to the pooled counts, each as a noisy simulation fitted by maximum likelihood:

- Rigetti: the registered circuit, with depolarizing error after each ``cx`` and, per
  qubit, a probability that a 1 ends as a 0 (energy decay or a lopsided readout).
- Tuna-9: the cQASM sent with every ``Rz`` reversed, the sign the exploratory circuits
  found, with depolarizing error after each ``CZ`` and per-bit read errors.

Each is set beside the same noise with no circuit in it (independent bits at the
measured shares of 1s) and, for Tuna-9, beside the circuit as intended and every bit
order. ``deviance`` is twice the log-likelihood gap to the counts themselves; sampling
alone leaves about 63, one per free outcome. A fit says what the counts are consistent
with. It does not show which part of the route put the error there.
"""
from __future__ import annotations

import itertools
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import optimize

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_vendor_analysis as analysis  # noqa: E402
import cross_vendor_run as run  # noqa: E402
from cross_vendor_tuna9_posthoc import parse, reorder, rotation, simulate  # noqa: E402

OUT = run.RESULTS / "cross_vendor_causes_posthoc.json"
RIGETTI = "Rigetti Cepheus-1-108Q through Open Quantum"
CALIBRATION = run.RESULTS / "cross_vendor_main_calibration_rigetti_cepheus-1-108q.json"
SEED, DRAWS, SHOTS, QUBITS = 20261223, 2000, 998, 6
RERUN_ERRORS = (0.05, 0.10)          # per-CZ error either side of the fitted one, for the rerun's range
HADAMARD = np.array([[1, 1], [1, -1]], dtype=complex) / np.sqrt(2)
QASM_ONE = re.compile(r"^(h|rz|rx)(?:\(([-0-9.e]+)\))? q\[(\d)\]$")
QASM_CX = re.compile(r"^cx q\[(\d)\],q\[(\d)\]$")
QASM_MEASURE = re.compile(r"^measure q\[(\d)\] -> meas\[(\d)\]$")


def parse_qasm(text: str) -> list:
    """The operations of the OpenQASM file sent to Rigetti, in ``parse``'s form."""
    ops = []
    for line in filter(None, map(str.strip, text.replace(";", "\n").splitlines())):
        if found := QASM_ONE.match(line):
            ops.append(({"h": "H", "rz": "Rz", "rx": "Rx"}[found[1]], float(found[2] or 0), (int(found[3]),), None))
        elif found := QASM_CX.match(line):
            ops.append(("CX", None, (int(found[1]), int(found[2])), None))
        elif found := QASM_MEASURE.match(line):
            ops.append(("measure", None, (int(found[1]),), int(found[2])))
        elif not line.startswith(("OPENQASM", "include", "qreg", "creg", "barrier")):
            raise ValueError(f"not understood: {line}")
    return ops


def noisy(ops: list, *, error: float = 0.0, sign=None) -> np.ndarray:
    """Outcome probabilities over the classical bits, by density matrix.

    After each two-qubit gate its two qubits are depolarized with probability
    ``error``. ``sign`` maps a rotation's name to a factor on its angle.
    """
    used = sorted({q for _, _, qubits, _ in ops for q in qubits})
    at, n = {q: i for i, q in enumerate(used)}, len(used)
    rho = np.zeros((2,) * (2 * n), dtype=complex)
    rho[(0,) * (2 * n)] = 1.0

    def one(matrix, q):
        nonlocal rho
        rho = np.moveaxis(np.tensordot(matrix, rho, axes=(1, q)), 0, q)
        rho = np.moveaxis(np.tensordot(matrix.conj(), rho, axes=(1, n + q)), 0, n + q)

    def cz(a, b):
        for offset in (0, n):
            index = [slice(None)] * (2 * n)
            index[offset + a], index[offset + b] = 1, 1
            rho[tuple(index)] *= -1

    def depolarize(pair):
        nonlocal rho
        mixed = rho
        for q in pair:
            spread = np.zeros_like(mixed)
            for v in (0, 1):
                index = [slice(None)] * (2 * n)
                index[q], index[n + q] = v, v
                part = mixed[tuple(index)]
                for w in (0, 1):
                    index[q], index[n + q] = w, w
                    spread[tuple(index)] += part / 2
            mixed = spread
        rho = (1 - error) * rho + error * mixed

    measured = {}
    for name, angle, qubits, clbit in ops:
        if name == "measure":
            measured[clbit] = at[qubits[0]]
        elif name in ("CZ", "CX"):
            a, b = at[qubits[0]], at[qubits[1]]
            if name == "CX":
                one(HADAMARD, b)
            cz(a, b)
            if name == "CX":
                one(HADAMARD, b)
            if error > 0:
                depolarize((a, b))
        else:
            one(HADAMARD if name == "H" else rotation(name, angle * (sign or {}).get(name, 1)), at[qubits[0]])
    weights = np.real(np.diag(rho.reshape(2 ** n, 2 ** n)))
    out = np.zeros(2 ** len(measured))
    for basis, weight in enumerate(weights):
        out[sum(((basis >> (n - 1 - measured[k])) & 1) << k for k in measured)] += weight
    return out


def misread(p: np.ndarray, rates) -> np.ndarray:
    """``p`` after each bit k reads 0 as 1 with ``rates[k][0]`` and 1 as 0 with ``rates[k][1]``."""
    out = p.copy()
    for bit, (up, down) in enumerate(rates):
        new = np.zeros_like(out)
        for outcome, weight in enumerate(out):
            stay = 1 - (down if (outcome >> bit) & 1 else up)
            new[outcome] += weight * stay
            new[outcome ^ (1 << bit)] += weight * (1 - stay)
        out = new
    return out


def shares_of_ones(p: np.ndarray) -> list:
    index = np.arange(p.size)
    return [float(p[(index >> bit) & 1 == 1].sum()) for bit in range(QUBITS)]


def independent(p: np.ndarray) -> np.ndarray:
    """Independent bits at ``p``'s shares of 1s: the noise with no circuit in it."""
    index, out = np.arange(p.size), np.ones(p.size)
    for bit, share in enumerate(shares_of_ones(p)):
        out *= np.where((index >> bit) & 1, share, 1 - share)
    return out


class Counts:
    """Pooled counts with the measures every fit reports."""

    def __init__(self, tables: list, ideal: np.ndarray, rng):
        self.n = np.sum([analysis.probabilities(t) * sum(t.values()) for t in tables], axis=0)
        self.q, self.ideal, self.rng = self.n / self.n.sum(), ideal, rng
        self.unit = 0.5 * float(np.abs(ideal - 1 / ideal.size).sum())
        self.saturated = self.loss(self.q)

    def loss(self, p) -> float:
        return -float((self.n * np.log(np.clip(p, 1e-12, 1))).sum())

    def deviance(self, p) -> float:
        return 2 * (self.loss(p) - self.saturated)

    def distance(self, a, b) -> float:
        return 0.5 * float(np.abs(a - b).sum()) / self.unit

    def score(self, p) -> float:
        """The mean registered score a machine with outcome law ``p`` would get at 998 shots."""
        p = p / p.sum()
        return float(np.mean([self.distance(self.rng.multinomial(SHOTS, p) / SHOTS, self.ideal)
                              for _ in range(DRAWS)]))

    def report(self, p, **extra) -> dict:
        return {"deviance": self.deviance(p), "model_to_counts": self.distance(p, self.q),
                "predicted_score": self.score(p), **extra}


def fit(counts: Counts, model, starts: list, bounds: list):
    best = None
    for start in starts:
        found = optimize.minimize(lambda x: counts.loss(model(x)), start, bounds=bounds, method="L-BFGS-B",
                                  options={"eps": 1e-4})
        if best is None or found.fun < best.fun:
            best = found
    return best.x, model(best.x)


def cached(ops: list, sign=None):
    seen = {}

    def at(error: float) -> np.ndarray:
        key = round(float(error), 4)
        if key not in seen:
            seen[key] = noisy(ops, error=key, sign=sign)
        return seen[key]
    return at


def rigetti(replicates: dict, ideal: np.ndarray, rng) -> dict:
    ops = parse_qasm((run.RESULTS / "cross_vendor_circuit.qasm").read_text())
    counts = Counts(replicates[RIGETTI], ideal, rng)
    base = cached(ops)

    def decay(x):                                   # a 1 ends as a 0 with x[1 + bit]; a 0 stays
        return misread(base(x[0]), [(0.0, down) for down in x[1:]])

    x, p = fit(counts, decay, [[0.03] + [0.1] * 6, [0.08] + [0.3] * 6], [(0, 0.5)] + [(0, 0.95)] * 6)
    alone_x, alone = fit(counts, lambda e: base(e[0]), [[0.03], [0.1]], [(0, 0.5)])
    calibration = json.loads(CALIBRATION.read_text())
    t1 = [q["t1"]["value"] for q in calibration["qubits"].values() if q.get("t1")]
    step_zero = next(j for j in json.loads((run.RESULTS / "cross_vendor_step_zero.json").read_text())["jobs"]
                     if j["status"] == "Completed" and j["machine"].startswith("Rigetti"))
    lost = sum(n * key[3:].count("0") for key, n in step_zero["counts"].items())   # 000111 expected
    return {"shots_pooled": int(counts.n.sum()),
            "share_of_ones": {"ideal": shares_of_ones(ideal), "measured": shares_of_ones(counts.q)},
            "uniform": {"deviance": counts.deviance(np.full(64, 1 / 64))},
            "no_circuit": counts.report(independent(counts.q), what="independent bits at the measured shares of 1s"),
            "depolarizing_alone": counts.report(alone, error_per_cx=float(alone_x[0])),
            "decay": counts.report(p, error_per_cx=float(x[0]), one_ends_as_zero=[float(v) for v in x[1:]]),
            "calibration_t1_median_us": float(np.median(t1) * 1e6),
            "known_answer_ones_lost": [int(lost), 3 * sum(step_zero["counts"].values())]}


def tuna9(replicates: dict, ideal: np.ndarray, rng) -> dict:
    ops = parse(json.loads(run.PINNED.read_text())["tuna9"]["cqasm"])
    counts = Counts(replicates["QI Tuna-9"], ideal, rng)
    reverse = {"Rz": -1}
    assert np.allclose(noisy(ops), ideal, atol=1e-6) and np.allclose(noisy(ops, sign=reverse), simulate(ops, sign=reverse))
    result = {"shots_pooled": int(counts.n.sum()),
              "reversed_perfect_machine_score": counts.distance(simulate(ops, sign=reverse), ideal),
              "uniform": {"deviance": counts.deviance(np.full(64, 1 / 64))},
              "no_circuit": counts.report(independent(counts.q), what="independent bits at the measured shares of 1s")}
    for label, sign in (("intended", None), ("reversed", reverse)):
        base = cached(ops, sign)
        e, alone = fit(counts, lambda x, base=base: base(x[0]), [[0.03], [0.1]], [(0, 0.5)])

        def with_reads(x, base=base):
            return misread(base(x[0]), np.reshape(x[1:], (QUBITS, 2)))

        x, p = fit(counts, with_reads, [[e0] + [0.05] * 12 for e0 in (0.03, 0.08, 0.2)], [(0, 0.5)] + [(0, 0.6)] * 12)
        result[label] = {"depolarizing_alone": counts.report(alone, error_per_cz=float(e[0])),
                         "with_read_errors": counts.report(p, error_per_cz=float(x[0]),
                                                           read_errors=np.reshape(x[1:], (QUBITS, 2)).tolist())}
    # every bit order, both circuits, at the reversed circuit's fitted error
    error = result["reversed"]["depolarizing_alone"]["error_per_cz"]
    registered = tuple(range(QUBITS))
    gains = {(label, order): -counts.deviance(reorder(noisy(ops, error=round(error, 4), sign=sign), order))
             for label, sign in (("intended", None), ("reversed", reverse))
             for order in itertools.permutations(registered)}
    mine = gains[("reversed", registered)]
    result["bit_orders"] = {"tried": len(gains), "error_per_cz": error,
                            "rank_of_reversed_in_registered_order": 1 + sum(g > mine for g in gains.values())}
    # the rerun: every Rz sent negated, so the machine runs the circuit as intended
    result["rerun_with_rz_negated"] = {
        "what": "predicted registered score if the reversed sign is the cause; not registered, not sent",
        "at_fitted_error": counts.score(noisy(ops, error=round(error, 4))),
        "range": sorted(counts.score(noisy(ops, error=e)) for e in RERUN_ERRORS), "errors_for_range": RERUN_ERRORS}
    return result


def main() -> None:
    replicates, ideal = analysis.load(), analysis.ideals()
    rng = np.random.default_rng(SEED)
    result = {"exploratory": "registered nowhere; no QPU; decides no verdict",
              "deviance_from_sampling_alone": 63,
              "rigetti": rigetti(replicates, ideal["registered"], rng),
              "tuna9": tuna9(replicates, ideal["rounded"], rng),
              "settings": {"seed": SEED, "draws": DRAWS, "shots": SHOTS}}
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    r, t = result["rigetti"], result["tuna9"]
    print(f"Rigetti  uniform {r['uniform']['deviance']:.0f}  no circuit {r['no_circuit']['deviance']:.0f}  "
          f"decay {r['decay']['deviance']:.0f}, predicted {r['decay']['predicted_score']:.3f}")
    print(f"Tuna-9   uniform {t['uniform']['deviance']:.0f}  no circuit {t['no_circuit']['deviance']:.0f}  "
          f"intended {t['intended']['with_read_errors']['deviance']:.0f}  reversed "
          f"{t['reversed']['with_read_errors']['deviance']:.0f}, predicted "
          f"{t['reversed']['with_read_errors']['predicted_score']:.3f}; rerun {t['rerun_with_rz_negated']['at_fitted_error']:.2f}")
    print(f"wrote {OUT.name}")


if __name__ == "__main__":
    main()
