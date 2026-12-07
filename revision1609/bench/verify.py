"""Independent strategy enumeration and cycle certificates for the sweeps."""

import random
from fractions import Fraction
from itertools import product

from .solvers import Work, CreditSweep, farey, solve


def oracle(owners, rows):
    max_vertices = [u for u, p in enumerate(owners) if p == "max"]
    min_vertices = [u for u, p in enumerate(owners) if p == "min"]
    answer = [None] * len(rows)
    for max_actions in product(*(range(len(rows[u])) for u in max_vertices)):
        worst = [None] * len(rows)
        for min_actions in product(*(range(len(rows[u])) for u in min_vertices)):
            play = dict(zip(max_vertices + min_vertices, max_actions + min_actions))
            for start in range(len(rows)):
                seen = {}
                u, weight = start, 0
                while u not in seen:
                    seen[u] = (len(seen), weight)
                    u, w = rows[u][play[u]]
                    weight += w
                step, old_weight = seen[u]
                value = Fraction(weight - old_weight, len(seen) - step)
                worst[start] = value if worst[start] is None else min(worst[start], value)
        for u, value in enumerate(worst):
            answer[u] = value if answer[u] is None else max(answer[u], value)
    return answer


def certify(owners, rows, values, strategy, player):
    """Verify one policy by value monotonicity and Bellman--Ford on value classes."""
    sign = 1 if player == "max" else -1
    internal = []
    for u, row in enumerate(rows):
        if owners[u] == player:
            action = strategy[u]
            assert isinstance(action, int) and 0 <= action < len(row)
            row = [row[action]]
        for v, w in row:
            assert sign * (values[v] - values[u]) >= 0
            if values[v] == values[u]:
                a, b = values[u].numerator, values[u].denominator
                internal.append((u, v, sign * (b * w - a)))
    distance = [0] * len(rows)
    for _ in rows:
        changed = False
        for u, v, w in internal:
            if distance[u] + w < distance[v]:
                distance[v] = distance[u] + w
                changed = True
        if not changed:
            return
    raise AssertionError(f"{player} policy permits a cycle beating the claimed value")


def check(owners, rows):
    expected = oracle(owners, rows)
    for method in ("full", "sparse", "jump"):
        values, sigma, tau, _ = solve(owners, rows, method, both=True)
        assert values == expected, (method, owners, rows, values, expected)
        certify(owners, rows, values, sigma, "max")
        certify(owners, rows, values, tau, "min")


def cold_credits(owners, rows, cut, upper):
    """Solve each cut independently by synchronous iteration from zero."""
    a, d = cut.numerator, cut.denominator
    cap = (len(rows) - 1) * d * max(0, upper - min(w for row in rows for _, w in row))
    top = cap + 1
    weights = [[(v, a - d * w) for v, w in row] for row in rows]
    credits = [0] * len(rows)
    while True:
        updated = []
        for owner, row in zip(owners, weights):
            op = min if owner == "max" else max
            updated.append(op(top if credits[v] == top else min(top, max(0, credits[v] + offset))
                              for v, offset in row))
        if updated == credits:
            return [None if x == top else x for x in credits]
        credits = updated


def check_cut_sequence(rng):
    checked = 0
    for _ in range(40):
        n = rng.randint(1, 5)
        owners = rng.choices(("min", "max"), k=n)
        rows = [[(rng.randrange(n), rng.randint(-2, 2)) for _ in range(rng.randint(1, 3))]
                for _ in owners]
        state = CreditSweep(owners, rows, 3, Work(), sparse=True)
        for i in range(-2, 3):
            for left, right in farey(n):
                cut = i + right
                state.advance(cut, i + left)
                assert state.credit == cold_credits(owners, rows, cut, 3), (owners, rows, cut)
                checked += 1
    return checked


def main():
    # All three vertices have value 1/2. Rescaling from 1/3 already reaches
    # the least measure at 1/2, despite the old positive numerator at u=0.
    owners = ["max"] * 3
    rows = [[(1, 0)], [(0, 1)], [(1, 1)]]
    work = Work()
    state = CreditSweep(owners, rows, 1, work, sparse=True)
    state.advance(Fraction(1, 3), Fraction(0))
    assert state.credit == [1, 0, 0]
    lifts = work.lifts
    state.advance(Fraction(1, 2), Fraction(1, 3))
    assert state.credit == [1, 0, 0] and work.lifts == lifts
    check(owners, rows)

    # Restricting to the band changes the least credit at the lower cut.
    owners = ["min", "max", "max"]
    rows = [[(1, 0), (2, -2)], [(0, 1)], [(2, 2)]]
    full = CreditSweep(owners, rows, 1, Work(), sparse=True)
    full.advance(Fraction(0), Fraction(0), initial=True, record=False)
    reduced = CreditSweep(owners[:2], [[(1, 0)], [(0, 1)]], 1, Work(), sparse=True)
    reduced.advance(Fraction(0), Fraction(0), initial=True, record=False)
    assert full.credit[0] == 2 and reduced.credit[0] == 0
    check(owners, rows)

    n = 2
    possible_rows = (
        [[(v, w)] for v, w in product(range(n), (-1, 0, 1))]
        + [[(0, w), (1, x)] for w, x in product((-1, 0, 1), repeat=2)]
    )
    count = 2
    for owners in product(("min", "max"), repeat=n):
        for rows in product(possible_rows, repeat=n):
            check(owners, rows)
            count += 1
    rng = random.Random(160901517)
    for _ in range(650):
        n = rng.randint(1, 6)
        owners = rng.choices(("min", "max"), k=n)
        rows = [[(rng.randrange(n), rng.randint(-7, 7)) for _ in range(rng.randint(1, 3))]
                for _ in range(n)]
        check(owners, rows)
        count += 1
    print(f"Verified {count} games against positional enumeration and certified both policies.")
    checked = check_cut_sequence(rng)
    print(f"Compared {checked} warm-started cuts with independent cold energy solves.")


if __name__ == "__main__":
    main()
