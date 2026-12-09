"""The verify command checks the postcondition given by --post, under the precondition given by --pre."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from treehornx.analysis.chc.solvers import Z3Solver
from treehornx.feature_flags import FeatureFlags
from treehornx.main import COMBINED, POST, PRE, app, verify
from treehornx.parser import parse_file

from .config import C_FILES, solver_available, solver_dir


pytestmark = pytest.mark.skipif(not solver_available("z3"), reason="z3 not found")

PROGRAM = C_FILES / "sll_safe_shape_increment.c"


@pytest.mark.parametrize(("pre", "expected"), [(None, "unsat"), ("sll_sorted", "sat")])
def test_verify_post_assuming_memory_safety_and_tree_shape(pre: str | None, expected: str) -> None:
    """--ignore-mem-safety and --ignore-tree-shape: the system checks the postcondition alone."""
    solver = Z3Solver(solver_dir("z3"))
    stats = verify(
        parse_file(str(PROGRAM)),
        128,
        0,
        PRE[pre] if pre else None,
        None,
        False,
        solver,
        120,
        FeatureFlags(),
        post=POST["sll_sorted"],
        ignore_mem_safety=True,
        ignore_tree_shape=True,
    )
    assert stats.outcome == {COMBINED: expected}
    assert stats.tainted_labels_count > 0


@pytest.mark.parametrize(("pre", "expected"), [(None, "unsat"), ("sll_sorted", "sat")])
def test_verify_combines_memory_shape_and_post(pre: str | None, expected: str) -> None:
    """The program is memory safe and builds a tree: the combined verdict is the post verdict."""
    solver = Z3Solver(solver_dir("z3"))
    pre_ctx = PRE[pre] if pre else None
    flags = FeatureFlags()
    stats = verify(parse_file(str(PROGRAM)), 128, 0, pre_ctx, None, False, solver, 120, flags, post=POST["sll_sorted"])
    assert stats.outcome == {COMBINED: expected}
    assert stats.tainted_labels_count > 0


def test_cli_dumps_the_post_system(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["verify", str(PROGRAM), "--post", "sll_sorted", "--smt2", ".", "--no-check-sat"])
    assert result.exit_code == 0, result.output
    text = (tmp_path / f"{PROGRAM.stem}_{COMBINED}.smt2").read_text()
    assert "(declare-fun THX" in text
    # the states of the negated automaton: the node state and the trail states
    assert "p_post_n_error" in text and "post_t" in text
