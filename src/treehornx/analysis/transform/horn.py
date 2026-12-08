"""A Horn clause as plain pysmt terms, the input and the output of the transformations.

A `HornClause` is `constraints ∧ premises → head`: the head and the premises are applications of predicates (pysmt
function symbols), the head is None for a query. Unlike `analysis/commons/clause.py::Clause`, it does not know the
TLabs: a transformation can rename the predicates or build new ones.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Iterable, Iterator, cast

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import PySMTType, _FunctionType  # pyright: ignore[reportPrivateUsage]

from treehornx.analysis.chc.system import clause
from treehornx.analysis.commons.clause import Clause


@dataclass(frozen=True)
class HornClause:
    head: FNode | None
    """The application of the head predicate, None for a query."""
    premises: tuple[FNode, ...]
    """The applications of the predicates of the body, in order."""
    constraints: tuple[FNode, ...]
    """The conjuncts of the body that are not predicates."""

    @staticmethod
    def of(c: Clause) -> HornClause:
        head = None if c.head is None else ps.Function(c.head.symbol(), c.head_terms())
        return HornClause(head, tuple(c.premises()), tuple(c.constraints()))

    @property
    def head_symbol(self) -> FNode | None:
        return None if self.head is None else self.head.function_name()

    @cached_property
    def premise_symbols(self) -> tuple[FNode, ...]:
        return tuple(p.function_name() for p in self.premises)

    def to_formula(self) -> FNode:
        """The Horn clause `body → head` (`FALSE()` for a query)."""
        head = ps.FALSE() if self.head is None else self.head
        return clause(head, [*self.premises, *self.constraints])


def signature(predicate: FNode) -> tuple[PySMTType, ...]:
    """The types of the arguments of `predicate`."""
    return cast("_FunctionType", predicate.symbol_type()).param_types


def predicates_of(clauses: Iterable[HornClause]) -> list[FNode]:
    """The predicates of `clauses`, in the order of their first occurrence (heads before premises in a clause)."""
    seen: dict[FNode, None] = {}
    for c in clauses:
        if c.head_symbol is not None:
            seen.setdefault(c.head_symbol)
        for p in c.premise_symbols:
            seen.setdefault(p)
    return list(seen)


def symbols_in_order(terms: Iterable[FNode]) -> Iterator[FNode]:
    """The symbols (not the predicates) of `terms`, each once, in the order of a left-to-right depth-first visit."""
    seen: set[FNode] = set()
    visited: set[FNode] = set()
    stack = list(reversed(list(terms)))
    while stack:
        t = stack.pop()
        if t in visited:
            continue
        visited.add(t)
        if t.is_symbol():
            if t not in seen and not t.symbol_type().is_function_type():
                seen.add(t)
                yield t
            continue
        stack.extend(reversed(t.args()))
