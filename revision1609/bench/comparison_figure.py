"""Plot complete solve times and counted work on the first wide-gap game."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator

from .comparison_table import complete, elapsed, load
from .range_study import HERE, LIMITS, SEEDS


def main():
    rows = load(HERE / "comparison-main.jsonl") + load(HERE / "comparison-extended.jsonl")
    series = {r["w"]: r for r in rows if r["suite"] == "range"
              and r["family"] == "wide" and r["seed"] == SEEDS[0]}
    assert set(series) == set(LIMITS)
    fig, (runtime, work) = plt.subplots(1, 2, figsize=(7.1, 2.85), layout="constrained")
    for method, name, color, marker, style in (
            ("full", "Full sweep", "#aa451f", "s", "-"),
            ("deferred", "Deferred", "#72518a", "o", "--"),
            ("control", "Exact entry", "#155865", "+", ":")):
        seconds = [elapsed(series[w], method)/1e9 if complete(series[w]) else float("nan")
                   for w in LIMITS]
        runtime.plot(LIMITS, seconds, label=name, color=color, marker=marker, linestyle=style,
                     markersize=6, markerfacecolor="none")
    runtime.set(title="All three solvers", ylabel="Complete solve (seconds)")
    for field, name, color, marker in (("lifts", "Strict lifts", "#155865", "o"),
                                       ("advances", "Threshold advances", "#705530", "s")):
        counts = [series[w]["counters"].get("control", {}).get(field, float("nan")) for w in LIMITS]
        work.plot(LIMITS, counts, label=name, color=color, marker=marker, markersize=4)
    work.set(title="Work with exact entry", ylabel="Count")
    for ax in (runtime, work):
        ax.set(xscale="log", yscale="log", xlabel="Weight limit W")
        ax.xaxis.set_major_locator(FixedLocator(LIMITS))
        ax.grid(axis="y", which="major", linewidth=.5, color="0.85")
        ax.spines[["right", "top"]].set_visible(False)
        ax.legend(loc="best", frameon=False, fontsize=8)
    fig.savefig(HERE.parent / "paper" / "weight-range-direct.pdf", metadata={"CreationDate": None})
    plt.close(fig)


if __name__ == "__main__":
    main()
