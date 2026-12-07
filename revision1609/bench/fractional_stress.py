"""Repeat the two short deterministic workloads in-process to reduce timing noise."""

import argparse
import json
import random
import statistics
import subprocess
from itertools import permutations
from pathlib import Path

from .fractional_study import decode, digest, encode, game, machine, pin_cpu


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    methods = ["control", "deferred"]
    cpu = pin_cpu()
    with args.output.open("x", encoding="utf-8") as file:
        file.write(json.dumps(dict(cpu=machine(), pinned_logical_cpu=cpu,
                                   executable_sha256=digest(args.executable),
                                   source_sha256=digest(Path(__file__)),
                                   blocks=8, retained_solves_per_block=15)) + "\n")
        for family, sizes, w in (("rounding", (12, 24, 48), 1), ("gap", (16, 32, 64), 35)):
            for n in sizes:
                owners, rows = game(family, n, w, 0)
                data = encode(owners, rows)
                orders = list(permutations(methods)) * 4
                random.Random(n).shuffle(orders)
                times = {m: [] for m in methods}
                values = None
                for order in orders:
                    for m in order:
                        run = subprocess.run([args.executable, m, "timed", "16"], input=data,
                                             capture_output=True, check=True, timeout=120)
                        lines = run.stdout.splitlines()
                        assert len(lines) == 16
                        batch = []
                        for line in lines:
                            values, metrics = decode(line, owners, rows, values)
                            batch.append(metrics[:2])
                        times[m].append(batch[1:])
                file.write(json.dumps(dict(family=family, n=n, w=w, orders=orders,
                                           times_ns=times, values=list(map(str, values)))) + "\n")
                file.flush()
                for col, metric in enumerate(("total", "fractional")):
                    ratios = [statistics.median(t[col] for t in a) / statistics.median(t[col] for t in b)
                              for a, b in zip(times["control"], times["deferred"])]
                    print(f"{family} {n} {metric} {statistics.median(ratios):.3f}", flush=True)


if __name__ == "__main__":
    main()
