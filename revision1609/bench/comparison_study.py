"""Reproduce the three-schedule experiment in comparison-protocol.md."""

import argparse
import hashlib
import json
import platform
import random
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from .fractional_study import HERE, decode, digest, encode, game, machine, pin_cpu
from .range_study import arena
from .refinement_study import COUNTERS


METHODS = ("full", "deferred", "control")
LIMIT = {"main": 120, "extended": 600}
FLAGS = ["-std=c++17", "-O3", "-DNDEBUG", "-Wall", "-Wextra"]
MANIFESTS = {"primary": "fractional-paired.jsonl", "range": "range-results.jsonl"}


def cases(cohort):
    selected = []
    for suite, name in MANIFESTS.items():
        _, *rows = map(json.loads, (HERE / name).read_text().splitlines())
        for r in rows:
            if suite == "primary":
                include = cohort == "main" and r["primary"]
            else:
                include = (r["w"] > 10000) == (cohort == "extended")
            if include:
                selected.append((suite, r))
    assert len(selected) == (123 if cohort == "main" else 26)
    random.Random(16091520).shuffle(selected)
    return selected


def measure(exe, suite, original, limit):
    record = {k: original[k] for k in ("family", "seed", "n", "w", "instance_sha256", "values")}
    family, seed, n, w = (record[k] for k in ("family", "seed", "n", "w"))
    values = list(map(Fraction, record["values"]))
    if suite == "range":
        owners, rows, expected = arena(family, w, seed)
        assert expected == values
    else:
        owners, rows = game(family, n, w, seed)
    data = encode(owners, rows)
    assert len(rows) == n and hashlib.sha256(data).hexdigest() == record["instance_sha256"]
    order = list(METHODS)
    random.Random(seed + w).shuffle(order)
    times = {m: [] for m in METHODS}
    counters, timeouts = {}, {}
    for block in range(4):
        counted = block == 3
        mode = "phase-counted" if counted else "timed"
        shift = block % 3
        for m in order[shift:] + order[:shift]:
            if m in timeouts:
                continue
            grid = "global" if m == "full" else "local"
            try:
                output = subprocess.run([exe, m, mode, "1", grid, "direct"], input=data,
                                        capture_output=True, check=True, timeout=limit)
            except subprocess.TimeoutExpired:
                timeouts[m] = {"mode": mode, "block": block + 1}
                continue
            words = output.stdout.split()
            _, fields = decode(b" ".join(words[:-5] if counted else words), owners, rows, values)
            if counted:
                counts = dict(zip(COUNTERS, fields[2:] + list(map(int, words[-5:])), strict=True))
                counts["advances"] = counts["closures"] - counts["bands"] - counts["classes"]
                counters[m] = counts
            else:
                times[m].append(fields[0])
    return dict(record, suite=suite, order=order, times_ns=times, counters=counters, timeouts=timeouts)


def run(cohort, output):
    if output.exists():
        raise FileExistsError(output)
    cpu = pin_cpu()
    if cpu is None:
        raise RuntimeError("Could not pin benchmark to one logical CPU")
    sources = ("comparison-protocol.md", "comparison_study.py", "fractional.cpp",
               "fractional_study.py", "refinement_study.py", "range_study.py", "verify.py",
               "run.py", "solvers.py", *MANIFESTS.values())
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "comparison.exe"
        subprocess.run(["g++", *FLAGS, HERE / "fractional.cpp", "-o", exe], check=True)
        header = dict(cohort=cohort, timeout_seconds=LIMIT[cohort], repetitions=3, cpu=machine(),
                      pinned_logical_cpu=cpu, platform=platform.platform(), flags=FLAGS,
                      compiler=subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
                      executable_sha256=digest(exe), source_sha256={n: digest(HERE/n) for n in sources})
        selected = cases(cohort)
        with output.open("x", encoding="utf-8") as f:
            print(json.dumps(header), file=f, flush=True)
            for idx, (suite, row) in enumerate(selected, 1):
                result = measure(exe, suite, row, LIMIT[cohort])
                print(json.dumps(result), file=f, flush=True)
                if idx % 10 == 0 or idx == len(selected):
                    print(f"{idx}/{len(selected)} arenas", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=LIMIT)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.cohort, args.output)
