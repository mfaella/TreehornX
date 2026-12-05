"""The labels of the knitted trees.

* `Lab` (CAV25): the log of frames of a node, an immutable linked list of frames: the top frame and the label below
  it (`prefix`). Positions are 1-based like the paper (`label[1]` is the first frame, `label[len(label)]` the top
  one). Equality walks the prefixes, the hash (cached) includes the prefix.
* `TLab`: a `Lab` with its tainting flags (POPL27, Sec. 6). `LabEngine` emits every label as a `TLab` with no taint
  (`untainted`); only `TaintingEngine` (tree-shape and postcondition checks) changes the flags.
* `ExitCode`: how the lace ends in a label.

The environment of the run builds the labels (`Env.make_label(frame=..., prefix=...)` and
`Env.make_tlabel(taint_node=..., taint_ptr=..., lab=...)`): it keeps one instance for each value, so a prefix is
always the instance of the environment, and numbers the TLabs (`Env.get_tlab_id`, the names of the predicates).

The initial labels and pairs of the Lab encoding are built in `initial.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from itertools import islice
from typing import Iterable, Iterator, overload

from typing_extensions import override

from treehornx.enum_models.tainting import BoolPlus, TaintPtr


@dataclass(slots=True, frozen=True)
class Up:
    pass


@dataclass(slots=True, frozen=True)
class Internal:
    pass


@dataclass(slots=True, frozen=True)
class Down:
    child: int


Dir = Up | Internal | Down


def are_opposite_directions(dir1: Dir, dir2: Dir) -> bool:
    return (
        (isinstance(dir1, Up) and isinstance(dir2, Down))
        or (isinstance(dir1, Down) and isinstance(dir2, Up))
        or (isinstance(dir1, Internal) and isinstance(dir2, Internal))
    )


# ---------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NOP:
    pass


@dataclass(frozen=True)
class ERR:
    pass


@dataclass(frozen=True)
class OOM:
    pass


@dataclass(frozen=True)
class LOF:
    """label overflow"""

    pass


@dataclass(slots=True, frozen=True)
class FieldAssignP:
    pfield: int
    p: int | None


@dataclass(slots=True, frozen=True)
class Here:
    p: int


@dataclass(slots=True, frozen=True)
class FieldHere:
    pfield: int


@dataclass(slots=True, frozen=True)
class Rewind:
    i: int


@dataclass(slots=True, frozen=True)
class RwdSpec:
    i: int
    p: int


@dataclass(frozen=True)
class Exit:
    pass


Event = NOP | OOM | ERR | FieldAssignP | Here | Rewind | RwdSpec | Exit | LOF | FieldHere


# ---------------------------------------------------------------------------
# frames
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class Frame:
    active: bool
    pc: int
    upd: tuple[bool, ...]
    isnil: tuple[bool, ...]
    event: Event
    active_child: tuple[bool, ...]
    prev: Dir | None
    # direction in which the lace leaves the frame, None when it never does
    next: Dir | None

    def to_mut(self) -> MutableFrame:
        return MutableFrame(
            self.active,
            self.pc,
            list(self.upd),
            list(self.isnil),
            self.event,
            list(self.active_child),
            self.prev,
            self.next,
        )


@dataclass(slots=True)
class MutableFrame:
    """A frame under construction.

    Every field starts unset (None) and is filled phase by phase: first by the step that
    sets the fields specific to the instruction, then by `default` for the remaining ones
    and finally by the Psi predicate that computes `upd`. `to_frozen` checks that no field
    has been forgotten."""

    active: bool | None = None
    pc: int | None = None
    upd: list[bool] | None = None
    isnil: list[bool] | None = None
    event: Event | None = None
    active_child: list[bool] | None = None
    prev: Dir | None = None
    # set last, by predict_next_dir; None is a valid value (the lace never leaves the frame)
    next: Dir | None = None

    def to_frozen(self) -> Frame:
        assert self.active is not None, "field 'active' of the new frame has not been set"
        assert self.pc is not None, "field 'pc' of the new frame has not been set"
        assert self.upd is not None, "field 'upd' of the new frame has not been set"
        assert self.isnil is not None, "field 'isnil' of the new frame has not been set"
        assert self.event is not None, "field 'event' of the new frame has not been set"
        assert self.active_child is not None, "field 'active_child' of the new frame has not been set"
        assert self.prev is not None, "field 'prev' of the new frame has not been set"
        return Frame(
            self.active,
            self.pc,
            tuple(self.upd),
            tuple(self.isnil),
            self.event,
            tuple(self.active_child),
            self.prev,
            self.next,
        )


class ExitCode(Enum):
    N = 0  # None
    C = 1  # Clean
    M = 2  # Memory
    E = 3  # Error
    O = 4  # Overflow  # noqa: E741


@dataclass(frozen=True, slots=True)
class Lab:
    frame: Frame
    prefix: Lab | None = field(default=None)
    _hash: int = field(init=False)
    _length: int = field(init=False)

    def __post_init__(self) -> None:
        # the prefix hash is cached, so including it is O(1) and keeps labels with different histories apart
        prefix_hash = None if self.prefix is None else self.prefix._hash
        object.__setattr__(self, "_hash", hash((self.frame, prefix_hash)))
        object.__setattr__(self, "_length", 1 + (len(self.prefix) if self.prefix is not None else 0))

    def __iter__(self) -> Iterator[Frame]:
        return iter(self[1 : len(self)])

    def __reversed__(self) -> Iterable[Frame]:
        return (label.frame for label in self._prefixes())

    @overload
    def __getitem__(self, index: int) -> Frame: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[Frame, ...]: ...

    def __getitem__(self, index: int | slice) -> Frame | tuple[Frame, ...]:
        match index:
            case int():
                if not 1 <= index <= len(self):
                    raise IndexError(index)
                return self.cut(index).frame
            case slice():
                assert index.step is None, "slicing with step is not supported"
                start = 1 if index.start is None else index.start
                stop = len(self) if index.stop is None else min(len(self), index.stop)  # inclusive stop
                start, stop = len(self) - stop, len(self) - start + 1
                prefixes = islice(self._prefixes(), start, stop)
                return tuple(reversed([label.frame for label in prefixes]))

    def __len__(self) -> int:
        return self._length

    @override
    def __hash__(self) -> int:
        return self._hash

    @override
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Lab):
            return NotImplemented
        a: Lab | None = self
        b: Lab | None = other
        while a is not None and b is not None:
            if a is b:
                return True
            if a._hash != b._hash or a._length != b._length or a.frame != b.frame:
                return False
            a, b = a.prefix, b.prefix
        return a is b

    def cut(self, index: int) -> Lab:
        """The label of the first `index` frames."""
        return next(islice(self._prefixes(), len(self) - index, None))

    def _prefixes(self) -> Iterable[Lab]:
        current: Lab | None = self
        while current is not None:
            yield current
            current = current.prefix

    def iter_indexed(self, start: int, stop: int) -> Iterable[tuple[int, Frame]]:
        return enumerate(self[start:stop], start=start)

    def reversed_iter_indexed(self, start: int, stop: int) -> Iterable[tuple[int, Frame]]:
        frames = self[start:stop]
        return zip(range(start + len(frames) - 1, start - 1, -1), reversed(frames))


@dataclass(frozen=True, slots=True, weakref_slot=True)
class TLab:
    """T(σ, taint, taint_ptr): a label with the tainting flags of its node and of its pointer trails."""

    taint_node: BoolPlus
    taint_ptr: TaintPtr
    lab: Lab


def is_initial(sigma: Lab) -> bool:
    """initial(σ) = ¬σ.avail^2 ∧ σ.prev^2 = −: the frames of a non-root node are all entered from above or below"""
    return len(sigma) >= 2 and sigma[2].prev == Internal()
