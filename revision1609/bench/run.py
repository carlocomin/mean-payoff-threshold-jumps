"""Generate paired benchmark instances and write one JSON record per run."""

import argparse
import json
import platform
import random
import statistics
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns

from .solvers import solve
from .verify import certify


METHODS = ("full", "sparse", "jump")


def arena(family, n, w, seed):
    rng = random.Random(seed)
    if family in ("dense", "sparse"):
        owners = rng.choices(("max", "min"), k=n)
        rows = []
        for u in range(n):
            degree = rng.randint(1, n) if family == "dense" else min(n, 3)
            targets = rng.sample(range(n), degree)
            rows.append([(v, rng.randint(-w, w)) for v in targets])
        return owners, rows
    if family == "clusters":
        rows = []
        owners = ["max" if u % 2 == 0 else "min" for u in range(n)]
        for start in range(0, n, 4):
            group = list(range(start, min(start + 4, n)))
            center = rng.randint(-w + 1, w - 1)
            for i, u in enumerate(group):
                row = [(group[(i + 1) % len(group)], center + int(i == 0))]
                if owners[u] == "max" and start:
                    row.append((rng.randrange(start), -w))
                rows.append(row)
        return owners, rows
    if family == "rounding":
        return ["max"] * n, [[(1, 0)], [(0, 1)]] + [[(1, 1)] for _ in range(n - 2)]
    if family == "gap":
        return ["max"] * n, [[(u, -w if u < n // 2 else w)] for u in range(n)]
    raise ValueError(f"unknown instance family {family!r}")


def worker(args):
    owners, rows = arena(args.family, args.n, args.w, args.seed)
    elapsed = []
    for _ in range(args.repeats):
        begin = perf_counter_ns()
        values, sigma, tau, work = solve(owners, rows, args.method, both=True)
        elapsed.append(perf_counter_ns() - begin)
        certify(owners, rows, values, sigma, "max")
        certify(owners, rows, values, tau, "min")
    print(json.dumps({
        "status": "ok",
        "n": len(rows),
        "m": sum(map(len, rows)),
        "span": max(w for row in rows for _, w in row) - min(w for row in rows for _, w in row),
        "values": list(map(str, values)),
        "times_ns": elapsed,
        "median_ms": statistics.median(elapsed) / 1e6,
        **asdict(work),
    }))


def run(args):
    if args.suite == "pilot":
        cases = [
            ("dense", 16, 10, 5), ("sparse", 16, 10, 5), ("clusters", 16, 10, 5),
            ("rounding", 24, 1, 1), ("gap", 16, 35, 1),
        ]
    else:
        cases = [("dense", n, 100, 25) for n in (20, 25, 30, 35, 40, 45, 50, 60, 70)]
        cases += [("dense", 25, w, 25) for w in (50, 100, 150, 200, 250, 300, 350)]
    if args.select is not None and not 1 <= args.select <= len(cases):
        raise ValueError(f"--select must be between 1 and {len(cases)} for {args.suite}")
    rows = []
    with args.output.open("w", encoding="utf-8") as file:
        file.write(json.dumps({
            "suite": args.suite, "python": sys.version, "platform": platform.platform(),
            "processor": platform.processor(), "timeout_seconds": args.timeout,
            "repeats": args.repeats, "seed_base": args.seed,
            "selected_case": args.select, "sample_cap": args.samples,
        }) + "\n")
        for case, (family, n, w, count) in enumerate(cases):
            if args.select is not None and case + 1 != args.select:
                continue
            if args.samples is not None:
                count = min(count, args.samples)
            for sample in range(count):
                seed = args.seed + 1000 * case + sample
                methods = list(METHODS)
                random.Random(seed).shuffle(methods)
                expected = None
                for method in methods:
                    command = [
                        sys.executable, "-B", "-m", "revision1609.bench.run", "worker",
                        family, str(n), str(w), str(seed), method, "--repeats", str(args.repeats),
                    ]
                    try:
                        result = subprocess.run(command, capture_output=True, text=True,
                                                check=True, timeout=args.timeout)
                    except subprocess.TimeoutExpired:
                        result_row = {"status": "timeout"}
                    except subprocess.CalledProcessError as error:
                        raise RuntimeError(f"{method} failed on {family} seed {seed}\n{error.stderr}") from error
                    else:
                        result_row = json.loads(result.stdout)
                        if expected is not None and result_row["values"] != expected:
                            raise ArithmeticError(f"disagreement on {family} seed {seed}")
                        expected = result_row["values"]
                    result_row.update(case=case + 1, family=family, requested_n=n, limit=w,
                                      seed=seed, method=method)
                    file.write(json.dumps(result_row) + "\n")
                    file.flush()
                    rows.append(result_row)
    for case, (family, n, w, _) in enumerate(cases, 1):
        if args.select is not None and case != args.select:
            continue
        for method in METHODS:
            group = [r for r in rows if (r["case"], r["method"]) == (case, method)]
            times = [r["median_ms"] for r in group if r["status"] == "ok"]
            visits = sum(r.get("edge_visits", 0) for r in group)
            if times:
                print(f"{family:9} n={n:2} W={w:3} {method:6} "
                      f"{len(times):2}/{len(group):2} {statistics.median(times):9.2f} ms visits={visits}")
            else:
                print(f"{family:9} n={n:2} W={w:3} {method:6} all timed out")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    suite = commands.add_parser("suite")
    suite.add_argument("suite", choices=("pilot", "historic-grid"))
    suite.add_argument("output", type=Path)
    suite.add_argument("--seed", type=int, default=160901517)
    suite.add_argument("--repeats", type=int, default=3)
    suite.add_argument("--timeout", type=float, default=90)
    suite.add_argument("--select", type=int, help="run only the specified 1-based scenario")
    suite.add_argument("--samples", type=int, help="cap the number of instances per scenario")
    single = commands.add_parser("worker")
    single.add_argument("family", choices=("dense", "sparse", "clusters", "rounding", "gap"))
    single.add_argument("n", type=int)
    single.add_argument("w", type=int)
    single.add_argument("seed", type=int)
    single.add_argument("method", choices=METHODS)
    single.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.command == "suite":
        if args.timeout <= 0:
            parser.error("--timeout must be positive")
        if args.samples is not None and args.samples < 1:
            parser.error("--samples must be positive")
        run(args)
    else:
        if args.n < 2 or args.w < 1:
            parser.error("benchmark instances require n >= 2 and w >= 1")
        worker(args)


if __name__ == "__main__":
    main()
