"""The facts of equalities and constants (`eq_const.py`): reading formulas, positions, join and substitution."""

from __future__ import annotations

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, INT

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.analysis.abstract_interpretation.eq_const import (
    EqConstFacts,
    at_positions,
    conjunct_facts,
    formulas,
    representatives,
)
from treehornx.utils import union_find as uf


def i(name: str) -> FNode:
    return ps.Symbol(f"eqc_{name}", INT)


def b(name: str) -> FNode:
    return ps.Symbol(f"eqc_{name}", BOOL)


def names(f: EqConstFacts[FNode]) -> tuple[set[frozenset[str]], dict[str, int | bool]]:
    classes = {frozenset(s.symbol_name()[4:] for s in cls) for cls in f.classes}
    consts = {s.symbol_name()[4:]: c.constant_value() for s, c in f.consts.items()}
    return classes, consts


def facts(f: EqConstFacts[FNode] | Bottom) -> EqConstFacts[FNode]:
    assert isinstance(f, EqConstFacts)
    return f


def on_positions(consts: list[tuple[int, FNode]], pairs: list[tuple[int, int]]) -> EqConstFacts[int]:
    result = EqConstFacts[int].make(consts, uf.of(pairs))
    assert isinstance(result, EqConstFacts)
    return result


class TestConjunctFacts:
    def test_equalities_and_constants_close_over_the_classes(self) -> None:
        x, y, z = i("x"), i("y"), i("z")
        f = facts(conjunct_facts([ps.And(ps.Equals(x, y), ps.Equals(y, ps.Int(3))), ps.LT(z, x)]))
        assert names(f) == ({frozenset({"x", "y"})}, {"x": 3, "y": 3})

    def test_bool_literals_and_iff(self) -> None:
        p, q, r = b("p"), b("q"), b("r")
        f = facts(conjunct_facts([p, ps.Not(q), ps.Iff(r, p)]))
        assert names(f) == ({frozenset({"p", "r"})}, {"p": True, "q": False, "r": True})

    def test_two_constants_in_one_class_clash(self) -> None:
        x, y = i("x"), i("y")
        assert conjunct_facts([ps.Equals(x, ps.Int(3)), ps.Equals(y, ps.Int(4)), ps.Equals(x, y)]) is BOTTOM

    def test_false_conjuncts_clash(self) -> None:
        assert conjunct_facts([ps.FALSE()]) is BOTTOM
        assert conjunct_facts([ps.Equals(ps.Int(3), ps.Int(4))]) is BOTTOM


class TestPositions:
    def test_positions_share_a_class_or_a_constant(self) -> None:
        x, y, z, w = i("x"), i("y"), i("z"), i("w")
        f = facts(conjunct_facts([ps.Equals(x, y), ps.Equals(z, ps.Int(5))]))
        pos = at_positions(f, [x, z, y, ps.Int(5), w])
        assert pos.classes == {frozenset({0, 2}), frozenset({1, 3})}
        assert {k: c.constant_value() for k, c in pos.consts.items()} == {1: 5, 3: 5}

    def test_formulas_give_back_the_facts(self) -> None:
        x, y, z = i("x"), i("y"), i("z")
        pos = on_positions([(2, ps.Int(7))], [(0, 1)])
        assert at_positions(facts(conjunct_facts(formulas(pos, [x, y, z]))), [x, y, z]) == pos

    def test_join_keeps_the_common_facts(self) -> None:
        a = on_positions([(0, ps.Int(1)), (1, ps.Int(1))], [(0, 1), (2, 3)])
        c = on_positions([(0, ps.Int(2)), (1, ps.Int(2))], [(0, 1)])
        joined = EqConstFacts.join(a, c)
        assert joined.classes == {frozenset({0, 1})}
        assert not joined.consts


class TestRepresentatives:
    def test_first_in_order_then_by_name(self) -> None:
        x, y, z, u, v = i("x"), i("y"), i("z"), i("u"), i("v")
        mapping = representatives([{x, y, z}, {u, v}], [], [z, y])
        assert mapping == {x: z, y: z, v: u}

    def test_constants_replace_the_whole_class(self) -> None:
        x, y, z = i("x"), i("y"), i("z")
        mapping = representatives([{x, y}], [(y, ps.Int(4)), (z, ps.Int(0))], [x])
        assert mapping == {x: ps.Int(4), y: ps.Int(4), z: ps.Int(0)}

    def test_two_constants_clash(self) -> None:
        x, y = i("x"), i("y")
        assert representatives([{x, y}], [(x, ps.Int(1)), (y, ps.Int(2))], []) is BOTTOM
