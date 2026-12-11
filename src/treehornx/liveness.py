"""Backward liveness on the CFG of a function, and the liveness of the data variables (`--data-liveness`).

`live_variables` is the least fixpoint live(pc) = uses(pc) | (live of the successors - defs(pc)), shared by the
pointer variables (`ptr_liveness.py`) and the data variables (`live_data_vars`). A frame holds the state at the entry
of its pc, so a data variable dead at the pc of a frame is never read before it is assigned again: its value at that
frame does not matter, and the frame does not need it as an argument of its predicate (`AnalysisContext.lab_symbols`).
The symbol stays in the constraints of the label and of the links, where it is a quantified variable.
"""

from __future__ import annotations

from typing import Callable

from treehornx import ir


def live_variables(
    function: ir.Function, uses: Callable[[ir.Stmt], frozenset[int]], defs: Callable[[ir.Stmt], frozenset[int]]
) -> list[frozenset[int]]:
    """The variables live at the entry of each statement: least fixpoint of
    live(pc) = uses(pc) | (live of the successors - defs(pc))."""
    statements = function.statements
    live = [frozenset[int]() for _ in statements]
    changed = True
    while changed:
        changed = False
        for pc in reversed(range(len(statements))):
            s = statements[pc]
            after = frozenset[int]().union(*(live[t] for t in function.successors(pc)))
            new = uses(s) | (after - defs(s))
            if new != live[pc]:
                live[pc] = new
                changed = True
    return live


def expr_vars(expr: ir.DataExpr) -> frozenset[int]:
    """The data variables that `expr` reads."""
    match expr:
        case ir.Var(var_id):
            return frozenset((var_id,))
        case ir.UnOp(_, operand):
            return expr_vars(operand)
        case ir.BinOp(_, left, right):
            return expr_vars(left) | expr_vars(right)
        case _:
            return frozenset()


def data_uses(s: ir.Stmt) -> frozenset[int]:
    """The data variables that `s` reads: the expression of an assignment, the value stored into a data field, a
    data condition."""
    if isinstance(s, ir.AssignData):
        return expr_vars(s.expr)
    if isinstance(s, ir.StoreDataField):
        return expr_vars(s.value)
    if isinstance(s, ir.IfGoto) and isinstance(s.cond, ir.DataCond):
        return expr_vars(s.cond.expr)
    return frozenset()


def data_defs(s: ir.Stmt) -> frozenset[int]:
    """The data variable that `s` assigns."""
    if isinstance(s, (ir.AssignData, ir.AssignCond, ir.LoadDataField)):
        return frozenset((s.target,))
    return frozenset()


def live_data_vars(function: ir.Function) -> list[frozenset[int]]:
    """The data variables live at the entry of each statement. Exit reads none: the output is the heap."""
    return live_variables(function, data_uses, data_defs)
