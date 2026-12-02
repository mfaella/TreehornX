"""The result of the constant propagation (`MustConstantEngine`) on a label: the symbols equal to a constant in every
derivation leave the arguments and are replaced by the constant in the constraints, which are then simplified (the
constants fold, the conjuncts that become true are dropped: `non_trivial_conjuncts`)."""

from __future__ import annotations

from functools import cached_property
from typing import Mapping

from frozendict import frozendict
from pysmt.fnode import FNode
from typing_extensions import override

from treehornx.analysis.commons import non_trivial_conjuncts
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Role, Slot, with_role


class ConstConstrTLab(ConstrTLab):
    def __init__(self, label: ConstrTLab, consts: Mapping[FNode, FNode]) -> None:
        """`consts`: the symbols of `label` equal to a constant in every derivation of it."""
        super().__init__(label.tlab, label.builder)
        self.label = label
        self.consts: frozendict[FNode, FNode] = frozendict(consts)

    @override
    def key(self) -> tuple[object, ...]:
        return (self.label, self.consts)

    def mapping(self, role: Role | None) -> dict[FNode, FNode]:
        return {with_role(s, role): c for s, c in self.consts.items()}

    @cached_property
    def _symbols(self) -> tuple[FNode, ...]:
        return tuple(s for s in self.label.symbols() if s not in self.consts)

    @cached_property
    def _args(self) -> tuple[FNode, ...]:
        return tuple(s for s in self.label.args() if s not in self.consts)

    @override
    def symbols(self, role: Role | None = None) -> list[FNode]:
        return [with_role(s, role) for s in self._symbols]

    @override
    def args(self, role: Role | None = None) -> list[FNode]:
        return [with_role(s, role) for s in self._args]

    @override
    def constraints(self, role: Role | None = None) -> list[FNode]:
        mapping = self.mapping(role)
        return non_trivial_conjuncts(c.substitute(mapping) for c in self.label.constraints(role))

    @override
    def consistency(self, child: ConstrTLab, j: int) -> list[FNode]:
        assert isinstance(child, ConstConstrTLab), "parent and child built by different phases"
        mapping = {**self.mapping(Parent()), **child.mapping(Slot(j))}
        return non_trivial_conjuncts(c.substitute(mapping) for c in self.label.consistency(child.label, j))

    @override
    def error_constraints(self, n: int, role: Role | None = None) -> list[FNode]:
        mapping = self.mapping(role)
        return non_trivial_conjuncts(c.substitute(mapping) for c in self.label.error_constraints(n, role))

    @override
    def edge_error(self, child: ConstrTLab, j: int) -> list[FNode]:
        assert isinstance(child, ConstConstrTLab), "parent and child built by different phases"
        mapping = {**self.mapping(Parent()), **child.mapping(Slot(j))}
        return non_trivial_conjuncts(c.substitute(mapping) for c in self.label.edge_error(child.label, j))

    @override
    def rename(self, expr: FNode, role: Role | None = None) -> FNode:
        return self.label.rename(expr, role).substitute(self.mapping(role)).simplify()
