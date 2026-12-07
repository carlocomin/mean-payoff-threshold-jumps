"""Exact Farey sweeps for integer-weight mean-payoff games."""

from collections import deque
from dataclasses import dataclass
from fractions import Fraction


@dataclass
class Work:
    cuts: int = 0
    productive_cuts: int = 0
    integer_cuts: int = 0
    replay_bands: int = 0
    lifts: int = 0
    edge_visits: int = 0


def farey(order):
    """Successive pairs of terms in F_order, including both endpoints."""
    a, b, c, d = 0, 1, 1, order
    while c <= d:
        yield Fraction(a, b), Fraction(c, d)
        k = (order + b) // d
        a, b, c, d = c, d, k * c - a, k * d - b


class CreditSweep:
    """Bellman lifts with exact compatibility flags, in one fixed arena.

    The persistent vector stores numerators at the last cut's denominator.
    None represents infinity. Each outgoing action is identified by its
    position in the row, so parallel arcs are supported.
    """

    def __init__(self, owners, rows, upper, work, sparse):
        self.owners = owners
        self.rows = rows
        self.work = work
        self.sparse = sparse
        n = len(rows)
        self.incoming = [[] for _ in rows]
        self.buckets = []
        min_weight = min(w for row in rows for _, w in row)
        self.cap = (n - 1) * max(0, upper - min_weight)
        for u, row in enumerate(rows):
            for action, (v, w) in enumerate(row):
                self.incoming[v].append((u, action))
                if sparse:
                    self.buckets.append((w, u, action))
        # Sorting only by weight preserves input order among ties.
        self.buckets.sort(key=lambda edge: edge[0])
        self.bucket = 0
        self.credit = [0] * n
        self.flags = [[True] * len(row) for row in rows]
        self.supports = [len(row) for row in rows]
        self.positive = {}
        self.finite = n
        self.denominator = 1

    def _need(self, v, w):
        if self.credit[v] is None:
            return self.top
        return min(self.top, max(0, self.credit[v] + self.numerator - self.denominator * w))

    def _refresh(self, u, action):
        v, w = self.rows[u][action]
        source = self.credit[u]
        compatible = source is None or self._need(v, w) <= source
        previous = self.flags[u][action]
        self.flags[u][action] = compatible
        self.supports[u] += compatible - previous
        self.work.edge_visits += 1

    def _inconsistent(self, u):
        target = 1 if self.owners[u] == "max" else len(self.rows[u])
        return self.supports[u] < target

    def advance(self, threshold, previous, *, initial=False, record=True):
        """Close the rounded warm start and report first transitions to top."""
        old_denominator = self.denominator
        self.denominator = threshold.denominator
        self.numerator = threshold.numerator
        self.top = self.cap * self.denominator + 1
        before = {}
        touched = {}
        losses = []
        pending = deque()
        queued = set()

        def enqueue(u):
            if u not in queued and self._inconsistent(u):
                pending.append(u)
                queued.add(u)

        def refresh_row(u):
            for action in range(len(self.rows[u])):
                self._refresh(u, action)

        for u in self.positive:
            if self.denominator != old_denominator:
                before[u] = self.credit[u]
                scaled = self.denominator * self.credit[u]
                self.credit[u] = (scaled + old_denominator - 1) // old_denominator

        if self.sparse:
            # Every changed inequality either has a positive endpoint or
            # crosses the weight of an edge with two zero endpoints.
            for u in self.positive:
                refresh_row(u)
                touched[u] = None
                for v, action in self.incoming[u]:
                    self._refresh(v, action)
                    touched[v] = None
            while self.bucket < len(self.buckets) and self.buckets[self.bucket][0] < threshold:
                _, u, action = self.buckets[self.bucket]
                self.bucket += 1
                v, _ = self.rows[u][action]
                self.work.edge_visits += 1
                if self.credit[u] == 0 and self.credit[v] == 0:
                    self._refresh(u, action)
                    touched[u] = None
        else:
            for u in range(len(self.rows)):
                refresh_row(u)
                touched[u] = None
        for u in touched:
            enqueue(u)

        lifted = False
        while pending:
            u = pending.popleft()
            queued.remove(u)
            op = min if self.owners[u] == "max" else max
            need = op(self._need(v, w) for v, w in self.rows[u])
            self.work.edge_visits += len(self.rows[u])
            assert self.credit[u] is not None and need > self.credit[u]
            before.setdefault(u, self.credit[u])
            self.work.lifts += 1
            lifted = True
            if need == self.top:
                self.credit[u] = None
                self.positive.pop(u, None)
                losses.append(u)
            else:
                self.credit[u] = need
                self.positive[u] = None
            refresh_row(u)
            enqueue(u)
            for v, action in self.incoming[u]:
                if v != u:
                    self._refresh(v, action)
                    enqueue(v)
        self.finite -= len(losses)
        if not initial:
            self.work.cuts += 1
            self.work.productive_cuts += lifted
        if not record:
            return losses, {}

        # Recover old numerators only at vertices queried by a witness scan.
        moves = {}
        for u in losses:
            if self.owners[u] != "max":
                continue
            source = before[u]
            for action, (v, w) in enumerate(self.rows[u]):
                self.work.edge_visits += 1
                target = before.get(v, self.credit[v])
                if target is not None and previous.denominator * (source - target + old_denominator * w) >= (
                    old_denominator * previous.numerator
                ):
                    moves[u] = action
                    break
            else:
                raise ArithmeticError("missing compatible action at the preceding cut")
        return losses, moves

    def scan(self, lower, upper, order, *, record=True):
        """Yield adjacent Farey cuts and the losses found by advancing to them."""
        i = lower
        while i < upper and self.finite:
            if self.sparse and not self.positive:
                if self.bucket == len(self.buckets) or self.buckets[self.bucket][0] >= upper:
                    break
                i = max(i, self.buckets[self.bucket][0])
            for left, right in farey(order):
                previous, threshold = i + left, i + right
                losses, moves = self.advance(threshold, previous, record=record)
                yield previous, threshold, losses, moves
                if not self.finite or (self.sparse and not self.positive):
                    break
            i += 1


def _band(owners, rows, vertices, lower, upper, order, work, values, strategy):
    indices = {u: i for i, u in enumerate(vertices)}
    subrows, actions = [], []
    for u in vertices:
        internal = [(indices[v], w, a) for a, (v, w) in enumerate(rows[u]) if v in indices]
        subrows.append([(v, w) for v, w, _ in internal])
        actions.append([a for _, _, a in internal])
        work.edge_visits += len(rows[u])
    assert all(subrows)
    state = CreditSweep([owners[u] for u in vertices], subrows, upper, work, sparse=True)
    state.advance(Fraction(lower), Fraction(lower), initial=True, record=False)
    assert state.finite == len(vertices)
    for previous, _, losses, moves in state.scan(lower, upper, order):
        for u in losses:
            values[vertices[u]] = previous
        for u, action in moves.items():
            strategy[vertices[u]] = actions[u][action]
    assert not state.finite


def orientation(owners, rows, method, work):
    """Return all values and one uniformly optimal Max policy."""
    n = len(rows)
    lower = min(w for row in rows for _, w in row)
    upper = 1 + max(w for row in rows for _, w in row)
    values, strategy = [None] * n, [None] * n
    if lower == upper - 1:
        return [Fraction(lower)] * n, [0 if p == "max" else None for p in owners]
    state = CreditSweep(owners, rows, upper, work, sparse=method != "full")
    if method == "jump":
        for previous, cut, losses, _ in state.scan(lower, upper, 1, record=False):
            work.integer_cuts += 1
            if losses:
                work.replay_bands += 1
                _band(owners, rows, losses, int(previous), int(cut), n, work, values, strategy)
    else:
        for previous, _, losses, moves in state.scan(lower, upper, n):
            for u in losses:
                values[u] = previous
            for u, action in moves.items():
                strategy[u] = action
    if state.finite or any(value is None for value in values):
        raise ArithmeticError("sweep stopped before all values had been found")
    return values, strategy


def solve(owners, rows, method="jump", *, both=False):
    """Solve a nonempty total arena with integer weights and numbered vertices."""
    if method not in ("full", "sparse", "jump"):
        raise ValueError(f"unknown sweep {method!r}")
    work = Work()
    values, max_policy = orientation(owners, rows, method, work)
    min_policy = None
    if both:
        dual_owners = ["min" if p == "max" else "max" for p in owners]
        dual_rows = [[(v, -w) for v, w in row] for row in rows]
        dual_values, min_policy = orientation(dual_owners, dual_rows, method, work)
        if values != [-v for v in dual_values]:
            raise ArithmeticError("primal and dual disagree")
    return values, max_policy, min_policy, work
