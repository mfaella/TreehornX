"""Must analysis of the order relations `x ≤ y` and `x < y` between Int variables (a DBM with the bounds 0 and -1,
`order.py`) on `MustEngine`.

A fact of a state is a closed `Order[int]` on the positions of its arguments (`i` is `lab.args()[i]`), as in
`MustEqualityEngine`. `meet` (conjunction) is the closure of the union of the bounds, `BOTTOM` when they contradict
(`x < y` and `y ≤ x`); `join` (common facts) keeps the pairs bounded in every alternative, with the weakest bound.
There are finitely many pairs and two bounds, so the fixpoint terminates.

The facts of a label are the order relations among the top-level conjuncts of its constraints (`x ≤ y`, `x < y`,
`x = y` on Int symbols and their negations: the guards of the branches, the bst order of the precondition), its
quantified symbols included, closed and restricted to its arguments. The facts of an edge are those of its
consistency constraints on the numbering of `MustEqualityEngine.edge_facts`. `up` and `down` move the facts between
the two numberings as in `MustEqualityEngine`. The conjuncts that are not order relations (sums, `ite`, `max`,
disjunctions) give no fact.

`apply` gives a `DBMConstrTLab`: the facts are asserted in the constraints of the label, and the atoms they decide
are replaced by their value, so a disjunct `not psi` of an error flag whose `psi` holds is removed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from frozendict import frozendict
from pysmt.fnode import FNode
from typing_extensions import override

import treehornx.analysis.abstract_interpretation.order as od
from treehornx.analysis.abstract_interpretation.DBMConstrTLab import DBMConstrTLab
from treehornx.analysis.abstract_interpretation.MustEngine import BOTTOM, Bottom, MustEngine
from treehornx.analysis.abstract_interpretation.MustEqualityEngine import numbering
from treehornx.analysis.abstract_interpretation.order import Order
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Slot
from treehornx.symbolic_tree import Edge


def number_order(constraints: Iterable[FNode], symbols: Iterable[FNode]) -> Order[int] | Bottom:
    """The closed order relations of `constraints` on the numbers of `numbering(symbols)`."""
    of = numbering(symbols)
    return od.close((of(x), of(y), w) for x, y, w in od.formula_bounds(constraints))


@dataclass
class MustDBMEngine(MustEngine[Order[int]]):
    _label_cache: dict[ConstrTLab, Order[int] | Bottom] = field(
        init=False, default_factory=dict[ConstrTLab, "Order[int] | Bottom"]
    )
    _edge_cache: dict[Edge[ConstrTLab], Order[int] | Bottom] = field(
        init=False, default_factory=dict[Edge[ConstrTLab], "Order[int] | Bottom"]
    )

    @override
    def meet(self, *ds: Order[int]) -> Order[int] | Bottom:
        return od.meet(*ds)

    @override
    def join(self, *ds: Order[int]) -> Order[int]:
        return od.join(*ds)

    @override
    def label_facts(self, lab: ConstrTLab) -> Order[int] | Bottom:
        if lab not in self._label_cache:
            args = lab.args()
            facts = number_order(lab.constraints(), args)
            self._label_cache[lab] = facts if isinstance(facts, Bottom) else od.restrict(facts, range(len(args)))
        return self._label_cache[lab]

    def edge_facts(self, e: Edge[ConstrTLab]) -> Order[int] | Bottom:
        """The facts of the consistency constraints of `e`: the parent's arguments are `0 … n-1`, the child's
        `n … n+m-1`; `BOTTOM` when they contradict."""
        if e not in self._edge_cache:
            symbols = [*e.parent.args(Parent()), *e.child.args(Slot(e.j))]
            self._edge_cache[e] = number_order(ConstrTLab.consistency_constraints(e.parent, e.child, e.j), symbols)
        return self._edge_cache[e]

    @override
    def up(self, e: Edge[ConstrTLab], child: Order[int]) -> Order[int] | Bottom:
        n = len(e.parent.args())
        edge = self.edge_facts(e)
        if isinstance(edge, Bottom):
            return BOTTOM
        met = od.meet(edge, od.transform(child, lambda i: i + n))
        return met if isinstance(met, Bottom) else od.restrict(met, range(n))

    @override
    def down(self, e: Edge[ConstrTLab], parent: Order[int]) -> Order[int] | Bottom:
        n = len(e.parent.args())
        m = len(e.child.args())
        edge = self.edge_facts(e)
        if isinstance(edge, Bottom):
            return BOTTOM
        met = od.meet(edge, parent)
        return met if isinstance(met, Bottom) else od.transform(od.restrict(met, range(n, n + m)), lambda i: i - n)

    @override
    def apply(self, s: ConstrTLab, d: Order[int]) -> ConstrTLab:
        return DBMConstrTLab(s, od.transform(d, s.args().__getitem__))

    @override
    def no_facts(self) -> Order[int]:
        return frozendict()
