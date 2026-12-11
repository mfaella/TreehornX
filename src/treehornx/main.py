"""TreehornX CLI."""

import contextlib
import csv
import json
import math
import resource
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Annotated, Callable, Iterator, Literal, Sequence, TypeAlias, cast

import typer
from humanfriendly import format_timespan
from pysmt import environment
from pysmt.typing import _FunctionType  # pyright: ignore[reportPrivateUsage]

from treehornx import ir
from treehornx.analysis.abstract_interpretation.MustEqConstEngine import MustEqConstEngine
from treehornx.analysis.chc.solvers import CHCSolver, SolverError, Status, Z3Solver
from treehornx.analysis.chc.system import CHCSystem, predicates
from treehornx.analysis.commons.clause import AnalysisContext, clauses_from_tree
from treehornx.analysis.constraints.errors import (
    combined_label_error,
    memory_label_error,
    no_edge_error,
    shape_edge_error,
)
from treehornx.analysis.constraints.sdta.SDTAContext import (
    SDTAContext,
    avl_ctx,
    avl_h_ctx,
    bst_ctx,
    bst_strict_ctx,
    not_avl_ctx,
    not_avl_h_ctx,
    not_avl_struct_ctx,
    not_bst_ctx,
    not_bst_strict_ctx,
    not_rb_black_height_ctx,
    not_rb_ctx,
    not_rb_red_ctx,
    not_rb_root_black_ctx,
    not_rb_struct_ctx,
    not_rb_struct_height_ctx,
    not_sll_sorted_ctx,
    not_sll_sorted_strict_ctx,
    rb_ctx,
    rb_struct_ctx,
    sll_sorted_ctx,
    sll_sorted_strict_ctx,
)
from treehornx.analysis.transform.horn import HornClause
from treehornx.analysis.transform.merge import merge_predicates
from treehornx.analysis.transform.slice import SliceStats, slice_arguments
from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.helpers import label_exit
from treehornx.enum_models.labels import ExitCode, TLab
from treehornx.enum_models.LabEngine import LabEngine
from treehornx.enum_models.shape import label_errors, pair_errors
from treehornx.enum_models.TaintingEngine import TaintingEngine
from treehornx.feature_flags import FeatureFlags
from treehornx.liveness import live_data_vars
from treehornx.parser import SubsetError, parse_file
from treehornx.ptr_liveness import nullify_dead_pointers
from treehornx.symbolic_tree import NO_SPLIT, Edge, SymbolicTree, ordered
from treehornx.tui import console, critical, error, fail, info, progress, success, warning


app = typer.Typer(help="TreehornX CLI.")


@app.callback()
def callback() -> None:
    """TreehornX: formal verification of tree-manipulating programs."""


DEFAULT_N = 128
DEFAULT_M = 0
DEFAULT_ROOT = "root"

PreType: TypeAlias = Literal["bst", "bst_strict", "sll_sorted", "sll_sorted_strict", "avl", "avl_h", "rb", "rb_struct"]

PRE: dict[str, Callable[[], SDTAContext]] = {
    "bst": bst_ctx,
    "bst_strict": bst_strict_ctx,
    "sll_sorted": sll_sorted_ctx,
    "sll_sorted_strict": sll_sorted_strict_ctx,
    "avl": avl_ctx,
    "avl_h": avl_h_ctx,
    "rb": rb_ctx,
    "rb_struct": rb_struct_ctx,
}

PostType: TypeAlias = Literal[
    "bst",
    "bst_strict",
    "sll_sorted",
    "sll_sorted_strict",
    "avl",
    "avl_h",
    "rb",
    "rb_struct",
    "rb_red",
    "rb_black_height",
    "rb_root_black",
    "avl_struct",
    "rb_struct_height",
]

POST: dict[str, Callable[[], SDTAContext]] = {
    "bst": not_bst_ctx,
    "bst_strict": not_bst_strict_ctx,
    "sll_sorted": not_sll_sorted_ctx,
    "sll_sorted_strict": not_sll_sorted_strict_ctx,
    "avl": not_avl_ctx,
    "avl_h": not_avl_h_ctx,
    "rb": not_rb_ctx,
    "rb_struct": not_rb_struct_ctx,
    "rb_red": not_rb_red_ctx,
    "rb_black_height": not_rb_black_height_ctx,
    "rb_root_black": not_rb_root_black_ctx,
    "avl_struct": not_avl_struct_ctx,
    "rb_struct_height": not_rb_struct_height_ctx,
}
"""The negated automaton of each postcondition: it accepts the output trees that violate it."""

COMBINED = "COMBINED"


@dataclass
class Stats:
    generation_elapsed_time: float = 0.0
    labels_count: int = 0
    taints_generation_elapsed_time: float = 0.0
    tainted_labels_count: int = 0
    largest_label_length: int = 0
    trivially_safe: dict[str, bool] = field(default_factory=dict[str, bool])
    system_creation_elapsed_time: dict[str, float] = field(default_factory=dict[str, float])
    analysis_elapsed_time: dict[str, float] = field(default_factory=dict[str, float])
    """The must analysis (`--prop`) and the merging (`--merge`) of every system of the check, a part of its
    creation time."""
    smt2_dumping_elapsed_time: dict[str, float] = field(default_factory=dict[str, float])
    check_sat_elapsed_time: dict[str, float] = field(default_factory=dict[str, float])
    largest_check_sat_elapsed_time: dict[str, float] = field(default_factory=dict[str, float])
    """The longest resolution of one system of the check."""
    outcome: dict[str, str] = field(default_factory=dict[str, str])
    prune_elapsed_time: float = 0.0
    prune_pairs_checked: int = 0
    prune_pairs_removed: int = 0
    prune_pairs_unknown: int = 0
    systems_count: dict[str, int] = field(default_factory=dict[str, int])
    predicates_count: dict[str, int] = field(default_factory=dict[str, int])
    clauses_count: dict[str, int] = field(default_factory=dict[str, int])
    """The clauses of every system of the check, queries included."""
    queries_count: dict[str, int] = field(default_factory=dict[str, int])
    system_args_count: dict[str, int] = field(default_factory=dict[str, int])
    """The arguments of the predicates of every system of the check (sum of the arities)."""
    largest_arity: dict[str, int] = field(default_factory=dict[str, int])
    sliced_args_count: dict[str, int] = field(default_factory=dict[str, int])
    """The positions removed by `--slice` from the predicates of every system of the check."""
    sliced_free_count: dict[str, int] = field(default_factory=dict[str, int])
    """The free positions among them."""
    """The largest arity of a predicate of the systems of the check."""
    memory_peak_mb: dict[str, float] = field(default_factory=dict[str, float])
    """The peak resident memory of the process (MB) after each step, so far."""
    solver_memory_peak_mb: dict[str, float] = field(default_factory=dict[str, float])
    """The peak resident memory of the largest solver process (MB) after each check, so far."""

    def record_memory(self, step: str) -> None:
        self.memory_peak_mb[step] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    def record_solver_memory(self, check: str) -> None:
        self.solver_memory_peak_mb[check] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024

    def start_check(self, check: str, systems: int) -> None:
        """Sets the number of systems of `check` and zeroes its times."""
        self.systems_count[check] = systems
        self.system_creation_elapsed_time[check] = 0.0
        self.analysis_elapsed_time[check] = 0.0
        self.smt2_dumping_elapsed_time[check] = 0.0
        self.check_sat_elapsed_time[check] = 0.0
        self.largest_check_sat_elapsed_time[check] = 0.0
        self.largest_arity[check] = 0

    def add_counts(self, check: str, predicates: int, clauses: int, queries: int) -> None:
        self.predicates_count[check] = self.predicates_count.get(check, 0) + predicates
        self.clauses_count[check] = self.clauses_count.get(check, 0) + clauses
        self.queries_count[check] = self.queries_count.get(check, 0) + queries

    def rows(self) -> list[tuple[str, object]]:
        rows: list[tuple[str, object]] = []
        for name, value in asdict(self).items():
            if isinstance(value, dict):
                entries = cast(dict[str, object], value)
                rows.extend((f"{name}_{key}", v) for key, v in entries.items())
            else:
                rows.append((name, value))
        return rows


# ---------------------------------------------------------------------------
# verification steps
# ---------------------------------------------------------------------------


EXIT_CODES: dict[str, ExitCode] = {"ERR": ExitCode.E, "OOM": ExitCode.M, "LABEL_OVERFLOW": ExitCode.O}
"""The memory checks: one system per exit status reached by the enumeration."""


BEST_Z3_OPTIONS = (
    "fp.spacer.global=true",
    "fp.spacer.max_num_contexts=50",
    "fp.spacer.native_mbp=false",
    "fp.spacer.gg.concretize=false",
    "fp.spacer.eq_prop=false",
)
"""The best Spacer configuration, found with z3 5.3.3."""


def accepts_options(binary: Path, options: Sequence[str]) -> bool:
    """Whether the z3 `binary` runs with `options`: an older z3 stops on the parameters it does not know."""
    try:
        proc = subprocess.run(
            [str(binary), *options, "-in"],
            input="(set-logic HORN)\n(check-sat)\n",
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and "unknown parameter" not in proc.stdout + proc.stderr


def make_solver(z3: Path | None) -> Z3Solver:
    """z3 at the path `z3`, else the z3 on PATH, with `BEST_Z3_OPTIONS` when it accepts them."""
    binary = Z3Solver(binary=z3).binary
    if accepts_options(binary, BEST_Z3_OPTIONS):
        info(f"Using {binary} with the options {' '.join(BEST_Z3_OPTIONS)}.")
        return Z3Solver(options=BEST_Z3_OPTIONS, binary=binary)
    warning(f"{binary} does not accept the options {' '.join(BEST_Z3_OPTIONS)} (z3 5.3.3), it runs without them.")
    return Z3Solver(binary=binary)


def check_sat(solver: CHCSolver, system: CHCSystem, timeout: int | None) -> Status:
    try:
        return solver.solve(system, timeout)
    except Exception as e:  # the solver gives up without a result
        warning(f"the solver did not return a result: {e}")
        return Status.UNKNOWN


def display_option_messages(
    function_name: str | None,
    root_name: str | None,
    n: int | None,
    m: int | None,
    c: int | None,
    partial_correctness: bool,
    interactive_check_sat: bool,
    dependency_graphs: bool,
) -> None:
    if function_name is None:
        info("No function specified, verifying the function in the file.")
    if root_name is None:
        info(f"No root specified, using default value of '{DEFAULT_ROOT}'.")
    if n is None:
        info(f"No value specified for n, using default value of {DEFAULT_N}.")
    if m is None:
        info(f"No value specified for m, using default value of {DEFAULT_M}.")
    if c is not None or partial_correctness:
        critical("-c and --partial-correctness are not supported by the current encoding, they are ignored.")
    if interactive_check_sat:
        critical("--interactive-check-sat not supported, it is ignored.")
    if dependency_graphs:
        critical("dependency graphs are not supported by the current encoding, they are ignored.")


def check_names(function: ir.Function, function_name: str | None, root_name: str) -> bool:
    if function_name is not None and function.name != function_name:
        error(f"Function {function_name} not found, the file defines {function.name}.")
        return False
    if function.root.name != root_name:
        error(
            f"Root variable {root_name} not found, the root of {function.name} is its parameter {function.root.name}."
        )
        return False
    return True


def with_parent_field(function: ir.Function, name: str) -> ir.Function | None:
    """Declares the pointer field `name` the parent field: nil in every input node and not a child for the pre- and
    postcondition automata. The parent field gets the last pointer field id. None if it is not a pointer field."""
    pointer_fields = {f.name: f.id for f in function.node.pointer_fields}
    if name not in pointer_fields:
        error(
            f"--parent: struct {function.node.name} has no pointer field {name!r}, "
            f"its pointer fields are {', '.join(pointer_fields)}."
        )
        return None
    return with_parent_last(function, pointer_fields[name])


def with_parent_last(function: ir.Function, parent_id: int) -> ir.Function:
    """Renumbers the pointer fields so that the parent field has the last id. The other fields keep their order."""
    old_ids = [f.id for f in function.node.pointer_fields]
    order = [i for i in old_ids if i != parent_id] + [parent_id]
    new_id = {old: new for new, old in enumerate(order)}
    names = {f.id: f.name for f in function.node.pointer_fields}

    def cond(c: ir.Cond) -> ir.Cond:
        return replace(c, field=new_id[c.field]) if isinstance(c, ir.FieldIsNil) else c

    def stmt(s: ir.Stmt) -> ir.Stmt:
        if isinstance(s, (ir.LoadPtrField, ir.StoreNilField, ir.StorePtrField)):
            return replace(s, field=new_id[s.field])
        if isinstance(s, ir.AssignCond):
            return replace(s, cond=cond(s.cond))
        if isinstance(s, ir.IfGoto):
            return replace(s, cond=cond(s.cond))
        return s

    node = replace(
        function.node,
        pointer_fields=tuple(ir.PointerField(new_id[old], names[old]) for old in order),
        parent_field=new_id[parent_id],
    )
    return replace(function, node=node, statements=tuple(stmt(s) for s in function.statements))


def display_outcome(check: str, status: Status) -> None:
    match status:
        case Status.SAT:
            success(f"The function is correct with respect to {check}.")
        case Status.UNSAT:
            fail(f"The function is not correct with respect to {check}.")
        case _:
            warning(f"Unknown result for {check}.")


def system_counts(system: CHCSystem) -> tuple[int, int, int]:
    """The predicates used, the clauses (queries included) and the queries of `system`."""
    used = {p for c in system.clauses for p in predicates(c)}
    return len(used), len(system.clauses), len(system.queries())


def smt2_counts(path: Path) -> tuple[int, int, int]:
    """The predicates, clauses (queries included) and queries of a HORN script written by `write_smt2`."""
    predicates = clauses = queries = 0
    with path.open() as f:
        for line in f:
            if line.startswith("(declare-fun"):
                predicates += 1
            elif line.startswith("(assert"):
                clauses += 1
                queries += line.rstrip().rstrip(")").endswith(" false")
    return predicates, clauses, queries


def verify(
    function: ir.Function,
    n: int,
    m: int,
    pre: Callable[[], SDTAContext] | None,
    smt2: Path | None,
    print_chc: bool,
    solver: CHCSolver | None,
    timeout: int | None,
    flags: FeatureFlags,
    tree_shape: bool = False,
    post: Callable[[], SDTAContext] | None = None,
    ignore_mem_safety: bool = False,
    ignore_tree_shape: bool = False,
) -> Stats:
    """Enumerates the labels, reports the exit statuses that are trivially unreachable and builds, dumps (into the
    folder `smt2`), prints and solves the system `COMBINED` (`run_combined`) on the inputs accepted by `pre`: it
    checks memory safety, the tree shape of the output heap (with `tree_shape` or `post`) and the postcondition `post`
    (a negated postcondition) together.

    `ignore_mem_safety` assumes memory safety: the runs ending in ERR, OOM or label overflow and their cones are
    dropped (`without_memory_errors`) and no memory error is checked. `ignore_tree_shape` assumes the tree shape: the
    labels and pairs with a shape error and their cones are dropped after the tainting (`without_shape_errors`) and
    no shape error is checked; it overrides `tree_shape`.

    `pre` and `post` build the automata: every system is built in its own pysmt environment (`fresh_pysmt_env`), so
    its terms are built again in it."""
    env = Env(function, len(function.node.pointer_fields), m, n)
    stats = Stats()

    def pre_ctx() -> SDTAContext | None:
        return None if pre is None else pre()

    lab_tree, stats.generation_elapsed_time = progress("Generating labels", lambda: LabEngine(env).finals())
    stats.record_memory("labels")
    stats.labels_count = len(lab_tree.labels)
    stats.largest_label_length = max((len(label.lab) for label in lab_tree.labels), default=0)
    console.print(f"Label generation completed in {format_timespan(stats.generation_elapsed_time)}.")
    console.print(f"Generated {stats.labels_count} labels.\nLargest label length: {stats.largest_label_length}.")

    reached = {label_exit(label.lab, env) for label in lab_tree.labels}
    codes: tuple[ExitCode, ...] = ()
    if ignore_mem_safety:
        info("Memory safety is assumed: the runs ending in ERR, OOM or LABEL_OVERFLOW are dropped.")
        lab_tree = without_memory_errors(lab_tree, env)
    else:
        codes = tuple(EXIT_CODES.values())
        report_exit_codes(reached, stats)
    if ignore_tree_shape:
        info("The tree shape is assumed: the labels and pairs with a shape error are dropped.")

    if not (smt2 is not None or print_chc or solver):
        return stats

    def run(check: str, tree: SymbolicTree[TLab], make_context: Callable[[], AnalysisContext]) -> None:
        run_check(function, check, tree, make_context, smt2, print_chc, solver, timeout, flags, stats)

    shape = (tree_shape and not ignore_tree_shape) or post is not None
    run_combined(env, lab_tree, reached, codes, pre_ctx, post, shape, ignore_tree_shape, run, stats)
    return stats


def run_combined(
    env: Env,
    lab_tree: SymbolicTree[TLab],
    reached: set[ExitCode],
    codes: tuple[ExitCode, ...],
    pre_ctx: Callable[[], SDTAContext | None],
    post: Callable[[], SDTAContext] | None,
    shape: bool,
    ignore_tree_shape: bool,
    run: Callable[[str, SymbolicTree[TLab], Callable[[], AnalysisContext]], None],
    stats: Stats,
) -> None:
    """The system `COMBINED`, whose error is a memory error of `codes`, with `shape` a shape error (unless
    `ignore_tree_shape`) and with `post` a post error. Without `shape` it is on the Lab labels, and it is not built
    when no exit status of `codes` is reached. With `shape` it is on the tainting of the runs of `lab_tree` (the runs
    ending in ERR, OOM or label overflow included, unless they were dropped): the post error of a run that is not
    memory safe or not a tree has no meaning, but such a run raises the memory or the shape error anyway, so the
    system is sat iff the separate checks are. With `ignore_tree_shape` the labels and pairs with a shape error and
    their cones are dropped instead (`without_shape_errors`)."""
    if not shape:
        if not reached & set(codes):
            if not codes:
                info(
                    f"{COMBINED}: nothing to check, memory safety is assumed and neither --tree-shape nor --post given."
                )
            return
        info(f"{COMBINED}: one system for every memory exit status.")

        def memory_context() -> AnalysisContext:
            return AnalysisContext(env, pre=pre_ctx(), label_error=memory_label_error(codes, env))

        run(COMBINED, lab_tree, memory_context)
        return

    checks = [
        name
        for name, on in (
            ("memory safety", bool(codes)),
            ("the tree shape", not ignore_tree_shape),
            ("the postcondition", post is not None),
        )
        if on
    ]
    listed = checks[0] if len(checks) == 1 else f"{', '.join(checks[:-1])} and {checks[-1]}"
    info(f"{COMBINED}: one system checks {listed} together.")

    def taint() -> tuple[TaintingEngine, SymbolicTree[TLab]]:
        engine = TaintingEngine.from_lab(lab_tree, env)
        return engine, engine.finals()

    (engine, tree), stats.taints_generation_elapsed_time = progress("Generating taints", taint)
    stats.tainted_labels_count = len(tree.labels)
    stats.record_memory("taints")
    console.print(
        f"Taint generation completed in {format_timespan(stats.taints_generation_elapsed_time)}: "
        f"{stats.tainted_labels_count} tainted labels."
    )
    edge_error = no_edge_error
    if ignore_tree_shape:
        tree, elapsed = progress("Dropping the shape errors", lambda: without_shape_errors(tree, engine))
        console.print(f"Shape errors dropped in {format_timespan(elapsed)}: {len(tree.labels)} tainted labels left.")
    else:
        edge_error = shape_edge_error(engine)

    def context() -> AnalysisContext:
        post_ctx = None if post is None else post()
        return AnalysisContext(
            env,
            pre=pre_ctx(),
            post=post_ctx,
            label_error=combined_label_error(engine, codes, env, post_ctx, shape=not ignore_tree_shape),
            edge_error=edge_error,
        )

    run(COMBINED, tree, context)


def report_exit_codes(reached: set[ExitCode], stats: Stats) -> None:
    """Reports each memory exit status as trivially safe when no final label reaches it."""
    for name, code in EXIT_CODES.items():
        stats.trivially_safe[name] = code not in reached
        if code in reached:
            fail(
                f"{name} is not trivially satisfiable, further analysis is needed to determine correctness "
                f"with respect to {name}."
            )
        else:
            success(f"{name} is trivially satisfiable, the function is correct with respect to {name}.")


def pruned(
    tree: SymbolicTree[TLab], keep_label: Callable[[TLab], bool], keep_edge: Callable[[Edge[TLab]], bool]
) -> SymbolicTree[TLab]:
    """`tree` without the labels that `keep_label` rejects, their pairs and the pairs that `keep_edge` rejects, and
    without their cones: what no longer composes a finite tree from a root (`SymbolicTree.filter_edges`)."""
    kept = frozenset(filter(keep_label, tree.labels))
    edges = frozenset(e for e in tree.edges if e.parent in kept and e.child in kept and keep_edge(e))
    return SymbolicTree(edges, tree.roots & kept, tree.arity, tree.leaves & kept).filter_edges(lambda _: True)


def without_memory_errors(tree: SymbolicTree[TLab], env: Env) -> SymbolicTree[TLab]:
    """`tree` without the labels whose lace ends in ERR, OOM or label overflow, and their cones (`pruned`)."""
    codes = set(EXIT_CODES.values())
    return pruned(tree, lambda label: label_exit(label.lab, env) not in codes, lambda _: True)


def without_shape_errors(tree: SymbolicTree[TLab], engine: TaintingEngine) -> SymbolicTree[TLab]:
    """`tree` without the labels and the pairs with a shape error (`shape.label_errors`, `shape.pair_errors`), and
    their cones (`pruned`)."""
    return pruned(tree, lambda label: not label_errors(engine, label), lambda edge: not pair_errors(engine, edge))


def arities(system: CHCSystem) -> list[int]:
    """The arity of each predicate used by the clauses of `system`."""
    used = {p.symbol_name(): p for c in system.clauses for p in predicates(c)}
    return [len(cast("_FunctionType", p.symbol_type()).param_types) for p in used.values()]


def arity_sum(system: CHCSystem) -> int:
    """The arguments of the predicates used by the clauses of `system`, summed."""
    return sum(arities(system))


def write_system(system: CHCSystem, path: Path | None, print_chc: bool, check: str) -> None:
    """Writes `system` to `path` (when given) and/or stdout."""
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w") as f:
            system.write(f)
    if print_chc:
        sys.stdout.write(f"; CHC system for {check}\n")
        if path is not None:
            with path.open() as f:
                shutil.copyfileobj(f, sys.stdout)
        else:
            system.write(sys.stdout)
        sys.stdout.flush()


def dump_system(system: CHCSystem, path: Path | None, print_chc: bool, check: str, name: str, stats: Stats) -> None:
    """Writes `system` to `path` and/or stdout (`write_system`) and records the time."""
    _, elapsed = progress(f"Writing the CHC system {name}", lambda: write_system(system, path, print_chc, check))
    stats.smt2_dumping_elapsed_time[check] += elapsed
    where = f": {path}" if path else " on stdout"
    console.print(f"CHC system {name} written in {format_timespan(elapsed)}{where}.")


def write_index(folder: Path, rows: list[list[object]], check: str) -> None:
    """The `index.csv` of the split systems of `check`: one row per system."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "index.csv").open("w", newline="") as index:
        writer = csv.writer(index)
        writer.writerow(["group", "file", "root_ids", "body", "pairs", "predicates", "clauses", "queries"])
        writer.writerows(rows)
    console.print(f"Index of the CHC systems for {check} written: {folder / 'index.csv'}.")


PROP_BACKWARD = 2
"""`--prop` level of the forward and backward must analysis."""


@contextlib.contextmanager
def fresh_pysmt_env() -> Iterator[None]:
    """A new pysmt environment for one system: the predicates `THX<tlab id>_<slot>` of two systems (two checks, two
    parts of a split, or after the must analysis) can have the same name with other argument types, and a name has
    one type in an environment."""
    environment.push_env()
    try:
        yield
    finally:
        environment.pop_env()


def clause_system(
    part: SymbolicTree[TLab],
    context: AnalysisContext,
    prop: int,
    merge: bool = False,
    slice_stats: SliceStats | None = None,
) -> tuple[CHCSystem, float]:
    """The clauses of `part` (`clauses_from_tree`), after the must analysis of equalities and constants when `prop`
    is 1 (forward) or 2 (forward and backward), the slicing of the arguments when `slice_stats` is given (it gets
    the counts), and the merging of the cp-equivalent predicates with `merge`; and the time of the analysis, the
    slicing and the merging, in seconds."""
    clauses = list(clauses_from_tree(part, context))
    start = time.perf_counter()
    if prop:
        clauses = MustEqConstEngine(clauses, backward=prop == PROP_BACKWARD).outputs()
    if slice_stats is not None or merge:
        horn = [HornClause.of(c) for c in clauses]
        if slice_stats is not None:
            horn = slice_arguments(horn, slice_stats)
        if merge:
            horn = merge_predicates(horn)
        formulas = [c.to_formula() for c in horn]
    else:
        formulas = [c.to_formula() for c in clauses]
    analysis = time.perf_counter() - start if prop or merge or slice_stats is not None else 0.0
    used = {p.symbol_name(): p for c in formulas for p in predicates(c)}
    return CHCSystem(predicates=list(used.values()), clauses=formulas), analysis


def build_system(
    part: SymbolicTree[TLab],
    make_context: Callable[[], AnalysisContext],
    name: str,
    flags: FeatureFlags,
    stats: Stats,
    check: str,
) -> tuple[CHCSystem, tuple[int, int, int]]:
    """The CHC system of `part` and its counts (`system_counts`)."""

    def make() -> tuple[CHCSystem, float]:
        context = make_context()
        if flags.data_liveness:
            context = replace(context, live_data=live_data_vars(context.function))
        slice_stats = SliceStats() if flags.slice else None
        result = clause_system(part, context, flags.prop, flags.merge, slice_stats)
        if slice_stats is not None:
            stats.sliced_free_count[check] = stats.sliced_free_count.get(check, 0) + slice_stats.free
            stats.sliced_args_count[check] = stats.sliced_args_count.get(check, 0) + slice_stats.removed
        return result

    (system, analysis), elapsed = progress(f"Creating the CHC system {name}", make)
    stats.system_creation_elapsed_time[check] += elapsed
    stats.analysis_elapsed_time[check] += analysis
    counts = system_counts(system)
    sizes = arities(system)
    stats.system_args_count[check] = stats.system_args_count.get(check, 0) + sum(sizes)
    stats.largest_arity[check] = max(stats.largest_arity[check], *sizes, 0)
    console.print(
        f"CHC system {name} created in {format_timespan(elapsed)}: {counts[0]} predicates, {counts[1]} clauses."
    )
    stats.add_counts(check, *counts)
    return system, counts


def solve_system(
    solver: CHCSolver, system: CHCSystem, deadline: float | None, check: str, name: str, stats: Stats
) -> Status | None:
    """Solves `system` in the time left before `deadline`; None when no time is left."""
    left = None
    if deadline is not None:
        left = math.ceil(deadline - time.monotonic())
        if left <= 0:
            return None
    status, elapsed = progress(f"Solving {name}", lambda: check_sat(solver, system, left))
    stats.check_sat_elapsed_time[check] += elapsed
    stats.largest_check_sat_elapsed_time[check] = max(stats.largest_check_sat_elapsed_time[check], elapsed)
    console.print(f"{name} solved in {format_timespan(elapsed)}: {status.value}.")
    return status


def run_check(
    function: ir.Function,
    check: str,
    tree: SymbolicTree[TLab],
    make_context: Callable[[], AnalysisContext],
    smt2: Path | None,
    print_chc: bool,
    solver: CHCSolver | None,
    timeout: int | None,
    flags: FeatureFlags,
    stats: Stats,
) -> None:
    """Builds, dumps, prints and solves the system of `check`: the clauses of `tree` (`clauses_from_tree`) with the
    context that `make_context` builds, after the must analysis of `flags.prop`.

    With `flags.split` > 0 the tree is split first (`SymbolicTree.split`) and each part gets its own system: they are
    written into `<smt2>/<function>_<check>_split<N>/` with an `index.csv`, and the check is sat iff every system is
    sat (solving stops at the first unsat one; `timeout` is the budget of all the systems together). Each system is
    built, written and solved in its own pysmt environment (`fresh_pysmt_env`)."""
    if flags.split == NO_SPLIT:
        parts = [tree]
    else:
        parts, elapsed = progress(f"Splitting {check}", lambda: ordered(tree.split(flags.split), tree))
        console.print(f"{check} split in {format_timespan(elapsed)}: {len(tree.roots)} roots, {len(parts)} systems.")
    root_index = {root: i for i, root in enumerate(tree.roots)}
    folder = None
    if smt2 is not None and flags.split != NO_SPLIT:
        folder = smt2 / f"{function.name}_{check}_split{flags.split}"
    stats.start_check(check, len(parts))

    deadline = None if timeout is None else time.monotonic() + timeout
    result = Status.SAT
    rows: list[list[object]] = []
    for g, part in enumerate(parts):
        name = check if len(parts) == 1 and flags.split == NO_SPLIT else f"{check} {g + 1}/{len(parts)}"
        with fresh_pysmt_env():
            system, counts = build_system(part, make_context, name, flags, stats, check)

            if smt2 is not None or print_chc:
                path = None
                if smt2 is not None:
                    file_name = f"{function.name}_{check}" + ("" if folder is None else f"_group{g:03d}") + ".smt2"
                    path = smt2 / file_name if folder is None else folder / file_name
                dump_system(system, path, print_chc, check, name, stats)
                if path is not None and folder is not None:
                    roots = " ".join(map(str, sorted(root_index[root] for root in part.roots)))
                    body = len(part.labels - part.roots)
                    rows.append([g, path.name, roots, body, len(part.edges), *counts])

            if solver is None:
                continue
            status = solve_system(solver, system, deadline, check, name, stats)
        if status is None:
            result = Status.UNKNOWN
            break
        if status is Status.UNSAT:
            result = Status.UNSAT
            break
        if status is Status.UNKNOWN:
            result = Status.UNKNOWN

    stats.record_memory(f"{check}_systems")
    stats.record_solver_memory(check)
    if folder is not None:
        write_index(folder, rows, check)

    if solver is not None:
        stats.outcome[check] = result.value
        if len(parts) > 1:
            console.print(f"{check} solved in {format_timespan(stats.check_sat_elapsed_time[check])}: {result.value}.")
        display_outcome(check, result)


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


@app.command("verify")
def verify_cmd(
    input_file: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, readable=True, resolve_path=True),
    ],
    function_name: Annotated[str | None, typer.Option("--function", "-f")] = None,
    root_name: Annotated[str | None, typer.Option("--root", "-r")] = None,
    n: Annotated[int | None, typer.Option("-n", help="maximum number of frames per label")] = None,
    m: Annotated[int | None, typer.Option("-m", help="maximum number of nodes allocated by the function")] = None,
    c: Annotated[int | None, typer.Option("-c", help="not supported")] = None,
    partial_correctness: Annotated[bool, typer.Option("--partial-correctness", help="not supported")] = False,
    smt2: Annotated[
        Path | None,
        typer.Option(
            "--smt2",
            file_okay=False,
            help="write the CHC systems as SMT-LIB2 scripts into this folder ('.' for the current one)",
        ),
    ] = None,
    print_chc: Annotated[
        bool, typer.Option("--print-chc", help="print the CHC systems on stdout, every other message goes to stderr")
    ] = False,
    check_sat_flag: Annotated[bool, typer.Option("--check-sat/--no-check-sat", help="solve the CHC systems")] = True,
    interactive_check_sat: Annotated[bool, typer.Option("--interactive-check-sat", help="not supported")] = False,
    z3: Annotated[
        Path | None,
        typer.Option(
            "--z3",
            exists=True,
            dir_okay=False,
            resolve_path=True,
            help="the z3 binary, the z3 on PATH by default; it runs with the best Spacer options when it accepts them",
        ),
    ] = None,
    timeout: Annotated[int | None, typer.Option("--timeout", help="solver timeout in seconds")] = None,
    full_dep_graph: Annotated[bool, typer.Option("--fdg", "--full-dep-graph", help="not supported")] = False,
    compressed_dep_graph: Annotated[
        bool, typer.Option("--cdg", "--compressed-dep-graph", help="not supported")
    ] = False,
    internal_dependency_graph: Annotated[
        bool, typer.Option("--idg", "--internal-dep-graph", help="not supported")
    ] = False,
    pre: Annotated[PreType | None, typer.Option("--pre")] = None,
    parent: Annotated[
        str | None,
        typer.Option(
            "--parent",
            help="pointer field to the parent: nil in every input node, not a child for the --pre/--post automata",
        ),
    ] = None,
    produce_csv: Annotated[bool, typer.Option("--csv", help="dump the statistics in a CSV file")] = False,
    produce_json: Annotated[bool, typer.Option("--json", help="dump the statistics in a JSON file")] = False,
    tree_shape: Annotated[
        bool,
        typer.Option("--tree-shape", help="also check that the output heap is a tree (under --pre, if given)"),
    ] = False,
    post: Annotated[
        PostType | None,
        typer.Option(
            "--post",
            help="also check that the output tree satisfies this postcondition (under --pre), and its tree shape",
        ),
    ] = None,
    ignore_mem_safety: Annotated[
        bool,
        typer.Option(
            "--ignore-mem-safety",
            help="assume memory safety: drop the runs ending in ERR, OOM or label overflow (and their cones) and do "
            "not check the memory errors",
        ),
    ] = False,
    ignore_tree_shape: Annotated[
        bool,
        typer.Option(
            "--ignore-tree-shape",
            help="assume the tree shape: drop the labels and pairs with a shape error (and their cones) and do not "
            "check the shape errors; with --post only",
        ),
    ] = False,
    split: Annotated[
        int,
        typer.Option(
            "--split",
            min=0,
            max=3,
            help="split every system on the final labels before building it: 0 no split, 1 one system per maximal "
            "body (the roots whose body is included in another are collapsed into the smallest maximal one), "
            "2 one system per body (roots with the same derivations), 3 one system per root (query); "
            "--smt2 writes the systems into <smt2>/<function>_<check>_split<N>/",
        ),
    ] = 0,
    prop: Annotated[
        int,
        typer.Option(
            "--prop",
            min=0,
            max=2,
            help="must analysis of equalities and constants on the clauses: 0 none, 1 forward, 2 forward and backward",
        ),
    ] = 0,
    merge: Annotated[
        bool,
        typer.Option("--merge", help="merge the cp-equivalent predicates (syntactic bodies) after --prop"),
    ] = False,
    slice_args: Annotated[
        bool,
        typer.Option(
            "--slice/--no-slice",
            help="remove the arguments constrained only by equalities between variables or not constrained at all, "
            "after --prop and before --merge",
        ),
    ] = False,
    data_liveness: Annotated[
        bool,
        typer.Option(
            "--data-liveness/--no-data-liveness",
            help="give a frame as arguments of its predicate only the data variables live at its pc: fewer "
            "arguments, same verdicts",
        ),
    ] = True,
    ptr_liveness: Annotated[
        bool,
        typer.Option(
            "--ptr-liveness/--no-ptr-liveness",
            help="set every pointer variable but the root to nil on the CFG edges where it dies (liveness): fewer "
            "labels, same verdicts",
        ),
    ] = True,
    prune_pairs: Annotated[
        bool,
        typer.Option(
            "--prune-pairs",
            help="with --tree-shape or --post, remove the Lab pairs whose data constraints are unsatisfiable "
            "(not available in the current pipeline, ignored)",
        ),
    ] = False,
) -> None:
    display_option_messages(
        function_name,
        root_name,
        n,
        m,
        c,
        partial_correctness,
        interactive_check_sat,
        full_dep_graph or compressed_dep_graph or internal_dependency_graph,
    )
    root_name = root_name or DEFAULT_ROOT

    try:
        function = parse_file(str(input_file))
    except (SubsetError, OSError) as e:
        error(f"Error parsing {input_file}: {e}")
        raise typer.Exit(1) from e
    if not check_names(function, function_name, root_name):
        raise typer.Exit(1)
    if parent is not None:
        function = with_parent_field(function, parent)
        if function is None:
            raise typer.Exit(1)
        info(f"Parent field: {parent}, nil in every input node and not a child for the automata.")
    if ptr_liveness:
        function = nullify_dead_pointers(function)
    if ignore_tree_shape and (tree_shape or post is None):
        error("--ignore-tree-shape needs --post and excludes --tree-shape.")
        raise typer.Exit(1)

    try:
        solver = make_solver(z3) if check_sat_flag else None
    except SolverError as e:
        error(f"{e}; give its path with --z3, or use --no-check-sat.")
        raise typer.Exit(1) from e
    stats = verify(
        function,
        n or DEFAULT_N,
        m or DEFAULT_M,
        PRE[pre] if pre else None,
        smt2,
        print_chc,
        solver,
        timeout,
        FeatureFlags(
            split=split, prune_pairs=prune_pairs, prop=prop, merge=merge, data_liveness=data_liveness, slice=slice_args
        ),
        tree_shape,
        POST[post] if post else None,
        ignore_mem_safety,
        ignore_tree_shape,
    )
    dump_stats(function, stats, produce_csv, produce_json)


def dump_stats(function: ir.Function, stats: Stats, produce_csv: bool, produce_json: bool) -> None:
    if produce_csv:
        file_path = Path(f"{function.name}_stats.csv")
        with file_path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Metric", "Value"])
            writer.writerows(stats.rows())
        info(f"Statistics written to {file_path}.")
    if produce_json:
        file_path = Path(f"{function.name}_stats.json")
        file_path.write_text(json.dumps(asdict(stats), indent=2))
        info(f"Statistics written to {file_path}.")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
