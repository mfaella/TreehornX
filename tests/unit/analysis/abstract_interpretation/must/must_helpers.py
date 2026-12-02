"""Helpers of the must-analysis tests: `FakeLabel`, a label built by hand, and `sym`/`eq` to write its constraints.

When the real `treehornx.analysis.commons.ConstrTLab` cannot be imported (during the refactor, `enum_models/frame.py`
and other modules are missing), this module installs a stub of it with the same interface (identity, `symbols`,
`args`, `constraints`, `consistency_constraints`) before the engines are imported. `conftest.py` imports it first.
"""

from __future__ import annotations

import re
import sys
import types
from functools import cached_property
from typing import TYPE_CHECKING, Iterable

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, INT
from typing_extensions import override

from treehornx.analysis.constraints.symbols import Parent, Role, Slot, variable, with_role


if TYPE_CHECKING:
    from treehornx.analysis.commons.ConstrTLab import ConstrTLab
else:
    try:
        from treehornx.analysis.commons.ConstrTLab import ConstrTLab
    except ImportError:

        class ConstrTLab:
            def __init__(self, tlab: object, builder: object) -> None:
                self.tlab = tlab
                self.builder = builder

            def key(self) -> tuple[object, ...]:
                return (self.tlab,)

            @cached_property
            def _hash(self) -> int:
                return hash((type(self), self.key()))

            def __hash__(self) -> int:
                return self._hash

            def __eq__(self, other: object) -> bool:
                if self is other:
                    return True
                if type(other) is not type(self):
                    return False
                assert isinstance(other, ConstrTLab)
                return self.key() == other.key()

            def symbols(self, role: Role | None = None) -> list[FNode]:
                raise NotImplementedError

            def args(self, role: Role | None = None) -> list[FNode]:
                raise NotImplementedError

            def constraints(self, role: Role | None = None) -> list[FNode]:
                raise NotImplementedError

            def rename(self, expr: FNode, role: Role | None = None) -> FNode:
                return expr

            @staticmethod
            def consistency_constraints(parent: ConstrTLab, child: ConstrTLab, j: int) -> list[FNode]:
                return parent.consistency(child, j)

            def consistency(self, child: ConstrTLab, j: int) -> list[FNode]:
                raise NotImplementedError

        _stub = types.ModuleType("treehornx.analysis.commons.ConstrTLab")
        _stub.ConstrTLab = ConstrTLab  # type: ignore[attr-defined]
        sys.modules["treehornx.analysis.commons.ConstrTLab"] = _stub


# ----------------------------------------------------------------------------- helpers for the tests


def sym(name: str, role: Role | None = None) -> FNode:
    """A symbol; the names `b<digits>` (`b1`, `b2`, …) are Bool, the others Int."""
    type_ = BOOL if re.fullmatch(r"b\d+", name) else INT
    return variable(name, type_, role)


def term(a: FNode | int | bool) -> FNode:
    """`a` as a term, a Python int or bool becomes a constant."""
    if isinstance(a, bool):
        return ps.Bool(a)
    return ps.Int(a) if isinstance(a, int) else a


def eq(a: FNode | int | bool, b: FNode | int | bool) -> FNode:
    return ps.EqualsOrIff(term(a), term(b))


def _with_role(expr: FNode, role: Role | None) -> FNode:
    mapping: dict[FNode, FNode] = {v: with_role(v, role) for v in expr.get_free_variables()}
    return expr.substitute(mapping)


class FakeLabel(ConstrTLab):
    """A label named `name` with the arguments `args` and the constraints `cons`, both on the bare symbols (`sym(n)`);
    the constraints may use symbols that are not arguments (quantified): `symbols()` gives them after the arguments.
    `links[(child, j)]` are the pairs
    (parent symbol, child symbol) equal on the edge to the j-th child `child` (a name), `extra[(child, j)]` more
    constraints of the edge, on the symbols with the roles `Parent()` and `Slot(j)`."""

    def __init__(
        self,
        name: str,
        args: Iterable[str],
        cons: Iterable[FNode] = (),
        links: dict[tuple[str, int], list[tuple[str, str]]] | None = None,
        extra: dict[tuple[str, int], list[FNode]] | None = None,
    ) -> None:
        super().__init__(name, None)  # pyright: ignore[reportArgumentType]
        self.name = name
        self._args = tuple(sym(a) for a in args)
        self.cons = list(cons)
        quantified = {v for c in self.cons for v in c.get_free_variables()} - set(self._args)
        self._symbols = self._args + tuple(sorted(quantified, key=FNode.symbol_name))
        self.links = links or {}
        self.extra = extra or {}

    @override
    def __repr__(self) -> str:
        return f"FakeLabel({self.name})"

    @override
    def symbols(self, role: Role | None = None) -> list[FNode]:
        """The arguments, then the quantified symbols of the constraints (in name order)."""
        return [with_role(s, role) for s in self._symbols]

    @override
    def args(self, role: Role | None = None) -> list[FNode]:
        return [with_role(s, role) for s in self._args]

    @override
    def constraints(self, role: Role | None = None) -> list[FNode]:
        return [_with_role(c, role) for c in self.cons]

    @override
    def consistency(self, child: ConstrTLab, j: int) -> list[FNode]:
        assert isinstance(child, FakeLabel)
        pairs = self.links.get((child.name, j), [])
        return [eq(sym(a, Parent()), sym(b, Slot(j))) for a, b in pairs] + self.extra.get((child.name, j), [])
