"""Test helper: gives a test a fresh pysmt environment.

pysmt hash-conses the terms in the formula manager of its current environment. A test that wants a known state (no
term built yet) calls `reset_env()`. `snapshot()` pushes a new environment and `restore()` pops it, so the
module-level terms of the other tests, built in the previous environment, stay canonical.
"""

from __future__ import annotations

from pysmt import environment
from pysmt.environment import Environment


def snapshot() -> Environment:
    """The current environment; a new one becomes current until `restore`."""
    saved = environment.get_env()
    environment.push_env()
    return saved


def restore(saved: Environment) -> None:
    """Pops the environments pushed after `saved`, which becomes current again."""
    while environment.get_env() is not saved:
        environment.pop_env()


def reset_env() -> None:
    """Replaces the current environment by a new one; terms built before the call are no longer equal to the ones
    built after it."""
    environment.reset_env()
