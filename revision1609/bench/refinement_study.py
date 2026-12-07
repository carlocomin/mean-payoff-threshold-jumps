"""Paired end-to-end measurements of Farey order and Min strategy recovery."""

import argparse
import hashlib
import json
import math
import platform
import random
import statistics
import subprocess
from fractions import Fraction
from pathlib import Path

from .fractional_study import HERE, decode, digest, encode, game, machine, pin_cpu
from .range_study import arena


LOGS = {"primary": "fractional-paired.jsonl", "range": "range-results.jsonl",
        "historical": "fractional-historical.jsonl"}
COUNTERS = ("closures", "lifts", "visits", "noop", "integer_cuts", "bands",
            "classes", "min_stage_lifts", "min_stage_visits")


def configurations(suite):
    if suite == "historical":
        return [(m, "local", "direct") for m in ("control", "deferred")]
    arms = [(m, order, rec) for m in ("control", "deferred")
            for order in ("global", "local") for rec in ("dual", "direct")]
    if suite == "range":
        arms.extend(("full", "global", rec) for rec in ("dual", "direct"))
    return arms


def load_cases():
    cases = []
    for suite, name in LOGS.items():
        _, *records = map(json.loads, (HERE / name).read_text().splitlines())
        for r in records:
            if suite == "primary" and not r["primary"]:
                continue
            if suite == "range" and r["w"] > 10000:
                continue
            cases.append((suite, r))
    random.Random(16091518).shuffle(cases)
    return cases


def measure(exe, suite, r):
    family, n, w, seed = (r[k] for k in ("family", "n", "w", "seed"))
    if suite == "range":
        owners, rows, values = arena(family, w, seed)
    else:
        owners, rows = game(family, n, w, seed)
        values = list(map(Fraction, r["values"]))
    data = encode(owners, rows)
    assert hashlib.sha256(data).hexdigest() == r["instance_sha256"]
    assert values == list(map(Fraction, r["values"]))
    order = configurations(suite)
    random.Random(seed + w).shuffle(order)
    times = {"/".join(arm): [] for arm in order}
    counters = {}
    failures = {}
    for block in range(4):
        counted = block == 3
        shift = block * len(order) // 3 % len(order)
        for arm in order[shift:] + order[:shift]:
            key = "/".join(arm)
            if key in failures:
                continue
            method, grid, recovery = arm
            mode = "phase-counted" if counted else "timed"
            try:
                output = subprocess.run([exe, method, mode, "1", grid, recovery],
                                        input=data, capture_output=True, check=True, timeout=30)
            except subprocess.TimeoutExpired:
                failures[key] = {"mode": mode, "block": block + 1}
                continue
            words = output.stdout.split()
            body = words[:-5] if counted else words
            _, fields = decode(b" ".join(body), owners, rows, values)
            if counted:
                counters[key] = dict(zip(COUNTERS, fields[2:] + list(map(int, words[-5:]))))
            else:
                times[key].append(fields[0])
    return dict(suite=suite, family=family, n=n, w=w, seed=seed, instance_sha256=r["instance_sha256"],
                values=list(map(str, values)), order=["/".join(a) for a in order],
                times_ns=times, counters=counters, failures=failures)


def run(exe, output):
    cpu = pin_cpu()
    files = ("fractional.cpp", "refinement_study.py", "fractional_study.py", "range_study.py",
             "run.py", "verify.py", *LOGS.values())
    header = dict(cpu=machine(), pinned_logical_cpu=cpu, platform=platform.platform(),
                  compiler=subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
                  flags=["-std=c++17", "-O3", "-DNDEBUG", "-Wall", "-Wextra"],
                  executable_sha256=digest(exe), source_sha256={f: digest(HERE/f) for f in files},
                  repetitions=3, timeout_seconds=30, counters=COUNTERS)
    cases = load_cases()
    with output.open("x", encoding="utf-8") as file:
        print(json.dumps(header), file=file, flush=True)
        for i, (suite, r) in enumerate(cases, 1):
            row = measure(exe, suite, r)
            print(json.dumps(row), file=file, flush=True)
            if i % 20 == 0 or i == len(cases):
                print(f"{i}/{len(cases)} arenas", flush=True)


def ratio(rows, first, second):
    pairs = [statistics.median(r["times_ns"][first]) / statistics.median(r["times_ns"][second])
             for r in rows if len(r["times_ns"][first]) == len(r["times_ns"][second]) == 3]
    return statistics.geometric_mean(pairs), len(pairs)


def summarize(path):
    _, *records = map(json.loads, path.read_text().splitlines())
    for suite in LOGS:
        rows = [r for r in records if r["suite"] == suite]
        print(suite, len(rows), "arenas;", sum(map(lambda r: len(r["failures"]), rows)), "timeouts")
        for m in ("control", "deferred") if suite != "historical" else ():
            for a, b in (("global/dual", "local/dual"), ("local/dual", "local/direct"),
                         ("global/direct", "local/direct"), ("global/dual", "global/direct"),
                         ("global/dual", "local/direct")):
                print(m, a, "/", b, ratio(rows, m+"/"+a, m+"/"+b))
        print("revised exact/deferred", ratio(rows, "control/local/direct", "deferred/local/direct"))
        if suite == "range":
            for m in ("control", "deferred"):
                print("matched CR17 /", m, ratio(rows, "full/global/direct", m+"/local/direct"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    acquire = cmd.add_parser("run")
    acquire.add_argument("executable", type=Path)
    acquire.add_argument("output", type=Path)
    cmd.add_parser("summary").add_argument("input", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.executable.resolve(), args.output)
    else:
        summarize(args.input)
