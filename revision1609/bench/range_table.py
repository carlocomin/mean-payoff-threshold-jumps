"""Verify the stored range study and generate the manuscript's primary results table."""

import hashlib
import json
import math
import statistics
from fractions import Fraction

from .fractional_study import digest, encode
from .range_study import FAMILIES, HERE, LIMITS, METHODS, SEEDS, arena
from .table_format import bold_best


def full_cuts(rows, values):
    n = len(rows)
    weights = [w for row in rows for _, w in row]
    fractions = sorted({Fraction(a, d) for d in range(1, n+1) for a in range(d+1)})

    def until_loss(lower, last_value):
        i = math.floor(last_value)
        return (i-lower)*(len(fractions)-1) + fractions.index(last_value-i) + 1

    return until_loss(min(weights), max(values)) + until_loss(-max(weights), -min(values))


def matched_long_runs():
    original = HERE / "range-long.jsonl"
    prior_header, *prior = map(json.loads, original.read_text().splitlines())
    header, *games = map(json.loads, (HERE / "range-three-way.jsonl").read_text().splitlines())
    assert header["previous_sha256"] == digest(original)
    assert header["executable_sha256"] == prior_header["executable_sha256"]
    assert header["driver_sha256"] == digest(HERE / "range_three_way.py")
    assert len(games) == len(prior) == 8
    by_hash = {r["instance_sha256"]: r for r in prior}
    assert set(by_hash) == {r["instance_sha256"] for r in games}
    for r in games:
        old = by_hash[r["instance_sha256"]]
        assert all(r[k] == old[k] for k in ("seed", "family", "n", "w"))
    return header, [(by_hash[r["instance_sha256"]], r) for r in games]


def long_table():
    header, pairs = matched_long_runs()
    lines = [r"\begin{table}[htbp]\centering\small", r"\begin{tabular}{rrlrrrrr}", r"\toprule",
             r" & & & \multicolumn{3}{c}{Complete solve (s)} & \multicolumn{2}{c}{Speedup over CR17}\\",
             r"\cmidrule(lr){4-6}\cmidrule(lr){7-8}",
             r"$n$ & $W$ & Gap & CR17 & Bookkeeping & Exact & Bookkeeping & Exact\\", r"\midrule"]
    for old, r in sorted(pairs, key=lambda pair: (pair[1]["n"], pair[1]["w"], pair[1]["family"])):
        seconds = {}
        for m, target in header["repeats"].items():
            samples = r["times_ns"][m]
            assert all(t > 0 for t in samples)
            if len(samples) == target:
                if m == "full":
                    earlier = old["times_ns"]["full"]
                    assert earlier is not None and earlier > 0
                    samples = [earlier, *samples]
                seconds[m] = statistics.median(samples) / 1e9
            else:
                assert m in r["timed_out"]
        counts = r["deferred_counters"]
        if counts is not None and old["exact_counters"] is not None:
            for k in ("cuts", "integer_cuts", "band_starts"):
                assert counts[k] == old["exact_counters"][k]
        order = ("full", "deferred", "control")
        cells = [str(r["n"]), f"$10^{{{int(math.log10(r['w']))}}}$", r["family"].capitalize()]
        times = [f"{seconds[m]:.2f}" if m in seconds else "---" for m in order]
        cells += bold_best(times)
        cells += [f"{seconds['full']/seconds[m]:.2g}" if m in seconds and "full" in seconds else "---"
                  for m in order[1:]]
        lines.append(" & ".join(cells) + r"\\")
    lines += [r"\bottomrule\end{tabular}",
              r"\caption{Global Farey order and two orientations. Each size uses one seeded topology "
              r"with value gap $4$ (narrow) or $2(W-1)$ (wide). Times are medians of two CR17 runs "
              r"and three per jumping solver, with a 240-second limit per run. "
              r"Bold marks the lowest displayed time, including ties.}",
              r"\label{tab:range-three-way}\end{table}"]
    (HERE.parent / "paper" / "weight-range-long-table.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")


def main():
    meta, *games = map(json.loads, (HERE / "range-results.jsonl").read_text().splitlines())
    archived = {"fractional.cpp": "archive/fractional-two-sweeps.cpp"}
    assert len(games) == 65 and all(digest(HERE/archived.get(f, f)) == sha
                                    for f, sha in meta["source_sha256"].items())
    seen = set()
    for r in games:
        key = r["family"], r["w"], r["seed"]
        assert key not in seen
        seen.add(key)
        owners, rows, values = arena(*key)
        assert hashlib.sha256(encode(owners, rows)).hexdigest() == r["instance_sha256"]
        assert list(map(str, values)) == r["values"]
        for m in METHODS:
            assert (len(r["times_ns"][m]) == 3 or r["timeouts"][m]["mode"] == "timed")
        if "full" in r["counters"]:
            assert r["counters"]["full"]["cuts"] == full_cuts(rows, values)
    for w in LIMITS:
        for s in SEEDS:
            a, rows_a, _ = arena("wide", w, s)
            b, rows_b, _ = arena("narrow", w, s)
            assert a == b and [[v for v, _ in row] for row in rows_a] == [[v for v, _ in row] for row in rows_b]

    caption = ("Speedup over the CR17 full sweep using global Farey order and two orientations throughout. "
               "Bookkeeping uses the corrected deferred worklist and Exact uses exact cut entry. "
               "Each entry is a geometric mean of paired ratios on arenas where all three solvers "
               "finished three timings. A dash means no complete triple. The last rows count "
               "completions separately for each solver, out of 13 arenas per weight. "
               r"At $10^5$, the two completions that distinguish Exact from Bookkeeping were close to the process limit.")
    lines = [r"\begin{table}[htbp]\centering\small", r"\begin{tabular}{llrrrrr}", r"\toprule",
             r"Family & Solver & $10^2$ & $10^3$ & $10^4$ & $10^5$ & $10^6$\\", r"\midrule"]
    labels = ("Wide two-band", "Narrow two-band", "One value", "Random", "Two absorbing values")
    for family, label in zip(FAMILIES, labels):
        for method, name in (("deferred", "Bookkeeping"), ("control", "Exact")):
            cells = [label if method == "deferred" else "", name]
            for w in LIMITS:
                group = [r for r in games if r["family"] == family and r["w"] == w]
                assert len(group) == (1 if family == "absorbing" else 3)
                ratios = [statistics.median(r["times_ns"]["full"]) / statistics.median(r["times_ns"][method])
                          for r in group if all(len(r["times_ns"][m]) == 3 for m in METHODS)]
                cells.append(f"{statistics.geometric_mean(ratios):.2f}" if ratios else "---")
            lines.append(" & ".join(cells) + r"\\")
    lines.append(r"\midrule")
    for m, label in (("full", "CR17"), ("deferred", "Bookkeeping"), ("control", "Exact")):
        counts = [sum(len(r["times_ns"][m]) == 3 for r in games if r["w"] == w) for w in LIMITS]
        lines.append(" & ".join(["Completed" if m == "full" else "", label, *map(str, counts)]) + r"\\")
    lines += [r"\bottomrule\end{tabular}", r"\caption{" + caption + "}", r"\label{tab:range}\end{table}"]
    (HERE.parent / "paper" / "weight-range-table.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")
    long_table()
    print("Validated 65 primary records, complete full-sweep counters and eight three-way follow-ups.")


if __name__ == "__main__":
    main()
