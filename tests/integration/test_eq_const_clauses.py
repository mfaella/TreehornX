"""The must analysis of equalities and constants (`MustEqConstEngine`) keeps the verdict of the clause systems
(`analysis/commons/clause.py`) of the memory, tree-shape and postcondition checks."""

from __future__ import annotations

import pytest

from treehornx.analysis.abstract_interpretation.MustEqConstEngine import MustEqConstEngine
from treehornx.analysis.chc.solvers import Status, Z3Solver
from treehornx.analysis.chc.system import CHCSystem
from treehornx.analysis.commons.clause import AnalysisContext, Clause, clauses_from_tree
from treehornx.analysis.constraints.errors import (
    memory_label_error,
    post_label_error,
    shape_edge_error,
    shape_label_error,
)
from treehornx.enum_models.labels import ExitCode
from treehornx.enum_models.LabEngine import LabEngine

from .config import POST, PRE, load, make_env, solver_available, solver_dir, tainting


SAT, UNSAT = Status.SAT, Status.UNSAT
N = 64
TIMEOUT = 120


def system(program: str, check: str, m: int, pre: str | None, post: str | None) -> list[Clause]:
    env = make_env(load(program), m, N)
    pre_ctx = PRE[pre]() if pre is not None else None
    if check == "memory":
        context = AnalysisContext(env, pre=pre_ctx, label_error=memory_label_error([ExitCode.E], env))
        return list(clauses_from_tree(LabEngine(env).finals(), context))
    engine, tree = tainting(env)
    if check == "shape":
        context = AnalysisContext(
            env, pre=pre_ctx, label_error=shape_label_error(engine), edge_error=shape_edge_error(engine)
        )
    else:
        assert post is not None
        post_ctx = POST[post]()
        context = AnalysisContext(env, pre=pre_ctx, post=post_ctx, label_error=post_label_error(engine, post_ctx))
    return list(clauses_from_tree(tree, context))


@pytest.mark.skipif(not solver_available("z3"), reason="z3 not found")
@pytest.mark.parametrize(
    ("program", "check", "m", "pre", "post", "expected"),
    [
        ("bst_safe_find", "memory", 0, "bst", None, SAT),
        ("bst_unsafe_find", "memory", 0, "bst", None, UNSAT),
        ("bst_unsafe_insert", "memory", 1, "bst", None, UNSAT),
        ("sll_safe_shape_insert_second", "shape", 1, None, None, SAT),
        ("bst_unsafe_shape_self_loop", "shape", 0, None, None, UNSAT),
        ("bst_safe_insert", "post", 1, "bst", "bst", SAT),
    ],
)
def test_the_analysis_keeps_the_verdict(
    program: str, check: str, m: int, pre: str | None, post: str | None, expected: Status
) -> None:
    clauses = MustEqConstEngine(system(program, check, m, pre, post)).outputs()
    solver = Z3Solver(solver_dir("z3"))
    assert solver.solve(CHCSystem(clauses=[c.to_formula() for c in clauses]), TIMEOUT) is expected
