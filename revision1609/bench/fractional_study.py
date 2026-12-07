"""Reproduce the paired native experiment in fractional-protocol.md."""

import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
from collections import defaultdict
from fractions import Fraction
from itertools import product
from pathlib import Path

from .run import arena
from .verify import certify, oracle


HERE = Path(__file__).resolve().parent
METHODS = ("eager", "control", "deferred")
COUNTERS = ("cuts", "lifts", "visits", "noop")
CASES = (
    ("dense", 16, 10, 12), ("dense", 25, 100, 12), ("dense", 40, 25, 12),
    ("sparse", 25, 100, 12), ("sparse", 48, 25, 12), ("clusters", 36, 25, 12),
    ("layered", 36, 25, 12), ("dense", 50, 100, 3), ("rounding", 24, 1, 1),
    ("gap", 32, 35, 1),
)
HISTORICAL = tuple(("dense", n, 100, 5) for n in (20, 25, 30, 35, 40, 45, 50, 60, 70)) + tuple(
    ("dense", 25, w, 5) for w in (50, 150, 200, 250, 300, 350))


def game(family, n, w, seed):
    if family != "layered":
        return arena(family, n, w, seed)
    rng = random.Random(seed)
    period = 9
    width = n // period
    assert width * period == n
    potential = [rng.randrange(w) for _ in range(n)]
    owners = rng.choices(("max", "min"), k=n)
    rows = []
    for u in range(n):
        layer = u // width
        start = ((layer + 1) % period) * width
        destinations = rng.sample(range(start, start + width), rng.randint(2, width))
        rows.append([(v, int(layer != 0) + potential[v] - potential[u]) for v in destinations])
    return owners, rows


def encode(owners, rows):
    lines = [str(len(rows))]
    for owner, row in zip(owners, rows):
        tokens = [int(owner == "min"), len(row)]
        for v, w in row:
            tokens.extend((v, w))
        lines.append(" ".join(map(str, tokens)))
    return ("\n".join(lines) + "\n").encode()


def decode(line, owners, rows, expected=None):
    fields = list(map(int, line.split()))
    assert len(fields) == 6 + 4 * len(rows), fields[:15]
    values = [Fraction(a, b) for a, b in zip(fields[6::4], fields[7::4])]
    if expected is not None and values != expected:
        raise AssertionError((values, expected))
    certify(owners, rows, values, fields[8::4], "max")
    certify(owners, rows, values, fields[9::4], "min")
    return values, fields[:6]


def native(executable, method, mode, data, timeout):
    result = subprocess.run([executable, method, mode, "1"], input=data,
                            capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{method} {mode} exited {result.returncode}: {result.stderr.decode()}")
    return result.stdout.splitlines()


def verify(executable):
    games = []
    rows2 = [[(v, w)] for v, w in product(range(2), (-1, 0, 1))]
    rows2 += [[(0, a), (1, b)] for a, b in product((-1, 0, 1), repeat=2)]
    for owners in product(("min", "max"), repeat=2):
        games.extend((owners, rows) for rows in product(rows2, repeat=2))
    games += [
        (["max"] * 3, [[(1, 0)], [(0, 1)], [(1, 1)]]),
        (["min", "max", "max"], [[(1, 0), (2, -2)], [(0, 1)], [(2, 2)]]),
        (["max", "min"], [[(0, -1), (1, -127)], [(1, 0)]]),
    ]
    rng = random.Random(160901517)
    for _ in range(650):
        n = rng.randint(1, 6)
        owners = rng.choices(("min", "max"), k=n)
        rows = [[(rng.randrange(n), rng.randint(-7, 7)) for _ in range(rng.randint(1, 3))]
                for _ in range(n)]
        games.append((owners, rows))
    exact = [oracle(owners, rows) for owners, rows in games]
    data = b"".join(encode(owners, rows) for owners, rows in games)
    for method in METHODS:
        for mode in ("counted", "timed"):
            lines = native(executable, method, mode, data, 180)
            assert len(lines) == len(games), (len(lines), len(games))
            for line, (owners, rows), values in zip(lines, games, exact):
                decode(line, owners, rows, values)
    print(f"Verified {len(games)} arenas in all three treatments, timed and counted.", flush=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pin_cpu():
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.GetProcessAffinityMask.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
        kernel.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
        process = kernel.GetCurrentProcess()
        mask, system = ctypes.c_size_t(), ctypes.c_size_t()
        if kernel.GetProcessAffinityMask(process, ctypes.byref(mask), ctypes.byref(system)):
            bit = mask.value & -mask.value
            if kernel.SetProcessAffinityMask(process, ctypes.c_size_t(bit)):
                return bit.bit_length() - 1
    elif hasattr(os, "sched_getaffinity"):
        cpu = min(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {cpu})
        return cpu
    return None


def machine():
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return platform.processor() or platform.machine()


def measure(executable, family, n, w, seed, timeout):
    owners, rows = game(family, n, w, seed)
    data = encode(owners, rows)
    order = list(METHODS)
    random.Random(seed).shuffle(order)
    record = dict(family=family, n=n, w=w, seed=seed, m=sum(map(len, rows)),
                  instance_sha256=hashlib.sha256(data).hexdigest(), first_order=order)
    times = {m: [] for m in METHODS}
    counters = {}
    failures = {}
    values = None
    for block in range(4):
        sequence = order[block % 3:] + order[:block % 3]
        for method in sequence:
            if method in failures:
                continue
            mode = "counted" if block == 3 else "timed"
            try:
                line, = native(executable, method, mode, data, timeout)
            except subprocess.TimeoutExpired:
                failures[method] = f"timeout at {mode} block {block + 1}"
                continue
            values, fields = decode(line, owners, rows, values)
            if mode == "timed":
                total, replay = fields[:2]
                assert 0 < replay <= total
                times[method].append([total, replay])
            else:
                counters[method] = dict(zip(COUNTERS, fields[2:]))
    if family == "layered" and values:
        assert all(v == Fraction(8, 9) for v in values)
    if counters:
        assert len({c["cuts"] for c in counters.values()}) == 1
    return dict(record, times_ns=times, counters=counters, failures=failures,
                values=list(map(str, values or [])))


def run(args):
    verify(args.executable)
    cpu = pin_cpu()
    compiler = subprocess.check_output([args.compiler, "--version"], text=True).splitlines()[0]
    meta = dict(suite=args.suite, cpu=machine(), pinned_logical_cpu=cpu, platform=platform.platform(),
                python=sys.version, compiler=compiler, flags=["-std=c++17", "-O3", "-DNDEBUG"],
                timeout_seconds=args.timeout, executable_sha256=digest(args.executable),
                source_sha256={p: digest(HERE / p) for p in (
                    "fractional.cpp", "fractional_study.py", "run.py", "verify.py", "fractional-protocol.md")})
    base = 16091207 if args.suite == "primary" else 26091207
    settings = CASES if args.suite == "primary" else HISTORICAL
    cases = [(group, f, n, w, base + 1000 * group + j)
             for group, (f, n, w, count) in enumerate(settings) for j in range(count)]
    random.Random(16091208).shuffle(cases)
    with args.output.open("x", encoding="utf-8") as file:
        file.write(json.dumps(meta) + "\n")
        for index, (group, family, n, w, seed) in enumerate(cases, 1):
            record = measure(args.executable, family, n, w, seed, args.timeout)
            file.write(json.dumps(dict(record, primary=args.suite == "historical" or group < 7)) + "\n")
            file.flush()
            print(f"{index}/{len(cases)} {family} n={n} W={w} seed={seed} {record['failures']}", flush=True)


def effect(records, comparator, column):
    return [math.log(statistics.median(x[column] for x in r["times_ns"][comparator])
                     / statistics.median(x[column] for x in r["times_ns"]["deferred"]))
            for r in records]


def summarize(path):
    records = [json.loads(line) for line in path.read_text().splitlines()][1:]
    groups = defaultdict(list)
    for r in records:
        groups[(r["family"], r["n"], r["w"], r["primary"])].append(r)
    for comparator in ("control", "eager"):
        for column, metric in enumerate(("end-to-end", "fractional")):
            print(f"Speed ratios {comparator}/deferred, {metric}")
            primary = []
            for key, group in sorted(groups.items()):
                pairs = [r for r in group if all(len(r["times_ns"][m]) == 3
                          for m in ("deferred", comparator))]
                logs = effect(pairs, comparator, column)
                if key[-1] and logs:
                    primary.append(logs)
                if logs:
                    print(key[:3], len(logs), "/", len(group), round(math.exp(statistics.mean(logs)), 3),
                          "deferred wins", sum(x > 0 for x in logs))
            rng = random.Random(16091209)
            pooled = math.exp(statistics.mean(statistics.mean(row) for row in primary))
            boots = sorted(math.exp(sum(sum(rng.choices(row, k=len(row))) / len(row)
                                         for row in primary) / len(primary)) for _ in range(10000))
            print(f"Pooled {pooled:.3f} [{boots[249]:.3f}, {boots[9749]:.3f}]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    check = cmd.add_parser("verify")
    check.add_argument("executable", type=Path)
    study = cmd.add_parser("run")
    study.add_argument("executable", type=Path)
    study.add_argument("output", type=Path)
    study.add_argument("--timeout", type=float, default=30)
    study.add_argument("--compiler", default="g++")
    study.add_argument("--suite", choices=("primary", "historical"), default="primary")
    report = cmd.add_parser("summary")
    report.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.command == "summary":
        summarize(args.input)
    elif args.command == "run":
        run(args)
    else:
        verify(args.executable)


if __name__ == "__main__":
    main()
