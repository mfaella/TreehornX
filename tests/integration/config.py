"""Per-test configuration of the integration tests.

Every case is a `TestConfig`, turned into a `pytest.param` by `params` and run by `run`: it fixes the
program, the bounds, the input restrictions (parent field, precondition), the feature flags, the solver and
the expected status, the same choices as the `treehornx verify` options.
"""

import multiprocessing
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal, TypeAlias

import pytest
from _pytest.mark import ParameterSet

from reset_env import reset_env
from treehornx import ir
from treehornx.analysis.chc.solvers import CHCSolver, EldaricaSolver, GolemSolver, PortfolioSolver, Status, Z3Solver
from treehornx.analysis.chc.system import CHCSystem
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.ConstraintsBuilder import ConstraintsBuilder
from treehornx.analysis.constraints.errors import (
    memory_label_error,
    post_label_error,
    shape_edge_error,
    shape_label_error,
)
from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.labels import ExitCode, TLab
from treehornx.enum_models.LabEngine import LabEngine
from treehornx.enum_models.TaintingEngine import TaintingEngine
from treehornx.feature_flags import FeatureFlags
from treehornx.main import (
    DEFAULT_N,
    POST,
    PRE,
    PostType,
    PreType,
    Stats,
    preprocess,
    with_parent_field,
    without_memory_errors,
)
from treehornx.parser import parse_file
from treehornx.symbolic_tree import SymbolicTree, ordered


C_FILES = Path(__file__).parent / "c_files"
SOLVERS_DIR = Path(__file__).parent / "solvers"

REPO_ROOT = Path(__file__).parents[2]
"""The directory of the z3 5.3.3 binary of `z3_best` (untracked, ignored by git)."""

BEST_Z3_OPTIONS = (
    "fp.spacer.global=true",
    "fp.spacer.max_num_contexts=50",
    "fp.spacer.native_mbp=false",
    "fp.spacer.gg.concretize=false",
    "fp.spacer.eq_prop=false",
)
"""The best z3 configuration of `PROPOSALS_REPORT.md` (Z1), with z3 5.3.3."""

SolverName: TypeAlias = Literal["z3", "z3_best", "eldarica", "golem", "portfolio"]

SOLVERS: dict[SolverName, Callable[[Path | None], CHCSolver]] = {
    "z3": Z3Solver,
    "z3_best": lambda solvers_dir: Z3Solver(solvers_dir, BEST_Z3_OPTIONS),
    "eldarica": EldaricaSolver,
    "golem": GolemSolver,
    "portfolio": PortfolioSolver,
}

BINARIES: dict[SolverName, tuple[str, ...]] = {
    "z3": (Z3Solver.NAME,),
    "z3_best": (Z3Solver.NAME,),
    "eldarica": (EldaricaSolver.NAME,),
    "golem": (GolemSolver.NAME,),
    "portfolio": (GolemSolver.NAME, Z3Solver.NAME, EldaricaSolver.NAME),
}
"""The executables a solver runs."""


@dataclass(frozen=True)
class TestConfig:
    __test__ = False  # not a test class, pytest must not collect it

    program: str
    """Name of the C file in `c_files`, without extension."""
    expected: Status
    """sat = safe, unsat = `exit_code` is reachable."""
    m: int = 0
    n: int = DEFAULT_N
    parent: str | None = None
    """Pointer field to the parent (`--parent`)."""
    pre: PreType | None = None
    post: PostType | None = None
    """Postcondition checked by the `post` layer (its negated automaton is run on the output tree)."""
    flags: FeatureFlags = field(default_factory=FeatureFlags)
    solver: SolverName = "z3"
    timeout: int = 120
    exit_code: ExitCode = ExitCode.E
    layer: Literal["pre", "tree_shape", "post"] = "pre"
    """The system: memory safety (`exit_code`) over the Lab labels, the tree shape or the postcondition over the
    tainted ones, as `main.verify` builds them."""
    id: str | None = None
    """Test id, the program name followed by the precondition by default."""
    marks: tuple[pytest.MarkDecorator, ...] = field(default=(), compare=False)

    @property
    def test_id(self) -> str:
        if self.id is not None:
            return self.id
        return self.program if self.pre is None else f"{self.program}-{self.pre}"


def solver_dir(name: SolverName) -> Path | None:
    """The directory shipping some binary of the solver, None to look them up on PATH (a binary missing from the
    directory is looked up on PATH anyway). `z3_best` uses only the binary in `REPO_ROOT`."""
    if name == "z3_best":
        return REPO_ROOT
    return SOLVERS_DIR if any(shutil.which(b, path=str(SOLVERS_DIR)) for b in BINARIES[name]) else None


def missing_binaries(name: SolverName) -> list[str]:
    """The binaries of the solver found neither in `SOLVERS_DIR` nor on PATH (for `z3_best`: not in `REPO_ROOT`)."""
    if name == "z3_best":
        return [f"{REPO_ROOT / b}" for b in BINARIES[name] if not shutil.which(b, path=str(REPO_ROOT))]
    return [b for b in BINARIES[name] if not shutil.which(b, path=str(SOLVERS_DIR)) and not shutil.which(b)]


def solver_available(name: SolverName) -> bool:
    return not missing_binaries(name)


def params(*configs: TestConfig) -> list[ParameterSet]:
    """One `pytest.param` per config, skipped when its solver is not available."""
    result: list[ParameterSet] = []
    for config in configs:
        marks = list(config.marks)
        if not solver_available(config.solver):
            marks.append(pytest.mark.skip(reason=f"{', '.join(missing_binaries(config.solver))} not found"))
        result.append(pytest.param(config, id=config.test_id, marks=marks))
    return result


def load(program: str, parent: str | None = None) -> ir.Function:
    """The function of `c_files/<program>.c`, with the parent field `parent` (`--parent`) when given."""
    function = parse_file(str(C_FILES / f"{program}.c"))
    if parent is not None:
        restricted = with_parent_field(function, parent)
        assert restricted is not None, f"{program} has no pointer field {parent}"
        function = restricted
    return function


def make_env(function: ir.Function, m: int, n: int) -> Env:
    return Env(function, len(function.node.pointer_fields), m, n)


def tainting(env: Env) -> tuple[TaintingEngine, SymbolicTree[TLab]]:
    """The tainting engine over the final Lab labels without memory errors, and its final labels."""
    engine = TaintingEngine.from_lab(without_memory_errors(LabEngine(env).finals(), env), env)
    return engine, engine.finals()


def make_tree(config: TestConfig) -> SymbolicTree[ConstrTLab]:
    """The tree of `config`, built like `main.run_check`: lift to `ConstrTLab`, then the phases of `config.flags`."""
    env = make_env(load(config.program, config.parent), config.m, config.n)
    ctx = PRE[config.pre]() if config.pre is not None else None
    if config.layer == "pre":
        tree = LabEngine(env).finals()
        builder = ConstraintsBuilder(pre=ctx, env=env, label_error=memory_label_error([config.exit_code], env))
    else:
        engine, tree = tainting(env)
        if config.layer == "tree_shape":
            builder = ConstraintsBuilder(
                pre=ctx, env=env, label_error=shape_label_error(engine), edge_error=shape_edge_error(engine)
            )
        else:
            assert config.post is not None, "the post layer needs a postcondition"
            post_ctx = POST[config.post]()
            builder = ConstraintsBuilder(
                pre=ctx, post=post_ctx, env=env, label_error=post_label_error(engine, post_ctx)
            )
    lifted = tree.map(lambda _, label: ConstrTLab(label, builder))
    return preprocess(config.layer, lifted, config.flags, Stats())


def make_parts(config: TestConfig) -> list[SymbolicTree[ConstrTLab]]:
    """The tree of `config`, split by `config.flags.split` (`SymbolicTree.split`, in the order of `main`)."""
    tree = make_tree(config)
    return ordered(tree.split(config.flags.split), tree)


def make_system(config: TestConfig) -> CHCSystem:
    """The system of `config` without the split."""
    return CHCSystem.from_tree(make_tree(config))


_parts: list[SymbolicTree[ConstrTLab]] = []
"""The parts of the running config. A forked child inherits them: their labels hold local functions (the errors of
the `ConstraintsBuilder`), which cannot be pickled."""


def _solve_part(config: TestConfig, g: int, timeout: int) -> Status:
    solver: CHCSolver = SOLVERS[config.solver](solver_dir(config.solver))
    return solver.solve(CHCSystem.from_tree(_parts[g]), timeout)


def _solve(config: TestConfig) -> Status:
    """Solves the system of each part, like `main.run_check`: sat iff every part is sat, it stops at the first
    unsat part; `config.timeout` is the budget of all the parts. Each part is built and solved in a forked
    process: `from_tree` names the predicates of every part `THX<id>_<n>` from 0, with other types."""
    # the child inherits the symbols of the parent
    reset_env()
    _parts[:] = make_parts(config)
    deadline = time.monotonic() + config.timeout
    result = Status.SAT
    for g in range(len(_parts)):
        left = int(deadline - time.monotonic())
        if left <= 0:
            return Status.UNKNOWN
        status = _forked(_solve_part, config, g, left)
        if status is Status.UNSAT:
            return Status.UNSAT
        if status is Status.UNKNOWN:
            result = Status.UNKNOWN
    return result


def _forked(f: Callable[..., Status], *args: object) -> Status:
    """`f(*args)` in a forked process; exceptions are raised again here."""
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("fork")) as executor:
        return executor.submit(f, *args).result()


def run(config: TestConfig) -> Status:
    """Builds and solves the system in a forked process: PyPy keeps the memory a large system takes for the
    rest of the session, a process exiting returns it to the OS. Exceptions are raised again here."""
    return _forked(_solve, config)
