"""Must analysis of the equalities and the constants on a CHC system (`ClauseMustEngine`).

The value of a predicate is a `PositionFacts` on the positions of its arguments: the positions with equal values in
every derivation and the positions with a constant. `alpha` reads the conjuncts `x = y`, `x = c`, `b` and `not b`
of the body (`conjunct_facts`, quantified symbols included) and restricts them to the terms of the head
(`at_positions`); `gamma` writes the facts as equalities (`formulas`); `join` keeps the common facts.

`transfer` gives the same value as `alpha(body, terms)` without building the body: the facts of the constraints of a
clause are read once (`clause_facts`), and the facts of the premises and of the head are added to a copy of them as
unions and constants (`with_positions`). For equalities and constants the two are equal, because the closure of a
union-find is exact.

`outputs()` rewrites the system with the result (`values()`: the backward values, or the forward ones without
`backward`):

* a predicate with the value `BOTTOM` has no derivation (of a query, for the backward values): the clauses where it
  occurs are removed;
* a clause whose body (`body_facts` with `result_values`: its constraints and the values of its premises and its head)
  clashes (two constants in one class, a false conjunct) is removed;
* every other predicate gets the classes and the constants of its value, together with those of its own constraints
  (`Predicate.classes`, `Predicate.constants`): the arguments equal to another one or to a constant leave the
  predicate, and the symbols of its constraints, the quantified ones included, are replaced;
* every other clause gets the classes and the constants of its body (`Clause.classes`,
  `Clause.constants`), so the links between the premises and the head are replaced too, and the trivial conjuncts
  (`x = x`) are removed.
"""

from __future__ import annotations

import dataclasses
from typing import Iterable, Sequence

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.analysis.abstract_interpretation.ClauseMustEngine import ClauseMustEngine
from treehornx.analysis.abstract_interpretation.eq_const import (
    EqConstFacts,
    PositionFacts,
    at_positions,
    conjunct_facts,
    formulas,
    with_positions,
)
from treehornx.analysis.commons.clause import Clause, Predicate


class MustEqConstEngine(ClauseMustEngine[PositionFacts]):
    def __init__(self, clauses: Iterable[Clause], backward: bool = True) -> None:
        super().__init__(clauses, backward)
        self._clause_facts: dict[Clause, EqConstFacts[FNode] | Bottom] = {}

    @override
    def alpha(self, phi: Sequence[FNode], terms: Sequence[FNode]) -> PositionFacts | Bottom:
        facts = conjunct_facts(phi)
        return BOTTOM if isinstance(facts, Bottom) else at_positions(facts, terms)

    @override
    def gamma(self, f: PositionFacts, terms: Sequence[FNode]) -> list[FNode]:
        return formulas(f, terms)

    @override
    def join(self, *facts: PositionFacts) -> PositionFacts:
        return PositionFacts.join(*facts)

    def clause_facts(self, c: Clause) -> EqConstFacts[FNode] | Bottom:
        """The facts of the constraints of `c`, read once."""
        if c not in self._clause_facts:
            self._clause_facts[c] = conjunct_facts(self.constraints(c))
        return self._clause_facts[c]

    def body_facts(
        self, c: Clause, premises: Sequence[PositionFacts], head: PositionFacts | None = None
    ) -> EqConstFacts[FNode] | Bottom:
        """`conjunct_facts(body(c, premises, head))`, without building the body."""
        base = self.clause_facts(c)
        if isinstance(base, Bottom):
            return BOTTOM
        additions = [(f, terms) for (_, terms), f in zip(c.premise_terms(), premises)]
        if head is not None:
            additions.append((head, c.head_terms()))
        return with_positions(base, additions)

    @override
    def transfer(
        self, c: Clause, premises: Sequence[PositionFacts], head: PositionFacts | None, terms: Sequence[FNode]
    ) -> PositionFacts | Bottom:
        facts = self.body_facts(c, premises, head)
        return BOTTOM if isinstance(facts, Bottom) else at_positions(facts, terms)

    def apply(self, p: Predicate, f: PositionFacts) -> Predicate:
        """`p` with the classes and the constants of `f` (on its arguments), of its own constraints (on all their
        symbols) and those it already has."""
        known = [ps.EqualsOrIff(s, c) for s, c in p.constants.items()]
        for cls in p.classes:
            first, *rest = cls
            known += [ps.EqualsOrIff(first, s) for s in rest]
        facts = conjunct_facts([*p.constraints(), *formulas(f, list(p.arguments())), *known])
        assert not isinstance(facts, Bottom), "a predicate with a value and unsatisfiable constraints"
        return dataclasses.replace(p, classes=facts.classes, constants=facts.consts)

    def outputs(self) -> list[Clause]:
        """The system rewritten with the values of the predicates (see the module docstring), in the input order."""
        predicates = {p: self.apply(p, f) for p, f in self.values().items() if not isinstance(f, Bottom)}
        result: list[Clause] = []
        for c in self.clauses:
            if c.head is not None and c.head not in predicates:
                continue
            if any(p not in predicates for p in c.premise_predicates()):
                continue
            values = self.result_values(c)
            facts = BOTTOM if isinstance(values, Bottom) else self.body_facts(c, *values)
            if isinstance(facts, Bottom):
                continue  # the body clashes: the clause derives nothing
            result.append(
                dataclasses.replace(
                    c,
                    head=None if c.head is None else predicates[c.head],
                    child_predicate=None if c.child_predicate is None else predicates[c.child_predicate],
                    parent_predicate=None if c.parent_predicate is None else predicates[c.parent_predicate],
                    classes=c.classes | facts.classes,
                    constants=frozendict({**c.constants, **facts.consts}),
                )
            )
        return result
