// Native paired experiment for the fractional worklist in the integer/replay solver.
// Build: g++ -std=c++17 -O3 -DNDEBUG fractional.cpp -o fractional
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <deque>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using Integer = std::int64_t;
using Clock = std::chrono::steady_clock;
constexpr Integer infinity = -1; // Finite energy numerators are nonnegative.
enum class Method { eager, control, deferred, full };

struct Ratio {
    Integer num = 0, den = 1;
};

struct Edge {
    int to;
    Integer weight;
    int action; // Index in the original arena row, also for induced subgames.
};

struct Arena {
    std::vector<char> min_owner;
    std::vector<std::vector<Edge>> rows;
    explicit Arena(int n) : min_owner(n), rows(n) {}
    int size() const { return static_cast<int>(rows.size()); }
};

struct Work {
    std::uint64_t cuts = 0, lifts = 0, visits = 0, noop = 0;
    std::uint64_t integer_cuts = 0, band_starts = 0;
    Integer replay_ns = 0;
};

std::uint64_t add_counts(std::uint64_t a, std::uint64_t b) {
    if (b > std::numeric_limits<std::uint64_t>::max() - a)
        throw std::overflow_error("work counter exceeds 64-bit range");
    return a + b;
}

struct Policy {
    std::vector<Ratio> values;
    std::vector<int> action;
    std::vector<std::vector<int>> value_classes;
    explicit Policy(int n) : values(n), action(n, -1) {}
};

Integer elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}

class Sweep {
    struct Ref { int from, index; };
    struct Event { Integer weight; Ref ref; };
    const Arena& g;
    Work& work;
    std::vector<std::vector<Ref>> incoming;
    std::vector<Event> events;
    std::size_t next_event = 0;
    Integer cap, top = 0;
    Ratio cut;
    std::vector<Integer> credit, old_credit;
    std::vector<int> positive; // In first-lift order; compact after a loss.
    std::vector<std::vector<char>> flag;
    std::vector<int> supports;
    std::vector<char> saved, marked, queued, min_bad;
    std::vector<int> journal, touched;
    std::deque<int> pending;

    template<bool Count> void visit() {
        if constexpr (Count) work.visits = add_counts(work.visits, 1);
    }

    Integer required(const Edge& edge) const {
        const Integer target = credit[edge.to];
        if (target == infinity) return top;
        return std::clamp(target + cut.num - cut.den * edge.weight, Integer(0), top);
    }

    bool compatible(int u, const Edge& edge) const {
        return credit[u] == infinity || required(edge) <= credit[u];
    }

    void refresh(int u, int index) {
        const bool current = compatible(u, g.rows[u][index]);
        supports[u] += int(current) - int(flag[u][index]);
        flag[u][index] = current;
    }

    bool inconsistent(int u) const {
        return g.min_owner[u] ? supports[u] < static_cast<int>(g.rows[u].size())
                              : supports[u] == 0;
    }

    void enqueue(int u) {
        if (!queued[u]) {
            queued[u] = true;
            pending.push_back(u);
        }
    }

    void touch(int u) {
        if (!marked[u]) {
            marked[u] = true;
            touched.push_back(u);
        }
    }

    void save(int u) {
        if (!saved[u]) {
            saved[u] = true;
            old_credit[u] = credit[u];
            journal.push_back(u);
        }
    }

    Integer previous_credit(int u) const {
        return saved[u] ? old_credit[u] : credit[u];
    }

    // At a fixed cut an increased target can only destroy compatibility.
    // A deferred positive row with stale flags has its own pending rebuild.
    void notify(int u, int index) {
        // A pending row will scan all its actions when popped. This is the
        // queued-predecessor guard in J-VI, valid for both optimized arms.
        if (credit[u] == infinity || queued[u]) return;
        if (g.min_owner[u]) {
            if (!compatible(u, g.rows[u][index])) enqueue(u);
        } else if (flag[u][index] && !compatible(u, g.rows[u][index])) {
            flag[u][index] = false;
            if (--supports[u] == 0) enqueue(u);
        }
    }

    template<Method M> void examine_regrid(int u, int index) {
        if constexpr (M == Method::eager) {
            refresh(u, index);
        } else {
            if (credit[u] == infinity) return;
            if (g.min_owner[u]) {
                if (!min_bad[u]) min_bad[u] = !compatible(u, g.rows[u][index]);
            } else {
                refresh(u, index); // Rounding can restore a Max support.
            }
        }
    }

    template<Method M, bool Count> void seed() {
        if constexpr (M == Method::full) {
            for (int u = 0; u < g.size(); ++u) {
                if (credit[u] == infinity) continue;
                bool min_violation = false;
                for (int i = 0; i < static_cast<int>(g.rows[u].size()); ++i) {
                    visit<Count>();
                    if (g.min_owner[u]) {
                        if (!compatible(u, g.rows[u][i])) {
                            min_violation = true;
                            break;
                        }
                    } else {
                        refresh(u, i);
                    }
                }
                if (g.min_owner[u] ? min_violation : supports[u] == 0) enqueue(u);
            }
            return;
        }
        for (const int u : positive) {
            if constexpr (M == Method::deferred) {
                enqueue(u);
            } else {
                for (int i = 0; i < static_cast<int>(g.rows[u].size()); ++i) {
                    visit<Count>();
                    examine_regrid<M>(u, i);
                }
                touch(u);
                for (const Ref pred : incoming[u]) {
                    visit<Count>();
                    // Control checks positive-source arcs in their outgoing row.
                    if (M == Method::eager || credit[pred.from] == 0) {
                        examine_regrid<M>(pred.from, pred.index);
                        touch(pred.from);
                    }
                }
            }
        }
        while (next_event < events.size() && events[next_event].weight * cut.den < cut.num) {
            const Ref edge = events[next_event++].ref;
            const int u = edge.from;
            visit<Count>();
            if (credit[u] != 0 || credit[g.rows[u][edge.index].to] != 0) continue;
            if constexpr (M == Method::deferred) {
                notify(u, edge.index);
            } else {
                examine_regrid<M>(u, edge.index);
                touch(u);
            }
        }
        if constexpr (M != Method::deferred) {
            for (const int u : touched) {
                bool bad;
                if constexpr (M == Method::eager) bad = inconsistent(u);
                else bad = g.min_owner[u] ? min_bad[u] : supports[u] == 0;
                if (bad && credit[u] != infinity) enqueue(u);
                marked[u] = min_bad[u] = false;
            }
            touched.clear();
        }
    }

    template<Method M, bool Count> void propagate(int u) {
        if constexpr (M == Method::eager) {
            for (int i = 0; i < static_cast<int>(g.rows[u].size()); ++i) {
                visit<Count>();
                refresh(u, i);
            }
            if (inconsistent(u)) enqueue(u);
        } else if (!g.min_owner[u] && credit[u] != infinity) {
            // Rebuild using the new source, including its new value as a self target.
            supports[u] = 0;
            for (int i = 0; i < static_cast<int>(g.rows[u].size()); ++i) {
                visit<Count>();
                flag[u][i] = compatible(u, g.rows[u][i]);
                supports[u] += flag[u][i];
            }
            if (supports[u] == 0) enqueue(u);
        }
        for (const Ref pred : incoming[u]) {
            visit<Count>();
            if constexpr (M == Method::eager) {
                if (pred.from == u) continue;
                refresh(pred.from, pred.index);
                if (inconsistent(pred.from)) enqueue(pred.from);
            } else {
                // Min needs no row refresh, but a self-loop can require a second lift.
                if (pred.from != u || g.min_owner[u]) notify(pred.from, pred.index);
            }
        }
    }

public:
    int finite;
    std::vector<int> losses, moves;

    Sweep(const Arena& arena, Integer upper, Work& w, bool use_events = true)
        : g(arena), work(w), incoming(g.size()), credit(g.size()), old_credit(g.size()),
          flag(g.size()), supports(g.size()), saved(g.size()), marked(g.size()),
          queued(g.size()), min_bad(g.size()), finite(g.size()), moves(g.size(), -1) {
        Integer minimum = g.rows[0][0].weight;
        for (int u = 0; u < g.size(); ++u) {
            supports[u] = static_cast<int>(g.rows[u].size());
            flag[u].assign(supports[u], true);
            for (int i = 0; i < supports[u]; ++i) {
                const Edge& edge = g.rows[u][i];
                minimum = std::min(minimum, edge.weight);
                incoming[edge.to].push_back({u, i});
                if (use_events) events.push_back({edge.weight, {u, i}});
            }
        }
        cap = (g.size() - 1) * std::max(Integer(0), upper - minimum);
        std::stable_sort(events.begin(), events.end(), [](const Event& a, const Event& b) {
            return a.weight < b.weight;
        });
    }

    template<bool Count> int current_witness(int u) {
        for (const Edge& edge : g.rows[u]) {
            visit<Count>();
            if (compatible(u, edge)) return edge.action;
        }
        throw std::logic_error("missing fixed-cut witness");
    }

    template<Method M, bool Count, bool Record> void advance(Ratio threshold, Ratio previous) {
        const Integer old_den = cut.den;
        cut = threshold;
        top = cap * cut.den + 1;
        losses.clear();
        if constexpr (Count) work.cuts = add_counts(work.cuts, 1);
        if (cut.den != old_den) {
            for (const int u : positive) {
                if constexpr (Record) save(u);
                credit[u] = (cut.den * credit[u] + old_den - 1) / old_den;
            }
        }
        seed<M, Count>();
        while (!pending.empty()) {
            const int u = pending.front();
            pending.pop_front();
            queued[u] = false;
            Integer need = g.min_owner[u] ? 0 : top;
            for (const Edge& edge : g.rows[u]) {
                visit<Count>();
                const Integer value = required(edge);
                need = g.min_owner[u] ? std::max(need, value) : std::min(need, value);
            }
            if (credit[u] == infinity) throw std::logic_error("infinite row queued");
            if (need > credit[u]) {
                if constexpr (Count) work.lifts = add_counts(work.lifts, 1);
                if constexpr (Record) save(u);
                if (need == top) {
                    credit[u] = infinity;
                    losses.push_back(u);
                } else {
                    if (credit[u] == 0) positive.push_back(u);
                    credit[u] = need;
                }
            } else {
                if constexpr (M != Method::deferred)
                    throw std::logic_error("exact worklist queued a consistent row");
                if constexpr (Count) work.noop = add_counts(work.noop, 1);
            }
            // A rounded positive seed must notify its predecessors even on a no-op.
            propagate<M, Count>(u);
        }
        if (!losses.empty()) {
            finite -= static_cast<int>(losses.size());
            positive.erase(std::remove_if(positive.begin(), positive.end(),
                                         [&](int u) { return credit[u] == infinity; }),
                           positive.end());
        }
        if constexpr (Record) {
            for (const int u : losses) {
                if (g.min_owner[u]) continue;
                const Integer source = previous_credit(u);
                for (const Edge& edge : g.rows[u]) {
                    visit<Count>();
                    const Integer target = previous_credit(edge.to);
                    if (target != infinity &&
                        previous.den * (source - target + old_den * edge.weight) >=
                            old_den * previous.num) {
                        moves[u] = edge.action;
                        break;
                    }
                }
                if (moves[u] < 0) throw std::logic_error("missing preceding-cut witness");
            }
            for (const int u : journal) saved[u] = false;
            journal.clear();
        }
    }

    template<Method M, bool Count, bool Record, class Consume>
    void scan(Integer lower, Integer upper, Integer order, Consume consume) {
        for (Integer i = lower; i < upper && finite; ++i) {
            if (M != Method::full && positive.empty()) {
                if (next_event == events.size() || events[next_event].weight >= upper) break;
                i = std::max(i, events[next_event].weight);
            }
            Integer a = 0, b = 1, c = 1, d = order;
            while (c <= d) {
                const Ratio previous{i * b + a, b};
                const Ratio threshold{i * d + c, d};
                advance<M, Count, Record>(threshold, previous);
                consume(previous, threshold);
                if (finite == 0 || (M != Method::full && positive.empty())) break;
                const Integer k = (order + b) / d;
                const Integer next_c = k * c - a, next_d = k * d - b;
                a = c;
                b = d;
                c = next_c;
                d = next_d;
            }
        }
    }
};

Arena induced(const Arena& g, const std::vector<int>& vertices, std::vector<int>& index,
              bool dual = false) {
    Arena sub(static_cast<int>(vertices.size()));
    for (int i = 0; i < sub.size(); ++i) index[vertices[i]] = i;
    for (int i = 0; i < sub.size(); ++i) {
        const int u = vertices[i];
        sub.min_owner[i] = dual ? !g.min_owner[u] : g.min_owner[u];
        for (const Edge& edge : g.rows[u])
            if (index[edge.to] >= 0)
                sub.rows[i].push_back({index[edge.to], dual ? -edge.weight : edge.weight, edge.action});
        if (sub.rows[i].empty()) throw std::logic_error("empty induced subgame row");
    }
    for (const int u : vertices) index[u] = -1;
    return sub;
}

template<Method M, bool Count, bool AllWork>
void replay(const Arena& g, const std::vector<int>& vertices, Integer lower, Integer upper,
            std::vector<int>& index, Work& work, Policy& result, bool local, bool save_classes) {
    Arena sub = induced(g, vertices, index);
    Sweep state(sub, upper, work);
    if constexpr (Count && AllWork) work.band_starts = add_counts(work.band_starts, 1);
    state.advance<Method::eager, Count && AllWork, false>({lower, 1}, {lower, 1});
    if (state.finite != sub.size()) throw std::logic_error("loss during replay reset");
    const auto start = Clock::now();
    state.scan<M, Count, true>(lower, upper, local ? sub.size() : g.size(), [&](Ratio previous, Ratio) {
        if (save_classes && !state.losses.empty()) {
            auto& group = result.value_classes.emplace_back();
            group.reserve(state.losses.size());
            for (const int u : state.losses) group.push_back(vertices[u]);
        }
        for (const int u : state.losses) {
            result.values[vertices[u]] = previous;
            if (!sub.min_owner[u]) result.action[vertices[u]] = state.moves[u];
        }
    });
    work.replay_ns += elapsed(start);
    if (state.finite) throw std::logic_error("incomplete replay");
}

template<Method M, bool Count, bool AllWork>
Policy orientation(const Arena& g, Work& work, bool local = true, bool save_classes = false) {
    Integer lower = g.rows[0][0].weight, highest = lower;
    for (const auto& row : g.rows)
        for (const Edge& edge : row) {
            lower = std::min(lower, edge.weight);
            highest = std::max(highest, edge.weight);
        }
    Policy result(g.size());
    if (lower == highest) {
        for (int u = 0; u < g.size(); ++u) {
            result.values[u] = {lower, 1};
            if (!g.min_owner[u]) result.action[u] = 0;
        }
        return result;
    }
    Sweep integer(g, highest + 1, work, M != Method::full);
    if constexpr (M == Method::full) {
        integer.scan<M, Count, true>(lower, highest + 1, g.size(), [&](Ratio left, Ratio) {
            if (save_classes && !integer.losses.empty()) result.value_classes.push_back(integer.losses);
            for (const int u : integer.losses) {
                result.values[u] = left;
                if (!g.min_owner[u]) result.action[u] = integer.moves[u];
            }
        });
        if (integer.finite) throw std::logic_error("incomplete full sweep");
        return result;
    }
    std::vector<int> index(g.size(), -1);
    integer.scan<Method::eager, Count && AllWork, false>(lower, highest + 1, 1, [&](Ratio left, Ratio right) {
        if constexpr (Count && AllWork) work.integer_cuts = add_counts(work.integer_cuts, 1);
        if (!integer.losses.empty())
            replay<M, Count, AllWork>(g, integer.losses, left.num, right.num, index, work, result,
                                      local, save_classes);
    });
    if (integer.finite) throw std::logic_error("incomplete integer sweep");
    return result;
}

template<bool Count>
std::vector<int> recover_min(const Arena& g, const Policy& primal, Work& work) {
    std::vector<int> moves(g.size(), -1);
    if (primal.value_classes.empty()) { // Constant-weight shortcut in orientation().
        for (int u = 0; u < g.size(); ++u)
            if (g.min_owner[u]) moves[u] = 0;
        return moves;
    }
    std::vector<int> index(g.size(), -1);
    for (const auto& vertices : primal.value_classes) {
        Arena sub = induced(g, vertices, index, true);
        const Ratio value = primal.values[vertices.front()];
        const Ratio cut{-value.num, value.den};
        const Integer upper = cut.num / cut.den + (cut.num % cut.den > 0);
        Sweep state(sub, upper, work, false);
        // A single full row scan seeds this fixed cut; no weight buckets are needed.
        state.advance<Method::full, Count, false>(cut, cut);
        if (state.finite != sub.size()) throw std::logic_error("loss at certified class value");
        for (int i = 0; i < sub.size(); ++i)
            if (!sub.min_owner[i]) moves[vertices[i]] = state.current_witness<Count>(i);
    }
    return moves;
}

template<Method M, bool Count, bool AllWork = false>
void run(const Arena& g, bool local, bool direct, bool phase_counts) {
    Work work;
    Work recovery;
    const auto start = Clock::now();
    const Policy primal = orientation<M, Count, AllWork>(g, work, local, direct);
    std::vector<int> min_moves;
    if (direct) {
        min_moves = recover_min<Count && AllWork>(g, primal, recovery);
    } else {
        Arena reverse = g;
        for (int u = 0; u < g.size(); ++u) {
            reverse.min_owner[u] = !g.min_owner[u];
            for (Edge& edge : reverse.rows[u]) edge.weight = -edge.weight;
        }
        Policy dual = orientation<M, Count, AllWork>(reverse, recovery, local);
        for (int u = 0; u < g.size(); ++u)
            if (primal.values[u].num != -dual.values[u].num || primal.values[u].den != dual.values[u].den)
                throw std::logic_error("primal and dual disagree");
        min_moves = std::move(dual.action);
    }
    const Integer total = elapsed(start);
    const auto cuts = add_counts(work.cuts, recovery.cuts);
    const auto lifts = add_counts(work.lifts, recovery.lifts);
    const auto visits = add_counts(work.visits, recovery.visits);
    const auto noop = add_counts(work.noop, recovery.noop);
    const auto integer_cuts = add_counts(work.integer_cuts, recovery.integer_cuts);
    const auto bands = add_counts(work.band_starts, recovery.band_starts);
    std::cout << total << ' ' << work.replay_ns + recovery.replay_ns << ' ' << cuts
              << ' ' << lifts << ' ' << visits << ' ' << noop;
    for (int u = 0; u < g.size(); ++u)
        std::cout << ' ' << primal.values[u].num << ' ' << primal.values[u].den
                  << ' ' << primal.action[u] << ' ' << min_moves[u];
    if constexpr (AllWork) {
        std::cout << ' ' << integer_cuts << ' ' << bands;
        if (phase_counts) std::cout << ' ' << primal.value_classes.size() << ' ' << recovery.lifts << ' ' << recovery.visits;
    }
    std::cout << '\n';
}

Arena read_arena(int n) {
    // Conservative sufficient bound for every scaled threshold, ceiling, and
    // witness cross-product: 16 (n+1)^3 (max |w|+1) <= INT64_MAX.
    Integer bound = std::numeric_limits<Integer>::max() / 16;
    for (int i = 0; i < 3; ++i) bound /= Integer(n) + 1;
    if (bound < 1) throw std::invalid_argument("arena exceeds 64-bit arithmetic bound");
    Arena g(n);
    for (int u = 0; u < n; ++u) {
        int owner, degree;
        if (!(std::cin >> owner >> degree) || (owner != 0 && owner != 1) || degree < 1)
            throw std::invalid_argument("invalid owner or outdegree");
        g.min_owner[u] = static_cast<char>(owner);
        for (int i = 0; i < degree; ++i) {
            int v;
            Integer w;
            if (!(std::cin >> v >> w) || v < 0 || v >= n)
                throw std::invalid_argument("invalid edge");
            if (w <= -bound || w >= bound)
                throw std::invalid_argument("weight exceeds 64-bit arithmetic bound");
            g.rows[u].push_back({v, w, i});
        }
    }
    return g;
}

template<Method M> void dispatch(const Arena& g, const std::string& mode, bool local, bool direct) {
    if (mode == "range-counted" || mode == "phase-counted")
        run<M, true, true>(g, local, direct, mode == "phase-counted");
    else if (mode == "counted") run<M, true>(g, local, direct, false);
    else run<M, false>(g, local, direct, false);
}

int main(int argc, char** argv) {
    try {
        if (argc < 3 || argc > 6)
            throw std::invalid_argument("usage: fractional METHOD MODE [repeats [global|local [dual|direct]]]");
        const std::string method(argv[1]), mode(argv[2]);
        if (method != "eager" && method != "control" && method != "deferred" && method != "full")
            throw std::invalid_argument("unknown method");
        if (mode != "timed" && mode != "counted" && mode != "range-counted" && mode != "phase-counted")
            throw std::invalid_argument("unknown mode");
        const std::string order = argc >= 5 ? argv[4] : (method == "full" ? "global" : "local");
        const std::string recovery = argc >= 6 ? argv[5] : "direct";
        if ((order != "local" && order != "global") || (order == "local" && method == "full"))
            throw std::invalid_argument("invalid Farey order for method");
        if (recovery != "dual" && recovery != "direct") throw std::invalid_argument("unknown recovery");
        int repeats = 1;
        if (argc >= 4) {
            std::size_t end;
            repeats = std::stoi(argv[3], &end);
            if (end != std::string(argv[3]).size() || repeats < 1)
                throw std::invalid_argument("repeats must be a positive integer");
        }
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        while (true) {
            std::cin >> std::ws;
            if (std::cin.eof()) break;
            int n;
            if (!(std::cin >> n) || n < 1) throw std::invalid_argument("invalid arena size");
            const Arena g = read_arena(n);
            for (int r = 0; r < repeats; ++r) {
                if (method == "eager") dispatch<Method::eager>(g, mode, order == "local", recovery == "direct");
                if (method == "control") dispatch<Method::control>(g, mode, order == "local", recovery == "direct");
                if (method == "deferred") dispatch<Method::deferred>(g, mode, order == "local", recovery == "direct");
                if (method == "full") dispatch<Method::full>(g, mode, false, recovery == "direct");
            }
        }
    } catch (const std::exception& error) {
        std::cerr << "fractional: " << error.what() << '\n';
        return 1;
    }
}
