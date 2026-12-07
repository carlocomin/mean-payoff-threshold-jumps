"""Rebuild the refinement table and check every paired observation it uses."""

import json
import math
import random
import statistics
from collections import defaultdict

from .refinement_study import HERE, configurations, digest, load_cases, ratio
from .table_format import bold_best


def load():
    header, *records = map(json.loads, (HERE/"refinement-paired.jsonl").read_text().splitlines())
    for name, sha in header["source_sha256"].items():
        path = HERE / name
        if name == "fractional.cpp" and digest(path) != sha:
            path = HERE / "archive/fractional-refinements.cpp"
        assert digest(path) == sha, name
    expected = {(suite, row["instance_sha256"]): row for suite, row in load_cases()}
    groups = defaultdict(list)
    for r in records:
        suite = r["suite"]
        original = expected.pop((suite, r["instance_sha256"]))
        assert all(r[k] == original[k] for k in ("family", "seed", "w", "n", "values"))
        keys = {"/".join(arm) for arm in configurations(suite)}
        assert set(r["times_ns"]) == set(r["counters"]) == keys and not r["failures"]
        assert all(len(times) == 3 and min(times) > 0 for times in r["times_ns"].values())
        for key, counts in r["counters"].items():
            assert 0 <= counts["min_stage_lifts"] <= counts["lifts"]
            if key.endswith("direct"):
                assert counts["classes"] == len(set(r["values"]))
        groups[suite].append(r)
    assert not expected
    return groups


def worklist_interval(rows):
    strata = defaultdict(list)
    for r in rows:
        a = statistics.median(r["times_ns"]["control/local/direct"])
        b = statistics.median(r["times_ns"]["deferred/local/direct"])
        strata[r["family"], r["n"], r["w"]].append(math.log(a/b))
    rng = random.Random(16091519)
    means = sorted(math.exp(statistics.mean(statistics.mean(rng.choices(group, k=len(group)))
                                            for group in strata.values())) for _ in range(10000))
    return means[249], means[9749]


def main():
    groups = load()
    lines = [r"\begin{table}[htbp]\centering\small",
             r"\begin{tabular}{@{}llrrr@{}}\toprule",
             r"Corpus & Worklist & Local order alone & Direct Min alone & Both\\\midrule"]
    for suite, name in (("primary", "Primary (84)"), ("range", "Weight range (39)")):
        rows = groups[suite]
        for m, label in (("control", "Exact"), ("deferred", "Deferred")):
            baseline = m + "/global/dual"
            cells = [f"{ratio(rows, baseline, m+'/'+choice)[0]:.2f}"
                     for choice in ("local/dual", "global/direct", "local/direct")]
            speedups = bold_best(cells, higher_is_better=True)
            lines.append(" & ".join([name if m == "control" else "", label, *speedups]) + r"\\")
    lines += [r"\bottomrule\end{tabular}",
              r"\caption{Speedup from changing the Farey order, Min recovery, or both. "
              r"Each entry compares the worklist with its own global-order, two-orientation "
              r"run on the same arenas (geometric mean of paired time ratios). "
              r"Bold marks the largest speedup in each row.}"
              r"\label{tab:refinements}\end{table}"]
    (HERE.parent/"paper"/"refinement-table.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")
    for suite in ("primary", "historical"):
        rows = groups[suite]
        print(suite, "exact/deferred", ratio(rows, "control/local/direct", "deferred/local/direct"),
              "stratified 95% interval", worklist_interval(rows))


if __name__ == "__main__":
    main()
