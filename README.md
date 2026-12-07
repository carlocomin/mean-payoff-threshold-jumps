# Solving Mean-Payoff Games by Threshold Jumps

Reproduction artifact for Carlo Comin's paper. [arXiv record](https://arxiv.org/abs/1609.01517).

The artifact includes the C++17 solver, exact source snapshots used for the reported runs,
independent verifiers, seeded arena generators, raw logs, and the scripts that produce the
tables and figures. The commands below run from the root of the extracted archive or clone.
Use Python 3.11 or later. Building the solver requires a C++17 compiler. Regenerating
figures requires Matplotlib.

## Regenerate results from the archived logs

Run these commands before attempting fresh timings. They validate the original records and
regenerate the tables and plots in `revision1609/paper/`.

```text
python -B -m revision1609.bench.comparison_table
python -B -m revision1609.bench.comparison_table revision1609/bench/comparison-extended.jsonl
python -B -m revision1609.bench.refinement_table
python -B -m revision1609.bench.range_table
python -B -m revision1609.bench.comparison_figure
python -B -m revision1609.bench.fractional_figure
```

See the [detailed reproduction instructions](revision1609/README.md) to build the solver,
check its results, or run the timing experiments again.

