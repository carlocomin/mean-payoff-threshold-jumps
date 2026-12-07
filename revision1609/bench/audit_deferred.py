"""Exhaustively compare the native deferred sweep with cold synchronous iteration.

Run from the repository root with Python 3 and a C++17 compiler:
    python -B -m revision1609.bench.audit_deferred
    python -B -m revision1609.bench.audit_deferred --archived

CXX may name a compiler instead of g++. All build products are temporary.
The first schedule forces all rational cuts on each arena. The second observes
deferred advances in actual band replays of the primal orientation. It uses
the current band-local order by default and the archived global order with
--archived. The integer sweep, band initialization and direct Min recovery use
different worklists and are outside this cut observer.
"""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Native source no longer has one matching location for {old!r}")
    return source.replace(old, new)


def instrumented_source(path):
    source = path.read_text(encoding="utf-8")
    main = "int main(int argc, char** argv) {"
    if source.count(main) != 1:
        raise ValueError("Cannot locate the native command-line entry point")
    source = source.split(main)[0]
    source = replace_once(
        source, "    const Arena& g;",
        "    Integer audit_upper;\n"
        "    void audit_deferred_cut(Integer, std::uint64_t, std::uint64_t) const;\n"
        "    const Arena& g;",
    )
    source = replace_once(source, ": g(arena), work(w)", ": audit_upper(upper), g(arena), work(w)")
    source = replace_once(
        source, "        const Integer old_den = cut.den;",
        "        const auto before_lifts = work.lifts, before_noops = work.noop;\n"
        "        const Integer old_den = cut.den;",
    )
    end = "            journal.clear();\n        }\n    }"
    source = replace_once(
        source, end,
        "            journal.clear();\n        }\n"
        "        if constexpr (M == Method::deferred)\n"
        "            audit_deferred_cut(old_den, before_lifts, before_noops);\n    }",
    )
    return source + "\n" + (HERE / "audit_deferred.cpp").read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archived", action="store_true",
                        help="use archive/fractional-two-sweeps.cpp for the historical counts")
    args = parser.parse_args()
    benchmark = HERE / ("archive/fractional-two-sweeps.cpp" if args.archived else "fractional.cpp")
    with tempfile.TemporaryDirectory(prefix="mpg-deferred-audit-") as tmp:
        source = Path(tmp) / "instrumented.cpp"
        exe = Path(tmp) / ("audit.exe" if os.name == "nt" else "audit")
        source.write_text(instrumented_source(benchmark), encoding="utf-8")
        command = [os.environ.get("CXX", "g++"), "-std=c++17", "-O3", "-DNDEBUG"]
        subprocess.run([*command, str(source), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    main()
