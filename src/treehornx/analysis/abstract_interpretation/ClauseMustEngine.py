"""Must analysis on a CHC system (`analysis/commons/clause.py`), clause by clause.

The value of a predicate P is a fact F on the positions of its arguments (`P.arguments()`). The values are ordered by
their concrete states, as usual in abstract interpretation: `BOTTOM` (⊥, `false`) means no derivation (found yet), a
higher value has fewer facts. The subclasses give:

* `alpha(phi, terms)`: the facts that the conjunction `phi` implies on `terms` (`terms[i]` at the position i);
  `BOTTOM` when `phi` is unsatisfiable;
* `gamma(f, terms)`: the facts `f` as formulas on `terms`;
* `join` (⊔): the facts common to alternative derivations.

**Forward pass.** `forward[P]` holds in every derivable tuple of P. A clause c gives its head
`post(c) = alpha(body(c), c.head_terms())`, where `body(c)` is the constraints of c and `gamma` of the forward value of
each premise on its terms (`c.premise_terms()`). `forward[P]` is the join of `post` over the clauses with head P. The
worklist starts from the heads of the facts (clauses without premises); when `forward[P]` changes, the heads of the
clauses that read P are computed again.

**Backward pass** (with `backward`, the default). `backward[P]` holds in every tuple of P that occurs in a derivation
of a query. The premise i of a clause c gets `pre(c, i) = alpha(body(c) and gamma(backward[head]), terms of premise i)`:
the other premises keep their forward values (their backward values would depend on this one, and a least fixpoint
would leave them all at `BOTTOM`), a query has no head part, and `BOTTOM` when the head is `BOTTOM` (the clause is in no
derivation of a query, yet). `backward[P]` is the join of `pre` over the places where P is a premise. The worklist
starts from the premises of the queries; when `backward[P]` changes, the premises of the clauses with head P are
computed again. It moves the facts of a clause down to its premises: the constraints of a node, on the clause of its
last child, reach the chain predicates (s, j) of the node, which have no constraints.

Both passes compute a least fixpoint from `BOTTOM`. `alpha` must be monotone and F must have no infinite ascending
chains, otherwise the fixpoint may not terminate on systems with cycles. `values()` is the backward result (the
forward one without `backward`); `result_body(c)` is the body of c with these values on its premises and its head.

`post` and `pre` compute `transfer(c, premises, head, terms) = alpha(body, terms)`, which a subclass can replace by a
faster computation of the same value. They are cached by the clause and the values they read (`fact_key`);
`evaluations` counts the clauses evaluated, `cache_hits` the results reused.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from typing import Callable, Generic, Hashable, Iterable, Sequence, TypeVar

from pysmt.fnode import FNode

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.analysis.commons.clause import Clause, Predicate


F = TypeVar("F")


class ClauseMustEngine(ABC, Generic[F]):
    def __init__(self, clauses: Iterable[Clause], backward: bool = True) -> None:
        self.clauses: list[Clause] = list(clauses)
        """The input system."""
        self.backward = backward
        """After the forward pass, also run the backward pass (`values()` is its result)."""
        self._by_head: dict[Predicate, list[Clause]] = {}
        """P → the clauses with head P (its alternatives)."""
        self._occurrences: dict[Predicate, list[tuple[Clause, int]]] = {}
        """P → the clauses where P is a premise, with its index among the premises."""
        self._forward: dict[Predicate, F | Bottom] = {}
        for c in self.clauses:
            for i, p in enumerate(c.premise_predicates()):
                self._forward.setdefault(p, BOTTOM)
                self._occurrences.setdefault(p, []).append((c, i))
            if c.head is not None:
                self._forward.setdefault(c.head, BOTTOM)
                self._by_head.setdefault(c.head, []).append(c)
        self._backward: dict[Predicate, F | Bottom] = {p: BOTTOM for p in self._forward}
        self._constraints: dict[Clause, list[FNode]] = {}
        self._cache: dict[tuple[object, ...], F | Bottom] = {}
        self._fixed = False
        self.evaluations = 0
        """The clauses evaluated (`post` or `pre` not found in the cache)."""
        self.cache_hits = 0
        """The `post` and `pre` results reused from the cache."""

    @abstractmethod
    def alpha(self, phi: Sequence[FNode], terms: Sequence[FNode]) -> F | Bottom:
        """The facts of the conjunction `phi` on the positions of `terms`; `BOTTOM` when `phi` is unsatisfiable."""

    @abstractmethod
    def gamma(self, f: F, terms: Sequence[FNode]) -> list[FNode]:
        """The facts `f` as formulas on `terms`."""

    @abstractmethod
    def join(self, *facts: F) -> F:
        """⊔: the facts common to all of `facts` (alternative derivations)."""

    def equal(self, a: F, b: F) -> bool:
        """True when `a` and `b` are the same facts (by default `==`)."""
        return a == b

    def fact_key(self, f: F) -> Hashable:
        """A hashable value of `f`, the same for equal facts (by default `f`): the key of the caches."""
        return f

    def _equal(self, a: F | Bottom, b: F | Bottom) -> bool:
        if isinstance(a, Bottom) or isinstance(b, Bottom):
            return a is b
        return self.equal(a, b)

    def _join(self, *facts: F | Bottom) -> F | Bottom:
        """`join` extended to `BOTTOM`, which is neutral; `BOTTOM` when all of `facts` are `BOTTOM` (or none)."""
        values: list[F] = [f for f in facts if not isinstance(f, Bottom)]
        return self.join(*values) if values else BOTTOM

    def constraints(self, c: Clause) -> list[FNode]:
        """The constraints of `c`, built once."""
        if c not in self._constraints:
            self._constraints[c] = c.constraints()
        return self._constraints[c]

    def _premise_values(self, c: Clause, values: dict[Predicate, F | Bottom]) -> list[F] | Bottom:
        """`values` of the premises of `c`, in order; `BOTTOM` when one of them is `BOTTOM`."""
        result: list[F] = []
        for p in c.premise_predicates():
            f = values[p]
            if isinstance(f, Bottom):
                return BOTTOM
            result.append(f)
        return result

    def body(self, c: Clause, premises: Sequence[F], head: F | None = None) -> list[FNode]:
        """The constraints of `c`, the facts `premises` of its premises on their terms and, when given, `head` on the
        terms of its head."""
        parts = list(self.constraints(c))
        for (_, terms), f in zip(c.premise_terms(), premises):
            parts += self.gamma(f, terms)
        if head is not None:
            parts += self.gamma(head, c.head_terms())
        return parts

    def transfer(self, c: Clause, premises: Sequence[F], head: F | None, terms: Sequence[FNode]) -> F | Bottom:
        """`alpha(body(c, premises, head), terms)`. A subclass can override it with a faster computation of the same
        value."""
        return self.alpha(self.body(c, premises, head), terms)

    def _cached(self, key: tuple[object, ...], compute: Callable[[], F | Bottom]) -> F | Bottom:
        if key in self._cache:
            self.cache_hits += 1
            return self._cache[key]
        self.evaluations += 1
        result = self._cache[key] = compute()
        return result

    def post(self, c: Clause) -> F | Bottom:
        """The value that `c` gives its head with the forward values of its premises."""
        premises = self._premise_values(c, self._forward)
        if isinstance(premises, Bottom):
            return BOTTOM
        return self._cached(
            ("post", c, *map(self.fact_key, premises)), lambda: self.transfer(c, premises, None, c.head_terms())
        )

    def pre(self, c: Clause, i: int) -> F | Bottom:
        """The value that `c` gives its premise i with the forward values of its premises and the backward value of its
        head."""
        head = None if c.head is None else self._backward[c.head]
        if isinstance(head, Bottom):
            return BOTTOM
        premises = self._premise_values(c, self._forward)
        if isinstance(premises, Bottom):
            return BOTTOM
        return self._cached(
            ("pre", c, i, None if head is None else self.fact_key(head)),
            lambda: self.transfer(c, premises, head, c.premise_terms()[i][1]),
        )

    def _worklist(
        self,
        start: Iterable[Predicate],
        compute: Callable[[Predicate], F | Bottom],
        results: dict[Predicate, F | Bottom],
        equal: Callable[[F | Bottom, F | Bottom], bool],
        next_predicates: Callable[[Predicate], Iterable[Predicate]],
    ) -> None:
        """Computes the predicates of `start`; when the result of a predicate changes, it stores it and computes
        `next_predicates` of it again. Stops when no result changes."""
        pending: deque[Predicate] = deque()
        queued: set[Predicate] = set()

        def enqueue(predicates: Iterable[Predicate]) -> None:
            for p in predicates:
                if p not in queued:
                    queued.add(p)
                    pending.append(p)

        enqueue(start)
        while pending:
            p = pending.popleft()
            queued.discard(p)
            new = compute(p)
            if not equal(new, results[p]):
                results[p] = new
                enqueue(next_predicates(p))

    def _fix(self) -> None:
        self._worklist(
            (c.head for c in self.clauses if c.head is not None and not c.premise_predicates()),
            lambda p: self._join(*(self.post(c) for c in self._by_head[p])),
            self._forward,
            self._equal,
            lambda p: (c.head for c, _ in self._occurrences.get(p, ()) if c.head is not None),
        )
        if self.backward:
            self._worklist(
                (p for c in self.clauses if c.head is None for p in c.premise_predicates()),
                lambda p: self._join(*(self.pre(c, i) for c, i in self._occurrences.get(p, ()))),
                self._backward,
                self._equal,
                lambda p: (q for c in self._by_head.get(p, ()) for q in c.premise_predicates()),
            )
        self._fixed = True

    def forward_values(self) -> dict[Predicate, F | Bottom]:
        """The forward value of every predicate of the system."""
        if not self._fixed:
            self._fix()
        return self._forward

    def values(self) -> dict[Predicate, F | Bottom]:
        """The value of every predicate of the system: the backward one, or the forward one without `backward`."""
        if not self._fixed:
            self._fix()
        return self._backward if self.backward else self._forward

    def value(self, p: Predicate) -> F | Bottom:
        return self.values()[p]

    def result_values(self, c: Clause) -> tuple[list[F], F | None] | Bottom:
        """`values()` of the premises and of the head of `c` (None for a query); `BOTTOM` when one of them is
        `BOTTOM`."""
        values = self.values()
        head = None if c.head is None else values[c.head]
        premises = self._premise_values(c, values)
        if isinstance(head, Bottom) or isinstance(premises, Bottom):
            return BOTTOM
        return premises, head

    def result_body(self, c: Clause) -> list[FNode] | Bottom:
        """The body of `c` with `values()` on its premises and its head; `BOTTOM` when one of them is `BOTTOM`."""
        values = self.result_values(c)
        return values if isinstance(values, Bottom) else self.body(c, *values)
