from dataclasses import dataclass, field
from functools import cached_property
from typing import Iterator

from treehornx.enum_models.labels import Frame, Lab, TLab
from treehornx.enum_models.tainting import BoolPlus, TaintPtr
from treehornx.ir import Function


# eq=False keeps the equality and the hash of the base class: the id does not take part in them, so `make_label` and
# `make_tlabel` find the label already built with the same fields
@dataclass(slots=True, frozen=True, eq=False)
class _LabWithId(Lab):
    id: int = field(default=-1)  # a default is needed after the fields with defaults of Lab


@dataclass(slots=True, frozen=True, eq=False)
class _TLabWithId(TLab):
    id: int = field(default=-1)


class Env:
    """Parameters of one verification run.

    func: the function under analysis.
    k: the number of child fields of a node. It comes from `func` when it is not set.
    m: the bound on the allocations.
    n: the bound on the frames of a label.

    The environment also builds the labels (`make_label`) and the TLabs (`make_tlabel`): it keeps one instance for
    each value and numbers the instances in the order of creation (`get_lab_id`, `get_tlab_id`). A label built by
    another environment, or by the constructor, is not one of its labels.
    """

    def __init__(
        self,
        func: Function | None = None,
        k: int | None = None,
        m: int | None = None,
        n: int | None = None,
    ):
        self._func = func
        self._k = k
        self._m = m
        self._n = n
        self._labs: dict[Lab, Lab] = dict()
        self._labs_by_id: list[Lab] = list()
        self._tlabs: dict[TLab, TLab] = dict()
        self._tlabs_by_id: list[TLab] = list()

    @cached_property
    def func(self) -> Function:
        if self._func is None:
            raise RuntimeError("func has not been set yet")
        return self._func

    @cached_property
    def k(self) -> int:
        if self._k is None:
            raise RuntimeError("k has not been set yet")
        return self._k

    @cached_property
    def m(self) -> int:
        if self._m is None:
            raise RuntimeError("m has not been set yet")
        return self._m

    @cached_property
    def n(self) -> int:
        if self._n is None:
            raise RuntimeError("n has not been set yet")
        return self._n

    def register_function(self, func: Function) -> None:
        if self._func is not None:
            raise RuntimeError("func can be set only once for each enviroment")
        if self._k is not None and self._k != len(func.node.pointer_fields):
            raise RuntimeError("inconsistency between k and number of pointer fields in the node structure")
        self._func = func

    def register_k(self, k: int) -> None:
        if self._k is not None:
            raise RuntimeError("k can be set only once for each enviroment")
        if self._func is not None and k != len(self.func.node.pointer_fields):
            raise RuntimeError("inconsistency between k and number of pointer fields in the node structure")
        self._k = k

    def register_m(self, m: int) -> None:
        if self._m is not None:
            raise RuntimeError("m can be set only once for each enviroment")
        self._m = m

    def register_n(self, n: int) -> None:
        if self._n is not None:
            raise RuntimeError("n can be set only once for each enviroment")
        self._n = n

    def labels(self) -> Iterator[Lab]:
        return iter(self._labs_by_id)

    def len_labels(self) -> int:
        return len(self._labs_by_id)

    def owns_label(self, lab: Lab) -> bool:
        return self._labs.get(lab) is lab

    def make_label(self, frame: Frame, prefix: Lab | None = None) -> Lab:
        """The label of this environment with top frame `frame` above `prefix`, built on its first request."""
        assert prefix is None or self.owns_label(prefix), "the prefix belongs to another environment"
        lab = self._labs.get(_LabWithId(frame, prefix))
        if lab is None:
            lab = _LabWithId(frame, prefix, len(self._labs_by_id))
            self._labs[lab] = lab
            self._labs_by_id.append(lab)
        return lab

    def get_lab_id(self, lab: Lab) -> int:
        assert isinstance(lab, _LabWithId) and self.owns_label(lab), "the label belongs to another environment"
        return lab.id

    def get_lab_by_id(self, id: int) -> Lab:
        return self._labs_by_id[id]

    def tlabels(self) -> Iterator[TLab]:
        return iter(self._tlabs_by_id)

    def len_tlabels(self) -> int:
        return len(self._tlabs_by_id)

    def owns_tlabel(self, tlab: TLab) -> bool:
        return self._tlabs.get(tlab) is tlab

    def make_tlabel(self, taint_node: BoolPlus, taint_ptr: TaintPtr, lab: Lab) -> TLab:
        """The TLab of this environment with these fields, built on its first request."""
        assert self.owns_label(lab), "the label belongs to another environment"
        tlab = self._tlabs.get(_TLabWithId(taint_node, taint_ptr, lab))
        if tlab is None:
            tlab = _TLabWithId(taint_node, taint_ptr, lab, len(self._tlabs_by_id))
            self._tlabs[tlab] = tlab
            self._tlabs_by_id.append(tlab)
        return tlab

    def get_tlab_id(self, tlab: TLab) -> int:
        assert isinstance(tlab, _TLabWithId) and self.owns_tlabel(tlab), "the TLab belongs to another environment"
        return tlab.id

    def get_tlab_by_id(self, id: int) -> TLab:
        return self._tlabs_by_id[id]


_DEFAULT_ENV = Env()


def global_env() -> Env:
    return _DEFAULT_ENV
