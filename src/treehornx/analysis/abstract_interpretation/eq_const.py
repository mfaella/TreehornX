"""Facts of equalities and constants, and the substitution that applies them.

An `EqConstFacts[V]` holds the equalities between variables (`eqs`, a `treehornx.utils.union_find.UnionFind`) and the
constants of the variables (`consts`). It is closed: when a variable of a class has a constant, every variable of the
class has it. Its variables are the symbols of a formula (`conjunct_facts`, `with_positions`).

A `PositionFacts` holds the same facts on the positions of the arguments of a predicate, in a canonical form
(`reps`, `values`), so that equal facts are equal tuples (`at_positions`, `formulas`, `PositionFacts.join`).

`representatives` turns classes and constants into a substitution: every symbol of a class with a constant becomes
the constant, every other symbol of a class becomes the representative of the class.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Generic, Hashable, Iterable, Sequence, TypeVar, cast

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


@dataclass(frozen=True)
class PositionFacts:
    """Facts on the positions 0 .. n-1 of the arguments of a predicate, in canonical form: `reps[i]` is the smallest
    position of the class of i, `values[i]` the constant of i (the same on its class) or None. Two positions with the
    same constant are in one class, so equal facts have equal tuples (value equality and hash of the dataclass)."""

    reps: tuple[int, ...]
    values: tuple[FNode | None, ...]

    @staticmethod
    def of_keys(keys: Sequence[Hashable | None], values: Sequence[FNode | None]) -> PositionFacts:
        """The facts where two positions are in one class when they have the same key (None: a class of its own)
        and the position i has the constant `values[i]` (the same for one key)."""
        first: dict[Hashable, int] = {}
        reps = tuple(i if key is None else first.setdefault(key, i) for i, key in enumerate(keys))
        return PositionFacts(reps, tuple(values))

    @staticmethod
    def make(n: int, consts: Iterable[tuple[int, FNode]], pairs: Iterable[tuple[int, int]]) -> PositionFacts | Bottom:
        """The canonical facts of the constants `consts` and the equalities `pairs` on n positions; `BOTTOM` when two
        constants meet in one class."""
        eqs = uf.of(pairs)
        facts = EqConstFacts.make(consts, eqs)
        if isinstance(facts, Bottom):
            return BOTTOM
        values = [facts.consts.get(i) for i in range(n)]
        keys = [(True, c) if c is not None else (False, uf.root(eqs, i)) for i, c in enumerate(values)]
        return PositionFacts.of_keys(keys, values)

    @staticmethod
    def join(*facts: PositionFacts) -> PositionFacts:
        """The facts common to all of `facts`: two positions in one class in every input, a constant given by every
        input."""
        first = facts[0]
        values = [v if all(f.values[i] is v for f in facts) else None for i, v in enumerate(first.values)]
        keys = [tuple(f.reps[i] for f in facts) for i in range(len(first.reps))]
        return PositionFacts.of_keys(keys, values)

    @property
    def classes(self) -> frozenset[frozenset[int]]:
        """The classes with at least two positions."""
        groups: dict[int, set[int]] = {}
        for i, r in enumerate(self.reps):
            groups.setdefault(r, set()).add(i)
        return frozenset(frozenset(g) for g in groups.values() if len(g) > 1)

    @property
    def consts(self) -> dict[int, FNode]:
        """position → its constant."""
        return {i: v for i, v in enumerate(self.values) if v is not None}


def at_positions(facts: EqConstFacts[FNode], terms: Sequence[FNode]) -> PositionFacts:
    """The facts of `facts` on the positions of `terms`: the position i has the constant of `terms[i]` (a constant,
    or a symbol with a constant); two positions are in one class when their terms are in one class or have the same
    constant. A compound term gives no fact."""
    values: list[FNode | None] = []
    keys: list[Hashable | None] = []
    for t in terms:
        if t.is_constant():
            c: FNode | None = t
        elif t.is_symbol():
            c = facts.consts.get(t)
        else:
            values.append(None)
            keys.append(None)
            continue
        values.append(c)
        keys.append((True, c) if c is not None else (False, uf.root(facts.eqs, t)))
    return PositionFacts.of_keys(keys, values)


def formulas(facts: PositionFacts, terms: Sequence[FNode]) -> list[FNode]:
    """The facts on positions as formulas on `terms` (`terms[i]` at the position i): each position equal to the
    representative of its class, and the constant of each representative."""
    result: list[FNode] = []
    for i, (r, v) in enumerate(zip(facts.reps, facts.values)):
        if r != i:
            result.append(ps.EqualsOrIff(terms[r], terms[i]))
        elif v is not None:
            result.append(ps.EqualsOrIff(terms[i], v))
    return result


def with_positions(
    base: EqConstFacts[FNode], additions: Iterable[tuple[PositionFacts, Sequence[FNode]]]
) -> EqConstFacts[FNode] | Bottom:
    """The facts of `base` and of every position facts on its terms: the facts that `conjunct_facts` gives on the
    formulas of `base` and `formulas(f, terms)`, without building the formulas. `BOTTOM` when two constants meet."""
    eqs = base.eqs.copy()
    consts: list[tuple[FNode, FNode]] = list(base.consts.items())

    def equal(a: FNode, b: FNode) -> bool:
        """Adds `a = b`; False when the two terms are different constants."""
        if a.is_symbol():
            if b.is_symbol():
                eqs.union(a, b)
            elif b.is_constant():
                consts.append((a, b))
        elif a.is_constant():
            if b.is_symbol():
                consts.append((b, a))
            elif b.is_constant():
                return a is b
        return True

    for f, terms in additions:
        for i, (r, v) in enumerate(zip(f.reps, f.values)):
            if r != i:
                if not equal(terms[r], terms[i]):
                    return BOTTOM
            elif v is not None and not equal(terms[i], v):
                return BOTTOM
    return EqConstFacts.make(consts, eqs)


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
