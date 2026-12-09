"""Benchmarks the verification of the programs with a pre- and a postcondition: the sorted list insertion and removal,
the bst insertion and removal, the red-black tree insertion and deletion, the AVL insertion with a balance field and
with a height field.

Each benchmark is a separate `treehornx verify` process (the combined check: memory safety, tree shape and
postcondition in one system) in its own folder `OUT/<benchmark>/`, with its logs and the statistics `--json`. The
script writes one row per benchmark into `OUT/results.csv` after each run, and keeps the rows of the benchmarks it does
not run:

- `generation_s`: generation of the Lab labels plus the TLab labels (tainting),
- `analysis_s`: must analysis (`--prop`) and merging (`--merge`) of all the systems,
- `max_arity`: the largest arity of a predicate,
- `predicates`, `clauses`: of all the systems (queries included),
- `z3_total_s`, `z3_max_s`: resolution time of all the systems, and of the slowest one.

    uv run python scripts/benchmark.py OUT [--only NAME ...] [--timeout S] [--z3 PATH] [--options "..."]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[1]
C_FILES = REPO / "tests" / "integration" / "c_files"
DEFAULT_Z3 = REPO / "z3" if (REPO / "z3").exists() else REPO / "tests" / "integration" / "solvers" / "z3"
DEFAULT_OPTIONS = "--split 1 --prop 2 --merge"


@dataclass(frozen=True)
class Benchmark:
    name: str
    file: str
    pre: str
    post: str
    m: int = 0
    parent: str | None = None

    def options(self, post: bool = True) -> list[str]:
        """The options of the program; without `post` the check is memory safety alone, under the precondition."""
        options = ["-m", str(self.m), "--pre", self.pre, *(["--post", self.post] if post else [])]
        return options if self.parent is None else [*options, "--parent", self.parent]


BENCHMARKS = (
    Benchmark("sll_sorted_insert", "sll_safe_insert_sorted.c", "sll_sorted", "sll_sorted", m=1),
    Benchmark("sll_sorted_remove", "sll_safe_shape_remove_key.c", "sll_sorted", "sll_sorted"),
    Benchmark("bst_insert", "bst_safe_insert.c", "bst", "bst", m=1),
    Benchmark("bst_remove", "bst_safe_remove_root.c", "bst", "bst"),
    Benchmark("rb_insert", "rb_safe_insert.c", "rb", "rb", m=1, parent="parent"),
    Benchmark("rb_delete", "rb_safe_delete.c", "rb", "rb", parent="parent"),
    Benchmark("avl_bal_insert", "avl_safe_insert_bal.c", "avl", "avl", m=1),
    Benchmark("avl_h_insert", "avl_safe_insert_h.c", "avl_h", "avl_h", m=1),
)

COLUMNS: tuple[str, ...] = (
    "benchmark", "file", "pre", "post", "options", "status", "systems", "generation_s", "analysis_s", "max_arity",
    "predicates", "clauses", "z3_total_s", "z3_max_s", "wall_s",
)  # fmt: skip


def outcome(outcomes: dict[str, str]) -> str:
    """The verdict of all the checks: unsat if one is, else unknown if one is, else sat."""
    for verdict in ("unsat", "unknown"):
        if verdict in outcomes.values():
            return verdict
    return "sat" if outcomes else "unknown"


def summary(stats: dict[str, Any]) -> dict[str, object]:
    """The columns of a row from the statistics `--json` of one run (`main.Stats`; per check: the systems of all the
    checks are summed)."""

    def per_check(key: str) -> list[float]:
        return list(stats[key].values())

    return {
        "status": outcome(stats["outcome"]),
        "systems": sum(per_check("systems_count")),
        "generation_s": round(stats["generation_elapsed_time"] + stats["taints_generation_elapsed_time"], 3),
        "analysis_s": round(sum(per_check("analysis_elapsed_time")), 3),
        "max_arity": max(per_check("largest_arity"), default=0),
        "predicates": sum(per_check("predicates_count")),
        "clauses": sum(per_check("clauses_count")),
        "z3_total_s": round(sum(per_check("check_sat_elapsed_time")), 3),
        "z3_max_s": round(max(per_check("largest_check_sat_elapsed_time"), default=0.0), 3),
    }


def run(
    benchmark: Benchmark, out: Path, z3: Path, options: list[str], timeout: int, wall: int, post: bool = True
) -> dict[str, object]:
    """Runs `benchmark` in `out/<name>/`: z3 has `timeout` seconds for all the systems, the process `wall` seconds.
    Without `post` it checks memory safety alone."""
    directory = out / benchmark.name
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*_stats.json"):
        old.unlink()
    cmd = [
        sys.executable, "-m", "treehornx.main", "verify", str(C_FILES / benchmark.file), *benchmark.options(post),
        *options, "--z3", str(z3), "--timeout", str(timeout), "--json",
    ]  # fmt: skip
    row: dict[str, object] = {
        "benchmark": benchmark.name,
        "file": benchmark.file,
        "pre": benchmark.pre,
        "post": benchmark.post if post else "",
        "options": " ".join(options),
    }
    start = time.monotonic()
    # its own process group, so that a kill also stops z3
    with subprocess.Popen(cmd, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True) as proc:  # fmt: skip
        try:
            stdout, stderr = proc.communicate(timeout=wall)
            killed = False
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()
            killed = True
    row["wall_s"] = round(time.monotonic() - start, 1)
    (directory / "stdout.log").write_text(stdout)
    (directory / "stderr.log").write_text(stderr)

    stats_files = list(directory.glob("*_stats.json"))
    if killed or proc.returncode != 0 or not stats_files:
        row["status"] = "timeout" if killed else f"error ({proc.returncode})"
        return row
    row.update(summary(json.loads(stats_files[0].read_text())))
    return row


def write_rows(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="folder of the results")
    parser.add_argument("--only", nargs="*", choices=[b.name for b in BENCHMARKS], help="benchmarks to run")
    parser.add_argument("--timeout", type=int, default=1800, help="z3 budget of one benchmark, in seconds")
    parser.add_argument("--wall", type=int, default=None, help="kill a benchmark after this time (2 x timeout)")
    parser.add_argument("--z3", type=Path, default=DEFAULT_Z3, help=f"z3 binary ({DEFAULT_Z3})")
    parser.add_argument("--options", default=DEFAULT_OPTIONS, help=f"verify options ({DEFAULT_OPTIONS!r})")
    parser.add_argument("--no-post", action="store_true", help="check memory safety alone, under the precondition")
    args = parser.parse_args()

    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "results.csv"
    rows: list[dict[str, object]] = []
    if csv_path.exists():
        with csv_path.open() as f:
            rows = [dict[str, object](r) for r in csv.DictReader(f)]
    options = shlex.split(args.options)
    wall = args.wall or 2 * args.timeout

    for benchmark in BENCHMARKS:
        if args.only and benchmark.name not in args.only:
            continue
        print(f"running {benchmark.name}", flush=True)
        row = run(benchmark, out, args.z3.resolve(), options, args.timeout, wall, not args.no_post)
        print(json.dumps(row), flush=True)
        rows = [r for r in rows if r["benchmark"] != benchmark.name] + [row]
        order = {b.name: i for i, b in enumerate(BENCHMARKS)}
        rows.sort(key=lambda r: order.get(str(r["benchmark"]), len(order)))
        write_rows(csv_path, rows)
    print(f"results: {csv_path}")


if __name__ == "__main__":
    main()
