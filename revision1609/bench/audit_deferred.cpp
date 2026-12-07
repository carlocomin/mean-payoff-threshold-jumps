// Appended to a temporary copy of fractional.cpp by audit_deferred.py.
// The observer reads the native state after each deferred advance returns.
#include <array>
#include <numeric>

namespace {
struct AuditCounts {
    std::uint64_t arenas = 0, cuts = 0, coordinates = 0, noops = 0;
    std::uint64_t rounding_only = 0, finite_max_flags = 0;
};

AuditCounts all_candidates, actual_replays;
AuditCounts* active_counts = nullptr;

// The cold solver starts from zero for *each* cut. Its next round reads only
// the preceding round. It represents infinity by the first number above the
// finite grid; the production solver uses -1 and an asynchronous worklist.
constexpr int largest_arena = 3;
using Vector = std::array<Integer, largest_arena>;

Integer cold_requirement(const Vector& credit, const Edge& edge, Ratio cut, Integer inf) {
    if (credit[edge.to] == inf) return inf;
    const Integer balance = credit[edge.to] - (cut.den * edge.weight - cut.num);
    return std::min(inf, std::max(Integer(0), balance));
}

Vector solve_from_zero(const Arena& arena, Ratio cut, Integer inf) {
    Vector current{}, next{};
    for (Integer pass = 0; ; ++pass) {
        if (pass > arena.size() * inf + 1)
            throw std::logic_error("cold solver exceeded finite-grid height");
        for (int u = 0; u < arena.size(); ++u) {
            Integer need = arena.min_owner[u] ? 0 : inf;
            for (const Edge& e : arena.rows[u]) {
                const Integer r = cold_requirement(current, e, cut, inf);
                need = arena.min_owner[u] ? std::max(need, r) : std::min(need, r);
            }
            next[u] = need;
        }
        if (current == next) return current;
        current = next;
    }
}

[[noreturn]] void mismatch(const Arena& arena, Ratio cut, int row, const char* message) {
    std::cerr << message << " at " << cut.num << '/' << cut.den << ", row " << row << '\n';
    for (int u = 0; u < arena.size(); ++u) {
        std::cerr << u << (arena.min_owner[u] ? " Min" : " Max");
        for (const auto& e : arena.rows[u])
            std::cerr << " (target " << e.to << ", weight " << e.weight << ')';
        std::cerr << '\n';
    }
    throw std::logic_error("deferred cut audit failed");
}
} // namespace

void Sweep::audit_deferred_cut(Integer old_den, std::uint64_t before_lifts,
                               std::uint64_t before_noops) const {
    Integer minimum = g.rows[0][0].weight;
    for (const auto& row : g.rows)
        for (const Edge& e : row) minimum = std::min(minimum, e.weight);
    const Integer h = (g.size() - 1) * std::max(Integer(0), audit_upper - minimum);
    if (cap != h) mismatch(g, cut, -1, "wrong cap");
    const Integer inf = h * cut.den + 1;
    const Vector cold = solve_from_zero(g, cut, inf);
    AuditCounts& counts = *active_counts;
    for (int u = 0; u < g.size(); ++u) {
        if (cold[u] != (credit[u] == infinity ? inf : credit[u]))
            mismatch(g, cut, u, "credit differs from cold solve");
        if (cold[u] == inf) continue;
        int compatible_edges = 0;
        for (int j = 0; j < static_cast<int>(g.rows[u].size()); ++j) {
            const bool good = cold_requirement(cold, g.rows[u][j], cut, inf) <= cold[u];
            if (g.min_owner[u]) {
                if (!good) mismatch(g, cut, u, "finite Min row has an incompatible edge");
            } else {
                if (bool(flag[u][j]) != good) mismatch(g, cut, u, "inexact finite Max flag");
                ++counts.finite_max_flags;
                compatible_edges += int(good);
            }
        }
        if (!g.min_owner[u] && (supports[u] != compatible_edges || compatible_edges == 0))
            mismatch(g, cut, u, "incorrect or empty finite Max support count");
    }
    ++counts.cuts;
    counts.coordinates += g.size();
    const auto unchanged = work.noop - before_noops;
    counts.noops += unchanged;
    if (cut.den != old_den && unchanged > 0 && work.lifts == before_lifts)
        ++counts.rounding_only;
}

namespace {
// For n <= 2, each ordered pair carries any subset of {-1,0,1}, so
// differently weighted parallel edges are possible. For n = 3 each pair is
// absent or carries exactly one of these weights. Exclude empty rows.
std::vector<std::vector<Edge>> row_catalog(int n) {
    const bool parallel = n <= 2;
    const int mask_limit = 1 << ((parallel ? 3 : 2) * n);
    std::vector<std::vector<Edge>> rows;
    for (int mask = 1; mask < mask_limit; ++mask) {
        std::vector<Edge> row;
        for (int v = 0; v < n; ++v) {
            if (parallel) {
                for (int w = -1; w <= 1; ++w)
                    if (mask & (1 << (3 * v + w + 1)))
                        row.push_back({v, w, static_cast<int>(row.size())});
            } else {
                const int code = (mask >> (2 * v)) & 3;
                if (code) row.push_back({v, code - 2, static_cast<int>(row.size())});
            }
        }
        rows.push_back(row);
    }
    return rows;
}

// Build the rational test schedule directly, independently of the Farey stream.
std::vector<Ratio> cuts_after_minus_one(int n) {
    std::vector<Ratio> cuts;
    for (int d = 1; d <= n; ++d)
        for (int a = 1 - d; a <= 2 * d; ++a)
            if (std::gcd(a, d) == 1) cuts.push_back({a, d});
    std::sort(cuts.begin(), cuts.end(), [](Ratio a, Ratio b) {
        return a.num * b.den < b.num * a.den;
    });
    return cuts;
}

void audit_size(int n) {
    const auto rows = row_catalog(n);
    const auto cuts = cuts_after_minus_one(n);
    int configurations = 1;
    for (int u = 0; u < n; ++u) configurations *= static_cast<int>(rows.size());
    Arena arena(n);
    for (int config = 0; config < configurations; ++config) {
        int rank = config;
        for (int u = 0; u < n; ++u) {
            arena.rows[u] = rows[rank % rows.size()];
            rank /= static_cast<int>(rows.size());
        }
        for (int owners = 0; owners < (1 << n); ++owners) {
            for (int u = 0; u < n; ++u) arena.min_owner[u] = (owners >> u) & 1;
            active_counts = &all_candidates;
            ++all_candidates.arenas;
            Work forced_work;
            Sweep sweep(arena, 2, forced_work);
            Ratio previous{-1, 1};
            for (Ratio cut : cuts) {
                sweep.advance<Method::deferred, true, true>(cut, previous);
                previous = cut;
            }
            active_counts = &actual_replays;
            ++actual_replays.arenas;
            Work replay_work;
            orientation<Method::deferred, true, true>(arena, replay_work);
        }
    }
}

void report(const char* label, int n, const AuditCounts& counts) {
    std::cout << label << " through_n=" << n
              << " arenas=" << counts.arenas << " cuts=" << counts.cuts
              << " coordinates=" << counts.coordinates << " noops=" << counts.noops
              << " rounding_only_phases=" << counts.rounding_only
              << " checked_finite_Max_flags=" << counts.finite_max_flags << std::endl;
}
} // namespace

int main() {
    for (int n = 1; n <= largest_arena; ++n) {
        audit_size(n);
        report("all_candidates", n, all_candidates);
        report("actual_replay", n, actual_replays);
    }
}
