"""Slicing of the arguments of the predicates (`--slice`): removes the arguments that are constrained only by
equalities between variables, or not constrained at all.

Each clause is first normalized (`normalize`): the variables joined by the copies `x = y` (both sides variables)
are replaced by one representative (the first of them in the clause) and the copies are removed. The arguments of the
applications must be variables or constants: the encoding gives no other term, and the must analysis puts constants
only in heads. The remaining conjuncts are definitions `x = t` (x a variable not in t) or guards (everything else,
the query flag `e` included). A position (P, i) of a predicate is:

* free (greatest fixpoint, `free_positions`): in every clause with head P, the i-th head argument is a variable that
  no guard reads, that has no definition and is read by none, that is no other head argument, and whose premise
  arguments are at free positions. Then the least model of P holds every value at (P, i): the position is
  unconstrained.
* needed (least fixpoint, `needed_positions`): it is a premise argument, at a position that is not free, that is a
  constant or a variable that matters. A variable matters when a guard reads it, a definition of a variable that
  matters reads it, it is a head argument at a needed position, it has two sources (definitions, premise arguments at
  positions that are not free: their equality is a constraint), or it is on a cycle of definitions.

Every position that is not needed is removed from the applications (`slice_arguments`), and with it the definitions
of the variables that do not matter. The system stays equisatisfiable: the normalization replaces equal variables by
one of them; removing arguments and conjuncts only weakens the system; and a derivation of the sliced system lifts to
the original one by giving each variable that does not matter the value of its only source (or any value without a
source) and each free position the value of its variable.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Sequence

from pysmt import shortcuts as ps
from pysmt.fnode import FNode
from pysmt.typing import BOOL, FunctionType

from treehornx.analysis.transform.horn import HornClause, signature, symbols_in_order
from treehornx.utils.union_find import UnionFind


Position = tuple[FNode, int]
"""A predicate and the index of one of its arguments."""


def _is_variable(t: FNode) -> bool:
    return t.is_symbol() and not t.symbol_type().is_function_type()


def _is_copy(conj: FNode) -> bool:
    return (conj.is_equals() or conj.is_iff()) and all(_is_variable(t) for t in conj.args())


def _substituted(conjuncts: Sequence[FNode], mapping: dict[FNode, FNode]) -> tuple[FNode, ...]:
    """`conjuncts` after `mapping`, in order and not simplified. pysmt checks the whole mapping at each `substitute`
    call, so the conjuncts are substituted together, in one conjunction."""
    if len(conjuncts) < 2:  # noqa: PLR2004
        return tuple(conj.substitute(mapping) for conj in conjuncts)
    conjunction = ps.And(conjuncts).substitute(mapping)
    if conjunction.is_and() and len(conjunction.args()) == len(conjuncts):
        return conjunction.args()
    return tuple(conj.substitute(mapping) for conj in conjuncts)


def normalize(c: HornClause) -> HornClause:
    """`c` without its copies `x = y`: the variables of each class of the copies are replaced by the first of them in
    the clause (head, premises, constraints)."""
    copies = [conj for conj in c.constraints if _is_copy(conj)]
    if not copies:
        return c
    uf: UnionFind[FNode] = UnionFind()
    for conj in copies:
        uf.union(*conj.args())
    atoms = ([c.head] if c.head is not None else []) + list(c.premises)
    order = {s: n for n, s in enumerate(symbols_in_order([*atoms, *c.constraints]))}
    mapping: dict[FNode, FNode] = {}
    for members in uf.to_sets():
        representative = min(members, key=order.__getitem__)
        mapping.update((s, representative) for s in members if s != representative)

    def apply(a: FNode) -> FNode:
        return ps.Function(a.function_name(), [mapping.get(t, t) for t in a.args()])

    rest = [conj for conj in c.constraints if not _is_copy(conj)]
    head = None if c.head is None else apply(c.head)
    return HornClause(head, tuple(apply(p) for p in c.premises), _substituted(rest, mapping))


def _definition(conj: FNode) -> tuple[FNode | None, list[FNode]]:
    """The variable that `conj` defines (`x = t`, x not in t; None for a guard) and the variables it reads."""
    if conj.is_equals() or conj.is_iff():
        left, right = conj.args()
        for x, t in ((left, right), (right, left)):
            if _is_variable(x):
                read = list(symbols_in_order([t]))
                if x not in read:
                    return x, read
    return None, list(symbols_in_order([conj]))


@dataclass
class _ClauseGraph:
    """A normalized clause and what the analyses read from it. Its variables are numbered 0 .. n-1; a port holds the
    number of its variable, or None for a constant."""

    clause: HornClause
    """The normalized clause."""
    variables: int
    """The number of variables."""
    head_ports: list[tuple[int, int | None]]
    """(argument index, variable) of each argument of the head."""
    premise_ports: list[tuple[FNode, int, int | None]]
    """(predicate, argument index, variable) of each argument of the premises."""
    guarded: set[int]
    """The variables that a guard reads, or that are on a cycle of definitions."""
    definitions: list[int]
    """The number of definitions of each variable."""
    depends: list[set[int]]
    """The variables read by the definitions of each variable."""
    feeds: set[int]
    """The variables read by some definition."""
    head_count: list[int]
    """The number of head arguments of each variable."""
    conjuncts: list[tuple[FNode, int | None]]
    """Each conjunct with the variable it defines, None for a guard (always kept)."""


def _graph(original: HornClause) -> _ClauseGraph:
    c = normalize(original)
    index: dict[FNode, int] = {}

    def var(s: FNode) -> int:
        return index.setdefault(s, len(index))

    def port(t: FNode) -> int | None:
        if _is_variable(t):
            return var(t)
        if t.is_constant():
            return None
        raise ValueError(f"the slicing takes variables or constants as arguments, not {t.serialize()}")

    head_ports = [] if c.head is None else [(i, port(t)) for i, t in enumerate(c.head.args())]
    premise_ports = [(p.function_name(), i, port(t)) for p in c.premises for i, t in enumerate(p.args())]
    items = [(conj, *_definition(conj)) for conj in c.constraints]
    for _, x, read in items:
        if x is not None:
            var(x)
        for s in read:
            var(s)

    n = len(index)
    guarded: set[int] = set()
    definitions = [0] * n
    depends: list[set[int]] = [set[int]() for _ in range(n)]
    conjuncts: list[tuple[FNode, int | None]] = []
    for conj, x, read in items:
        if x is None:
            guarded.update(index[s] for s in read)
            conjuncts.append((conj, None))
            continue
        k = index[x]
        definitions[k] += 1
        depends[k].update(index[s] for s in read)
        conjuncts.append((conj, k))
    guarded |= _on_cycles(depends)
    feeds = {d for k in range(n) for d in depends[k]}
    head_count = [0] * n
    for _, k in head_ports:
        if k is not None:
            head_count[k] += 1
    return _ClauseGraph(c, n, head_ports, premise_ports, guarded, definitions, depends, feeds, head_count, conjuncts)


def _on_cycles(depends: Sequence[set[int]]) -> set[int]:
    """The variables on a cycle of the graph k -> depends[k] (Tarjan's strongly connected components, iterative). A
    definition does not read its own variable, so there is no self-loop."""
    n = len(depends)
    order = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    stack: list[int] = []
    result: set[int] = set()
    counter = 0
    for start in range(n):
        if order[start] != -1 or not depends[start]:
            continue
        work: list[tuple[int, list[int]]] = [(start, list(depends[start]))]
        order[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack[start] = True
        while work:
            v, succ = work[-1]
            if succ:
                w = succ.pop()
                if order[w] == -1:
                    order[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack[w] = True
                    work.append((w, list(depends[w])))
                elif on_stack[w]:
                    low[v] = min(low[v], order[w])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == order[v]:
                component: list[int] = []
                while True:
                    w = stack.pop()
                    on_stack[w] = False
                    component.append(w)
                    if w == v:
                        break
                if len(component) > 1:
                    result.update(component)
    return result


@dataclass
class SliceStats:
    positions: int = 0
    """The positions of the predicates."""
    free: int = 0
    """The free positions (all removed)."""
    removed: int = 0
    """The removed positions, the free ones included."""
    removed_positions: set[Position] = field(default_factory=set[Position])


def free_positions(graphs: Sequence[_ClauseGraph]) -> set[Position]:
    """The free positions: greatest fixpoint, from every position of every predicate."""
    free: set[Position] = set()
    for g in graphs:
        c = g.clause
        for a in ([c.head] if c.head is not None else []) + list(c.premises):
            free.update((a.function_name(), i) for i in range(len(a.args())))
    by_premise: dict[FNode, list[int]] = defaultdict(list)
    for n, g in enumerate(graphs):
        for p in set(g.clause.premise_symbols):
            by_premise[p].append(n)
    work = [n for n, g in enumerate(graphs) if g.clause.head is not None]
    queued = set(work)
    while work:
        n = work.pop()
        queued.discard(n)
        g = graphs[n]
        head = g.clause.head_symbol
        if head is None:
            continue
        bound = [False] * g.variables
        for predicate, i, k in g.premise_ports:
            if k is not None and (predicate, i) not in free:
                bound[k] = True
        changed = False
        for i, k in g.head_ports:
            if (head, i) not in free:
                continue
            if k is None or bound[k] or k in g.guarded or g.definitions[k] or k in g.feeds or g.head_count[k] > 1:
                free.discard((head, i))
                changed = True
        if changed:
            for m in by_premise[head]:
                if m not in queued:
                    queued.add(m)
                    work.append(m)
    return free


def _mattering(g: _ClauseGraph, needed: set[Position], free: set[Position]) -> list[bool]:
    """The variables of the clause that matter."""
    sources = list(g.definitions)
    for predicate, i, k in g.premise_ports:
        if k is not None and (predicate, i) not in free:
            sources[k] += 1
    matters = [False] * g.variables
    seeds = set(g.guarded) | {k for k in range(g.variables) if sources[k] > 1}
    head = g.clause.head_symbol
    if head is not None:
        seeds |= {k for i, k in g.head_ports if k is not None and (head, i) in needed}
    stack: list[int] = []
    for k in seeds:
        matters[k] = True
        stack.append(k)
    while stack:
        k = stack.pop()
        for d in g.depends[k]:
            if not matters[d]:
                matters[d] = True
                stack.append(d)
    return matters


def needed_positions(graphs: Sequence[_ClauseGraph], free: set[Position]) -> set[Position]:
    """The needed positions: least fixpoint."""
    needed: set[Position] = set()
    by_head: dict[FNode, list[int]] = defaultdict(list)
    for n, g in enumerate(graphs):
        if g.clause.head_symbol is not None:
            by_head[g.clause.head_symbol].append(n)
    work = list(range(len(graphs)))
    queued = set(work)
    while work:
        n = work.pop()
        queued.discard(n)
        g = graphs[n]
        matters = _mattering(g, needed, free)
        for predicate, i, k in g.premise_ports:
            position = (predicate, i)
            if position not in free and position not in needed and (k is None or matters[k]):
                needed.add(position)
                for m in by_head[predicate]:
                    if m not in queued:
                        queued.add(m)
                        work.append(m)
    return needed


def slice_arguments(clauses: Sequence[HornClause], stats: SliceStats | None = None) -> list[HornClause]:
    """The normalized `clauses` without the positions that are not needed and without the definitions of the
    variables that do not matter. A predicate that loses arguments is renamed `<name>_s` (a name has one type in a
    pysmt environment); one that would lose all of them keeps the last one."""
    graphs = [_graph(c) for c in clauses]
    free = free_positions(graphs)
    needed = needed_positions(graphs, free)

    renamed: dict[FNode, tuple[FNode, list[int]]] = {}

    def apply(a: FNode) -> FNode:
        p = a.function_name()
        if p not in renamed:
            types = signature(p)
            kept = [i for i in range(len(types)) if (p, i) in needed]
            if not kept and types:
                # pysmt has no application without arguments: keep the last one (it only weakens the clauses less)
                kept = [len(types) - 1]
            if stats is not None:
                stats.positions += len(types)
                stats.free += sum((p, i) in free for i in range(len(types)))
                stats.removed += len(types) - len(kept)
                stats.removed_positions.update((p, i) for i in range(len(types)) if i not in kept)
            if len(kept) == len(types):
                renamed[p] = (p, kept)
            else:
                symbol = ps.Symbol(f"{p.symbol_name()}_s", FunctionType(BOOL, [types[i] for i in kept]))
                renamed[p] = (symbol, kept)
        symbol, kept = renamed[p]
        if symbol is p:
            return a
        args = a.args()
        return ps.Function(symbol, [args[i] for i in kept])

    result: list[HornClause] = []
    for g in graphs:
        c = g.clause
        matters = _mattering(g, needed, free)
        constraints = tuple(conj for conj, k in g.conjuncts if k is None or matters[k])
        head = None if c.head is None else apply(c.head)
        result.append(HornClause(head, tuple(apply(p) for p in c.premises), constraints))
    return result
