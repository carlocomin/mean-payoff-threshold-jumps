"""Plot the measured range series for the first matched topology."""

import json
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import LogLocator

from .range_study import HERE, LIMITS, SEEDS
from .range_table import matched_long_runs


def records(filename):
    return [json.loads(s) for s in (HERE / filename).read_text().splitlines()[1:]]


def main():
    primary = {(r["family"], r["w"]): r for r in records("range-results.jsonl")
               if r["seed"] == SEEDS[0]}
    _, long_runs = matched_long_runs()
    extended = {(r["family"], r["w"]): (old, r) for old, r in long_runs if r["n"] == 12}
    assert set(extended) == {(family, w) for family in ("narrow", "wide") for w in LIMITS[-2:]}
    times = {}
    for family in ("narrow", "wide"):
        for w in LIMITS:
            key = family, w
            if key in extended:
                old, followup = extended[key]
                data = {**followup["times_ns"],
                        "full": [old["times_ns"]["full"], *followup["times_ns"]["full"]]}
            else:
                data = primary[key]["times_ns"]
            times[key] = {}
            for m in ("full", "deferred", "control"):
                expected = 2 if key in extended and m == "full" else 3
                samples = data[m]
                times[key][m] = (statistics.median(samples) / 1e9
                                 if len(samples) == expected and all(t is not None for t in samples)
                                 else float("nan"))

    fig, (runtime, ratio) = plt.subplots(1, 2, figsize=(7.1, 3.0), layout="constrained")
    for m, label, color, marker, style in (
            ("full", "CR17", "#aa451f", "s", "-"),
            ("deferred", "Bookkeeping", "#72518a", "o", "--"),
            ("control", "Exact cut entry", "#155865", "+", ":")):
        runtime.plot(LIMITS, [times["wide", w][m] for w in LIMITS], label=label, color=color,
                     linestyle=style, marker=marker, markersize=6, markerfacecolor="none")
    runtime.set(yscale="log", title="Wide value gap", ylabel="Complete solve (seconds)")
    ratio.axhline(1, color="0.5", linewidth=1)
    for family, label, marker, color in (("wide", "Wide gap", "o", "#155865"),
                                         ("narrow", "Narrow gap", "s", "#aa451f")):
        ratio.plot(LIMITS, [times[family,w]["deferred"]/times[family,w]["control"] for w in LIMITS],
                   marker=marker, markersize=4, color=color, label=label)
    ratio.set(title="Bookkeeping versus exact cut entry", ylabel="Bookkeeping time / exact time")
    for ax in (runtime, ratio):
        ax.set(xscale="log", xlabel="Weight limit W")
        ax.xaxis.set_major_locator(LogLocator(base=10, numticks=8))
        ax.grid(axis="y", which="major", linewidth=.5, color="0.85")
        ax.spines[["right", "top"]].set_visible(False)
        ax.legend(loc="best", frameon=False, fontsize=8)
    fig.savefig(HERE.parent / "paper" / "weight-range.pdf")
    plt.close(fig)


if __name__ == "__main__":
    main()
