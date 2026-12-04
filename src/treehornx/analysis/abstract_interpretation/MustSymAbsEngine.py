"""Must analysis by symbolic abstraction (Yices 2 through pysmt) of the Bool arguments and of the error flag.

A fact of a state is an `ErrorFacts`: the values of its Bool arguments that hold in every derivation (`values`,
position → value, `i` is `lab.args()[i]`) and `safe`: the error flag `e` of the state, after all its children are
collected, is false in every derivation. The facts are computed by an SMT solver (symbolic abstraction): the values
of a formula are those of one model that no other model changes (`ask`).

* `label_facts(s)`: the values of the constraints of `s`; `safe` is true (the flag is decided by `refine`).
* `up(e, f)`: the values of the parent's arguments under the constraints of both nodes, the consistency constraints
  and the child's values `f`; `safe` when the child is safe and the edge raises no error (`edge_error_constraints`
  with the two incoming flags false cannot make the new flag true).
* `down(e, f)`: the values of the child's arguments under the same constraints and the parent's values `f`; `safe`
  is true (the flag of a node does not depend on its context).
* `meet`: the union of the values, `BOTTOM` when two values clash; `safe` when every part is safe. `join`: the common
  values; `safe` when every alternative is safe. So `safe` is the conjunction over the slots and the alternatives:
  the flag is the disjunction of the errors of the node, of its edges and of its children.
* `refine(s, f)` closes the bottom-up result of every state: the values of the constraints of `s` with the values
  of `f` (the values of the children reach the other arguments of `s`, e.g. `post_n_error` from `post_s0_error`), and
  `safe` only when, under these, the label's own error (`error_constraints`) is false too.

`outputs()` substitutes the values in the constraints (`ConstConstrTLab`, the Bool arguments with a value leave the
predicate) and removes the roots whose result is `safe`: their query `THX<R> ∧ e → false` cannot fire. When every
root is safe, the system is empty (sat).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Sequence

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.solvers.solver import Solver
from typing_extensions import override

from treehornx.analysis.abstract_interpretation.ConstConstrTLab import ConstConstrTLab
from treehornx.analysis.abstract_interpretation.MustEngine import BOTTOM, Bottom, MustEngine
from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Role, Slot, error
from treehornx.symbolic_tree import Edge, SymbolicTree


@dataclass(frozen=True)
class ErrorFacts:
    values: frozendict[int, bool]
    """Bool argument position → its value in every derivation."""
    safe: bool
    """The error flag of the state is false in every derivation."""


@dataclass
class MustSymAbsEngine(MustEngine[ErrorFacts]):
    solver: Solver = field(kw_only=True)
    """An incremental SMT solver (push/pop, assumptions)."""
    log: Callable[[str], None] = field(default=lambda _: None, kw_only=True)
    queries: int = field(default=0, init=False)
    """The `solve` calls."""
    _label_cache: dict[ConstrTLab, ErrorFacts | Bottom] = field(
        init=False, default_factory=dict[ConstrTLab, "ErrorFacts | Bottom"]
    )
    _refine_cache: dict[tuple[ConstrTLab, ErrorFacts], ErrorFacts | Bottom] = field(
        init=False, default_factory=dict[tuple[ConstrTLab, ErrorFacts], "ErrorFacts | Bottom"]
    )

    # SMT ---------------------------------------------------------------------

    def _solve(self, assumptions: Iterable[FNode] = ()) -> bool:
        self.queries += 1
        return self.solver.solve(list(assumptions))

    def ask(
        self, formula: list[FNode], symbols: list[FNode], errors: Sequence[FNode] = ()
    ) -> tuple[dict[int, bool], bool] | None:
        """The values of the Bool `symbols` (by index) in every model of `formula`, and whether every flag of `errors`
        is false in every model; None when `formula` is unsat."""
        self.solver.push()
        try:
            self.solver.add_assertion(ps.And(formula))
            if not self._solve():
                return None
            free = ps.And(formula).get_free_variables()
            candidates: dict[int, bool] = {
                i: self.solver.get_value(s).is_true() for i, s in enumerate(symbols) if s in free
            }
            fixed: dict[int, bool] = {}
            while candidates:
                i, v = candidates.popitem()
                s = symbols[i]
                if not self._solve([ps.Not(s) if v else s]):
                    fixed[i] = v
                    continue
                # a model with s flipped: drop every candidate it flips too
                candidates = {k: w for k, w in candidates.items() if self.solver.get_value(symbols[k]).is_true() == w}
            safe = all(not self._solve([flag]) for flag in errors)
            return fixed, safe
        finally:
            self.solver.pop()

    @staticmethod
    def _bools(lab: ConstrTLab, role: Role | None) -> tuple[list[int], list[FNode]]:
        """The positions and the symbols (for `role`) of the Bool arguments of `lab`."""
        args = lab.args(role)
        positions = [i for i, s in enumerate(args) if s.symbol_type().is_bool_type()]
        return positions, [args[i] for i in positions]

    @staticmethod
    def _assume(lab: ConstrTLab, values: frozendict[int, bool], role: Role | None) -> list[FNode]:
        args = lab.args(role)
        return [args[i] if v else ps.Not(args[i]) for i, v in values.items()]

    def _values(
        self, formula: list[FNode], lab: ConstrTLab, role: Role | None, errors: Sequence[FNode] = ()
    ) -> tuple[frozendict[int, bool], bool] | None:
        positions, symbols = self._bools(lab, role)
        answer = self.ask(formula, symbols, errors)
        if answer is None:
            return None
        fixed, safe = answer
        return frozendict({positions[k]: v for k, v in sorted(fixed.items())}), safe

    # the lattice -------------------------------------------------------------

    @override
    def meet(self, *ds: ErrorFacts) -> ErrorFacts | Bottom:
        values: dict[int, bool] = {}
        for d in ds:
            for i, v in d.values.items():
                if values.setdefault(i, v) != v:
                    return BOTTOM
        return ErrorFacts(frozendict(sorted(values.items())), all(d.safe for d in ds))

    @override
    def join(self, *ds: ErrorFacts) -> ErrorFacts:
        first, rest = ds[0], ds[1:]
        values = {i: v for i, v in first.values.items() if all(d.values.get(i) == v for d in rest)}
        return ErrorFacts(frozendict(values), all(d.safe for d in ds))

    @override
    def label_facts(self, lab: ConstrTLab) -> ErrorFacts | Bottom:
        if lab not in self._label_cache:
            answer = self._values(lab.constraints(), lab, None)
            self._label_cache[lab] = BOTTOM if answer is None else ErrorFacts(answer[0], True)
        return self._label_cache[lab]

    def _start(self, lab: ConstrTLab) -> int:
        """The index of the first flag of `lab`: the arity for a leaf, 0 otherwise (`CHCSystem.from_tree`)."""
        return self.tree.arity if lab in self.tree.leaves else 0

    def refine(self, lab: ConstrTLab, d: ErrorFacts) -> ErrorFacts | Bottom:
        """The values of the constraints of `lab` under `d`, and `d.safe` and the label's own error false."""
        key = (lab, d)
        if key not in self._refine_cache:
            n = self._start(lab)
            formula = [*lab.constraints(), *self._assume(lab, d.values, None), *lab.error_constraints(n)]
            answer = self._values(formula, lab, None, [error(n)] if d.safe else [])
            self._refine_cache[key] = BOTTOM if answer is None else ErrorFacts(answer[0], d.safe and answer[1])
        return self._refine_cache[key]

    def _edge_formula(self, e: Edge[ConstrTLab]) -> list[FNode]:
        return [
            *e.parent.constraints(Parent()),
            *e.child.constraints(Slot(e.j)),
            *ConstrTLab.consistency_constraints(e.parent, e.child, e.j),
        ]

    @override
    def up(self, e: Edge[ConstrTLab], child: ErrorFacts) -> ErrorFacts | Bottom:
        j, arity = e.j, self.tree.arity
        incoming = {error(j, Parent()): ps.FALSE(), error(arity, Slot(j)): ps.FALSE()}
        edge_error = [c.substitute(incoming) for c in ConstrTLab.edge_error_constraints(e.parent, e.child, j)]
        formula = [*self._edge_formula(e), *self._assume(e.child, child.values, Slot(j)), *edge_error]
        answer = self._values(formula, e.parent, Parent(), [error(j + 1, Parent())] if child.safe else [])
        if answer is None:
            return BOTTOM
        return ErrorFacts(answer[0], child.safe and answer[1])

    @override
    def down(self, e: Edge[ConstrTLab], parent: ErrorFacts) -> ErrorFacts | Bottom:
        formula = [*self._edge_formula(e), *self._assume(e.parent, parent.values, Parent())]
        answer = self._values(formula, e.child, Slot(e.j))
        return BOTTOM if answer is None else ErrorFacts(answer[0], True)

    # the passes --------------------------------------------------------------

    @override
    def _bu_init(self) -> None:
        super()._bu_init()
        for leaf in self.tree.leaves:
            facts = self._bu_result[leaf]
            if not isinstance(facts, Bottom):
                self._bu_result[leaf] = self.refine(leaf, facts)

    @override
    def _bu_compute_state(self, parent: ConstrTLab) -> ErrorFacts | Bottom:
        facts = super()._bu_compute_state(parent)
        return facts if isinstance(facts, Bottom) else self.refine(parent, facts)

    @override
    def apply(self, s: ConstrTLab, d: ErrorFacts) -> ConstrTLab:
        args = s.args()
        return ConstConstrTLab(s, {args[i]: ps.Bool(v) for i, v in d.values.items()})

    @override
    def no_facts(self) -> ErrorFacts:
        return ErrorFacts(frozendict(), False)

    def safe_roots(self) -> frozenset[ConstrTLab]:
        """The roots whose error flag is false in every derivation: their query cannot fire."""
        return frozenset(r for r in self.tree.roots if isinstance(d := self._bu_result_of(r), ErrorFacts) and d.safe)

    def _bu_result_of(self, s: ConstrTLab) -> ErrorFacts | Bottom:
        if not self._fixed:
            self._fix()
        return self._bu_result[s]

    @override
    def outputs(self) -> SymbolicTree[ConstrTLab]:
        tree = self.feasible() if self.prune else self.tree
        safe = self.safe_roots()
        self.log(f"symabs: {len(safe)} of {len(self.tree.roots)} roots safe, {self.queries} SMT queries")
        kept = SymbolicTree(tree.edges, tree.roots - safe, tree.arity, tree.leaves).filter_edges(lambda _: True)

        def rewrite(s: ConstrTLab) -> ConstrTLab:
            d = self.result(s)
            return self.apply(s, self.no_facts() if isinstance(d, Bottom) else d)

        return kept.map(lambda _, s: rewrite(s))
