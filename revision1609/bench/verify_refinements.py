"""Verify the native band orders and both Min-policy recovery methods.

Run from the repository root with a compiled fractional.cpp executable:
    python -B -m revision1609.bench.verify_refinements PATH_TO_EXECUTABLE
"""

import argparse
import random
import subprocess
from fractions import Fraction
from itertools import product
from math import ceil
from pathlib import Path

from .fractional_study import decode, encode
from .verify import cold_credits, oracle


def small_games():
    # Two distinct negative fractions in the same integer band, each with a
    # tempting exit across classes. Both branching owners need original action
    # index 2. Vertex 5 adds a singleton class with no Min-owned vertices.
    owners = ["min", "max", "max", "max", "min", "max"]
    rows = [[(3, -6), (1, 3), (1, 0)], [(2, -1)], [(0, -1)],
            [(2, 6), (4, -4), (4, -1)], [(3, 0)], [(5, 2)]]
    yield owners, rows
    # Reflect and translate, including common offsets near the native integer
    # bound. These cases exercise both signs of the rational ceiling.
    guard = (2**63 - 1) // (16 * (len(rows) + 1)**3)
    for sign, offset in ((-1, 0), (1, guard - 7), (1, 7 - guard)):
        players = owners if sign == 1 else ["min" if p == "max" else "max" for p in owners]
        yield players, [[(v, sign * w + offset) for v, w in row] for row in rows]
    for p in ("min", "max"):
        yield [p], [[(0, -3), (0, 4), (0, -3)]]
        yield [p], [[(0, -5), (0, -5)]]
    yield ["max", "min", "max"], [[(0, 0), (1, 0)], [(2, 0)], [(0, 0)]]

    choices = [[(v, w)] for v, w in product(range(2), (-1, 0, 1))]
    choices += [[(0, a), (1, b)] for a, b in product((-1, 0, 1), repeat=2)]
    for owners in product(("min", "max"), repeat=2):
        for rows in product(choices, repeat=2):
            yield owners, rows
    rng = random.Random(16091207)
    for _ in range(250):
        n = rng.randint(1, 7)
        owners = rng.choices(("max", "min"), k=n)
        rows = [[(rng.randrange(n), rng.randrange(-4, 5)) for _ in range(rng.randint(1, 3))]
                for _ in owners]
        yield owners, rows


def direct_actions(owners, rows, values):
    """All compatible original Min actions at each class's independent cold solution."""
    allowed = [set() for _ in rows]
    for value in set(values):
        vertices = [u for u in range(len(rows)) if values[u] == value]
        index = {u: i for i, u in enumerate(vertices)}
        dual_owners = ["max" if owners[u] == "min" else "min" for u in vertices]
        dual_rows = [[(index[v], -w) for v, w in rows[u] if v in index] for u in vertices]
        cut = -value
        credit = cold_credits(dual_owners, dual_rows, cut, ceil(cut))
        assert all(c is not None for c in credit)
        for i, u in enumerate(vertices):
            if owners[u] == "min":
                allowed[u] = {a for a, (v, w) in enumerate(rows[u]) if v in index
                              and credit[i] >= credit[index[v]] + cut.numerator + cut.denominator * w}
                assert allowed[u]
    return allowed


def run(exe, method, mode, options, arenas):
    command = [exe, method, mode, *options]
    data = b"".join(encode(owners, rows) for owners, rows, _ in arenas)
    result = subprocess.run(command, input=data, capture_output=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f"{command}: {result.stderr.decode()}")
    lines = result.stdout.splitlines()
    assert len(lines) == len(arenas), (command, len(lines), len(arenas))
    answers = []
    for i, (line, (owners, rows, values)) in enumerate(zip(lines, arenas)):
        try:
            parts = line.split()
            body = 6 + 4 * len(rows)
            extra = tuple(map(int, parts[body:]))
            assert len(extra) == {"timed": 0, "counted": 0, "range-counted": 2, "phase-counted": 5}[mode]
            _, header = decode(b" ".join(parts[:body]), owners, rows, values)
            actions = tuple(map(int, parts[9:body:4]))
            assert all(int(parts[8 + 4*u]) == -1 if p == "min" else actions[u] == -1
                       for u, p in enumerate(owners))
            answers.append((tuple(header[2:]), actions, extra))
        except (ValueError, AssertionError, ZeroDivisionError) as error:
            raise AssertionError((command[1:], i, owners, rows, line)) from error
    return answers


def verify_small(exe):
    arenas = [(o, r, oracle(o, r)) for o, r in small_games()]
    assert arenas[0][2] == [Fraction(-2, 3)] * 3 + [Fraction(-1, 2)] * 2 + [Fraction(2)]
    allowed = [direct_actions(*a) for a in arenas]
    classes = [len(set(v)) if len({w for row in r for _, w in row}) > 1 else 0
               for _, r, v in arenas]
    configurations = 0
    for method in ("control", "deferred", "full", "eager"):
        orders = ("global",) if method == "full" else ("global", "local")
        fractional_cuts = {}
        for order, recovery in product(orders, ("dual", "direct")):
            opts = ("1", order, recovery)
            phase = run(exe, method, "phase-counted", opts, arenas)
            for i, (counts, moves, extra) in enumerate(phase):
                assert 0 <= extra[3] <= counts[1] and 0 <= extra[4] <= counts[2]
                assert extra[2] == (classes[i] if recovery == "direct" else 0)
                if recovery == "direct":
                    assert all(a in allowed[i][u] for u, a in enumerate(moves) if a != -1)
            for mode in ("counted", "range-counted", "timed"):
                observations = run(exe, method, mode, opts, arenas)
                for (counts, moves, extra), (all_counts, phase_moves, phases) in zip(observations, phase):
                    assert moves == phase_moves
                    if mode == "range-counted":
                        assert (counts, extra) == (all_counts, phases[:2])
                    elif mode == "counted":
                        # The full reference has no band resets or integer sweep.
                        assert counts[0] + sum(phases[:3]) == all_counts[0]
                    else:
                        assert counts == (0, 0, 0, 0)
                if mode == "counted":
                    fractional_cuts[order, recovery] = observations[0][0][0]
            if order == orders[-1] and recovery == "direct":
                assert run(exe, method, "phase-counted", (), arenas) == phase
                configurations += 1
            configurations += 4
        if method != "full":
            for recovery in ("direct", "dual"):
                assert fractional_cuts["local", recovery] < fractional_cuts["global", recovery]
    print(f"{len(arenas)} arenas, {configurations} CLI configurations, "
          f"{len(arenas) * configurations} native solutions verified.", flush=True)


def verify_cycle(exe, alternating):
    n = 256
    owners = ["min" if alternating and u % 2 else "max" for u in range(n)]
    label = "alternating owners (even vertices Max)" if alternating else "all Max"
    rows = [[((u + 1) % n, 1 if u == n - 1 else 2 * (u % 2))] for u in range(n)]
    arenas = [(owners, rows, [Fraction(n-1, n)] * n)]
    for method in ("control", "deferred"):
        stages = {}
        fractional = {}
        for recovery in ("direct", "dual"):
            opts = ("1", "local", recovery)
            [(counts, _, extra)] = run(exe, method, "phase-counted", opts, arenas)
            [(band, _, _)] = run(exe, method, "counted", opts, arenas)
            stages[recovery] = (counts[1] - extra[3], extra[3], extra[4])
            fractional[recovery] = band[1]
            assert extra[2] == int(recovery == "direct")
        primal, fixed_cut, fixed_visits = stages["direct"]
        second_primal, dual, dual_visits = stages["dual"]
        dual_band = fractional["dual"] - fractional["direct"]
        assert primal == second_primal == 261505
        assert fixed_cut == 16384 and fixed_visits == (41408 if alternating else 33024)
        assert dual == 33277690 + int(method == "deferred")
        assert dual_band == 33179644 + int(method == "deferred")
        print(f"Forced cycle n={n}, {label}, {method}: primal {primal} strict lifts; "
              f"recovery {fixed_cut} lifts/{fixed_visits} visits; dual sweep "
              f"{dual} lifts/{dual_visits} visits ({dual_band} fractional lifts).", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    verify_exe = parser.parse_args().executable.resolve()
    verify_small(verify_exe)
    for alternating in (True, False):
        verify_cycle(verify_exe, alternating)
