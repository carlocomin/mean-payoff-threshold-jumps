"""Time all three methods on the eight instances in the long-budget range study."""

import argparse
import hashlib
import json
import random
import subprocess
from pathlib import Path

from .fractional_study import digest, encode, machine, native, pin_cpu
from .range_study import arena, read_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    header, *cases = map(json.loads, args.previous.read_text().splitlines())
    cpu = pin_cpu()
    assert cpu == header["pinned_logical_cpu"] and machine() == header["cpu"]
    assert digest(args.executable) == header["executable_sha256"]
    assert len({(r["family"], r["n"], r["w"], r["seed"]) for r in cases}) == len(cases) == 8
    random.Random(16091213).shuffle(cases)
    limit = header["process_limit_s"]
    meta = dict(previous_sha256=digest(args.previous), executable_sha256=digest(args.executable),
                driver_sha256=digest(Path(__file__)), cpu=machine(), pinned_logical_cpu=cpu,
                process_limit_s=limit, repeats=dict(full=1, deferred=3, control=3))
    with args.output.open("x", encoding="utf-8") as file:
        print(json.dumps(meta), file=file, flush=True)
        for i, case in enumerate(cases):
            family, n, w, seed = (case[k] for k in ("family", "n", "w", "seed"))
            owners, rows, expected = arena(family, w, seed, n=n)
            data = encode(owners, rows)
            assert hashlib.sha256(data).hexdigest() == case["instance_sha256"]
            times = {m: [] for m in meta["repeats"]}
            orders, timed_out = [], set()
            for block in range(3):
                pair = ["deferred", "control"] if (i + block) % 2 == 0 else ["control", "deferred"]
                if block == i % 3:
                    pair.insert((i // 3 + i) % 3, "full")
                orders.append(pair)
                for method in pair:
                    if method in timed_out:
                        continue
                    try:
                        line, = native(args.executable, method, "timed", data, limit)
                    except subprocess.TimeoutExpired:
                        timed_out.add(method)
                        continue
                    times[method].append(read_result(line, owners, rows, expected, False))
            counter = None
            if "deferred" not in timed_out:
                try:
                    line, = native(args.executable, "deferred", "range-counted", data, limit)
                    counter = read_result(line, owners, rows, expected, True)
                except subprocess.TimeoutExpired:
                    pass
            record = dict(family=family, n=n, w=w, seed=seed, instance_sha256=case["instance_sha256"],
                          times_ns=times, orders=orders, timed_out=sorted(timed_out),
                          deferred_counters=counter)
            print(json.dumps(record), file=file, flush=True)
            print(f"{i+1}/8 {family} n={n} W={w} completed: "
                  f"{ {m: len(t) for m,t in times.items()} }", flush=True)


if __name__ == "__main__":
    main()
