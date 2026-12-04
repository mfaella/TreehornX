"""Tests of the domains (`domains.py`), their enumeration by an SMT solver (`smt_domains.py`) and `MustDomainEngine`."""

from __future__ import annotations

from typing import Iterator

import pytest
from must_helpers import FakeLabel, eq, sym
from pysmt import shortcuts as ps
from pysmt.fnode import FNode

from treehornx.analysis.abstract_interpretation.differences import difference_pairs
from treehornx.analysis.abstract_interpretation.domains import AbstractBoolDomain, AbstractIntDomain, AnyDomain
from treehornx.analysis.abstract_interpretation.MustDomainEngine import MustDomainEngine
from treehornx.analysis.abstract_interpretation.MustEngine import Bottom
from treehornx.analysis.abstract_interpretation.RefinedConstrTLab import RefinedConstrTLab
from treehornx.analysis.abstract_interpretation.smt_domains import enumerate_domains
from treehornx.analysis.abstract_interpretation.smt_solvers import SmtSolver, make_smt_solver
from treehornx.analysis.abstract_interpretation.yices_solver import load_yices
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.symbolic_tree import Edge, SymbolicTree


def _yices_available() -> bool:
    try:
        load_yices()
    except Exception:  # the library is not found
        return False
    return True


@pytest.fixture(
    params=["z3", pytest.param("yices", marks=pytest.mark.skipif(not _yices_available(), reason="no libyices"))]
)
def solver(request: pytest.FixtureRequest) -> Iterator[SmtSolver]:
    """The pysmt z3 solver and the native Yices one."""
    with make_smt_solver(str(request.param)) as s:
        yield s


def tree(
    edges: list[tuple[FakeLabel, FakeLabel, int]], roots: list[FakeLabel], leaves: list[FakeLabel], arity: int = 1
) -> SymbolicTree[ConstrTLab]:
    return SymbolicTree(
        frozenset(Edge[ConstrTLab](p, c, j) for p, c, j in edges), frozenset(roots), arity, frozenset(leaves)
    )


def implied(formula: FNode, symbols: list[FNode], domains: list[AnyDomain] | Bottom) -> bool:
    """Every model of `formula` is in `domains` (soundness)."""
    assert not isinstance(domains, Bottom)
    return ps.is_valid(ps.Implies(formula, ps.And(*(d.to_smt(x) for x, d in zip(symbols, domains)))))


def int_domain(*values: int) -> AbstractIntDomain:
    d = AbstractIntDomain()
    for v in values:
        d.add(v)
    return d


class TestIntDomain:
    def test_empty_is_bottom(self) -> None:
        d = AbstractIntDomain()
        assert d.is_bottom() and not d.is_top()
        assert d.to_smt(sym("x")).is_false()

    def test_small_set(self) -> None:
        d = int_domain(1, 2)
        assert not d.is_bottom() and d.domain == {1, 2}

    def test_widening_to_interval_then_unbounded(self) -> None:
        d = int_domain(1, 2, 3, 4)
        assert d.domain == (1, 4)
        for v in range(5, 9):
            d.add(v)
        assert d.domain == (1, None)

    def test_join(self) -> None:
        a, b = int_domain(1), int_domain(2)
        j = a.join(b)
        assert j.domain == {1, 2}
        assert a.domain == {1}  # join builds a new domain

    def test_join_with_interval(self) -> None:
        j = int_domain(0).join(int_domain(1, 2, 3, 4))
        assert j.domain == (0, 4)

    def test_same_as_ignores_counters(self) -> None:
        a, b = int_domain(1, 2), int_domain(2, 1)
        b.pcounter = 2
        assert a.same_as(b)


class TestBoolDomain:
    def test_bottom_top(self) -> None:
        d = AbstractBoolDomain()
        assert d.is_bottom()
        d.add(True)
        assert not d.is_bottom() and not d.is_top()
        d.add(False)
        assert d.is_top()

    def test_join(self) -> None:
        t, f = AbstractBoolDomain(), AbstractBoolDomain()
        t.add(True)
        f.add(False)
        assert t.join(f).is_top() and not t.is_top()


class TestEnumerate:
    def test_finite_values(self, solver: SmtSolver) -> None:
        x = sym("x")
        formula = ps.And(ps.GT(x, ps.Int(0)), ps.LT(x, ps.Int(3)))
        domains = enumerate_domains(solver, formula, [x])
        assert not isinstance(domains, Bottom)
        (d,) = domains
        assert isinstance(d, AbstractIntDomain) and d.domain == {1, 2}

    def test_greedy_example(self, solver: SmtSolver) -> None:
        x, y = sym("x"), sym("y")
        formula = ps.And(ps.GT(x, ps.Int(0)), ps.GT(y, ps.Int(0)))
        domains = enumerate_domains(solver, formula, [x, y])
        assert implied(formula, [x, y], domains)
        assert not isinstance(domains, Bottom)
        for d in domains:
            assert isinstance(d, AbstractIntDomain) and d.maximum() is None and (d.minimum() or 0) >= 1

    def test_constant_and_bool(self, solver: SmtSolver) -> None:
        x, b = sym("x"), sym("b1")
        formula = ps.And(b, eq(x, 5))
        domains = enumerate_domains(solver, formula, [x, b])
        assert not isinstance(domains, Bottom)
        dx, db = domains
        assert isinstance(dx, AbstractIntDomain) and dx.domain == {5}
        assert db.to_smt(b) == b

    def test_unsat_is_bottom(self, solver: SmtSolver) -> None:
        x = sym("x")
        assert isinstance(enumerate_domains(solver, ps.And(eq(x, 1), eq(x, 2)), [x]), Bottom)

    def test_symbol_not_in_formula_is_top(self, solver: SmtSolver) -> None:
        x, y = sym("x"), sym("y")
        domains = enumerate_domains(solver, eq(x, 1), [x, y])
        assert not isinstance(domains, Bottom)
        assert domains[1].is_top()

    def test_solver_left_empty(self, solver: SmtSolver) -> None:
        x = sym("x")
        enumerate_domains(solver, eq(x, 1), [x])
        solver.add_assertion(eq(x, 2))
        assert solver.solve()


class TestEngine:
    def test_leaf(self, solver: SmtSolver) -> None:
        x = sym("x")
        leaf = FakeLabel("leaf", ["x"], [ps.GT(x, ps.Int(0)), ps.LT(x, ps.Int(3))])
        result = MustDomainEngine(tree([], [leaf], [leaf]), True, solver).result(leaf)
        assert not isinstance(result, Bottom)
        (d,) = result
        assert isinstance(d, AbstractIntDomain) and d.domain == {1, 2}

    def test_up_through_edge(self, solver: SmtSolver) -> None:
        c = FakeLabel("c", ["x"], [ps.GT(sym("x"), ps.Int(0)), ps.LT(sym("x"), ps.Int(3))])
        r = FakeLabel("r", ["a", "b"], [eq(sym("b"), 7)], links={("c", 0): [("a", "x")]})
        result = MustDomainEngine(tree([(r, c, 0)], [r], [c]), True, solver).result(r)
        assert not isinstance(result, Bottom)
        da, db = result
        assert isinstance(da, AbstractIntDomain) and da.domain == {1, 2}
        assert isinstance(db, AbstractIntDomain) and db.domain == {7}

    def test_join_over_alternatives(self, solver: SmtSolver) -> None:
        c1 = FakeLabel("c1", ["x"], [eq(sym("x"), 1)])
        c2 = FakeLabel("c2", ["x"], [eq(sym("x"), 2)])
        r = FakeLabel("r", ["a"], [], links={("c1", 0): [("a", "x")], ("c2", 0): [("a", "x")]})
        result = MustDomainEngine(tree([(r, c1, 0), (r, c2, 0)], [r], [c1, c2]), True, solver).result(r)
        assert not isinstance(result, Bottom)
        (da,) = result
        assert isinstance(da, AbstractIntDomain) and da.domain == {1, 2}

    def test_up_is_cached(self, solver: SmtSolver) -> None:
        c = FakeLabel("c", ["x"], [eq(sym("x"), 3)])
        r = FakeLabel("r", ["a"], [], links={("c", 0): [("a", "x")]})
        engine = MustDomainEngine(tree([(r, c, 0)], [r], [c]), False, solver)
        facts = engine.label_facts(c)
        assert not isinstance(facts, Bottom)
        e = Edge[ConstrTLab](r, c, 0)
        first = engine._up(e, facts)  # pyright: ignore[reportPrivateUsage]
        queries = engine.stats.queries
        assert engine._up(e, tuple(d.copy() for d in facts)) is first  # pyright: ignore[reportPrivateUsage]
        assert engine.stats.queries == queries and engine.cache_hits == 1

    def test_outputs_are_refined(self, solver: SmtSolver) -> None:
        x, y = sym("x"), sym("y")
        leaf = FakeLabel("leaf", ["x", "y"], [eq(x, 4)])
        (new,) = MustDomainEngine(tree([], [leaf], [leaf]), True, solver).outputs().labels
        assert isinstance(new, RefinedConstrTLab)
        assert new.args() == [x, y]
        assert eq(x, 4) in new.constraints()
        assert x in new.refinements and y not in new.refinements  # y is top


class TestDifferences:
    def test_pairs_in_one_atom(self) -> None:
        x, y, z = sym("x"), sym("y"), sym("z")
        cons = [ps.LE(x, ps.Plus(y, ps.Int(1))), ps.GT(z, ps.Int(0))]
        assert difference_pairs(cons, [x, y, z]) == [(x, y)]

    def test_quantified_symbol_stands_for_its_argument(self) -> None:
        x, y, h = sym("x"), sym("y"), sym("h")
        assert difference_pairs([eq(h, y), ps.LT(x, h)], [x, y]) == [(x, y)]

    def test_plain_equality_is_skipped(self) -> None:
        x, y = sym("x"), sym("y")
        assert difference_pairs([eq(x, y)], [x, y]) == []

    def test_bool_arguments_are_ignored(self) -> None:
        x, b = sym("x"), sym("b1")
        assert difference_pairs([ps.Iff(b, ps.GT(x, ps.Int(0)))], [x, b]) == []

    def test_engine_refines_the_difference(self, solver: SmtSolver) -> None:
        x, y = sym("x"), sym("y")
        leaf = FakeLabel("leaf", ["x", "y"], [ps.GT(x, ps.Int(0)), eq(y, ps.Plus(x, ps.Int(1)))])
        engine = MustDomainEngine(tree([], [leaf], [leaf]), False, solver, differences=True)
        diff = ps.Minus(x, y)
        assert engine.terms(leaf) == [x, y, diff]
        (new,) = engine.outputs().labels
        assert isinstance(new, RefinedConstrTLab)
        assert new.refinements[diff] == eq(diff, -1)
        assert x in new.refinements and y in new.refinements  # x >= 1, y >= 2
