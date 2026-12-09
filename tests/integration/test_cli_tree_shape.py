"""The verify command checks the tree shape with --tree-shape, under the precondition given by --pre."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from treehornx.analysis.chc.solvers import Z3Solver
from treehornx.feature_flags import FeatureFlags
from treehornx.main import COMBINED, PRE, TREE_SHAPE, app, verify
from treehornx.parser import parse_file

from .config import C_FILES, solver_available, solver_dir


pytestmark = pytest.mark.skipif(not solver_available("z3"), reason="z3 not found")

PROGRAM = C_FILES / "bst_pre_shape_left_greater.c"


@pytest.mark.parametrize(("pre", "expected"), [(None, "unsat"), ("bst", "sat")])
def test_verify_reports_tree_shape(pre: str | None, expected: str) -> None:
    solver = Z3Solver(solver_dir("z3"))
    ctx = PRE[pre] if pre else None
    program = parse_file(str(PROGRAM))
    stats = verify(program, 128, 0, ctx, None, False, solver, 120, FeatureFlags(), tree_shape=True, separate=True)
    assert stats.outcome[TREE_SHAPE] == expected
    assert stats.tainted_labels_count > 0


@pytest.mark.parametrize(("pre", "expected"), [(None, "unsat"), ("bst", "sat")])
def test_verify_combines_memory_and_tree_shape(pre: str | None, expected: str) -> None:
    """The program is memory safe: the combined verdict is the tree-shape verdict."""
    ctx = PRE[pre] if pre else None
    solver = Z3Solver(solver_dir("z3"))
    stats = verify(parse_file(str(PROGRAM)), 128, 0, ctx, None, False, solver, 120, FeatureFlags(), tree_shape=True)
    assert stats.outcome == {COMBINED: expected}


def test_verify_without_tree_shape_skips_it() -> None:
    stats = verify(parse_file(str(PROGRAM)), 128, 0, None, None, False, Z3Solver(solver_dir("z3")), 120, FeatureFlags())
    assert TREE_SHAPE not in stats.outcome


def test_cli_dumps_the_tree_shape_system(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        app, ["verify", str(PROGRAM), "--tree-shape", "--pre", "bst", "--smt2", str(tmp_path), "--no-check-sat"]
    )
    assert result.exit_code == 0, result.output
    dumped = tmp_path / f"{PROGRAM.stem}_{COMBINED}.smt2"
    text = dumped.read_text()
    assert "(set-logic HORN)" in text and "(check-sat)" in text
    assert "(declare-fun THX" in text
    # the states of the bst automaton: the precondition is part of the system
    assert "p_pre_n_min" in text and "p_pre_n_max" in text


def test_cli_solves_the_tree_shape_system() -> None:
    solvers_dir = solver_dir("z3")
    args = ["verify", str(PROGRAM), "--tree-shape", "--pre", "bst"]
    if solvers_dir is not None:
        args += ["--z3", str(solvers_dir / Z3Solver.NAME)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert COMBINED in result.output
