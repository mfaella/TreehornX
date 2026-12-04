"""Order relations between Int variables: the facts `x ≤ y` and `x < y`, a DBM whose bounds are only 0 and -1.

An `Order[V]` maps a pair `(x, y)` to the bound `w` of `x - y ≤ w`: `0` is `x ≤ y`, `STRICT` (-1) is `x < y` (on the
integers, `x < y` is `x - y ≤ -1`). A missing pair has no bound. The relations are kept **closed**: every bound that
follows from a path of bounds is in the map, and a path from `x` to `x` with a strict bound is a contradiction
(`BOTTOM`). The sum of two bounds is clamped at `STRICT` (`x < y < z` gives `x < z`, not `x - z ≤ -2`): this loses
the differences, so the facts stay order relations.

`x = y` is `x ≤ y` and `y ≤ x`. The operations never modify their inputs.
"""

from __future__ import annotations

from typing import Callable, Iterable, Iterator, TypeVar

from frozendict import frozendict
from pysmt.fnode import FNode
from pysmt.rewritings import conjunctive_partition
from pysmt.typing import INT

from treehornx.analysis.abstract_interpretation.MustEngine import BOTTOM, Bottom


V = TypeVar("V")
W = TypeVar("W")

STRICT = -1
"""The bound of `x < y`."""
WEAK = 0
"""The bound of `x ≤ y`."""

Order = frozendict[tuple[V, V], int]
"""(x, y) → the bound w of `x - y ≤ w`, closed."""


def plus(a: int, b: int) -> int:
    """The bound of a path of two bounds: strict when one of them is strict."""
    return min(a, b)


def close(bounds: Iterable[tuple[V, V, int]]) -> Order[V] | Bottom:
    """The closure of `bounds` (triples `(x, y, w)`: `x - y ≤ w`); `BOTTOM` when they contradict (`x < x`)."""
    succ: dict[V, dict[V, int]] = {}
    pred: dict[V, dict[V, int]] = {}

    def add(x: V, y: V, w: int) -> bool:
        """Adds `x - y ≤ w`; False when it is a contradiction."""
        if x == y:
            return w >= 0
        old = succ.get(x, {}).get(y)
        if old is None or w < old:
            succ.setdefault(x, {})[y] = w
            pred.setdefault(y, {})[x] = w
        return True

    for x, y, w in bounds:
        if not add(x, y, w):
            return BOTTOM
    # Floyd-Warshall on the variables with a bound: k is the last intermediate variable allowed in a path
    for k in list({*succ, *pred}):
        for x, wxk in list(pred.get(k, {}).items()):
            for y, wky in list(succ.get(k, {}).items()):
                if not add(x, y, plus(wxk, wky)):
                    return BOTTOM
    return frozendict({(x, y): w for x, ys in succ.items() for y, w in ys.items()})


def meet(*orders: Order[V]) -> Order[V] | Bottom:
    """The conjunction of `orders`; `BOTTOM` when they contradict."""
    return close((x, y, w) for order in orders for (x, y), w in order.items())


def join(*orders: Order[V]) -> Order[V]:
    """The facts common to `orders`: a pair bounded in every order, with the weakest bound. The orders are closed, so
    the result is closed too."""
    first, rest = orders[0], orders[1:]
    common: dict[tuple[V, V], int] = {}
    for pair, w in first.items():
        bounds = [o.get(pair) for o in rest]
        if all(b is not None for b in bounds):
            common[pair] = max([w, *(b for b in bounds if b is not None)])
    return frozendict(common)


def restrict(order: Order[V], keep: Iterable[V]) -> Order[V]:
    """The facts between the variables of `keep` only (still closed: the paths through a dropped variable are already
    bounds of the closure)."""
    kept = set(keep)
    return frozendict({(x, y): w for (x, y), w in order.items() if x in kept and y in kept})


def transform(order: Order[V], f: Callable[[V], W]) -> Order[W]:
    """Every variable renamed by `f` (injective)."""
    return frozendict({(f(x), f(y)): w for (x, y), w in order.items()})


def reduced(order: Order[V], rank: Callable[[V], int]) -> Iterator[tuple[V, V, int]]:
    """Bounds that imply all of `order`: one chain `x = r` from each class of equal variables to its representative
    `r` (the variable of least `rank`), and between the representatives only the bounds that no other representative
    implies (the transitive reduction: the representatives are a strict order, so there is no cycle)."""
    # the order is closed, so the variables equal to x are exactly those with two weak bounds to x
    rep: dict[V, V] = {}
    for (x, y), w in order.items():
        if w == WEAK and order.get((y, x)) == WEAK:
            rep[x] = min(rep.get(x, x), y, key=rank)
    for v, r in sorted(rep.items(), key=lambda vr: rank(vr[0])):
        if v != r:
            yield (v, r, WEAK)
            yield (r, v, WEAK)
    reps = {(x, y): w for (x, y), w in order.items() if rep.get(x, x) == x and rep.get(y, y) == y}
    succ: dict[V, dict[V, int]] = {}
    for (x, y), w in reps.items():
        succ.setdefault(x, {})[y] = w
    for (x, y), w in sorted(reps.items(), key=lambda kv: (rank(kv[0][0]), rank(kv[0][1]))):
        implied = any(
            z != y and (wzy := succ.get(z, {}).get(y)) is not None and plus(wxz, wzy) <= w for z, wxz in succ[x].items()
        )
        if not implied:
            yield (x, y, w)


# facts of formulas ---------------------------------------------------------------------------------------------------


def _int_symbol(t: FNode) -> bool:
    return t.is_symbol(INT)


def atom_bounds(atom: FNode) -> list[tuple[FNode, FNode, int]]:
    """The bounds of `atom` when it is an order relation between two Int symbols (`x ≤ y`, `x < y`, `x = y`, or the
    negation of `x ≤ y` or `x < y`), else none."""
    negated = atom.is_not()
    a = atom.arg(0) if negated else atom
    if not (a.is_le() or a.is_lt() or a.is_equals()):
        return []
    x, y = a.args()
    if not (_int_symbol(x) and _int_symbol(y)):
        return []
    if a.is_equals():
        return [] if negated else [(x, y, WEAK), (y, x, WEAK)]
    if negated:  # not (x ≤ y) is y < x, not (x < y) is y ≤ x
        return [(y, x, STRICT if a.is_le() else WEAK)]
    return [(x, y, STRICT if a.is_lt() else WEAK)]


def formula_bounds(constraints: Iterable[FNode]) -> list[tuple[FNode, FNode, int]]:
    """The bounds of the top-level conjuncts of `constraints` that are order relations (`atom_bounds`)."""
    return [b for constraint in constraints for c in conjunctive_partition(constraint) for b in atom_bounds(c)]


def decide(atom: FNode, order: Order[FNode]) -> bool | None:
    """The value of `atom` (`x ≤ y`, `x < y` or `x = y` on two Int symbols) under `order`, None when `order` does not
    decide it."""
    if not (atom.is_le() or atom.is_lt() or atom.is_equals()):
        return None
    x, y = atom.args()
    if not (_int_symbol(x) and _int_symbol(y)):
        return None
    xy, yx = order.get((x, y)), order.get((y, x))
    if atom.is_le():
        if xy is not None:
            return True
        return False if yx == STRICT else None
    if atom.is_lt():
        if xy == STRICT:
            return True
        return False if yx is not None else None
    if xy == WEAK and yx == WEAK:
        return True
    return False if STRICT in (xy, yx) else None
