"""The merging of the cp-equivalent predicates (`merge.py`): the coarsest partition on a small system, and the merged
system of a program after the must analysis of equalities and constants."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pysmt import shortcuts as ps
from pysmt.typing import BOOL, INT, FunctionType

from reset_env import restore, snapshot
from treehornx.analysis.abstract_interpretation.MustEqConstEngine import MustEqConstEngine
from treehornx.analysis.commons.clause import AnalysisContext, clauses_from_tree
from treehornx.analysis.constraints.errors import memory_label_error
from treehornx.analysis.constraints.sdta.SDTAContext import bst_ctx
from treehornx.analysis.transform.horn import HornClause, predicates_of
from treehornx.analysis.transform.merge import MergeStats, merge_predicates
from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.labels import ExitCode
from treehornx.enum_models.LabEngine import LabEngine
from treehornx.parser import parse_file


C_FILES = Path(__file__).parents[3] / "integration" / "c_files"
N = 24


@pytest.fixture(autouse=True)
def fresh_env() -> Iterator[None]:
    saved = snapshot()
    yield
    restore(saved)


def test_predicates_with_renamed_bodies_are_merged() -> None:
    """P and Q have the same body up to the names of the variables, so R and S, whose premises are P and Q, merge in
    the second round; U has another constant and stays apart."""
    p, q, r, s, u = (ps.Symbol(name, FunctionType(BOOL, [INT])) for name in "PQRSU")
    x, y = ps.Symbol("x", INT), ps.Symbol("y", INT)
    system = [
        HornClause(ps.Function(p, [x]), (), (ps.Equals(x, ps.Int(0)),)),
        HornClause(ps.Function(q, [y]), (), (ps.Equals(y, ps.Int(0)),)),
        HornClause(ps.Function(r, [x]), (ps.Function(p, [x]),), (ps.GT(x, ps.Int(0)),)),
        HornClause(ps.Function(s, [y]), (ps.Function(q, [y]),), (ps.GT(y, ps.Int(0)),)),
        HornClause(ps.Function(u, [x]), (), (ps.Equals(x, ps.Int(1)),)),
        HornClause(None, (ps.Function(r, [x]), ps.Function(s, [x]), ps.Function(u, [x])), ()),
    ]
    stats = MergeStats()
    merged = merge_predicates(system, stats)
    assert predicates_of(merged) == [p, r, u]
    assert merged[-1].premise_symbols == (r, r, u)
    assert (stats.predicates_before, stats.predicates_after) == (5, 3)
    assert (stats.clauses_before, stats.clauses_after) == (6, 4)


def test_the_merged_system_of_a_program_is_smaller_and_closed() -> None:
    function = parse_file(str(C_FILES / "bst_safe_find.c"))
    env = Env(function, len(function.node.pointer_fields), 0, N)
    context = AnalysisContext(env, pre=bst_ctx(), label_error=memory_label_error([ExitCode.E], env))
    system = [
        HornClause.of(c) for c in MustEqConstEngine(list(clauses_from_tree(LabEngine(env).finals(), context))).outputs()
    ]
    stats = MergeStats()
    merged = merge_predicates(system, stats)
    assert stats.predicates_after < stats.predicates_before
    assert len(merged) < len(system)
    heads = {c.head_symbol for c in merged}
    # every premise still has its clauses: the premises are renamed to the representatives, whose clauses are kept
    assert {p for c in merged for p in c.premise_symbols} <= heads
    assert any(c.head is None for c in merged)
