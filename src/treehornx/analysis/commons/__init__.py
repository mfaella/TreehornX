"""Parts shared by the analyses: `ConstrTLab`, `symbol_generator` and `non_trivial_conjuncts`."""

from __future__ import annotations

from typing import Iterable, Iterator

from pysmt.fnode import FNode
from pysmt.rewritings import conjunctive_partition
from pysmt.typing import INT, PySMTType

from treehornx.analysis.commons.ConstrTLab import ConstrTLab
from treehornx.analysis.constraints.symbols import variable


def symbol_generator(n: int, type: PySMTType) -> Iterator[FNode]:
    """`n` symbols of type `type` with no role: `I1 .. In` for `Int`, `B1 .. Bn` for `Bool`."""
    prefix = "I" if type is INT else "B"
    for i in range(1, n + 1):
        yield variable(f"{prefix}{i}", type)


def non_trivial_conjuncts(constraints: Iterable[FNode]) -> list[FNode]:
    """`constraints` simplified and split into their top-level conjuncts, without the true ones (such as `x = x`
    after a substitution)."""
    return [c for constraint in constraints for c in conjunctive_partition(constraint.simplify()) if not c.is_true()]


__all__ = ["ConstrTLab", "non_trivial_conjuncts", "symbol_generator"]
