"""Facts of equalities and constants, and the substitution that applies them.

An `EqConstFacts[V]` holds the equalities between variables (`eqs`, a `networkx.utils.UnionFind`,
`treehornx.utils.union_find`) and the constants of the variables (`consts`). It is closed: when a variable of a class
has a constant, every variable of the class has it. The variables are symbols (`FNode`) for the facts of a formula
(`conjunct_facts`), or the positions of the arguments of a predicate (`at_positions`, `formulas`).

`representatives` turns classes and constants into a substitution: every symbol of a class with a constant becomes
the constant, every other symbol of a class becomes the representative of the class.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Generic, Iterable, Sequence, TypeVar, cast

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.rewritings import conjunctive_partition
from pysmt.typing import BOOL
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.utils import union_find as uf
from treehornx.utils.union_find import UnionFind


V = TypeVar("V")
W = TypeVar("W")


def _name(v: object) -> str:
    return v.symbol_name() if isinstance(v, FNode) else str(v)


@dataclass(frozen=True, eq=False)
class EqConstFacts(Generic[V]):
    consts: frozendict[V, FNode]
    """variable → its constant."""
    eqs: UnionFind[V]
    """The equalities between variables. Never modified after construction."""

    @staticmethod
    def make(consts: Iterable[tuple[W, FNode]], eqs: UnionFind[W]) -> EqConstFacts[W] | Bottom:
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
        return EqConstFacts(frozendict(closed), eqs)

    @staticmethod
    def join(*facts: EqConstFacts[W]) -> EqConstFacts[W]:
        """The facts common to all of `facts`: a constant given by all with the same value, the common equalities.
        The inputs are closed, so the result is closed too."""
        first, rest = facts[0], facts[1:]
        consts = {v: c for v, c in first.consts.items() if all(f.consts.get(v) is c for f in rest)}
        return EqConstFacts(frozendict(consts), uf.meet(*(f.eqs for f in facts)))

    @cached_property
    def classes(self) -> frozenset[frozenset[V]]:
        """The classes with at least two variables."""
        return uf.partition(self.eqs)

    @override
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, EqConstFacts):
            return False
        that = cast("EqConstFacts[V]", other)
        return self.consts == that.consts and self.classes == that.classes

    @override
    def __hash__(self) -> int:
        return hash((self.consts, self.classes))

    @override
    def __repr__(self) -> str:
        consts = ", ".join(
            f"{_name(v)}={c.to_smtlib(daggify=False)}"
            for v, c in sorted(self.consts.items(), key=lambda kv: _name(kv[0]))
        )
        classes = ", ".join(sorted("{" + ", ".join(sorted(_name(v) for v in cls)) + "}" for cls in self.classes))
        return f"EqConstFacts({{{consts}}}, [{classes}])"


def conjunct_facts(constraints: Iterable[FNode]) -> EqConstFacts[FNode] | Bottom:
    """The facts of the conjuncts of `constraints`: `x = y` (Int or Bool), `x = c`, `b` and `not b`. The other
    conjuncts give no fact. `BOTTOM` when a conjunct is false (`false`, two different constants) or two constants
    meet in one class."""
    consts: list[tuple[FNode, FNode]] = []
    pairs: list[tuple[FNode, FNode]] = []
    for constraint in constraints:
        for c in conjunctive_partition(constraint):
            if c.is_false():
                return BOTTOM
            if c.is_symbol(BOOL):
                consts.append((c, ps.TRUE()))
            elif c.is_not() and c.arg(0).is_symbol():
                consts.append((c.arg(0), ps.FALSE()))
            elif c.is_equals() or c.is_iff():
                a, b = c.args()
                if a.is_symbol() and b.is_symbol():
                    pairs.append((a, b))
                elif a.is_symbol() and b.is_constant():
                    consts.append((a, b))
                elif b.is_symbol() and a.is_constant():
                    consts.append((b, a))
                elif a.is_constant() and b.is_constant() and a is not b:
                    return BOTTOM
    return EqConstFacts.make(consts, uf.of(pairs))


def at_positions(facts: EqConstFacts[FNode], terms: Sequence[FNode]) -> EqConstFacts[int]:
    """The facts of `facts` on the positions of `terms`: the position i has the constant of `terms[i]` (a constant,
    or a symbol with a constant); two positions are in one class when their terms are in one class or have the same
    constant. A compound term gives no fact."""
    consts: list[tuple[int, FNode]] = []
    pairs: list[tuple[int, int]] = []
    first: dict[tuple[bool, FNode], int] = {}
    for i, t in enumerate(terms):
        if t.is_constant():
            key = (True, t)
        elif t.is_symbol():
            c = facts.consts.get(t)
            key = (True, c) if c is not None else (False, uf.root(facts.eqs, t))
        else:
            continue
        if key[0]:
            consts.append((i, key[1]))
        if key in first:
            pairs.append((first[key], i))
        else:
            first[key] = i
    result = EqConstFacts.make(consts, uf.of(pairs))
    assert not isinstance(result, Bottom), "one constant per class"
    return result


def formulas(facts: EqConstFacts[int], terms: Sequence[FNode]) -> list[FNode]:
    """The facts on positions as formulas on `terms` (`terms[i]` at the position i)."""
    result: list[FNode] = []
    for cls in sorted(sorted(cls) for cls in facts.classes):
        first = terms[cls[0]]
        result += [ps.EqualsOrIff(first, terms[i]) for i in cls[1:]]
    result += [ps.EqualsOrIff(terms[i], c) for i, c in sorted(facts.consts.items())]
    return result


def representatives(
    classes: Iterable[Iterable[FNode]], constants: Iterable[tuple[FNode, FNode]], order: Sequence[FNode]
) -> dict[FNode, FNode] | Bottom:
    """The substitution of the symbols of `classes` and `constants`: a symbol of a class with a constant becomes the
    constant; another symbol of a class becomes the representative of the class, the first symbol of the class in
    `order`, else the first by name (the representative is not a key). `BOTTOM` when two constants meet."""
    eqs: UnionFind[FNode] = UnionFind()
    for cls in classes:
        members = list(cls)
        if members:
            eqs.union(*members)
    facts = EqConstFacts.make(constants, eqs)
    if isinstance(facts, Bottom):
        return BOTTOM
    rank: dict[FNode, int] = {}
    for i, s in enumerate(order):
        rank.setdefault(s, i)
    mapping: dict[FNode, FNode] = dict(facts.consts)
    for cls in facts.eqs.to_sets():
        if len(cls) < 2 or next(iter(cls)) in facts.consts:  # noqa: PLR2004
            continue
        rep = min(cls, key=lambda s: (rank.get(s, len(rank)), s.symbol_name()))
        mapping.update((s, rep) for s in cls if s is not rep)
    return mapping
