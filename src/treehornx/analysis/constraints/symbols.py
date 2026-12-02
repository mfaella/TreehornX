"""The symbols of a node of the CHC systems, independent of the place of the node in a clause.

The place of a node in a clause is its `Role`: `Parent()` names its symbols with the prefix `p_`, `Slot(j)` (the
j-th child) with the prefix `c<j>_`; no role (None) gives the bare names. A symbol is a pysmt symbol that identifies
one argument of a node (or one quantified variable of its constraints), and `with_role(symbol, role)` gives the same
symbol in another place of a clause. Every module builds its variables through the functions below, so the names have
a single definition:

* `local(id, i, type)`: the data variable `id` at the frame i, `<prefix>v<id>_<i>`;
* `field(id, i, type)`: the data field `id` at the frame i, `<prefix>f<id>_<i>`;
* `pre_state(state, type)`: a component of the state of the precondition automaton at the node,
  `<prefix>pre_n_<state>`;
* `pre_slot_state(j, state, type)`: the same component of the state of the j-th input child, kept as data of the
  parent, `<prefix>pre_s<j>_<state>` (`analysis/constraints/pre.py`);
* `post_state(state, type)`, `post_child_state(j, state, type)`, `post_trail_state(p, i, state, type)`: the states
  of A¬post (`analysis/constraints/post.py`), `<prefix>post_n_<state>`, `<prefix>post_s<j>_<state>`,
  `<prefix>post_t<p>_<i>_<state>`;
* `error(n)`: the error flag of a node after its first n children are collected, `<prefix>e<n>`
  (`ConstraintsBuilder.error_constraints`, `edge_error_constraints`);
* `variable(name, type)`: any other symbol, `<prefix><name>`.

`<prefix>` is `prefix_of(role)`; no role gives the bare names (`v<id>_<i>`). No base name starts with `p_` or
`c<j>_`, so `with_role` finds the role of a symbol from its name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, PySMTType


@dataclass(frozen=True, slots=True)
class Parent:
    """The parent of a clause."""


@dataclass(frozen=True, slots=True)
class Slot:
    """The j-th child of a clause."""

    j: int


Role = Parent | Slot


def prefix_of(role: Role | None) -> str:
    """The prefix of the names of the symbols of a node with `role`: `p_`, `c<j>_`, or none."""
    match role:
        case None:
            return ""
        case Parent():
            return "p_"
        case Slot(j):
            return f"c{j}_"


_PREFIX = re.compile(r"p_|c\d+_")


def with_role(symbol: FNode, role: Role | None) -> FNode:
    """The same symbol in another place of a clause: the prefix of its name is replaced by the prefix of `role`."""
    name = symbol.symbol_name()
    match = _PREFIX.match(name)
    base_name = name[match.end() :] if match else name
    return variable(base_name, symbol.symbol_type(), role)


def variable(name: str, type: PySMTType, role: Role | None = None) -> FNode:
    return ps.Symbol(f"{prefix_of(role)}{name}", type)


def local(id: int, index: int, type: PySMTType, role: Role | None = None) -> FNode:
    """The data variable `id` at the frame `index`."""
    return variable(f"v{id}_{index}", type, role)


def field(id: int, index: int, type: PySMTType, role: Role | None = None) -> FNode:
    """The data field `id` at the frame `index`."""
    return variable(f"f{id}_{index}", type, role)


def pre_state(state: str, type: PySMTType, role: Role | None = None) -> FNode:
    """A component of the state of the precondition automaton at the node."""
    return variable(f"pre_n_{state}", type, role)


def pre_slot_state(j: int, state: str, type: PySMTType, role: Role | None = None) -> FNode:
    """The same component of the state of the j-th input child, kept as data of the parent."""
    return variable(f"pre_s{j}_{state}", type, role)


def post_state(state: str, type: PySMTType, role: Role | None = None) -> FNode:
    """A component of the state of A¬post at the node."""
    return variable(f"post_n_{state}", type, role)


def post_child_state(j: int, state: str, type: PySMTType, role: Role | None = None) -> FNode:
    """A component of the state of A¬post at the j-th structural child."""
    return variable(f"post_s{j}_{state}", type, role)


def post_trail_state(p: int, i: int, state: str, type: PySMTType, role: Role | None = None) -> FNode:
    """A component of the state of A¬post carried by the trail of the pointer `p` at the frame `i`."""
    return variable(f"post_t{p}_{i}_{state}", type, role)


def error(n: int, role: Role | None = None) -> FNode:
    """The error flag of a node after its first `n` children are collected (`e<n>`). It is not an argument of
    `ConstrTLab.args`: `ConstrTLab.apply` adds it, so the phases never touch it."""
    return variable(f"e{n}", BOOL, role)
