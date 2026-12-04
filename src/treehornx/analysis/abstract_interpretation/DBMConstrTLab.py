"""The result of the order must analysis (`MustDBMEngine`) on a label: the order relations `x ≤ y`, `x < y` between
its arguments that hold in every derivation.

The relations are asserted in the constraints of the label (a reduced set, `order.reduced`: one chain per class of
equal arguments and the transitive reduction of the rest). In every constraint of the label, of its edges and of its
error flag, the atoms `x ≤ y`, `x < y`, `x = y` that the relations decide are replaced by their value (`order.decide`)
and the formula is simplified: for example `e <-> e1 | ... | not psi` loses the disjunct `not psi` when the relations
give `psi`. The edges read the relations of the parent (role `Parent()`) and of the child (role `Slot(j)`), which the
predicates of both nodes assert."""

from __future__ import annotations

from functools import cached_property
from typing import Iterable

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from typing_extensions import override

import treehornx.analysis.abstract_interpretation.order as od
from treehornx.analysis.abstract_interpretation.order import STRICT, Order
from treehornx.analysis.commons import non_trivial_conjuncts
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Role, Slot, with_role


def decide_atoms(expr: FNode, order: Order[FNode]) -> FNode:
    """`expr` with the atoms decided by `order` replaced by their value."""
    values = {a: ps.Bool(v) for a in expr.get_atoms() if (v := od.decide(a, order)) is not None}
    return expr.substitute(values) if values else expr


def decided(constraints: Iterable[FNode], order: Order[FNode]) -> list[FNode]:
    """`constraints` with the atoms decided by `order` replaced by their value, simplified (`non_trivial_conjuncts`)."""
    return non_trivial_conjuncts(decide_atoms(c, order) for c in constraints)


class DBMConstrTLab(ConstrTLab):
    def __init__(self, label: ConstrTLab, order: Order[FNode]) -> None:
        """`order`: the closed order relations between the arguments of `label` (no role) that hold in every
        derivation of it."""
        super().__init__(label.tlab, label.builder)
        self.label = label
        self.order: Order[FNode] = order

    @override
    def key(self) -> tuple[object, ...]:
        return (self.label, self.order)

    def order_of(self, role: Role | None) -> Order[FNode]:
        return od.transform(self.order, lambda s: with_role(s, role)) if role is not None else self.order

    @cached_property
    def _position(self) -> dict[FNode, int]:
        return {s: i for i, s in enumerate(self._args)}

    @cached_property
    def facts(self) -> tuple[FNode, ...]:
        """The relations asserted in the constraints (no role)."""
        return tuple(
            ps.LT(x, y) if w == STRICT else ps.LE(x, y)
            for x, y, w in od.reduced(self.order, self._position.__getitem__)
        )

    @cached_property
    def _symbols(self) -> tuple[FNode, ...]:
        return tuple(self.label.symbols())

    @cached_property
    def _args(self) -> tuple[FNode, ...]:
        return tuple(self.label.args())

    @override
    def symbols(self, role: Role | None = None) -> list[FNode]:
        return self.label.symbols(role)

    @override
    def args(self, role: Role | None = None) -> list[FNode]:
        return self.label.args(role)

    @override
    def constraints(self, role: Role | None = None) -> list[FNode]:
        facts = [f.substitute({s: with_role(s, role) for s in f.get_free_variables()}) for f in self.facts]
        return [*decided(self.label.constraints(role), self.order_of(role)), *facts]

    def _edge_order(self, child: DBMConstrTLab, j: int) -> Order[FNode]:
        return frozendict({**self.order_of(Parent()), **child.order_of(Slot(j))})

    @override
    def consistency(self, child: ConstrTLab, j: int) -> list[FNode]:
        assert isinstance(child, DBMConstrTLab), "parent and child built by different phases"
        return decided(self.label.consistency(child.label, j), self._edge_order(child, j))

    @override
    def error_constraints(self, n: int, role: Role | None = None) -> list[FNode]:
        return decided(self.label.error_constraints(n, role), self.order_of(role))

    @override
    def edge_error(self, child: ConstrTLab, j: int) -> list[FNode]:
        assert isinstance(child, DBMConstrTLab), "parent and child built by different phases"
        return decided(self.label.edge_error(child.label, j), self._edge_order(child, j))

    @override
    def rename(self, expr: FNode, role: Role | None = None) -> FNode:
        return decide_atoms(self.label.rename(expr, role), self.order_of(role)).simplify()
