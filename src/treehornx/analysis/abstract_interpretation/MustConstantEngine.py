"""Must analysis of the constants (`var = const`) on `MustEngine`.

A fact is a `ConstFacts`: the dictionary `consts` (variable → constant) and the equalities `eqs` between variables (a
`networkx.utils.UnionFind`, `treehornx.utils.union_find`).
The equalities are needed to move a constant from one variable to another (across an edge, `p_x = c0_y`, or inside a
label); the result of the analysis is `consts`.

A `ConstFacts` is closed: when a variable of a class of `eqs` has a constant, every variable of the class has it.
`meet` (conjunction) merges the equalities and the constants, then closes them; two different constants in one class
are a clash, and `meet` returns `BOTTOM`. `join` (common facts) keeps a constant only when every alternative gives the
same one, and the equalities common to all alternatives.

The engine's variables are the positions of the arguments of a state, as in `MustEqualityEngine`: `i` is
`lab.args()[i]`. The facts of a label are the `var = const`, `var = var`, `b` and `not b` (Bool) conjuncts of its
constraints, its quantified symbols included, restricted to its arguments. The facts of an edge are those of its
consistency constraints on one numbering of the parent and the child (`numbering`): the arguments of the parent are
`0 … n-1`, the arguments of the child `n … n+m-1`. `up` and `down` move the facts between the two numberings as in
`MustEqualityEngine`. A label whose own constants clash has no derivation: its facts are `BOTTOM`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import Callable, Generic, Iterable, TypeVar, cast

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.rewritings import conjunctive_partition
from pysmt.typing import BOOL
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.ConstConstrTLab import ConstConstrTLab
from treehornx.analysis.abstract_interpretation.MustEngine import BOTTOM, Bottom, MustEngine
from treehornx.analysis.abstract_interpretation.MustEqualityEngine import numbering, var_equalities
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Slot
from treehornx.symbolic_tree import Edge
from treehornx.utils import union_find as uf
from treehornx.utils.union_find import UnionFind


V = TypeVar("V")
W = TypeVar("W")


def _name(v: object) -> str:
    return v.symbol_name() if isinstance(v, FNode) else str(v)


@dataclass(frozen=True, eq=False)
class ConstFacts(Generic[V]):
    consts: frozendict[V, FNode]
    """variable → its constant."""
    eqs: UnionFind[V]
    """The equalities between variables (to move the constants). Never modified after construction."""

    @staticmethod
    def make(consts: Iterable[tuple[W, FNode]], eqs: UnionFind[W]) -> ConstFacts[W] | Bottom:
        """The closed facts of `consts` and `eqs`; `BOTTOM` when two different constants meet in one class (or on one
        variable)."""
        by_root: dict[W, FNode] = {}
        for v, c in consts:
            old = by_root.setdefault(uf.root(eqs, v), c)
            if old is not c:  # constants are interned: identity is equality
                return BOTTOM
        closed: dict[W, FNode] = {}
        for cls in eqs.to_sets():
            r = uf.root(eqs, next(iter(cls)))
            if r in by_root:
                closed.update((v, by_root[r]) for v in cls)
        # the variables in no class are their own root
        closed.update((v, c) for v, c in by_root.items() if v not in eqs.parents)
        return ConstFacts(frozendict(closed), eqs)

    @staticmethod
    def empty() -> ConstFacts[int]:
        return ConstFacts(frozendict(), UnionFind())

    def restrict(self, keep: Iterable[V]) -> ConstFacts[V]:
        """The facts on the variables of `keep` only (the classes are cut)."""
        kept = set(keep)
        return ConstFacts(frozendict({v: c for v, c in self.consts.items() if v in kept}), uf.restrict(self.eqs, kept))

    def transform(self, f: Callable[[V], W]) -> ConstFacts[W]:
        """Every variable renamed by `f` (injective)."""
        return ConstFacts(frozendict({f(v): c for v, c in self.consts.items()}), uf.transform(self.eqs, f))

    @cached_property
    def _partition(self) -> frozenset[frozenset[V]]:
        return uf.partition(self.eqs)

    @override
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ConstFacts):
            return False
        that = cast("ConstFacts[V]", other)
        return self.consts == that.consts and self._partition == that._partition

    @override
    def __hash__(self) -> int:
        return hash((self.consts, self._partition))

    @override
    def __repr__(self) -> str:
        consts = ", ".join(
            f"{_name(v)}={c.to_smtlib(daggify=False)}"
            for v, c in sorted(self.consts.items(), key=lambda kv: _name(kv[0]))
        )
        classes = ", ".join(sorted("{" + ", ".join(sorted(_name(v) for v in cls)) + "}" for cls in self._partition))
        return f"ConstFacts({{{consts}}}, [{classes}])"


def const_facts(constraints: Iterable[FNode]) -> list[tuple[FNode, FNode]]:
    """The `var = const`, `b` and `not b` conjuncts of `constraints`."""
    result: list[tuple[FNode, FNode]] = []
    for constraint in constraints:
        for c in conjunctive_partition(constraint):
            if c.is_symbol(BOOL):
                result.append((c, ps.TRUE()))
            elif c.is_not() and c.arg(0).is_symbol():
                result.append((c.arg(0), ps.FALSE()))
            elif c.is_equals() or c.is_iff():
                a, b = c.args()
                if a.is_symbol() and b.is_constant():
                    result.append((a, b))
                elif b.is_symbol() and a.is_constant():
                    result.append((b, a))
    return result


def number_facts(constraints: list[FNode], symbols: Iterable[FNode]) -> ConstFacts[int] | Bottom:
    """The constants and the `var = var` conjuncts of `constraints` on the numbers of `numbering(symbols)`."""
    of = numbering(symbols)
    return ConstFacts.make(
        [(of(v), c) for v, c in const_facts(constraints)],
        uf.of((of(a), of(b)) for a, b in var_equalities(constraints)),
    )


@dataclass
class MustConstantEngine(MustEngine[ConstFacts[int]]):
    _label_cache: dict[ConstrTLab, ConstFacts[int] | Bottom] = field(
        init=False, default_factory=dict[ConstrTLab, ConstFacts[int] | Bottom]
    )
    _edge_cache: dict[Edge[ConstrTLab], ConstFacts[int] | Bottom] = field(
        init=False, default_factory=dict[Edge[ConstrTLab], ConstFacts[int] | Bottom]
    )

    @override
    def meet(self, *ds: ConstFacts[int]) -> ConstFacts[int] | Bottom:
        eqs = uf.join(*(d.eqs for d in ds))
        return ConstFacts.make((kv for d in ds for kv in d.consts.items()), eqs)

    @override
    def join(self, *ds: ConstFacts[int]) -> ConstFacts[int]:
        first, rest = ds[0], ds[1:]
        consts = {v: c for v, c in first.consts.items() if all(d.consts.get(v) is c for d in rest)}
        # the inputs are closed, so the common constants and the common equalities are closed too
        return ConstFacts(frozendict(consts), uf.meet(*(d.eqs for d in ds)))

    @override
    def label_facts(self, lab: ConstrTLab) -> ConstFacts[int] | Bottom:
        if lab not in self._label_cache:
            args = lab.args()
            facts = number_facts(lab.constraints(), args)
            self._label_cache[lab] = facts if isinstance(facts, Bottom) else facts.restrict(range(len(args)))
        return self._label_cache[lab]

    def edge_facts(self, e: Edge[ConstrTLab]) -> ConstFacts[int] | Bottom:
        """The facts of the consistency constraints of `e`: the parent's arguments are `0 … n-1`, the child's
        `n … n+m-1`; `BOTTOM` when they clash."""
        if e not in self._edge_cache:
            symbols = [*e.parent.args(Parent()), *e.child.args(Slot(e.j))]
            self._edge_cache[e] = number_facts(ConstrTLab.consistency_constraints(e.parent, e.child, e.j), symbols)
        return self._edge_cache[e]

    @override
    def up(self, e: Edge[ConstrTLab], child: ConstFacts[int]) -> ConstFacts[int] | Bottom:
        n = len(e.parent.args())
        met = self._meet(self.edge_facts(e), child.transform(lambda i: i + n))
        return met if isinstance(met, Bottom) else met.restrict(range(n))

    @override
    def down(self, e: Edge[ConstrTLab], parent: ConstFacts[int]) -> ConstFacts[int] | Bottom:
        n = len(e.parent.args())
        m = len(e.child.args())
        met = self._meet(self.edge_facts(e), parent)
        return met if isinstance(met, Bottom) else met.restrict(range(n, n + m)).transform(lambda i: i - n)

    @override
    def apply(self, s: ConstrTLab, d: ConstFacts[int]) -> ConstrTLab:
        args = s.args()
        return ConstConstrTLab(s, {args[i]: c for i, c in d.consts.items()})

    @override
    def no_facts(self) -> ConstFacts[int]:
        return ConstFacts.empty()
