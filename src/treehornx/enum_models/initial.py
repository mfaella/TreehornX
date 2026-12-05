"""The initial labels and pairs of the Lab encoding (CAV25, Appendix C.1, C.2, C.4): `start_labels`,
`backbone_labels` and `initial_pairs`, as untainted TLabs built by the environment of the run. Fields left
unconstrained by the paper take the default value of their type: False for bool, 0 for int and NOP for event.
"""

from __future__ import annotations

from itertools import product
from typing import Callable, Iterable

from treehornx.enum_models.enviroment import Env
from treehornx.enum_models.labels import NOP, Dir, Frame, Here, Internal, Lab, MutableFrame, TLab, is_initial
from treehornx.enum_models.tainting import BoolPlus, TaintPtr
from treehornx.symbolic_tree import Edge


# ---------------------------------------------------------------------------
# factories
# ---------------------------------------------------------------------------


_NO_TAINT = TaintPtr()


def untainted(lab: Lab, e: Env) -> TLab:
    """The TLab of `lab` with no taint (⊥ node, no trail)."""
    return e.make_tlabel(taint_node=BoolPlus.Bottom, taint_ptr=_NO_TAINT, lab=lab)


# ---------------------------------------------------------------------------
# initial labels and pairs (CAV25, Appendix C.1, C.2, C.4)
# ---------------------------------------------------------------------------


def _first_frame(num_ptrs: int, active: bool, active_child: tuple[bool, ...]) -> Frame:
    return Frame(
        active=active,
        pc=0,
        upd=(False,) * num_ptrs,
        isnil=(False,) * num_ptrs,
        event=NOP(),
        active_child=active_child,
        prev=None,
        next=None,
    )


def input_shapes(e: Env) -> Iterable[tuple[bool, ...]]:
    """active_child flags of the first k children of an input node: the parent field never points to an input
    child."""
    node = e.func.node
    return product(*(((True, False) if node.is_child_field(j) else (False,)) for j in range(e.k)))


def backbone_labels(e: Env) -> Iterable[TLab]:
    """Labels of non-root nodes before the lace reaches them (CHC I).

    first_frame(f) = f.active ∧ ∧_{j∈[k+1,k+m]} ¬f.active_child_j ∨
                     ¬f.active ∧ ∧_{j∈[k+1,k+m]} f.active_child_j

    The active_child flags of the first k children of an active node encode the shape of
    the input tree, so every combination is generated (see `input_shapes`); for an inactive
    node they are unconstrained and default to False.
    """
    k, m = e.k, e.m
    num_ptrs = len(e.func.pointer_vars)
    for named in input_shapes(e):
        yield untainted(e.make_label(frame=_first_frame(num_ptrs, True, named + (False,) * m)), e)
    yield untainted(e.make_label(frame=_first_frame(num_ptrs, False, (False,) * k + (True,) * m)), e)


def start_labels(predict_next: Callable[[Lab, MutableFrame], Dir | None], e: Env) -> Iterable[TLab]:
    """Labels of the root holding the first frame of the lace (CHC II, predicate start).

    The first frame copies active and active_child from the second one (Section 3.1), the
    second frame has prev = − as required by initial(σ). `predict_next` sets the next direction of the second frame
    (`LabEngine.predict_next_dir`).
    """
    k, m, function = e.k, e.m, e.func
    num_ptrs, root = len(function.pointer_vars), function.ROOT
    second_frames: list[Frame] = []
    # non-empty input tree
    for named in input_shapes(e):
        second_frames.append(
            Frame(
                active=True,
                pc=0,
                upd=(False,) * num_ptrs,
                isnil=tuple(p != root for p in range(num_ptrs)),
                event=Here(root),
                active_child=named + (False,) * m,
                prev=Internal(),
                next=None,
            )
        )
    # empty input tree
    second_frames.append(
        Frame(
            active=False,
            pc=0,
            upd=(False,) * num_ptrs,
            isnil=(True,) * num_ptrs,
            event=NOP(),
            active_child=(False,) * (k + m),
            prev=Internal(),
            next=None,
        )
    )
    for f2 in second_frames:
        first = e.make_label(frame=_first_frame(num_ptrs, f2.active, f2.active_child))
        second = f2.to_mut()
        second.next = predict_next(first, second)
        yield untainted(e.make_label(frame=second.to_frozen(), prefix=first), e)


def consistent_first_frames(tau: Lab, j: int, sigma: Lab, k: int) -> bool:
    """(initial(σ) ∨ σ.active^1) ∧ (τ.active^1 → σ.active^1) ∧ (j > k → ¬τ.active^1) ∧
    σ.active_child^1_j = τ.active^1

    The child index j is 0-based, so the auxiliary children are those with j >= k.
    """
    sigma_1, tau_1 = sigma[1], tau[1]
    return (
        (is_initial(sigma) or sigma_1.active)
        and (not tau_1.active or sigma_1.active)
        and (j < k or not tau_1.active)
        and sigma_1.active_child[j] == tau_1.active
    )


def initial_pairs(starts: Iterable[TLab], backbones: Iterable[TLab], e: Env) -> Iterable[Edge[TLab]]:
    """Pairs (σ, τ, j) where τ is the label of the j-th child of σ before the lace reaches it.

    With a single frame in τ, consistent_child reduces to consistent_first_frames.
    """
    k, m = e.k, e.m
    backbones = list(backbones)
    for sigma in [*starts, *backbones]:
        for tau in backbones:
            for j in range(k + m):
                if consistent_first_frames(tau.lab, j, sigma.lab, k):
                    yield Edge(sigma, tau, j)
