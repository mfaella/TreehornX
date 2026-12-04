"""The pysmt Yices 2 solver, with the Yices library found by path.

The `yices` bindings (`yices_api`) load the library at import, by the name `libyices.so` only, so the shipped
`scripts/solvers/linux/x86-64/lib/libyices.so.2.6.4` (or the file of `YICES_LIB`) is loaded before pysmt imports
them: `ctypes.util.find_library("yices")` gives its path during the import."""

from __future__ import annotations

import ctypes.util
import os
from pathlib import Path

from pysmt.logics import QF_LIA
from pysmt.shortcuts import Solver
from pysmt.solvers.solver import Solver as PysmtSolver


DEFAULT_LIB = Path(__file__).parents[4] / "scripts" / "solvers" / "linux" / "x86-64" / "lib" / "libyices.so.2.6.4"


def _load_yices() -> None:
    path = os.environ.get("YICES_LIB") or str(DEFAULT_LIB)
    find_library = ctypes.util.find_library
    ctypes.util.find_library = lambda name: path if name == "yices" else find_library(name)
    try:
        import yices_api  # type: ignore[import-untyped]  # noqa: PLC0415
    finally:
        ctypes.util.find_library = find_library


def yices_solver() -> PysmtSolver:
    """A new incremental Yices 2 solver for QF_LIA (pysmt's `yices`)."""
    _load_yices()
    return Solver(name="yices", logic=QF_LIA)
