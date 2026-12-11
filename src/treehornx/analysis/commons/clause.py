"""The CHC system of a tree of TLabs, one predicate for each prefix of collected children.

A predicate is a pair (TLab, slot) (`Predicate`): `slot = j` holds the node after its children 0 .. j are collected,
`slot = None` holds the complete node (all its k+m children are collected, or the node is a leaf). The arguments of a
predicate are, in order:

* pre: `pre_s<i>` of the input slots i ≤ j, or `pre_n` of the complete input node;
* lab: the data of the kept frames (`kept_frames`); the first frame gives only its data fields; with `live_data`
  a frame gives only the data variables live at its pc (`liveness.py`);
* post: `post_s<i>` of the structural slots i ≤ j, or `post_n` of the complete output node, then the trail states;
* the error flag: `e<j+1>`, or `e<k+m>` of the complete node. It is last: on the rb post systems this order gives
  z3 about 6% less work than the flag after pre (rlimit-count at fixed seeds).

The internal constraints of a node (the steps of its label, ψ of the precondition, S1 and S4 of A¬post) are on its
complete predicate only. A clause (`Clause`) is:

* a fact, leaf s: `C(s) and e = err(s) -> (s, None)`;
* an edge (s, c, j): `[(s, j-1)] and (c, None) and link(s, c, j) and e' = ([e] or c.e or err(s, c, j)) -> (s, j)`;
  the edge of the last slot has the head (s, None) and adds `C(s)` and `err(s)`;
* a query, root r: `(r, None) and ψ_F(r.pre_n) and e -> false`, ψ_F on None when the root is not an input node.

A predicate and a clause can carry classes of equal symbols and constants (the result of
`abstract_interpretation/MustEqConstEngine.py`): the symbols are replaced by their representative or constant, the
replaced arguments leave the predicates, and the trivial conjuncts (`x = x`) leave the constraints.

The symbols are those of `analysis/constraints/symbols.py`: the head and the parent premise have the role `Parent()`,
the child the role `Slot(j)`, the root of a query no role.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import Callable, ClassVar, Iterator, Sequence

from frozendict import frozendict
from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, INT, FunctionType, PySMTType

from treehornx import ir
from treehornx.analysis.abstract_interpretation.bottom import Bottom
from treehornx.analysis.abstract_interpretation.eq_const import representatives
from treehornx.analysis.chc.system import clause
from treehornx.analysis.commons import substituted_conjuncts
from treehornx.analysis.constraints import symbols as sy
from treehornx.analysis.constraints.errors import EdgeError, LabelError, States, no_edge_error, no_label_error
from treehornx.analysis.constraints.sdta.SDTAContext import SDTAContext
from treehornx.analysis.constraints.symbols import Parent, Role, Slot
from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.helpers import (
    are_equal_after_rewind,
    child_is_struct,
    field_is_nil,
    get_pfield_ptr,
    is_input_node,
    is_leaf,
    linked_frames,
    points_here,
)
from treehornx.enum_models.labels import ERR, Internal, Lab, TLab, is_initial
from treehornx.enum_models.tainting import TaintPtrCoord
from treehornx.enum_models.TaintingEngine import trail_down, trail_up
from treehornx.symbolic_tree import SymbolicTree


PREDICATE_PREFIX = "THX"
ROOT_SECOND_FRAME = 2
"""The second frame of the root: CHC II copies the data fields of the first frame into it."""


def equal_states(left: States, right: States) -> list[FNode]:
    """Component-wise equality of two states of the same automaton."""
    return [ps.EqualsOrIff(left[state], right[state]) for state in left]


@dataclass(frozen=True, eq=False)
class AnalysisContext:
    """What a check adds to the TLabs: the environment of the run, the precondition SDTA, the negated postcondition
    A¬post and the error functions (`errors.py`). It builds the symbols and the constraints of a node."""

    env: Env
    pre: SDTAContext | None = None
    """The states of the precondition automaton, None without a precondition."""
    post: SDTAContext | None = None
    """The states of the negated postcondition automaton, None without a postcondition."""
    label_error: LabelError = no_label_error
    """The error of a single label, given the A¬post state of its node."""
    edge_error: EdgeError = no_edge_error
    """The error of an edge (parent, child, j), given the A¬post states of both nodes."""
    label_constraints_cache: dict[tuple[Lab, Role | None], tuple[FNode, ...]] = field(
        default_factory=dict[tuple[Lab, Role | None], tuple[FNode, ...]], repr=False
    )
    """`label_constraints` of every (label, role), built on the entry of the label's prefix."""
    live_data: Sequence[frozenset[int]] | None = None
    """The data variables live at each pc (`liveness.live_data_vars`, `--data-liveness`): a frame gives only these
    as arguments of the predicate. None gives every data variable."""

    @property
    def function(self) -> ir.Function:
        return self.env.func

    @property
    def arity(self) -> int:
        """The number of children of a node: k child fields and m allocations."""
        return self.env.k + self.env.m

    @property
    def child_fields(self) -> tuple[int, ...]:
        """The pointer fields that are children of the output tree (all but the parent field)."""
        node = self.function.node
        return tuple(j for j in node.pointer_fields_ids if node.is_child_field(j))

    # symbols -----------------------------------------------------------------

    @staticmethod
    def smt_type(data_type: ir.DataType) -> PySMTType:
        match data_type:
            case ir.DataType.INT:
                return INT
            case ir.DataType.BOOL:
                return BOOL

    def var_symbol(self, var_id: int, index: int, role: Role | None = None) -> FNode:
        return sy.local(var_id, index, self.smt_type(self.function.data_var_type(var_id)), role)

    def var_symbols(self, index: int, role: Role | None = None) -> list[FNode]:
        return [self.var_symbol(v.id, index, role) for v in self.function.data_vars]

    def field_symbol(self, field_id: int, index: int, role: Role | None = None) -> FNode:
        return sy.field(field_id, index, self.smt_type(self.function.data_field_type(field_id)), role)

    def field_symbols(self, index: int, role: Role | None = None) -> list[FNode]:
        return [self.field_symbol(f.id, index, role) for f in self.function.node.data_fields]

    def frame_symbols(self, index: int, role: Role | None = None) -> list[FNode]:
        return [*self.var_symbols(index, role), *self.field_symbols(index, role)]

    def live_var_symbols(self, lab: Lab, index: int, role: Role | None = None) -> list[FNode]:
        """The data variables of the frame `index` of `lab` that are live at its pc (all of them without
        `live_data`)."""
        if self.live_data is None:
            return self.var_symbols(index, role)
        live = self.live_data[lab[index].pc]
        return [self.var_symbol(v.id, index, role) for v in self.function.data_vars if v.id in live]

    _BINARY_OPS: ClassVar[dict[str, Callable[[FNode, FNode], FNode]]] = {
        "+": ps.Plus,
        "-": ps.Minus,
        "*": ps.Times,
        "<": ps.LT,
        "<=": ps.LE,
        ">": ps.GT,
        ">=": ps.GE,
        "==": ps.EqualsOrIff,
        "&&": ps.And,
        "||": ps.Or,
    }
    """The binary operators of the IR. pysmt has no integer division or remainder, so `/` and `%` are not supported."""

    def expr_to_smt(self, expr: ir.DataExpr, index: int, role: Role | None = None) -> FNode:
        """`expr` with every data variable evaluated at the frame `index`."""
        match expr:
            case ir.Const(value, ir.DataType.BOOL):
                return ps.Bool(bool(value))
            case ir.Const(value, ir.DataType.INT):
                return ps.Int(int(value))
            case ir.Var(var_id):
                return self.var_symbol(var_id, index, role)
            case ir.UnOp("-", operand):
                return ps.Minus(ps.Int(0), self.expr_to_smt(operand, index, role))
            case ir.UnOp("!", operand):
                return ps.Not(self.expr_to_smt(operand, index, role))
            case ir.BinOp("!=", left, right):
                return ps.Not(ps.EqualsOrIff(self.expr_to_smt(left, index, role), self.expr_to_smt(right, index, role)))
            case ir.BinOp(op, left, right) if op in self._BINARY_OPS:
                return self._BINARY_OPS[op](self.expr_to_smt(left, index, role), self.expr_to_smt(right, index, role))
            case _:
                raise NotImplementedError(f"Unsupported data expression: {expr}")

    # Lab ---------------------------------------------------------------------

    @staticmethod
    def kept_frames(lab: Lab) -> list[int]:
        """The positions of the frames whose data are arguments of the predicate: the first frame, the last frame
        and every intermediate frame whose `prev` or `next` is not `Internal` (reached or left through another node).
        An intermediate frame of an internal chain is dropped: its data only occur as quantified symbols."""
        a = len(lab)
        return [i for i in range(1, a + 1) if i in (1, a) or lab[i].prev != Internal() or lab[i].next != Internal()]

    def lab_symbols(self, lab: Lab, role: Role | None = None) -> list[FNode]:
        """The data of the kept frames of `lab`; the first frame gives only its data fields (its data variables are
        never read), the other frames their live data variables (`live_var_symbols`) and their data fields."""
        return [
            s
            for i in self.kept_frames(lab)
            for s in (
                self.field_symbols(i, role)
                if i == 1
                else [*self.live_var_symbols(lab, i, role), *self.field_symbols(i, role)]
            )
        ]

    def initial_constraints(self, role: Role | None = None) -> list[FNode]:
        """The root's second frame copies the data fields from the first (CHC II)."""
        return [ps.EqualsOrIff(f2, f1) for f2, f1 in zip(self.field_symbols(2, role), self.field_symbols(1, role))]

    @staticmethod
    def _assign_cond_value(label: Lab, a: int, cond: ir.HeapCond) -> bool:
        """Value of the heap condition evaluated by the internal step leaving the frame label^a."""
        f = label[a]
        match cond:
            case ir.IsNil(p, neg):
                return f.isnil[p] != neg
            case ir.PtrEq(p, q, neg):
                if f.isnil[p] or f.isnil[q]:
                    return (f.isnil[p] == f.isnil[q]) != neg
                return are_equal_after_rewind(label.cut(a), a, p, q) != neg
            case ir.FieldIsNil(_, pfield, neg):
                # p points to the node holding label^a, otherwise the step dereferences nil or rewinds
                return field_is_nil(label.cut(a), a, pfield) != neg

    def psi_internal(self, label: Lab, role: Role | None = None) -> list[FNode]:
        """Data constraints of the internal step from label^{b-1} to the top frame label^b."""
        b = len(label)
        a = b - 1
        f_a, f_b = label[a], label[b]
        vars_value: dict[int, FNode] = {}
        fields_value: dict[int, FNode] = {}
        constraints: list[FNode] = []

        match self.function[f_a.pc]:
            case ir.AssignData(d, expr):
                vars_value[d] = self.expr_to_smt(expr, a, role)
            case ir.AssignCond(d, cond) if not isinstance(f_b.event, ERR):
                vars_value[d] = ps.Bool(self._assign_cond_value(label, a, cond))
            case ir.IfGoto(ir.DataCond(expr), target) if target != f_a.pc + 1:
                cond = self.expr_to_smt(expr, a, role)
                constraints.append(cond if f_b.pc == target else ps.Not(cond))
            case ir.StoreDataField(_, field_id, value) if not isinstance(f_b.event, ERR):
                fields_value[field_id] = self.expr_to_smt(value, a, role)
            case ir.LoadDataField(d, _, field_id) if not isinstance(f_b.event, ERR):
                vars_value[d] = self.field_symbol(field_id, a, role)
            case _:
                pass

        for v in self.function.data_vars:
            value = vars_value.get(v.id, self.var_symbol(v.id, a, role))
            constraints.append(ps.EqualsOrIff(self.var_symbol(v.id, b, role), value))
        for fd in self.function.node.data_fields:
            value = fields_value.get(fd.id, self.field_symbol(fd.id, a, role))
            constraints.append(ps.EqualsOrIff(self.field_symbol(fd.id, b, role), value))
        return constraints

    def _local_constraints(self, label: Lab, role: Role | None) -> list[FNode]:
        """Constraints of the step reaching the top frame of `label`, if any.

        An internal step is constrained by ψ_internal; an external one (CHC IV/V) copies the data fields from the
        frame below in the same node, the data variables being copied by the consistency constraints."""
        b = len(label)
        if b == 1:
            return []
        if label.frame.prev != Internal():
            return [
                ps.EqualsOrIff(f_b, f_below)
                for f_b, f_below in zip(self.field_symbols(b, role), self.field_symbols(b - 1, role))
            ]
        if b == ROOT_SECOND_FRAME and is_initial(label):
            # (Internal(), 2) marks the second frame of the root, it is not a step of the program
            return self.initial_constraints(role)
        return self.psi_internal(label, role)

    def label_constraints(self, label: Lab, role: Role | None = None) -> list[FNode]:
        """Constraints of every step reaching a frame of `label`, including the frames dropped from its arguments.

        The frames dropped by the compression only occur here, so they are quantified variables of the clause."""
        cache = self.label_constraints_cache
        # walk back to the longest prefix already computed, then extend it frame by frame
        missing: list[Lab] = []
        current: Lab | None = label
        while current is not None and (current, role) not in cache:
            missing.append(current)
            current = current.prefix
        cached = () if current is None else cache[current, role]
        for prefix_label in reversed(missing):
            cached = cached + tuple(self._local_constraints(prefix_label, role))
            cache[prefix_label, role] = cached
        return list(cached)

    def lab_consistency(self, parent: Lab, child: Lab, j: int) -> list[FNode]:
        """The data variables agree on every pair of frames of the parent and its j-th child adjacent in the lace."""
        return [
            ps.EqualsOrIff(left, right)
            for i, c in linked_frames(parent, child, j)
            for left, right in zip(self.var_symbols(i, Parent()), self.var_symbols(c, Slot(j)))
        ]

    # Pre ---------------------------------------------------------------------

    @staticmethod
    def _states(ctx: SDTAContext, make: Callable[[str, PySMTType, Role | None], FNode], role: Role | None) -> States:
        """The state of `ctx` whose component `state` is the symbol `make(state, type, role)`."""
        return {state: make(state, INT if kind == "int" else BOOL, role) for state, kind in ctx.states.items()}

    def _pre(self) -> SDTAContext:
        assert self.pre is not None, "no precondition"
        return self.pre

    def _post(self) -> SDTAContext:
        assert self.post is not None, "no postcondition"
        return self.post

    def input_slots(self, label: TLab) -> list[int]:
        """The child fields (the parent field excluded) whose child is an input node."""
        k, node, first = self.env.k, self.function.node, label.lab[1]
        return [j for j in range(k) if node.is_child_field(j) and first.active_child[j]]

    def pre_node(self, role: Role | None = None) -> States:
        """The state of the precondition automaton at the node."""
        return self._states(self._pre(), sy.pre_state, role)

    def pre_slot(self, j: int, role: Role | None = None) -> States:
        """The state of the precondition automaton at the j-th input child, kept as data of the parent."""
        return self._states(self._pre(), lambda state, t, r: sy.pre_slot_state(j, state, t, r), role)

    def pre_psi(self, label: TLab, role: Role | None = None) -> FNode:
        """ψ of the precondition at an input node, on the data fields of the first frame and the states of the input
        children (nil for a child that is not an input node)."""
        ctx = self._pre()
        node = self.function.node
        slots = set(self.input_slots(label))
        children: dict[str, dict[str, FNode] | None] = {
            node.pointer_fields[j].name: (dict(self.pre_slot(j, role)) if j in slots else None)
            for j in range(self.env.k)
            if node.is_child_field(j)
        }
        fields = {f.name: self.field_symbol(f.id, 1, role) for f in node.data_fields}
        return ctx.psi(children, fields, dict(self.pre_node(role)))

    def pre_final(self, label: TLab, role: Role | None = None) -> FNode:
        """ψ_F of the precondition on the state of the node, on None when the node is not an input node (the input
        tree is empty)."""
        state = dict(self.pre_node(role)) if is_input_node(label.lab) else None
        return self._pre().psiF(state)

    def pre_consistency(self, parent: TLab, child: TLab, j: int) -> list[FNode]:
        """The slot j of the parent holds the state of its j-th child."""
        if self.pre is None or not (is_input_node(parent.lab) and j in self.input_slots(parent)):
            return []
        assert is_input_node(child.lab), "the input child of a pair is not an input node"
        return equal_states(self.pre_slot(j, Parent()), self.pre_node(Slot(j)))

    # Post --------------------------------------------------------------------

    @staticmethod
    def has_post_node(label: TLab) -> bool:
        """`label` is the label of an output node (tainted and active)."""
        return bool(label.taint_node) and label.lab.frame.active

    def post_slots(self, label: TLab) -> list[int]:
        """The structural children of an output node."""
        if not self.has_post_node(label):
            return []
        return [j for j in self.child_fields if child_is_struct(label.lab, j, self.env.k)]

    @staticmethod
    def post_keys(label: TLab) -> list[TaintPtrCoord]:
        """The keys of the trails of `label`, in order."""
        return sorted(label.taint_ptr)

    def post_node(self, role: Role | None = None) -> States:
        """The state of A¬post at the node."""
        return self._states(self._post(), sy.post_state, role)

    def post_slot(self, j: int, role: Role | None = None) -> States:
        """The state of A¬post at the j-th structural child, kept as data of the parent."""
        return self._states(self._post(), lambda state, t, r: sy.post_child_state(j, state, t, r), role)

    def post_trail(self, key: TaintPtrCoord, role: Role | None = None) -> States:
        """The state of A¬post carried by the trail of the pointer `key[0]` at the frame `key[1]`."""
        p, i = key
        return self._states(self._post(), lambda state, t, r: sy.post_trail_state(p, i, state, t, r), role)

    def _post_psi(self, label: TLab, role: Role | None) -> FNode:
        """S4: ψ of A¬post at the output node of `label`."""
        ctx = self._post()
        sigma = label.lab
        children: dict[str, dict[str, FNode] | None] = {}
        for j in self.child_fields:
            pfield = self.function.node.pointer_fields[j]
            ptr = get_pfield_ptr(sigma, len(sigma), j)
            if child_is_struct(sigma, j, self.env.k):
                children[pfield.name] = dict(self.post_slot(j, role))
            elif ptr is not None:
                assert ptr in label.taint_ptr, f"the field {pfield.name} of a tainted node seeds no trail"
                children[pfield.name] = dict(self.post_trail(ptr, role))
            else:
                children[pfield.name] = None
        fields = {f.name: self.field_symbol(f.id, len(sigma), role) for f in self.function.node.data_fields}
        return ctx.psi(children, fields, dict(self.post_node(role)))

    def post_constraints(self, label: TLab, role: Role | None = None) -> list[FNode]:
        """S1 and S4 at `label`."""
        constraints: list[FNode] = []
        if self.post is not None and self.has_post_node(label):
            for key in self.post_keys(label):
                if points_here(label.lab, key[1], key[0]):
                    constraints += equal_states(self.post_trail(key, role), self.post_node(role))
            constraints.append(self._post_psi(label, role))
        return constraints

    def post_consistency(self, parent: TLab, child: TLab, j: int) -> list[FNode]:
        """S2 and S3 between `parent` and its j-th child."""
        if self.post is None:
            return []
        constraints: list[FNode] = []
        for child_key, parent_key, _ in trail_up(parent, child, j):
            constraints += equal_states(self.post_trail(parent_key, Parent()), self.post_trail(child_key, Slot(j)))
        for parent_key, child_key, _ in trail_down(parent, child, j):
            constraints += equal_states(self.post_trail(child_key, Slot(j)), self.post_trail(parent_key, Parent()))
        if j in self.post_slots(parent) and self.has_post_node(child):
            constraints += equal_states(self.post_slot(j, Parent()), self.post_node(Slot(j)))
        return constraints

    # error flag --------------------------------------------------------------

    def error_states(self, label: TLab, role: Role | None = None) -> States:
        """The state given to the error functions: the A¬post state of an output node, empty otherwise."""
        if self.post is None or not self.has_post_node(label):
            return {}
        return self.post_node(role)


@dataclass(frozen=True)
class Predicate:
    """The node of `tlab` after its children 0 .. `collected_slots` are collected; None: the complete node.

    `classes` and `constants` are facts on the symbols of the predicate without a role (its arguments and the
    quantified symbols of its constraints) that hold in every derivation: a symbol with a constant becomes the
    constant, another symbol of a class becomes the representative of the class (the first argument of the class,
    else the first symbol by name; `representatives`). The arguments replaced leave the predicate, and the
    constraints are rewritten without their trivial conjuncts (`x = x`)."""

    tlab: TLab
    collected_slots: int | None
    context: AnalysisContext = field(compare=False, repr=False)
    classes: frozenset[frozenset[FNode]] = field(default=frozenset(), repr=False)
    """Disjoint sets of equal symbols (no role)."""
    constants: frozendict[FNode, FNode] = field(default=frozendict(), repr=False)
    """symbol (no role) → its constant."""

    @cached_property
    def _substitution(self) -> dict[FNode, FNode]:
        """The symbols (no role) replaced by `classes` and `constants`, with their representative or constant."""
        if not self.classes and not self.constants:
            return {}
        mapping = representatives(self.classes, self.constants.items(), list(self._raw_arguments(None)))
        assert not isinstance(mapping, Bottom), "two constants in one class"
        return mapping

    @cached_property
    def _role_substitutions(self) -> dict[Role | None, dict[FNode, FNode]]:
        return {None: self._substitution}

    def substitution(self, role: Role | None = None) -> dict[FNode, FNode]:
        """The substitution of `classes` and `constants` on the symbols with `role`."""
        cache = self._role_substitutions
        if role not in cache:
            cache[role] = {
                sy.with_role(s, role): t if t.is_constant() else sy.with_role(t, role)
                for s, t in self._substitution.items()
            }
        return cache[role]

    def flag(self, role: Role | None = None) -> FNode:
        """The error flag: `e<j+1>` after the children 0 .. j, `e<k+m>` for the complete node (it can be replaced by
        the substitution, see `Clause`)."""
        n = self.context.arity if self.collected_slots is None else self.collected_slots + 1
        return sy.error(n, role)

    def _pre_arguments(self, role: Role | None) -> Iterator[FNode]:
        ctx, tlab, j = self.context, self.tlab, self.collected_slots
        if ctx.pre is None or not is_input_node(tlab.lab):
            return
        if j is None:
            yield from ctx.pre_node(role).values()
            return
        for i in ctx.input_slots(tlab):
            if i <= j:
                yield from ctx.pre_slot(i, role).values()

    def _post_arguments(self, role: Role | None) -> Iterator[FNode]:
        ctx, tlab, j = self.context, self.tlab, self.collected_slots
        if ctx.post is None:
            return
        if j is None:
            if ctx.has_post_node(tlab):
                yield from ctx.post_node(role).values()
        else:
            for i in ctx.post_slots(tlab):
                if i <= j:
                    yield from ctx.post_slot(i, role).values()
        for key in ctx.post_keys(tlab):
            yield from ctx.post_trail(key, role).values()

    def _raw_arguments(self, role: Role | None) -> Iterator[FNode]:
        """The arguments before the substitution, in order: the states of the precondition, the data of the label, the
        states of A¬post, the error flag."""
        yield from self._pre_arguments(role)
        yield from self.context.lab_symbols(self.tlab.lab, role)
        yield from self._post_arguments(role)
        yield self.flag(role)

    @cached_property
    def _arguments_by_role(self) -> dict[Role | None, tuple[FNode, ...]]:
        return {}

    def arguments(self, role: Role | None = None) -> tuple[FNode, ...]:
        """The arguments that the substitution keeps (`_raw_arguments` without the replaced symbols), built once for
        each role."""
        cache = self._arguments_by_role
        if role not in cache:
            mapping = self._substitution
            raw = zip(self._raw_arguments(None), self._raw_arguments(role))
            cache[role] = tuple(s for r, s in raw if r not in mapping)
        return cache[role]

    def _raw_constraints(self, role: Role | None) -> Iterator[FNode]:
        if self.collected_slots is not None:
            return
        ctx, tlab = self.context, self.tlab
        yield from ctx.label_constraints(tlab.lab, role)
        if ctx.pre is not None and is_input_node(tlab.lab):
            yield ctx.pre_psi(tlab, role)
        yield from ctx.post_constraints(tlab, role)

    def constraints(self, role: Role | None = None) -> Iterator[FNode]:
        """The internal constraints of the node, on the complete predicate only: the steps of the label, ψ of the
        precondition at an input node, S1 and S4 of A¬post at an output node; with the substitution applied and
        without the trivial conjuncts."""
        mapping = self.substitution(role)
        if not mapping:
            yield from self._raw_constraints(role)
            return
        yield from substituted_conjuncts(self._raw_constraints(role), mapping)

    def symbol(self) -> FNode:
        """The predicate, a pysmt function symbol `THX<tlab id>_<slot or c>`."""
        types = [s.symbol_type() for s in self.arguments()]
        slot = "c" if self.collected_slots is None else str(self.collected_slots)
        tlab_id = self.context.env.get_tlab_id(self.tlab)
        name = f"{PREDICATE_PREFIX}{tlab_id}_{slot}"
        return ps.Symbol(name, FunctionType(BOOL, types))

    def apply(self, role: Role | None = None) -> FNode:
        """The predicate applied to `arguments(role)`."""
        return ps.Function(self.symbol(), list(self.arguments(role)))


@dataclass(frozen=True)
class Clause:
    """A fact (`child_predicate` None), an edge that collects the child `child_predicate` (after `parent_predicate`
    when it is not the first slot), or a query (`head` None, `child_predicate` the complete root).

    `classes` and `constants` are facts on the symbols of the clause, with their roles, that hold in its body. The
    clause applies them together with those of its predicates (each in its role): every symbol of the head, the
    premises and the constraints is replaced by its constant or by the representative of its class (an argument of
    the head first, then of the premises; `representatives`), and the trivial conjuncts (`x = x`) are removed. When
    two constants meet, the body is false."""

    head: Predicate | None
    child_predicate: Predicate | None = None
    parent_predicate: Predicate | None = None
    classes: frozenset[frozenset[FNode]] = field(default=frozenset(), repr=False)
    """Disjoint sets of equal symbols of the clause."""
    constants: frozendict[FNode, FNode] = field(default=frozendict(), repr=False)
    """symbol of the clause → its constant."""

    @property
    def context(self) -> AnalysisContext:
        node = self.head if self.head is not None else self.child_predicate
        assert node is not None, "a clause without predicates"
        return node.context

    @property
    def slot(self) -> int:
        """The index j of the child collected by an edge."""
        assert self.head is not None and self.child_predicate is not None, "not an edge"
        j = self.head.collected_slots
        return self.context.arity - 1 if j is None else j

    def _check(self) -> None:
        head, child, parent = self.head, self.child_predicate, self.parent_predicate
        if head is None:
            assert child is not None and child.collected_slots is None and parent is None, "malformed query"
            return
        if child is None:
            assert head.collected_slots is None and parent is None, "malformed fact"
            return
        j = self.slot
        assert child.collected_slots is None, "the child of an edge is not complete"
        assert head.collected_slots is None or j < self.context.arity - 1, "the last slot gives the complete node"
        if j == 0:
            assert parent is None, "the first slot has no parent premise"
        else:
            assert parent is not None and parent.collected_slots == j - 1, "the parent premise is not the slot j - 1"
            assert parent.tlab is head.tlab, "the parent premise is another node"

    @cached_property
    def _premises_with_roles(self) -> list[tuple[Predicate, Role | None]]:
        self._check()
        if self.head is None:
            assert self.child_predicate is not None
            return [(self.child_predicate, None)]
        if self.child_predicate is None:
            return []
        premises: list[tuple[Predicate, Role | None]] = []
        if self.parent_predicate is not None:
            premises.append((self.parent_predicate, Parent()))
        return [*premises, (self.child_predicate, Slot(self.slot))]

    def premise_predicates(self) -> list[Predicate]:
        """The predicates of the body, in order."""
        return [p for p, _ in self._premises_with_roles]

    @cached_property
    def substitution(self) -> dict[FNode, FNode] | Bottom:
        """The substitution of `classes` and `constants` and of those of the predicates, each in its role; `BOTTOM`
        when two constants meet."""
        nodes = self._premises_with_roles if self.head is None else [(self.head, Parent()), *self._premises_with_roles]
        classes = [*self.classes]
        constants = [*self.constants.items()]
        for p, role in nodes:
            classes += [frozenset(sy.with_role(s, role) for s in cls) for cls in p.classes]
            constants += [(sy.with_role(s, role), c) for s, c in p.constants.items()]
        if not classes and not constants:
            return {}
        order = [a for p, role in nodes for a in p.arguments(role)]
        return representatives(classes, constants, order)

    def _substitute(self, terms: list[FNode]) -> list[FNode]:
        """`terms` after the substitution; a symbol is looked up in the mapping (pysmt checks the whole mapping at
        each `substitute` call)."""
        mapping = self.substitution
        if isinstance(mapping, Bottom) or not mapping:
            return terms
        return [mapping.get(t, t) if t.is_symbol() else t.substitute(mapping) for t in terms]

    @cached_property
    def _head_terms(self) -> list[FNode]:
        return [] if self.head is None else self._substitute(list(self.head.arguments(Parent())))

    def head_terms(self) -> list[FNode]:
        """The arguments of the head, after the substitution (none for a query)."""
        return self._head_terms

    @cached_property
    def _premise_terms(self) -> list[tuple[Predicate, list[FNode]]]:
        return [(p, self._substitute(list(p.arguments(role)))) for p, role in self._premises_with_roles]

    def premise_terms(self) -> list[tuple[Predicate, list[FNode]]]:
        """Each predicate of the body with its arguments, after the substitution."""
        return self._premise_terms

    def premises(self) -> list[FNode]:
        """The predicates of the body, applied."""
        return [ps.Function(p.symbol(), terms) for p, terms in self.premise_terms()]

    def _raw_constraints(self) -> Iterator[FNode]:
        ctx, head, child = self.context, self.head, self.child_predicate
        if head is None:
            assert child is not None
            if ctx.pre is not None:
                yield ctx.pre_final(child.tlab)
            yield child.flag()
            return
        sigma = head.tlab
        yield from head.constraints(Parent())
        if child is None:
            yield ps.EqualsOrIff(head.flag(Parent()), ctx.label_error(sigma, ctx.error_states(sigma, Parent())))
            return
        j, c = self.slot, child.tlab
        yield from ctx.lab_consistency(sigma.lab, c.lab, j)
        yield from ctx.pre_consistency(sigma, c, j)
        yield from ctx.post_consistency(sigma, c, j)
        errors = [
            child.flag(Slot(j)),
            ctx.edge_error(sigma, ctx.error_states(sigma, Parent()), c, ctx.error_states(c, Slot(j)), j),
        ]
        if self.parent_predicate is not None:
            errors.insert(0, self.parent_predicate.flag(Parent()))
        if head.collected_slots is None:
            errors.append(ctx.label_error(sigma, ctx.error_states(sigma, Parent())))
        yield ps.EqualsOrIff(head.flag(Parent()), ps.Or(errors).simplify())

    def constraints(self) -> list[FNode]:
        """The constraints of the body, after the substitution and without the trivial conjuncts; `[false]` when two
        constants meet."""
        self._check()
        mapping = self.substitution
        if isinstance(mapping, Bottom):
            return [ps.FALSE()]
        if not mapping:
            return list(self._raw_constraints())
        return substituted_conjuncts(self._raw_constraints(), mapping)

    def to_formula(self) -> FNode:
        """The Horn clause `body → head` (`FALSE()` for a query)."""
        head = ps.FALSE() if self.head is None else ps.Function(self.head.symbol(), self.head_terms())
        return clause(head, [*self.premises(), *self.constraints()])


def clauses_from_tree(tree: SymbolicTree[TLab], context: AnalysisContext) -> Iterator[Clause]:
    """The clauses of `tree`, labels in the order of `context.env`: the fact of each leaf, the edges of each node by
    slot and child, then the query of each root. The edge of the last slot (k+m-1) has the complete head (None)."""
    env = context.env
    arity = env.k + env.m
    labels = sorted(tree.labels, key=env.get_tlab_id)
    edges = sorted(tree.edges, key=lambda e: (env.get_tlab_id(e.parent), e.j, env.get_tlab_id(e.child)))

    def predicate(tlab: TLab, slot: int | None) -> Predicate:
        return Predicate(tlab, slot, context)

    for label in labels:
        if is_leaf(label.lab):
            yield Clause(predicate(label, None))
    for edge in edges:
        j = edge.j
        head = predicate(edge.parent, None if j == arity - 1 else j)
        parent = predicate(edge.parent, j - 1) if j > 0 else None
        yield Clause(head, predicate(edge.child, None), parent)
    for label in labels:
        if label in tree.roots:
            yield Clause(None, predicate(label, None))
