"""Liveness of the pointer variables and nullification of the dead ones, an IR pass (`--ptr-liveness`).

A pointer variable that stays on a node after its last read splits the labels: every later frame keeps its nil bit
and the node keeps the frame of its last update, so labels that differ only by where a dead variable points are
enumerated apart. `nullify_dead_pointers` sets every pointer variable to nil on the CFG edges where it dies. It changes
no read (on every path the variable is assigned again before it is read) and leaves the root, the output, as it is,
so the verdicts do not change. Lab labels, m = 1: AVL insertion with heights 5507 -> 2235, rb delete 30416 -> 2288.
"""

from dataclasses import replace

from treehornx import ir


def pointer_uses(s: ir.Stmt, root: int) -> frozenset[int]:
    """The pointer variables that `s` reads: sources, dereferenced pointers, pointers of a condition; Exit reads the
    root, the output."""
    if isinstance(s, (ir.AssignPtr, ir.LoadPtrField)):
        return frozenset((s.source,))
    if isinstance(s, ir.StorePtrField):
        return frozenset((s.ptr, s.source))
    if isinstance(s, (ir.StoreNilField, ir.LoadDataField, ir.StoreDataField, ir.Free)):
        return frozenset((s.ptr,))
    if isinstance(s, (ir.IfGoto, ir.AssignCond)):
        c = s.cond
        if isinstance(c, ir.PtrEq):
            return frozenset((c.left, c.right))
        if isinstance(c, (ir.IsNil, ir.FieldIsNil)):
            return frozenset((c.ptr,))
        return frozenset()
    if isinstance(s, ir.Exit):
        return frozenset((root,))
    return frozenset()


def pointer_defs(s: ir.Stmt) -> frozenset[int]:
    """The pointer variable that `s` assigns."""
    if isinstance(s, (ir.AssignNil, ir.AssignPtr, ir.LoadPtrField, ir.New)):
        return frozenset((s.target,))
    return frozenset()


def live_pointers(function: ir.Function) -> list[frozenset[int]]:
    """The pointer variables live at the entry of each statement (least fixpoint of
    live(pc) = uses(pc) | (live of the successors - defs(pc)))."""
    statements = function.statements
    live = [frozenset[int]() for _ in statements]
    changed = True
    while changed:
        changed = False
        for pc in reversed(range(len(statements))):
            s = statements[pc]
            after = frozenset[int]().union(*(live[t] for t in function.successors(pc)))
            new = pointer_uses(s, function.ROOT) | (after - pointer_defs(s))
            if new != live[pc]:
                live[pc] = new
                changed = True
    return live


def nil_on_edge(function: ir.Function, pc: int, succ: int) -> frozenset[int]:
    """The pointer variables nil on the edge pc -> succ with no new statement: set to nil by pc, proved nil by the
    branch of pc, or set to nil by the run of `v := nil` statements at succ."""
    s = function.statements[pc]
    known = set(pointer_defs(s)) if isinstance(s, ir.AssignNil) else set[int]()
    if isinstance(s, ir.IfGoto) and isinstance(s.cond, ir.IsNil) and s.target != pc + 1:
        # `if p == nil goto` taken, or `if p != nil goto` not taken
        if (succ == s.target) != s.cond.negated:
            known.add(s.cond.ptr)
    while succ < len(function.statements) and isinstance(function.statements[succ], ir.AssignNil):
        known |= pointer_defs(function.statements[succ])
        succ += 1
    return frozenset(known)


def dying_on_edge(function: ir.Function, live: list[frozenset[int]], pc: int, succ: int) -> list[int]:
    """The pointer variables to set to nil on the edge pc -> succ: live at pc or assigned by pc, dead at succ, not
    already nil on the edge, not the root. None on an edge into Exit (the measured systems do not change)."""
    if isinstance(function.statements[succ], ir.Exit):
        return []
    s = function.statements[pc]
    dying = (live[pc] | pointer_defs(s)) - live[succ] - nil_on_edge(function, pc, succ)
    return sorted(dying - {function.ROOT})


def nullify_dead_pointers(function: ir.Function) -> ir.Function:
    """Inserts `v := nil` on every CFG edge where the pointer variable v dies (`dying_on_edge`): after the statement
    on a fall-through edge, before the jump of a Goto, and in a trampoline (the nils, then a Goto to the target)
    appended at the end for the jump of an IfGoto."""
    live = live_pointers(function)

    def nils(variables: list[int]) -> list[ir.Stmt]:
        return [ir.AssignNil(v) for v in variables]

    body: list[ir.Stmt] = []
    start: list[int] = []  # the new pc of each statement
    jumps: list[tuple[int, ir.Goto | ir.IfGoto, list[int]]] = []  # (new pc, jump, variables dying on the jump)
    for pc, s in enumerate(function.statements):
        start.append(len(body))
        if isinstance(s, ir.Goto):
            body += nils(dying_on_edge(function, live, pc, s.target))
            jumps.append((len(body), s, []))
            body.append(s)
        elif isinstance(s, ir.IfGoto):
            jumps.append((len(body), s, dying_on_edge(function, live, pc, s.target)))
            body.append(s)
            body += nils(dying_on_edge(function, live, pc, pc + 1))
        elif isinstance(s, ir.Exit):
            body.append(s)
        else:
            body.append(s)
            body += nils(dying_on_edge(function, live, pc, pc + 1))
    for at, jump, dying in jumps:
        if dying:
            body[at] = replace(jump, target=len(body))
            body += [*nils(dying), ir.Goto(start[jump.target])]
        else:
            body[at] = replace(jump, target=start[jump.target])
    return replace(function, statements=tuple(body))
