"""`BOTTOM` (⊥, `false`): the value of the must analyses when there is no derivation (found yet)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from treehornx.intern import intern


@intern
@dataclass(slots=True)
class Bottom:
    """The type of `BOTTOM`. It has the single instance `BOTTOM`."""

    if TYPE_CHECKING:

        @staticmethod
        def make() -> Bottom: ...


BOTTOM = Bottom.make()
