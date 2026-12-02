"""Must analysis of the equalities between variables (`var = var`) on `MustEngine`.

A fact of a state is a `networkx.utils.UnionFind` (`treehornx.utils.union_find`) on the positions of its arguments:
`i` is `lab.args()[i]`, and two positions in one class hold equal values. The engine's `meet` (conjunction) is
`union_find.join` (the union of the classes), the engine's `join` (common facts) is `union_find.meet` (two positions
stay together only when every alternative does): the module names the operations by the order on facts, the engine
by the order on concrete states. A conjunction of equalities between variables is always satisfiable, so `meet` never
returns `BOTTOM`.

The facts of a label are the `var = var` conjuncts of its constraints, its quantified symbols included, restricted to
its arguments. The facts of an edge are those of its consistency constraints on one numbering of the symbols of the
parent and the child: the arguments of the parent are `0 … n-1`, the arguments of the child `n … n+m-1`, and the other
symbols of the constraints come after them. `up` moves the child's facts to `n … n+m-1`, meets them with the edge and
keeps `0 … n-1`; `down` meets the parent's facts with the edge, keeps `n … n+m-1` and moves them back to `0 … m-1`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from typing import TYPE_CHECKING, Callable, Iterable

from pysmt.fnode import FNode
from pysmt.rewritings import conjunctive_partition
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.EqConstrTLab import EqConstrTLab
from treehornx.analysis.abstract_interpretation.MustEngine import Bottom, MustEngine
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Slot
from treehornx.symbolic_tree import Edge
from treehornx.utils import union_find as uf
from treehornx.utils.union_find import UnionFind


if TYPE_CHECKING:
    PosUnionFind = UnionFind[int]
else:  # nx.utils.UnionFind is not subscriptable at runtime
    PosUnionFind = UnionFind


def var_equalities(constraints: Iterable[FNode]) -> list[tuple[FNode, FNode]]:
    """The `var = var` conjuncts of `constraints`."""
    pairs: list[tuple[FNode, FNode]] = []
    for constraint in constraints:
        for c in conjunctive_partition(constraint):
            if c.is_equals() or c.is_iff():
                a, b = c.args()
                if a.is_symbol() and b.is_symbol():
                    pairs.append((a, b))
    return pairs


def numbering(symbols: Iterable[FNode]) -> Callable[[FNode], int]:
    """The number of a symbol: the i-th of `symbols` is `i`, every other symbol gets a new number after them (the same
    one at each call)."""
    number = {s: i for i, s in enumerate(symbols)}
    fresh = count(max(number.values(), default=-1) + 1)

    def of(s: FNode) -> int:
        if s not in number:
            number[s] = next(fresh)
        return number[s]

    return of


def number_equalities(constraints: Iterable[FNode], symbols: Iterable[FNode]) -> UnionFind[int]:
    """The `var = var` conjuncts of `constraints` on the numbers of `numbering(symbols)`."""
    of = numbering(symbols)
    return uf.of((of(a), of(b)) for a, b in var_equalities(constraints))


@dataclass
class MustEqualityEngine(MustEngine[PosUnionFind]):
    _label_cache: dict[ConstrTLab, PosUnionFind] = field(init=False, default_factory=dict[ConstrTLab, PosUnionFind])
    _edge_cache: dict[Edge[ConstrTLab], PosUnionFind] = field(
        init=False, default_factory=dict[Edge[ConstrTLab], PosUnionFind]
    )

    @override
    def meet(self, *ds: UnionFind[int]) -> UnionFind[int] | Bottom:
        return uf.join(*ds)

    @override
    def join(self, *ds: UnionFind[int]) -> UnionFind[int]:
        return uf.meet(*ds)

    @override
    def equal(self, a: UnionFind[int], b: UnionFind[int]) -> bool:
        return uf.equal(a, b)

    @override
    def label_facts(self, lab: ConstrTLab) -> UnionFind[int]:
        if lab not in self._label_cache:
            args = lab.args()
            self._label_cache[lab] = uf.restrict(number_equalities(lab.constraints(), args), range(len(args)))
        return self._label_cache[lab]

    def edge_facts(self, e: Edge[ConstrTLab]) -> UnionFind[int]:
        """The facts of the consistency constraints of `e`: the parent's arguments are `0 … n-1`, the child's
        `n … n+m-1`."""
        if e not in self._edge_cache:
            symbols = [*e.parent.args(Parent()), *e.child.args(Slot(e.j))]
            self._edge_cache[e] = number_equalities(ConstrTLab.consistency_constraints(e.parent, e.child, e.j), symbols)
        return self._edge_cache[e]

    @override
    def up(self, e: Edge[ConstrTLab], child: UnionFind[int]) -> UnionFind[int]:
        n = len(e.parent.args())
        met = uf.join(self.edge_facts(e), uf.transform(child, lambda i: i + n))
        return uf.restrict(met, range(n))

    @override
    def down(self, e: Edge[ConstrTLab], parent: UnionFind[int]) -> UnionFind[int]:
        n = len(e.parent.args())
        m = len(e.child.args())
        met = uf.join(self.edge_facts(e), parent)
        return uf.transform(uf.restrict(met, range(n, n + m)), lambda i: i - n)

    @override
    def apply(self, s: ConstrTLab, d: UnionFind[int]) -> ConstrTLab:
        args = s.args()
        return EqConstrTLab(s, [{args[i] for i in cls} for cls in uf.partition(d)])

    @override
    def no_facts(self) -> UnionFind[int]:
        return uf.of(())
