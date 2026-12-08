"""Must analysis of the equalities and the constants on a CHC system (`ClauseMustEngine`).

The value of a predicate is an `EqConstFacts[int]` on the positions of its arguments: the positions with equal values
in every derivation and the positions with a constant. `alpha` reads the conjuncts `x = y`, `x = c`, `b` and `not b`
of the body (`conjunct_facts`, quantified symbols included) and restricts them to the terms of the head
(`at_positions`); `gamma` writes the facts as equalities (`formulas`); `join` keeps the common facts.

`outputs()` rewrites the system with the result (`values()`: the backward values, or the forward ones without
`backward`):

* a predicate with the value `BOTTOM` has no derivation (of a query, for the backward values): the clauses where it
  occurs are removed;
* a clause whose body (`result_body`: its constraints and the values of its premises and its head) clashes (two
  constants in one class, a false conjunct) is removed;
* every other predicate gets the classes and the constants of its value, together with those of its own constraints
  (`Predicate.classes`, `Predicate.constants`): the arguments equal to another one or to a constant leave the
  predicate, and the symbols of its constraints, the quantified ones included, are replaced;
* every other clause gets the classes and the constants of its body (`result_body`; `Clause.classes`,
  `Clause.constants`), so the links between the premises and the head are replaced too, and the trivial conjuncts
  (`x = x`) are removed.
"""

from __future__ import annotations

import dataclasses
from typing import Sequence

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.bottom import BOTTOM, Bottom
from treehornx.analysis.abstract_interpretation.ClauseMustEngine import ClauseMustEngine
from treehornx.analysis.abstract_interpretation.eq_const import (
    EqConstFacts,
    at_positions,
    conjunct_facts,
    formulas,
)
from treehornx.analysis.commons.clause import Clause, Predicate


class MustEqConstEngine(ClauseMustEngine[EqConstFacts[int]]):
    @override
    def alpha(self, phi: Sequence[FNode], terms: Sequence[FNode]) -> EqConstFacts[int] | Bottom:
        facts = conjunct_facts(phi)
        return BOTTOM if isinstance(facts, Bottom) else at_positions(facts, terms)

    @override
    def gamma(self, f: EqConstFacts[int], terms: Sequence[FNode]) -> list[FNode]:
        return formulas(f, terms)

    @override
    def join(self, *facts: EqConstFacts[int]) -> EqConstFacts[int]:
        return EqConstFacts.join(*facts)

    def apply(self, p: Predicate, f: EqConstFacts[int]) -> Predicate:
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
            body = self.result_body(c)
            facts = BOTTOM if isinstance(body, Bottom) else conjunct_facts(body)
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
