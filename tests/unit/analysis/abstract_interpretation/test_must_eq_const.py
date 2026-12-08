"""The must analysis of equalities and constants on the clauses of a program (`MustEqConstEngine`): the rewritten
system has fewer arguments, no replaced symbol and no trivial equality."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pysmt.fnode import FNode

from reset_env import restore, snapshot
from treehornx.analysis.abstract_interpretation.bottom import Bottom
from treehornx.analysis.abstract_interpretation.MustEqConstEngine import MustEqConstEngine
from treehornx.analysis.commons.clause import AnalysisContext, Clause, clauses_from_tree
from treehornx.analysis.constraints.errors import memory_label_error
from treehornx.analysis.constraints.sdta.SDTAContext import bst_ctx
from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.labels import ExitCode
from treehornx.enum_models.LabEngine import LabEngine
from treehornx.parser import parse_file


C_FILES = Path(__file__).parents[3] / "integration" / "c_files"
N = 24


@pytest.fixture(autouse=True)
def fresh_env() -> Iterator[None]:
    """The predicates of two programs have the same names with other types."""
    saved = snapshot()
    yield
    restore(saved)


def clauses(program: str) -> list[Clause]:
    function = parse_file(str(C_FILES / f"{program}.c"))
    env = Env(function, len(function.node.pointer_fields), 0, N)
    context = AnalysisContext(env, pre=bst_ctx(), label_error=memory_label_error([ExitCode.E], env))
    return list(clauses_from_tree(LabEngine(env).finals(), context))


def arity_sum(system: list[Clause]) -> int:
    predicates = {p for c in system for p in (c.head, *c.premise_predicates()) if p is not None}
    return sum(len(list(p.arguments())) for p in predicates)


def is_trivial(atom: FNode) -> bool:
    return (atom.is_equals() or atom.is_iff()) and atom.arg(0) is atom.arg(1)


@pytest.mark.parametrize("program", ["bst_safe_find", "bst_unsafe_find"])
def test_the_rewritten_system_is_smaller_and_clean(program: str) -> None:
    before = clauses(program)
    engine = MustEqConstEngine(before)
    after = engine.outputs()
    assert after, "the queries are kept"
    assert arity_sum(after) < arity_sum(before)
    for c in after:
        mapping = c.substitution
        assert not isinstance(mapping, Bottom), "a clause with a clash is removed"
        formula = c.to_formula()
        assert not set(mapping) & formula.get_free_variables(), "a replaced symbol is left"
        assert not any(is_trivial(atom) for atom in formula.get_atoms())


def test_predicates_replace_their_quantified_symbols() -> None:
    after = MustEqConstEngine(clauses("bst_safe_find")).outputs()
    predicates = {p for c in after for p in (c.head, *c.premise_predicates()) if p is not None}
    for p in predicates:
        arguments = set(p.arguments())
        for cls in p.classes:
            kept = [s for s in cls if s not in p.substitution()]
            assert len(kept) <= 1, "one representative per class"
            assert not (cls - set(kept)) & arguments, "a replaced argument is left"
        constraint_symbols = {s for c in p.constraints() for s in c.get_free_variables()}
        assert not set(p.substitution()) & constraint_symbols, "a replaced symbol is left in the constraints"


def test_the_forward_values_are_a_fixpoint() -> None:
    engine = MustEqConstEngine(clauses("bst_safe_find"))
    values = engine.forward_values()
    for c in engine.clauses:
        if c.head is None:
            continue
        post = engine.post(c)
        if isinstance(post, Bottom):
            continue
        value = values[c.head]
        assert not isinstance(value, Bottom)
        assert engine.join(value, post) == value, "a clause gives its head a value above the fixpoint"


def test_the_backward_values_are_below_the_forward_ones() -> None:
    engine = MustEqConstEngine(clauses("bst_safe_find"))
    forward, backward = engine.forward_values(), engine.values()
    assert any(not isinstance(f, Bottom) for f in backward.values())
    for p, f in backward.items():
        if isinstance(f, Bottom):
            continue
        g = forward[p]
        assert not isinstance(g, Bottom), "a tuple in a derivation of a query is derivable"
        assert engine.join(f, g) == g, "the backward value has fewer facts than the forward one"
        for c, i in ((c, i) for c in engine.clauses for i, q in enumerate(c.premise_predicates()) if q == p):
            pre = engine.pre(c, i)
            if not isinstance(pre, Bottom):
                assert engine.join(f, pre) == f, "a clause gives its premise a value above the fixpoint"


def test_the_backward_pass_removes_more_arguments() -> None:
    system = clauses("bst_safe_find")
    forward_only = MustEqConstEngine(system, backward=False).outputs()
    both = MustEqConstEngine(system).outputs()
    assert arity_sum(both) < arity_sum(forward_only) < arity_sum(system)
