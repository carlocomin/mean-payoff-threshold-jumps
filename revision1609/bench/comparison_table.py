"""Verify the paired runs and regenerate the manuscript's three-schedule table."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from .comparison_study import HERE, LIMIT, METHODS, cases, digest
from .fractional_study import CASES, game
from .range_study import FAMILIES, arena
from .table_format import bold_best


def farey_unit(order):
    """Members of F_order in [0,1), sufficient for counting up to each loss."""
    return {Fraction(a, d) for d in range(1, order + 1) for a in range(d)}


def load(path):
    head, *records = map(json.loads, path.read_text().splitlines())
    cohort = head["cohort"]
    assert head["repetitions"] == 3 and head["timeout_seconds"] == LIMIT[cohort]
    for name, sha in head["source_sha256"].items():
        path = HERE / name
        if name == "fractional.cpp" and digest(path) != sha:
            path = HERE / "archive/fractional-comparison.cpp"
        assert digest(path) == sha, name
    expected = {(suite, row["instance_sha256"]): row for suite, row in cases(cohort)}
    for r in records:
        original = expected.pop((r["suite"], r["instance_sha256"]))
        assert all(r[k] == original[k] for k in ("values", "n", "family", "seed", "w"))
        assert set(r["times_ns"]) == set(r["order"]) == set(METHODS)
        assert len(r["order"]) == len(METHODS)
        for m in METHODS:
            samples = r["times_ns"][m]
            stop = r["timeouts"].get(m)
            assert all(t > 0 for t in samples)
            if stop and stop["mode"] == "timed":
                assert 0 <= len(samples) < 3 and stop["block"] == len(samples) + 1
                assert m not in r["counters"]
            else:
                assert len(samples) == 3
                if stop:
                    assert stop == {"mode": "phase-counted", "block": 4} and m not in r["counters"]
                else:
                    c = r["counters"][m]
                    assert 0 <= c["integer_cuts"] <= c["advances"] == c["closures"] - c["classes"] - c["bands"]
                    assert 0 <= c["min_stage_lifts"] <= c["lifts"]
                    if c["classes"]:
                        assert c["classes"] == len(set(r["values"]))
        f, n, w, seed = (r[k] for k in ("family", "n", "w", "seed"))
        rows = arena(f, w, seed)[1] if r["suite"] == "range" else game(f, n, w, seed)[1]
        weights = [wt for row in rows for _, wt in row]
        values = list(map(Fraction, r["values"]))
        if min(weights) == max(weights):
            assert all(c["advances"] == c["classes"] == c["bands"] == 0 for c in r["counters"].values())
            continue
        if "full" in r["counters"]:
            highest = max(values)
            unit = math.floor(highest)
            farey = farey_unit(n)
            cuts = (unit - min(weights)) * len(farey) + sum(x <= highest - unit for x in farey)
            assert r["counters"]["full"]["advances"] == cuts
        bands = defaultdict(list)
        for value in values:
            bands[math.floor(value)].append(value)
        # A band tests successive Farey pairs until its largest value is lost.
        fractional = 0
        for i, group in bands.items():
            last_value = max(group) - i
            fractional += sum(x <= last_value for x in farey_unit(len(group)))
        for method in METHODS[1:]:
            if method in r["counters"]:
                c = r["counters"][method]
                assert c["bands"] == len(bands) and c["classes"] == len(set(values))
                assert c["advances"] - c["integer_cuts"] == fractional
    assert not expected
    return records


def elapsed(r, m):
    return statistics.median(r["times_ns"][m])


def complete(r):
    return all(len(r["times_ns"][m]) == 3 for m in METHODS)


def speed(rows, m):
    return statistics.geometric_mean(elapsed(r, "full") / elapsed(r, m) for r in rows)


def row_text(label, rows, time_unit_ns=1e6):
    paired = [r for r in rows if complete(r)]
    cells = [label, str(len(paired))]
    if paired:
        times = [f"{statistics.median(elapsed(r, m) for r in paired)/time_unit_ns:.2f}"
                 for m in METHODS]
        cells += bold_best(times)
        cells += [f"{speed(paired, m):.2f}" for m in METHODS[1:]]
    else:
        cells += ["---"] * 5
    return " & ".join(cells) + r"\\"


def extended_table(records):
    lines = [r"\begin{table}[htbp]\centering\small",
             r"\begin{tabular}{@{}llrrrrrr@{}}\toprule",
             r"& & & \multicolumn{3}{c}{Complete solve (s)} & \multicolumn{2}{c}{Speedup over full}\\",
             r"\cmidrule(lr){4-6}\cmidrule(l){7-8}",
             r"$W$ & Family & Arenas & Full & Deferred & Exact & Deferred & Exact\\\midrule"]
    labels = ("Wide gap", "Narrow gap", "One value", "Random", "Two absorbing values")
    cell_speedups = defaultdict(list)
    completion_notes = []
    for w in (100000, 1000000):
        group = [r for r in records if r["w"] == w]
        assert len(group) == 13
        if w == 1000000:
            lines.append(r"\midrule")
        for i, (f, label) in enumerate(zip(FAMILIES, labels)):
            cell = [r for r in group if r["family"] == f]
            assert len(cell) == (1 if f == "absorbing" else 3)
            weight = rf"$10^{{{int(math.log10(w))}}}$" if i == 0 else ""
            lines.append(weight + " & " + row_text(label, cell, 1e9))
            paired = [r for r in cell if complete(r)]
            if paired:
                for m in METHODS[1:]:
                    cell_speedups[m].append(speed(paired, m))
        lines.append(" & " + row_text(r"\emph{All}", group, 1e9))
        finished = [sum(len(r["times_ns"][m]) == 3 for r in group) for m in METHODS]
        if min(finished) < len(group):
            completion_notes.append(
                rf"At \(W=10^{int(math.log10(w))}\), Full, Deferred and Exact completed "
                + ", ".join(map(str, finished)) + " of 13 arenas, respectively.")
    caption = ("High-weight comparison. An arena enters a row when all three solvers "
               "finish three timings. Each row gives the median of the per-arena medians "
               "and the geometric mean of the paired speedups. "
               "Bold marks the lowest time, including ties at the displayed precision.")
    caption = " ".join([caption, *completion_notes])
    lines.extend([r"\bottomrule\end{tabular}", r"\caption{" + caption + r"}\label{tab:extended}\end{table}"])
    (HERE.parent/"paper"/"comparison-extended-table.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")
    paired = [r for r in records if complete(r)]
    print("Complete triples", len(paired), "of", len(records))
    for m in METHODS[1:]:
        if paired:
            print(m, "arena-weighted speedup", speed(paired, m), "wins",
                  sum(elapsed(r, m) < elapsed(r, "full") for r in paired),
                  "equal-cell speedup", statistics.geometric_mean(cell_speedups[m]),
                  "over", len(cell_speedups[m]), "of 10 cells")
    if paired:
        print("Exact/deferred time", statistics.geometric_mean(
            elapsed(r, "control") / elapsed(r, "deferred") for r in paired))
    by_setting = defaultdict(dict)
    for r in paired:
        by_setting[r["family"], r["seed"]][r["w"]] = r
    matched = [g for g in by_setting.values() if len(g) == 2]
    if matched:
        for m in METHODS:
            print(m, "tenfold weight increase on", len(matched), "settings", statistics.geometric_mean(
                elapsed(g[1000000], m) / elapsed(g[100000], m) for g in matched))
    differences = [r["counters"]["control"]["lifts"] - r["counters"]["deferred"]["lifts"]
                   for r in records if all(m in r["counters"] for m in METHODS[1:])]
    print("Strict lifts, exact minus deferred:", sorted(differences))
    print("Timeouts", [(r["family"], r["w"], r["seed"], r["timeouts"]) for r in records if r["timeouts"]])


def main_table(records):
    assert len(records) == 123 and all(complete(r) and not r["timeouts"] for r in records)
    primary = [r for r in records if r["suite"] == "primary"]
    ranges = [r for r in records if r["suite"] == "range"]
    assert len(primary) == 84 and len(ranges) == 39
    lines = [r"\begin{table}[htbp]\centering\small",
             r"\begin{tabular}{@{}lrrrrrr@{}}\toprule",
             r"& & \multicolumn{3}{c}{Complete solve (ms)} & \multicolumn{2}{c}{Speedup over full}\\",
             r"\cmidrule(lr){3-5}\cmidrule(l){6-7}",
             r"Setting & Arenas & Full & Deferred & Exact & Deferred & Exact\\\midrule"]
    for f, n, w, _ in CASES[:7]:
        group = [r for r in primary if (r["family"], r["n"], r["w"]) == (f, n, w)]
        assert len(group) == 12
        lines.append(row_text(f"{f.capitalize()} ($n={n}$, $W={w}$)", group))
    lines.extend([row_text(r"\emph{All primary arenas}", primary), r"\midrule"])
    labels = ("Wide gap", "Narrow gap", "One value", "Random", "Two absorbing values")
    for f, label in zip(FAMILIES, labels):
        lines.append(row_text(label, [r for r in ranges if r["family"] == f]))
    lines.extend([row_text(r"\emph{All weight-range arenas}", ranges), r"\bottomrule\end{tabular}",
                  r"\caption{Full sweep, deferred bookkeeping and exact entry with common Min recovery. "
                  r"Times are medians across arenas of their three-run medians. Speedups are geometric "
                  r"means of within-arena time ratios. Bold marks the lowest displayed time in each row. "
                  r"The lower panel pools $W=10^2,10^3,10^4$.}"
                  r"\label{tab:comparison}\end{table}"])
    (HERE.parent/"paper"/"comparison-table.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")
    for label, rows in (("primary", primary), ("range", ranges)):
        print(label, "wins over full", {m: sum(elapsed(r, m) < elapsed(r, "full") for r in rows)
                                       for m in METHODS[1:]})
    cells = defaultdict(list)
    for r in ranges:
        cells[r["family"], r["w"]].append(r)
    for m in METHODS[1:]:
        print(m, "equal-cell range speedup", statistics.geometric_mean(speed(g, m) for g in cells.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", nargs="?", type=Path, default=HERE / "comparison-main.jsonl")
    args = parser.parse_args()
    rows = load(args.log)
    if any(r["suite"] == "primary" for r in rows):
        main_table(rows)
    else:
        extended_table(rows)
