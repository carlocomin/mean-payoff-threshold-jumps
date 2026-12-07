"""Paired native benchmarks varying edge-weight span and gaps in game values."""

import argparse
import hashlib
import json
import platform
import random
import statistics
import subprocess
from collections import defaultdict
from fractions import Fraction
from itertools import product
from pathlib import Path

from .fractional_study import HERE, decode, digest, encode, machine, native, pin_cpu
from .verify import oracle


METHODS = ("full", "control", "deferred")
FAMILIES = ("wide", "narrow", "one", "random", "absorbing")
LIMITS = (100, 1000, 10000, 100000, 1000000)
SEEDS = (160901, 160902, 160903)


def arena(family, w, seed, n=12):
    rng = random.Random(seed)
    if family == "absorbing":
        return ["min", "max", "max"], [[(0, -w)], [(1, w-1)], [(0, 0), (1, 1)]], [
            Fraction(-w), Fraction(w-1), Fraction(w-1)]
    owners = rng.choices(("max", "min"), k=n)
    rows = []
    if family in ("wide", "narrow"):
        size = n // 2
        assert size % 3 == 0
        gap_half = w-1 if family == "wide" else 2
        values = []
        for u in range(n):
            high = u >= size
            start = size if high else 0
            i = u - start
            center = gap_half if high else -gap_half
            weight = center + int(i % 3 == 0)
            row = [(start + (i+1) % size, weight)]
            if size > 3 and rng.randrange(4):
                row.append((start + (i+4) % size, weight))
            if i == 0:
                owners[u] = "max" if high else "min"
            if owners[u] == ("max" if high else "min") and (i == 0 or rng.randrange(2)):
                row.append((size - start + rng.randrange(size), -w if high else w))
            rows.append(row)
            values.append(Fraction(3 * center + 1, 3))
        return owners, rows, values
    if family == "one":
        assert n % 3 == 0
        potential = [rng.randrange(10001) * (w-1) // 10000 for _ in range(n)]
        potential[:3] = [0, w-1, 0]
        for u in range(n):
            targets = [(u+1) % n, (u+4) % n]
            rows.append([(v, potential[v]-potential[u]+int(u % 3 == 0)) for v in targets])
        return owners, rows, [Fraction(1, 3)] * n
    if family != "random":
        raise ValueError(family)
    for u in range(n):
        target = (u+1) % n
        other = rng.choice([v for v in range(n) if v != target])
        row = [(v, rng.randint(-1000000, 1000000)*w//1000000) for v in (target, other)]
        rows.append(row)
    rows[0][0] = (rows[0][0][0], -w)
    rows[1][0] = (rows[1][0][0], w)
    return owners, rows, oracle(owners, rows)


def read_result(line, owners, rows, expected, counted):
    words = line.split()
    if counted:
        integer_cuts, band_starts = map(int, words[-2:])
        words = words[:-2]
    _, fields = decode(b" ".join(words), owners, rows, expected)
    if not counted:
        return fields[0]
    return dict(cuts=fields[2]-band_starts, integer_cuts=integer_cuts,
                band_starts=band_starts, lifts=fields[3], visits=fields[4], noop=fields[5])


def verify(exe):
    choices = [[(v, w)] for v, w in product(range(2), (-1, 0, 1))]
    choices += [[(0, a), (1, b)] for a, b in product((-1, 0, 1), repeat=2)]
    games = [(owners, rows, oracle(owners, rows)) for owners in product(("min", "max"), repeat=2)
             for rows in product(choices, repeat=2)]
    for family, w, seed in product(FAMILIES, (3, 11), SEEDS):
        owners, rows, values = arena(family, w, seed, n=6)
        assert values == oracle(owners, rows)
        games.append((owners, rows, values))
    data = b"".join(encode(owners, rows) for owners, rows, _ in games)
    for method, mode in product(METHODS, ("timed", "range-counted")):
        outputs = native(exe, method, mode, data, 90)
        assert len(outputs) == len(games)
        for line, (owners, rows, values) in zip(outputs, games):
            read_result(line, owners, rows, values, mode == "range-counted")
    print(f"Verified {len(games)} small games in both modes of all three solvers.", flush=True)


def measure(exe, family, w, seed, timeout):
    owners, rows, values = arena(family, w, seed)
    data = encode(owners, rows)
    weights = [weight for row in rows for _, weight in row]
    distinct = sorted(set(values))
    gap = max((b-a for a, b in zip(distinct, distinct[1:])), default=Fraction(0))
    if family in ("wide", "narrow"):
        assert max(weights)-min(weights) == 2*w
        assert gap == (2*(w-1) if family == "wide" else 4)
    order = list(METHODS)
    random.Random(seed + w).shuffle(order)
    times = {m: [] for m in METHODS}
    counters, timeouts = {}, {}
    for block in range(4):
        counted = block == 3
        mode = "range-counted" if counted else "timed"
        for m in order[block % 3:] + order[:block % 3]:
            if m in timeouts:
                continue
            try:
                line, = native(exe, m, mode, data, 10 if counted else timeout)
            except subprocess.TimeoutExpired:
                timeouts[m] = dict(mode=mode, block=block+1)
                continue
            result = read_result(line, owners, rows, values, counted)
            if counted:
                counters[m] = result
            else:
                times[m].append(result)
    return dict(family=family, w=w, seed=seed, n=len(rows), m=sum(map(len, rows)),
                span=max(weights)-min(weights), max_gap=str(gap), values=list(map(str, values)),
                instance_sha256=hashlib.sha256(data).hexdigest(), first_order=order,
                times_ns=times, counters=counters, timeouts=timeouts)


def summary(path):
    groups = defaultdict(list)
    for line in path.read_text().splitlines()[1:]:
        r = json.loads(line)
        groups[r["family"], r["w"]].append(r)
    for f in FAMILIES:
        print(f, " W | completed full/exact/deferred | paired full/exact speed | median ms full/exact/deferred")
        for w in LIMITS:
            rows = groups[f, w]
            samples = {m: [statistics.median(r["times_ns"][m])/1e6 for r in rows
                           if len(r["times_ns"][m]) == 3] for m in METHODS}
            ratios = [statistics.median(r["times_ns"]["full"])/statistics.median(r["times_ns"]["control"])
                      for r in rows if all(len(r["times_ns"][m]) == 3 for m in ("full", "control"))]
            print(w, [len(samples[m]) for m in METHODS],
                  round(statistics.geometric_mean(ratios), 2) if ratios else None,
                  [round(statistics.median(samples[m]), 3) if samples[m] else None for m in METHODS])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "verify"):
        sub = cmd.add_parser(name)
        sub.add_argument("executable", type=Path)
        if name == "run":
            sub.add_argument("output", type=Path)
    cmd.add_parser("summary").add_argument("input", type=Path)
    args = parser.parse_args()
    if args.command == "summary":
        return summary(args.input)
    verify(args.executable)
    if args.command == "verify":
        return
    cpu = pin_cpu()
    cases = [(f, w, s) for f, w in product(FAMILIES, LIMITS)
             for s in ((0,) if f == "absorbing" else SEEDS)]
    random.Random(16091210).shuffle(cases)
    files = ("fractional.cpp", "range_study.py", "range-protocol.md", "fractional_study.py", "verify.py")
    meta = dict(cpu=machine(), pinned_logical_cpu=cpu, platform=platform.platform(),
                compiler=subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
                flags=["-std=c++17", "-O3", "-DNDEBUG", "-Wall", "-Wextra"],
                executable_sha256=digest(args.executable), source_sha256={f: digest(HERE/f) for f in files},
                timing_timeout_s=3, counter_timeout_s=10, blocks=3)
    with args.output.open("x", encoding="utf-8") as file:
        print(json.dumps(meta), file=file, flush=True)
        for i, (f, w, s) in enumerate(cases, 1):
            r = measure(args.executable, f, w, s, meta["timing_timeout_s"])
            print(json.dumps(r), file=file, flush=True)
            print(f"{i}/{len(cases)} {f} W={w} seed={s} timeouts={r['timeouts']}", flush=True)


if __name__ == "__main__":
    main()
