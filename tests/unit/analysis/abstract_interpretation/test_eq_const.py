"""The facts of equalities and constants (`eq_const.py`): reading formulas, positions, join, incremental facts and
substitution; the union-find of `utils/union_find.py`."""

from __future__ import annotations

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, INT

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.analysis.abstract_interpretation.eq_const import (
    EqConstFacts,
    PositionFacts,
    at_positions,
    conjunct_facts,
    formulas,
    representatives,
    with_positions,
)
from treehornx.utils import union_find as uf
from treehornx.utils.union_find import UnionFind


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


def on_positions(n: int, consts: list[tuple[int, FNode]], pairs: list[tuple[int, int]]) -> PositionFacts:
    result = PositionFacts.make(n, consts, pairs)
    assert isinstance(result, PositionFacts)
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
        pos = on_positions(3, [(2, ps.Int(7))], [(0, 1)])
        assert at_positions(facts(conjunct_facts(formulas(pos, [x, y, z]))), [x, y, z]) == pos

    def test_join_keeps_the_common_facts(self) -> None:
        a = on_positions(4, [(0, ps.Int(1)), (1, ps.Int(1))], [(0, 1), (2, 3)])
        c = on_positions(4, [(0, ps.Int(2)), (1, ps.Int(2))], [(0, 1)])
        joined = PositionFacts.join(a, c)
        assert joined.classes == {frozenset({0, 1})}
        assert not joined.consts

    def test_the_form_is_canonical(self) -> None:
        # positions with the same constant share a class, and the representative is the smallest position
        a = on_positions(4, [(1, ps.Int(5)), (3, ps.Int(5))], [(2, 0)])
        assert a.reps == (0, 1, 0, 1)
        assert a == on_positions(4, [(3, ps.Int(5))], [(3, 1), (0, 2)])
        assert hash(a) == hash(on_positions(4, [(3, ps.Int(5))], [(3, 1), (0, 2)]))
        assert PositionFacts.make(2, [(0, ps.Int(1)), (1, ps.Int(2))], [(0, 1)]) is BOTTOM

    def test_with_positions_is_conjunct_facts_of_the_formulas(self) -> None:
        x, y, z, w, v = i("x"), i("y"), i("z"), i("w"), i("v")
        base_formulas = [ps.Equals(x, y), ps.Equals(w, ps.Int(2))]
        base = facts(conjunct_facts(base_formulas))
        pos = on_positions(3, [(2, ps.Int(2))], [(0, 1)])
        terms = [y, z, v]
        expected = facts(conjunct_facts([*base_formulas, *formulas(pos, terms)]))
        assert with_positions(base, [(pos, terms)]) == expected
        # w and v share a constant, not a class: the classes of EqConstFacts are its unions only
        assert names(expected) == ({frozenset({"x", "y", "z"})}, {"w": 2, "v": 2})

    def test_with_positions_clashes_on_constant_terms(self) -> None:
        pos = on_positions(1, [(0, ps.Int(2))], [])
        assert with_positions(facts(conjunct_facts([])), [(pos, [ps.Int(3)])]) is BOTTOM


def int_uf(pairs: list[tuple[int, int]]) -> UnionFind[int]:
    return uf.of(pairs)


class TestUnionFind:
    OUTSIDE = 9
    """An element in no class."""

    def test_classes_meet_and_join(self) -> None:
        a = int_uf([(1, 2), (2, 3), (5, 6)])
        assert uf.partition(a) == {frozenset({1, 2, 3}), frozenset({5, 6})}
        assert uf.root(a, 3) == uf.root(a, 1)
        assert uf.root(a, self.OUTSIDE) == self.OUTSIDE and self.OUTSIDE not in a.parents
        c = int_uf([(1, 2), (3, 5)])
        assert uf.partition(uf.meet(a, c)) == {frozenset({1, 2})}
        assert uf.partition(uf.join(a, c)) == {frozenset({1, 2, 3, 5, 6})}

    def test_copy_is_independent(self) -> None:
        a = int_uf([(1, 2)])
        c = a.copy()
        c.union(2, 3)
        assert uf.partition(a) == {frozenset({1, 2})}
        assert uf.partition(c) == {frozenset({1, 2, 3})}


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
