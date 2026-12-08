"""Merging of the cp-equivalent predicates (De Angelis, Fioravanti, Meo, Pettorossi, Proietti, *Verification of
Time-Aware Business Processes using Constrained Horn Clauses*, LOPSTR 2016, arXiv:1608.02807, Sec. 4.3).

A partition E of the predicates, with the renaming π that sends each predicate to the representative of its class,
is a cp-equivalence when two predicates p, q of a class have the same argument types and, on new variables X,
`π(Bodies(p(X)))` and `π(Bodies(q(X)))` are equivalent: there is a bijection between the two sets of bodies such that
∃Y B ⇔ ∃Z η(B) (Y, Z the variables of the bodies that are not in X). The coarsest cp-equivalence is a greatest
fixpoint: start from one class per argument types and split the classes until the bodies of the predicates of a
class agree. Then (Theorem 4.1) the system is satisfiable iff the system π̃(P, E) is: the clauses whose head is not a
representative are removed and π renames the premises of the others.

Here a body is compared in two parts:

* its premises: the tuple of the classes of its predicates, which changes with the partition;
* the rest: the constraints together with the arguments of the head and of the premises, which does not. Each
  clause gets a body id once (`SyntacticBodies`): two clauses have the same id when their bodies are equal after a
  renaming of the variables, a sufficient condition for their equivalence once their premises are in the same
  classes.

So two predicates that `merge_predicates` merges are cp-equivalent. The sets of bodies are compared as sets of body
ids, so two equal bodies of a predicate count once (the bijection of the paper is on the classes of equivalent
bodies). The merge runs after the must analysis of equalities and constants, whose rewriting makes more bodies equal.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Hashable, Sequence

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import PySMTType

from treehornx.analysis.transform.horn import HornClause, predicates_of, signature, symbols_in_order


def _placeholder(i: int, t: PySMTType) -> FNode:
    """A new symbol of the canonical bodies; its name gives its type (a name has one type in an environment)."""
    return ps.Symbol(f"__v{i}_{'B' if t.is_bool_type() else 'I'}", t)


@dataclass
class SyntacticBodies:
    """Two bodies are equivalent when they are equal after a renaming of their variables: every symbol is renamed by
    the order of its first occurrence in the head, the premises and the constraints (in their order), and the
    constraints are compared as a set."""

    def key(self, c: HornClause) -> Hashable:
        head_terms = () if c.head is None else c.head.args()
        premise_terms = [p.args() for p in c.premises]
        order = symbols_in_order([*head_terms, *(t for args in premise_terms for t in args), *c.constraints])
        mapping = {s: _placeholder(i, s.symbol_type()) for i, s in enumerate(order)}

        def rename(terms: Sequence[FNode]) -> tuple[FNode, ...]:
            return tuple(mapping.get(t, t) if t.is_symbol() else t.substitute(mapping) for t in terms)

        constraints: frozenset[FNode] = frozenset()
        if c.constraints:
            conjunction = ps.And(c.constraints).substitute(mapping) if mapping else ps.And(c.constraints)
            constraints = frozenset(conjunction.args() if conjunction.is_and() else [conjunction])
        return (rename(head_terms), tuple(rename(args) for args in premise_terms), constraints)

    def classify(self, clauses: Sequence[HornClause]) -> list[int]:
        ids: dict[Hashable, int] = {}
        return [ids.setdefault(self.key(c), len(ids)) for c in clauses]


@dataclass
class MergeStats:
    predicates_before: int = 0
    predicates_after: int = 0
    clauses_before: int = 0
    clauses_after: int = 0
    rounds: int = 0
    """Rounds of the refinement of the partition."""
    classify_time: float = 0.0
    refine_time: float = 0.0
    rewrite_time: float = 0.0


def coarsest_partition(
    clauses: Sequence[HornClause], body_ids: Sequence[int], stats: MergeStats | None = None
) -> dict[FNode, int]:
    """The coarsest cp-equivalence: the class of each predicate. The classes start from the argument types and are
    split while two predicates of a class have different sets of (classes of the premises, body id)."""
    predicates = predicates_of(clauses)
    by_head: dict[FNode, list[int]] = defaultdict(list)
    for n, c in enumerate(clauses):
        if c.head_symbol is not None:
            by_head[c.head_symbol].append(n)
    types: dict[tuple[PySMTType, ...], int] = {}
    classes = {p: types.setdefault(signature(p), len(types)) for p in predicates}
    count = len(types)
    while True:
        if stats is not None:
            stats.rounds += 1
        keys: dict[Hashable, int] = {}
        refined: dict[FNode, int] = {}
        for p in predicates:
            bodies = frozenset(
                (tuple(classes[q] for q in clauses[n].premise_symbols), body_ids[n]) for n in by_head.get(p, ())
            )
            refined[p] = keys.setdefault((classes[p], bodies), len(keys))
        classes = refined
        if len(keys) == count:
            return classes
        count = len(keys)


def merge_predicates(clauses: Sequence[HornClause], stats: MergeStats | None = None) -> list[HornClause]:
    """π̃(P, E) for the coarsest cp-equivalence E that `SyntacticBodies` finds: the representative of a class is its
    first predicate; the clauses of the other predicates are removed, their occurrences in the premises renamed, and the
    clauses that become equal are kept once."""
    stats = stats if stats is not None else MergeStats()
    stats.clauses_before = len(clauses)
    start = time.monotonic()
    rules = [n for n, c in enumerate(clauses) if c.head is not None]  # the bodies of the queries are not compared
    body_ids = [-1] * len(clauses)
    for n, body_id in zip(rules, SyntacticBodies().classify([clauses[n] for n in rules])):
        body_ids[n] = body_id
    stats.classify_time = time.monotonic() - start

    start = time.monotonic()
    classes = coarsest_partition(clauses, body_ids, stats)
    stats.refine_time = time.monotonic() - start
    stats.predicates_before = len(classes)

    start = time.monotonic()
    representative: dict[int, FNode] = {}
    for p, cls in classes.items():
        representative.setdefault(cls, p)
    stats.predicates_after = len(representative)
    pi = {p: representative[cls] for p, cls in classes.items()}
    result: list[HornClause] = []
    kept: set[tuple[FNode | None, tuple[FNode, ...], tuple[FNode, ...]]] = set()
    for c in clauses:
        if c.head_symbol is not None and pi[c.head_symbol] is not c.head_symbol:
            continue
        premises = tuple(
            p if pi[s] is s else ps.Function(pi[s], list(p.args())) for p, s in zip(c.premises, c.premise_symbols)
        )
        key = (c.head, premises, c.constraints)
        if key in kept:
            continue
        kept.add(key)
        result.append(HornClause(c.head, premises, c.constraints))
    stats.clauses_after = len(result)
    stats.rewrite_time = time.monotonic() - start
    return result
