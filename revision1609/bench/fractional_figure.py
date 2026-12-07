"""Generate the manuscript figure from the two paired timing logs."""

import json
import math
import random
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

from .fractional_study import CASES, HERE, effect


def strata(path):
    groups = {}
    for line in path.read_text().splitlines()[1:]:
        r = json.loads(line)
        if r["primary"] and all(len(r["times_ns"][m]) == 3 for m in ("control", "deferred")):
            groups.setdefault((r["family"], r["n"], r["w"]), []).append(r)
    return groups


def estimate(groups, column):
    logs = [effect(g, "control", column) for g in groups]
    center = math.exp(statistics.mean(statistics.mean(g) for g in logs))
    rng = random.Random(16091209)
    draws = sorted(math.exp(sum(sum(rng.choices(g, k=len(g))) / len(g) for g in logs) / len(logs))
                   for _ in range(10000))
    return center, draws[249], draws[9749]


def main():
    primary = strata(HERE / "fractional-paired.jsonl")
    historical = strata(HERE / "fractional-historical.jsonl")
    groups, labels = [], []
    for family, n, w, _ in CASES[:7]:
        groups.append([primary[family, n, w]])
        labels.append(f"{family.capitalize()}  ({n}, {w})")
    groups.extend(([primary[k] for k in sorted(primary)], [historical[k] for k in sorted(historical)]))
    labels.extend(("Primary corpus", "Historical grid"))
    fig, ax = plt.subplots(figsize=(7, 3.65), layout="constrained")
    for col, offset, color, marker, name in ((0, -.13, "#155865", "o", "Complete solve"),
                                            (1, .13, "#b35720", "s", "Fractional sweep")):
        for i, group in enumerate(groups):
            point, low, high = estimate(group, col)
            ax.errorbar(point, i + offset, xerr=[[point - low], [high - point]], fmt=marker,
                        markersize=4, color=color, capsize=2, linewidth=1.1,
                        label=name if i == 0 else None)
    ax.axvline(1, color="0.35", lw=1)
    ax.axvline(1.10, color="0.55", ls=":", lw=1)
    ax.axhline(6.5, color="0.8", lw=.8)
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.set_xlabel("Time with exact cut entry / time with deferred updates")
    ax.xaxis.set_major_locator(MaxNLocator(nbins=8))
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="upper center", bbox_to_anchor=(.5, 1.16), frameon=False, ncol=2)
    fig.savefig(HERE.parent / "paper" / "fractional-speedups.pdf")
    plt.close(fig)


if __name__ == "__main__":
    main()
