import shutil
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from typing import IO, Iterable

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.smtlib.commands import DECLARE_FUN
from pysmt.smtlib.script import SmtLibCommand

from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import Parent, Slot, error
from treehornx.enum_models.labels import get_tlab_id
from treehornx.symbolic_tree import Edge, SymbolicTree


def clause(head: FNode, body: Iterable[FNode]) -> FNode:
    """The Horn clause `body → head` as a pysmt formula, `head` is `FALSE()` for a query. Its free variables (the
    predicates excluded) are universally quantified when it is printed."""
    return ps.Implies(ps.And(list(body)), head)


def is_query(clause: FNode) -> bool:
    return clause.arg(1).is_false()


def predicates(clause: FNode) -> list[FNode]:
    """The predicates (function symbols) applied in `clause`."""
    return [s for s in clause.get_free_variables() if s.symbol_type().is_function_type()]


def clause_to_smt(clause: FNode) -> str:
    """`(assert (forall (...) clause))` over the free variables of `clause` that are not predicates."""
    variables = sorted(
        (s for s in clause.get_free_variables() if not s.symbol_type().is_function_type()), key=FNode.symbol_name
    )
    return f"(assert {ps.ForAll(variables, clause).to_smtlib(daggify=False)})"


def declaration(predicate: FNode) -> str:
    return SmtLibCommand(DECLARE_FUN, [predicate]).serialize_to_string(daggify=False)


def write_horn(clauses: Iterable[FNode], out: IO[str]) -> None:
    """Writes the HORN script of `clauses`, declaring the predicates they use.

    The clauses are consumed once: each one is spooled to a temporary file while the used predicates are
    collected, then copied after the declarations, so a lazily generated system is never held in memory."""
    used: dict[str, FNode] = {}
    with tempfile.TemporaryFile("w+") as spool:
        for c in clauses:
            for predicate in predicates(c):
                used.setdefault(predicate.symbol_name(), predicate)
            spool.write(clause_to_smt(c))
            spool.write("\n")

        out.write("(set-logic HORN)\n")
        for name in sorted(used):
            out.write(declaration(used[name]))
            out.write("\n")
        out.write("\n")
        spool.seek(0)
        shutil.copyfileobj(spool, out)
        out.write("(check-sat)\n")


@dataclass
class CHCSystem:
    predicates: list[FNode] = field(default_factory=list[FNode])
    clauses: list[FNode] = field(default_factory=list[FNode])

    def queries(self) -> list[FNode]:
        """The clauses with head False, in order."""
        return [c for c in self.clauses if is_query(c)]

    def write(self, out: IO[str]) -> None:
        write_horn(self.clauses, out)

    def to_smt(self) -> str:
        """The SMT-LIB script of the system, only the predicates used by some clause are declared."""
        clauses = self.clauses
        lines = ["(set-logic HORN)"]
        used = {p.symbol_name(): p for c in clauses for p in predicates(c)}
        lines += [declaration(used[name]) for name in sorted(used)]
        lines.append("")
        lines += [clause_to_smt(c) for c in clauses]
        lines.append("(check-sat)")
        return "\n".join(lines) + "\n"

    @staticmethod
    def from_tree(tree: SymbolicTree[ConstrTLab]) -> "CHCSystem":
        """The CHC system of `tree`. Every label L has the predicates `THX<id>_<n>` (n = 0 .. arity): the
        arguments of L and the error flag after its first n children are collected (`ConstrTLab.apply`).

        * base, L with children: `constraints(L) ∧ e0 = error(L) → THX<L>_0`;
        * leaf L: `constraints(L) ∧ e<a> = error(L) → THX<L>_<a>`, a = arity;
        * edge (P, C, j): `THX<P>_j ∧ THX<C>_<a> ∧ consistency(P, C, j) ∧ p_e<j+1> = (or p_e<j> c<j>_e<a>
          error(P, C, j)) → THX<P>_<j+1>`;
        * query, root R: `THX<R>_<a> ∧ e<a> → false`.

        sat = no error is reachable."""
        arity = tree.arity
        labels = sorted(tree.labels, key=lambda label: get_tlab_id(label.tlab))
        ids: dict[ConstrTLab, int] = {label: i for i, label in enumerate(labels)}

        children: defaultdict[ConstrTLab, defaultdict[int, list[ConstrTLab]]] = defaultdict(
            lambda: defaultdict(list[ConstrTLab])
        )
        for edge in tree.edges:
            children[edge.parent][edge.j].append(edge.child)

        def apply(label: ConstrTLab, n: int, role: Parent | Slot | None = None) -> FNode:
            return label.apply(role, f"{ids[label]}_{n}")

        def edge_clause(edge: Edge[ConstrTLab]) -> FNode:
            parent, child, j = edge.parent, edge.child, edge.j
            body = [
                apply(parent, j, Parent()),
                apply(child, arity, Slot(j)),
                *ConstrTLab.consistency_constraints(parent, child, j),
                *ConstrTLab.edge_error_constraints(parent, child, j),
            ]
            return clause(apply(parent, j + 1, Parent()), body)

        clauses: list[FNode] = []
        for label in labels:
            start = arity if label in tree.leaves else 0
            body = [*label.constraints(), *label.error_constraints(start)]
            clauses.append(clause(apply(label, start), body))
            by_slot = children.get(label)
            if by_slot is None:
                continue
            for j in range(arity):
                for child in sorted(by_slot[j], key=ids.__getitem__):
                    clauses.append(edge_clause(Edge(label, child, j)))

        for root in labels:
            if root in tree.roots:
                body = [apply(root, arity), error(arity)]
                clauses.append(clause(ps.FALSE(), body))

        used = {p.symbol_name(): p for c in clauses for p in predicates(c)}
        return CHCSystem(predicates=list(used.values()), clauses=clauses)
