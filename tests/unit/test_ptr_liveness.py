from dataclasses import replace
from pathlib import Path

import pytest

from treehornx import ir
from treehornx.parser import SubsetError, parse_file, parse_program
from treehornx.ptr_liveness import live_pointers, nullify_dead_pointers


C_FILES = Path(__file__).parent.parent / "integration" / "c_files"

PROGRAM = """
struct node { int data; struct node *left; struct node *right; };

void f(struct node *root) {
    struct node *x;
    struct node *y;
    int a;
    int b;
    x = root->left;
    if (x == NULL)
        a = 0;
    else
        a = x->data;
    y = root->right;
    b = 1;
    while (b > 0) {
        b = y->data;
    }
    root->data = a;
}
"""


@pytest.fixture(scope="module")
def function() -> ir.Function:
    return parse_program(PROGRAM)


def nils_of(function: ir.Function, var: str) -> list[int]:
    v = function.pointer_var_id(var)
    return [pc for pc, s in function if isinstance(s, ir.AssignNil) and s.target == v]


def test_dead_pointer_set_to_nil_after_its_last_read(function: ir.Function) -> None:
    result = nullify_dead_pointers(function)
    x = function.pointer_var_id("x")
    (read,) = [pc for pc, s in result if isinstance(s, ir.LoadDataField) and s.ptr == x]
    assert result[read + 1] == ir.AssignNil(x)


def test_no_nil_on_the_branch_that_proves_it(function: ir.Function) -> None:
    """x is nil on the then branch of `x == NULL`: only the else branch sets it to nil."""
    assert len(nils_of(nullify_dead_pointers(function), "x")) == 1


def test_loop_exit_goes_through_a_trampoline(function: ir.Function) -> None:
    """y dies on the jump that leaves the loop: the jump goes to `y := nil; goto <after the loop>`."""
    result = nullify_dead_pointers(function)
    y = function.pointer_var_id("y")
    (exit_jump,) = [s for _, s in result if isinstance(s, ir.IfGoto) and isinstance(s.cond, ir.DataCond)]
    assert result[exit_jump.target] == ir.AssignNil(y)
    after = result[exit_jump.target + 1]
    assert isinstance(after, ir.Goto)
    assert isinstance(result[after.target], ir.LoadPtrField | ir.StoreDataField | ir.LoadDataField)


def test_root_and_exit_edges_untouched(function: ir.Function) -> None:
    result = nullify_dead_pointers(function)
    assert nils_of(result, function.root.name) == nils_of(function, function.root.name)
    for pc, s in result:
        if isinstance(s, ir.Exit) and pc > 0:
            assert not isinstance(result[pc - 1], ir.AssignNil)


def programs() -> list[ir.Function]:
    functions: list[ir.Function] = []
    for path in sorted(C_FILES.glob("*.c")):
        try:
            functions.append(parse_file(str(path)))
        except SubsetError:
            pass
    return functions


def without_target(s: ir.Stmt) -> ir.Stmt:
    return replace(s, target=0) if isinstance(s, ir.Goto | ir.IfGoto) else s


def align(original: ir.Function, result: ir.Function) -> dict[int, int]:
    """The pc in `result` of each statement of `original` (the inserted statements are `v := nil` and the
    trampolines at the end)."""
    position: dict[int, int] = {}
    j = 0
    for k, s in original:
        while without_target(result[j]) != without_target(s):
            assert isinstance(result[j], ir.AssignNil), (k, j)
            j += 1
        position[k] = j
        j += 1
    return position


def reached(result: ir.Function, pc: int, original_at: dict[int, int]) -> int:
    """The original statement reached from `pc` through inserted nils and trampoline gotos."""
    while pc not in original_at:
        s = result[pc]
        pc = s.target if isinstance(s, ir.Goto) else pc + 1
    return original_at[pc]


@pytest.mark.parametrize("function", programs(), ids=lambda f: f.name)
def test_pass_keeps_the_program(function: ir.Function) -> None:
    """The original statements keep their order, jumps and liveness (a nil goes only to a dead variable), and a
    second pass changes nothing."""
    result = nullify_dead_pointers(function)
    position = align(function, result)
    original_at = {j: k for k, j in position.items()}
    before, after = live_pointers(function), live_pointers(result)
    for k, s in function:
        j = position[k]
        assert after[j] == before[k], (function.name, k)
        if isinstance(s, ir.Goto | ir.IfGoto):
            target = result[j]
            assert isinstance(target, ir.Goto | ir.IfGoto)
            assert reached(result, target.target, original_at) == s.target, (function.name, k)
    for pc, s in result:
        if isinstance(s, ir.AssignNil) and pc not in original_at:
            assert s.target not in after[pc + 1] and s.target != function.ROOT, (function.name, pc)
    assert nullify_dead_pointers(result).statements == result.statements
