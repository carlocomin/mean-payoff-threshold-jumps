# Reproduction instructions

## Three-schedule comparison

The [main comparison](bench/comparison-main.jsonl) measures the full CR17 schedule, corrected deferred bookkeeping, and exact entry with common direct Min recovery. It covers the 84 primary arenas and the 39 weight-range cases through 10,000. All three methods completed all three timings and the counter run on every arena. The first table in the manuscript gives median absolute times by setting and geometric means of paired speedups. The [protocol](bench/comparison-protocol.md) fixes the cohorts, timing order, limits and treatment of censored runs.

Run these commands from the workspace root. The study driver compiles the reference source with the recorded flags, pins the process, checks input hashes, certifies both policies and creates a new log. The table generator checks the original log and independently predicts the full-sweep and local Farey advance counts from the game values on every arena.

~~~~powershell
python -B -m revision1609.bench.comparison_study main revision1609/bench/my-comparison.jsonl
python -B -m revision1609.bench.comparison_table
~~~~

The [extended run](bench/comparison-extended.jsonl) covers all 13 original family/seed settings at each of 100,000 and 1,000,000 with the same solver source. All 234 uninstrumented solves and 78 counter runs finished within the 600-second limit per invocation. Both jumping methods beat the full sweep on all 26 arenas. Their geometric-mean speedups were 4.94× for deferred bookkeeping and 4.96× for exact entry. The [table](paper/comparison-extended-table.tex) gives absolute times in seconds and paired speedups. The [figure generator](bench/comparison_figure.py) follows the first wide-gap game across all five weight limits.

~~~~powershell
python -B -m revision1609.bench.comparison_table revision1609/bench/comparison-extended.jsonl
python -B -m revision1609.bench.comparison_figure
~~~~

The [source used for both cohorts](bench/archive/fractional-comparison.cpp) matches the SHA-256 recorded in both logs. To reproduce that build, use a separate copy of the benchmark directory with this snapshot as `fractional.cpp`. The current solver also checks 64-bit diagnostic counters for overflow.

For fresh measurements, run `python -B -m revision1609.bench.comparison_study extended revision1609/bench/my-extended.jsonl`. Historical two-orientation controls use a different solver configuration and have their own timing records below.

## Solver and paired refinement comparison

The jumping methods use the band size as the Farey order. Each nonempty loss list identifies an entire exact value class. The solver computes Min's moves with one energy closure at the known class value in the dual game. For a constant-weight arena, every legal move is optimal.

Build and verify the current solver from the workspace root. The earlier refinement study includes a weight-event sort in the full-sweep setup. The current source omits that unused work.

```powershell
$exe = Join-Path ([System.IO.Path]::GetTempPath()) 'mpg-refined.exe'
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra revision1609/bench/fractional.cpp -o $exe
python -B -m revision1609.bench.verify_refinements $exe
```

To reproduce the earlier study and its original source metadata, use a separate copy of the benchmark tree and follow these commands there:

```powershell
Copy-Item revision1609/bench/archive/fractional-refinements.cpp revision1609/bench/fractional.cpp -Force
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra revision1609/bench/fractional.cpp -o $exe
python -B -m revision1609.bench.refinement_study run $exe revision1609/bench/my-refinement.jsonl
python -B -m revision1609.bench.refinement_study summary revision1609/bench/my-refinement.jsonl
python -B -m revision1609.bench.refinement_table
```

The solver accepts `METHOD MODE [repeats [global|local [dual|direct]]]` and reads arenas from standard input. Each arena starts with the vertex count. Row (u) gives the owner (0 for Max, 1 for Min), outdegree and a sequence of target/weight pairs. For example, `control timed` uses exact entry, local order and direct Min recovery. Use `control timed 1 global dual` for the two-orientation control, or `full timed 1 global direct` to give the full sweep the same recovery as the revised solvers. The full sweep uses the global order. In `phase-counted` mode the last three fields are the number of direct class closures, strict lifts in Min's stage, and edge visits in that stage.

The [paired log](bench/refinement-paired.jsonl) records all configurations and counts. The first record identifies the executable, compiler, sources, input manifests and CPU affinity. The [table generator](bench/refinement_table.py) checks the source hashes, case identities, completeness and counter consistency before calculating the results.

## Reproduce the checks and pilot

The [C++17 reference implementation](bench/fractional.cpp) contains the three solvers used for the main comparison. Its command-line names are `full` for the CR17 sweep, `deferred` for corrected bookkeeping, and `control` for exact cut entry. The [Python verifier](bench/verify.py) independently enumerates positional strategies on small games and certifies the returned policies. The [Python solver](bench/solvers.py) reproduces the earlier pilot. A separate [C++ audit](bench/audit_deferred.cpp) checks intermediate credits in the deferred worklist.

Run these commands from the workspace root with Python 3.11 or later.

```powershell
python -B -m revision1609.bench.verify
python -B -m revision1609.bench.run suite pilot revision1609/bench/my-pilot.jsonl
python -B -m revision1609.bench.run suite historic-grid revision1609/bench/my-grid.jsonl
```

The `full` solver follows the predecessor's Farey schedule with a warm start and a fresh compatibility scan, starting at the minimum arc weight and stopping once every value is known. The `sparse` solver adds edge-weight events and incremental refresh. The `jump` solver adds integer lookahead and replay. All three use a common arithmetic and lifting kernel. The historical grid reproduces the reported size and weight settings with newly seeded instances, including all three methods at each size. Each timing record gives the parameters, per-repetition wall times, edge visits, cut counts, strict lifts, and exact values. A timeout is recorded explicitly. The default timeout is 90 seconds per solver process including its three repetitions and certificate checks.

The callable interface is `solve(owners, rows, method="jump", both=True)` in `bench/solvers.py`. Each owner is `"max"` or `"min"`. Each row is a nonempty list of `(target_vertex, integer_weight)` pairs. Values are fractions, and policies use outgoing row indices. Comparing values with zero gives the original winning partition.

The verifier checks 1,552 test cases against positional enumeration and certifies both policies from every solver. It also compares 970 warm-started energy vectors with independent synchronous solves from zero. The theoretical bound counts word operations. The Python measurements include the overhead of its exact-integer and fraction arithmetic.

The [first historical scenario](bench/grid-first-scenario.jsonl) samples three new dense arenas at \(n=20\) and \(W=100\), with one timing per solver per arena. The median times were 34.60 s for `full`, 31.15 s for `sparse`, and 7.80 s for `jump`. All nine runs completed and the values agreed. To repeat this subset, add `--select 1 --samples 3 --repeats 1 --timeout 60` to the historical-grid command.

### Exhaustive check of the deferred cut invariant

From the workspace root, run the command below with Python 3 and a C++17 compiler. The runner instruments a temporary copy of the native code and compares the completed deferred vector with synchronous iteration from zero. It checks finite Max support bits and counts and every finite Min row.

~~~~powershell
python -B -m revision1609.bench.audit_deferred
~~~~

The [driver](bench/audit_deferred.py), [independent reference and arena generator](bench/audit_deferred.cpp), and [local-order output](bench/audit-local-results.txt) cover 2,016,266 labeled arenas of up to three vertices. The all-candidate run compared 24,099,810 cut vectors. The local-order band replays contributed 3,270,956 more, including 230,034 denominator-changing fractional advances with unchanged pops and zero strict lifts. Pass `--archived` to reproduce the [global-order counts](bench/audit-deferred-results.txt).

## Global-order, two-orientation worklist benchmark

The [native implementation](bench/fractional.cpp) provides three fractional worklists. Select `control` for exact cut-entry detection with owner-specific lift handling. Select `eager` for the draft's original flags-and-counts translation, or `deferred` for corrected J-VI-style scheduling of every previously positive row. The three arms share the integer sweep, subgames, lower-endpoint closure and strategy extraction.

The [protocol](bench/fractional-protocol.md) specifies the comparison and the 1.10 speed-ratio criterion. The [primary and stress results](bench/fractional-paired.jsonl) and the [historical-grid results](bench/fractional-historical.jsonl) contain per-instance timings in nanoseconds, paired run order, fractional work counters and exact values. Source and executable hashes, CPU, affinity, compiler and flags are in the first record. The `times_ns` entries give total and fractional time, in that order. Each measured solve computes exact values and optimal policies for both players. The timed binary compiles out work counters.

We recommend `control` for the paper and as the solver's standard configuration. The table gives the optimized exact time divided by the deferred time. Values above one favor deferral. Brackets give paired 95% bootstrap intervals over arenas on the benchmark machine.

| Corpus | Complete solve | Fractional sweep |
| --- | ---: | ---: |
| Seven settings, 84 arenas | 0.991 [0.967, 1.016] | 0.991 [0.963, 1.019] |
| Original parameter grid, 75 fresh arenas | 1.027 [1.004, 1.055] | 1.032 [1.004, 1.066] |

The historical grid's stratified 95% t interval for the complete solve is [0.996, 1.059] with global order and two orientations. Dropping the selected 60-vertex case gives 1.017 [0.995, 1.039]. The interval with both refinements is [0.996, 1.072]. For each setting h, let v_h be the sample variance of its paired log ratios divided by its number of cases n_h. Average the setting means equally. The standard error is sqrt(sum v_h)/15, and the Welch–Satterthwaite degrees of freedom are (sum v_h)² / sum(v_h²/(n_h−1)). Exponentiate the interval endpoints.

Moving from `eager` to `control` gave a 1.342× fractional speedup and a 1.275× end-to-end speedup on the primary corpus. Deferral still helps particular instances. On the dense 60-vertex arena with seed 26098208 it reduced fractional lifts from 19.34 million to 8.62 million. Its end-to-end speedup was 2.05× and was 2.11× in a [separate repeat](bench/fractional-outlier.jsonl). This instance was selected for the repeat because it showed the largest observed historical-grid speedup. It enters the corpus estimate once. Across the two corpora, nine of 159 arenas had an exact-to-deferred edge-visit ratio of at least 1.10. The [batched stress runs](bench/fractional-stress.jsonl) repeat the short rounding and separated-weight examples at three sizes apiece. Their end-to-end ratios ranged from 0.959 to 1.026.

For the historical worklist experiment, use a separate copy of the benchmark directory tree. Place `bench/archive/fractional-worklist.cpp` at `bench/fractional.cpp` in that copy before running these commands so the recorded source hash identifies the binary.

```powershell
$exe = Join-Path ([System.IO.Path]::GetTempPath()) 'fractional-study.exe'
g++ -std=c++17 -O3 -DNDEBUG revision1609/bench/fractional.cpp -o $exe
python -B -m revision1609.bench.fractional_study run $exe revision1609/bench/my-fractional.jsonl
python -B -m revision1609.bench.fractional_study run $exe revision1609/bench/my-historical.jsonl --suite historical
python -B -m revision1609.bench.fractional_study summary revision1609/bench/my-fractional.jsonl
python -B -m revision1609.bench.fractional_study summary revision1609/bench/my-historical.jsonl
python -B -m revision1609.bench.fractional_stress $exe revision1609/bench/my-stress.jsonl
```

Both `run` commands first compare all treatments and modes with exhaustive policy enumeration on 1,553 test cases (1,531 distinct labeled inputs). The `verify` subcommand runs these checks alone. Use `python -B -m revision1609.bench.fractional_figure` to regenerate the manuscript figure from the distributed logs (requires Matplotlib). The Python solver used in the original pilot is in `bench/solvers.py`.

The [archived native source](bench/archive/fractional-worklist.cpp) matches the source hash in the four original worklist logs. The current native source also implements the full Farey schedule for the weight-range experiment. To reconstruct the original source layout, use the archived file as `fractional.cpp` in a separate copy of the benchmark directory.

To remeasure the selected historical instance, run the same paired measurement function on its recorded seed.

```powershell
python -B -c "import sys; from pathlib import Path; from revision1609.bench.fractional_study import measure,pin_cpu; pin_cpu(); print(measure(Path(sys.argv[1]),'dense',60,100,26098208,30))" $exe
```

## Weight span and value gaps

The [experiment protocol](bench/range-protocol.md) specifies five families and five weight limits from 100 to 1,000,000. The strongly connected wide- and narrow-gap games have the same topology, owners, and edge span for each seed and weight limit. Both have two nonintegral values. The gap is either 4 or twice the weight limit minus 2. A one-value control makes recurrent edges expensive, a random two-action family samples other patterns of values, and a three-vertex game provides a small deterministic comparison. The [primary log](bench/range-results.jsonl) records every timing and timeout, actual span, exact values, maximum consecutive gap, input hash, threshold count, strict lifts and edge visits. The methods are `full` for the Comin–Rizzi full Farey schedule, `control` for exact cut entry, and `deferred` for the corrected fractional worklist.

The [initial longer runs](bench/range-long.jsonl) compared CR17 and exact cut entry on the first seed in the two matched families. At 12 vertices they revisit the two highest limits. At weight limit 10,000 they also test 24 and 36 vertices. The [three-way follow-up](bench/range-three-way.jsonl) times all three solvers afresh on the identical eight inputs using the same executable, pinned CPU and 240-second process limit. It records one complete CR17 time per input and three per jumping method, rotating the order of the jumping solvers. Both policies and the constructed exact values are checked outside the timer. Work counts come from separate invocations.

On the 39 cases through weight limit 10,000, all three methods completed all repetitions. The geometric-mean speedup over CR17 was 4.09× with corrected bookkeeping and 4.08× with exact cut entry. At weight limit 10,000 these respective ratios were 8.22 and 7.86 for the wide-gap family, 8.40 and 8.14 for narrow gaps, and 1.89 and 1.86 for the one-value control. At 100,000, one of 13 full-sweep runs, eight bookkeeping runs, and ten exact runs completed all three repetitions within the three-second per-attempt limit. At one million the three-vertex control completed all three methods under that limit. The 65 primary cases comprise 13 topology/family cases at five magnitudes.

The long-run table uses the median of the two CR17 times for each input and the medians of the three follow-up times for each jumping variant. At 12 vertices and weight limit 1,000,000, the wide-gap game gives 98.19 s for CR17, 11.56 s for corrected bookkeeping and 11.55 s for exact cut entry. Both jumping solvers used 103 threshold advances and 528,001,424 strict lifts on that game. The [complete three-way table](paper/weight-range-long-table.tex) gives times and speedups for both gap settings at each selected size and weight.

For new timings with the historical range protocol, use a separate copy of the tree and place `bench/archive/fractional-two-sweeps.cpp` at `bench/fractional.cpp` in that copy before compiling. The last two commands also run in the current tree to regenerate the original tables and figure from their distributed logs.

```powershell
$exe = Join-Path ([System.IO.Path]::GetTempPath()) 'range-study.exe'
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra revision1609/bench/fractional.cpp -o $exe
python -B -m revision1609.bench.range_study run $exe revision1609/bench/my-range.jsonl
python -B -m revision1609.bench.range_study summary revision1609/bench/my-range.jsonl
python -B -m revision1609.bench.range_long $exe revision1609/bench/my-range.jsonl revision1609/bench/my-long.jsonl
python -B -m revision1609.bench.range_three_way $exe revision1609/bench/my-long.jsonl revision1609/bench/my-three-way.jsonl
python -B -m revision1609.bench.range_table
python -B -m revision1609.bench.range_figure
```

