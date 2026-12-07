"""Long-budget follow-up on matched bands at larger weights and graph sizes."""

import argparse
import hashlib
import json
import random
import subprocess
from pathlib import Path

from .fractional_study import HERE, digest, encode, native, pin_cpu
from .range_study import SEEDS, arena, read_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("primary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    header, *records = map(json.loads, args.primary.read_text().splitlines())
    assert len(records) == 65 and header["executable_sha256"] == digest(args.executable)
    cpu = pin_cpu()
    assert cpu == header["pinned_logical_cpu"]
    settings = ((12, 100000), (12, 1000000), (24, 10000), (36, 10000))
    cases = [(n, w, f) for n, w in settings for f in ("wide", "narrow")]
    random.Random(16091211).shuffle(cases)
    with args.output.open("x", encoding="utf-8") as file:
        print(json.dumps(dict(primary_sha256=digest(args.primary), executable_sha256=digest(args.executable),
                              driver_sha256=digest(Path(__file__)), cpu=header["cpu"], pinned_logical_cpu=cpu,
                              process_limit_s=240, repeats=1)), file=file, flush=True)
        for i, (n, w, family) in enumerate(cases):
            seed = SEEDS[0]
            owners, rows, expected = arena(family, w, seed, n=n)
            data = encode(owners, rows)
            instance_hash = hashlib.sha256(data).hexdigest()
            if n == 12:
                primary, = [r for r in records if (r["w"], r["family"], r["seed"]) == (w, family, seed)]
                assert instance_hash == primary["instance_sha256"]
            methods = ["full", "control"] if i % 2 == 0 else ["control", "full"]
            times = {}
            for m in methods:
                try:
                    line, = native(args.executable, m, "timed", data, 240)
                    times[m] = read_result(line, owners, rows, expected, False)
                except subprocess.TimeoutExpired:
                    times[m] = None
                print(f"{family} n={n} W={w} {m}: {times[m]} ns", flush=True)
            counter = None
            if times["control"] is not None:
                try:
                    line, = native(args.executable, "control", "range-counted", data, 240)
                    counter = read_result(line, owners, rows, expected, True)
                except subprocess.TimeoutExpired:
                    pass
            print(json.dumps(dict(family=family, n=n, w=w, seed=seed, order=methods, times_ns=times,
                                  exact_counters=counter, instance_sha256=instance_hash)),
                  file=file, flush=True)


if __name__ == "__main__":
    main()
