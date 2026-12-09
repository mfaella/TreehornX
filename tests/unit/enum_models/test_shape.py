"""Every tree-shape check fires on the program built to violate it, and none fires on programs keeping a tree."""

from pathlib import Path

import pytest

from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.LabEngine import LabEngine
from treehornx.enum_models.shape import ShapeError, label_errors, pair_errors
from treehornx.enum_models.TaintingEngine import TaintingEngine
from treehornx.main import without_memory_errors, without_shape_errors
from treehornx.parser import parse_file


C_FILES = Path(__file__).parents[2] / "integration" / "c_files"
N = 24


def tainting(program: str, m: int) -> TaintingEngine:
    function = parse_file(str(C_FILES / f"{program}.c"))
    env = Env(function, len(function.node.pointer_fields), m, N)
    return TaintingEngine.from_lab(without_memory_errors(LabEngine(env).finals(), env), env)


def shape_errors(program: str, m: int, drop: bool = False) -> set[ShapeError]:
    engine = tainting(program, m)
    shape = engine.finals()
    if drop:
        shape = without_shape_errors(shape, engine)
    errors = {e for label in shape.labels for e in label_errors(engine, label)}
    return errors | {e for pair in shape.edges for e in pair_errors(engine, pair)}


@pytest.mark.parametrize(
    ("program", "m", "expected"),
    [
        ("sll_unsafe_circular", 0, {ShapeError.ROOT_SEED_ON_FIELD_SEED, ShapeError.SELF_LOOP}),
        ("bst_unsafe_shape_share_children", 0, {ShapeError.STRUCTURAL_AND_POINTER}),
        ("bst_unsafe_shape_two_fields", 1, {ShapeError.TRAILS_MERGE}),
        ("bst_unsafe_shape_two_nodes", 1, {ShapeError.TRAILS_MERGE}),
        ("bst_unsafe_shape_seed", 1, {ShapeError.TRAIL_ON_SEED}),
        ("bst_unsafe_shape_free_child", 0, {ShapeError.DANGLING_STRUCTURAL_CHILD}),
        ("bst_unsafe_shape_free_moved", 0, {ShapeError.DANGLING_POINTER_CHILD}),
        ("bst_safe_shape_swap", 0, set[ShapeError]()),
        ("sll_safe_shape_set_zero", 0, set[ShapeError]()),
        ("sll_safe_reverse", 0, set[ShapeError]()),
    ],
)
def test_shape_errors(program: str, m: int, expected: set[ShapeError]) -> None:
    assert shape_errors(program, m) == expected


@pytest.mark.parametrize(
    ("program", "m"), [("sll_unsafe_circular", 0), ("bst_unsafe_shape_seed", 1), ("bst_unsafe_shape_free_moved", 0)]
)
def test_without_shape_errors_drops_them(program: str, m: int) -> None:
    assert shape_errors(program, m, drop=True) == set()


def test_without_shape_errors_keeps_a_tree_without_errors() -> None:
    engine = tainting("sll_safe_reverse", 0)
    shape = engine.finals()
    assert without_shape_errors(shape, engine) == shape
