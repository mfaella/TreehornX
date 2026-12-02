from typing import Callable, Mapping, TypeAlias

from loguru import logger
from pysmt import shortcuts as ps
from pysmt.fnode import FNode


PsiType: TypeAlias = Callable[
    [
        Mapping[str, Mapping[str, FNode] | None],  # children states
        Mapping[str, FNode],  # fields
        Mapping[str, FNode],
    ],  # states
    FNode,
]
PsiFType: TypeAlias = Callable[[Mapping[str, FNode] | None], FNode]


def psi_sll_sorted(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    if children_states["next"] is None:
        return ps.EqualsOrIff(states["data"], fields["data"])

    return ps.And(
        ps.GE(children_states["next"]["data"], fields["data"]), ps.EqualsOrIff(states["data"], fields["data"])
    )


def not_psi_sll_sorted(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    if children_states["next"] is None:
        return ps.And(ps.EqualsOrIff(states["data"], fields["data"]), ps.Not(states["error"]))

    return ps.And(
        ps.EqualsOrIff(
            states["error"],
            ps.Or(ps.LT(children_states["next"]["data"], fields["data"]), children_states["next"]["error"]),
        ),
        ps.EqualsOrIff(states["data"], fields["data"]),
    )


def psi_sll_sorted_strict(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    if children_states["next"] is None:
        return ps.EqualsOrIff(states["data"], fields["data"])

    return ps.And(
        ps.GT(children_states["next"]["data"], fields["data"]), ps.EqualsOrIff(states["data"], fields["data"])
    )


def not_psi_sll_sorted_strict(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    if children_states["next"] is None:
        logger.debug("Next state is None, returning base case for not_psi_sll_sorted_strict")
        return ps.And(ps.EqualsOrIff(states["data"], fields["data"]), ps.Not(states["error"]))

    logger.debug("Next state is not None, proceeding with recursive case for not_psi_sll_sorted_strict")

    const = ps.And(
        ps.EqualsOrIff(
            states["error"],
            ps.Or(ps.LE(children_states["next"]["data"], fields["data"]), children_states["next"]["error"]),
        ),
        ps.EqualsOrIff(states["data"], fields["data"]),
    )
    logger.debug(f"Constructed condition for not_psi_sll_sorted_strict: {const}")
    return const


def psi_bst(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    left_state = children_states["left"]
    right_state = children_states["right"]

    conditions: list[FNode] = []

    if left_state is None and right_state is None:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))
        return ps.And(conditions)

    if left_state is not None:
        conditions.append(ps.LE(left_state["max"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["min"], left_state["min"]))
    else:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))

    if right_state is not None:
        conditions.append(ps.GE(right_state["min"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["max"], right_state["max"]))
    else:
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))

    conditions.append(ps.EqualsOrIff(states["data"], fields["data"]))
    return ps.And(conditions)


def not_psi_bst(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    left_state = children_states["left"]
    right_state = children_states["right"]

    conditions: list[FNode] = []

    if left_state is None and right_state is None:
        return ps.And(
            ps.EqualsOrIff(states["min"], fields["data"]),
            ps.EqualsOrIff(states["max"], fields["data"]),
            ps.EqualsOrIff(states["data"], fields["data"]),
            ps.Not(states["error"]),
        )

    if left_state is not None:
        conditions.append(ps.EqualsOrIff(states["min"], left_state["min"]))
    else:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))

    if right_state is not None:
        conditions.append(ps.EqualsOrIff(states["max"], right_state["max"]))
    else:
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))

    conditions.append(ps.EqualsOrIff(states["data"], fields["data"]))
    conditions.append(
        ps.EqualsOrIff(
            states["error"],
            ps.Or(
                ps.GT(left_state["max"], fields["data"]) if left_state is not None else ps.FALSE(),
                ps.LT(right_state["min"], fields["data"]) if right_state is not None else ps.FALSE(),
                left_state["error"] if left_state is not None else ps.FALSE(),
                right_state["error"] if right_state is not None else ps.FALSE(),
            ),
        )
    )
    return ps.And(conditions)


def psi_bst_strict(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    left_state = children_states["left"]
    right_state = children_states["right"]

    conditions: list[FNode] = []
    conditions.append(ps.EqualsOrIff(states["data"], fields["data"]))

    if left_state is None and right_state is None:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))
        return ps.And(conditions)

    if left_state is not None:
        conditions.append(ps.LT(left_state["max"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["min"], left_state["min"]))
    else:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))

    if right_state is not None:
        conditions.append(ps.GT(right_state["min"], fields["data"]))
        conditions.append(ps.EqualsOrIff(states["max"], right_state["max"]))
    else:
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))

    return ps.And(conditions)


def not_psi_bst_strict(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    left_state = children_states["left"]
    right_state = children_states["right"]

    conditions: list[FNode] = []
    conditions.append(ps.EqualsOrIff(states["data"], fields["data"]))

    if left_state is None and right_state is None:
        conditions.append(
            ps.And(
                ps.EqualsOrIff(states["min"], fields["data"]),
                ps.EqualsOrIff(states["max"], fields["data"]),
                ps.EqualsOrIff(states["data"], fields["data"]),
                ps.Not(states["error"]),
            )
        )
        return ps.And(conditions)

    if left_state is not None:
        conditions.append(ps.EqualsOrIff(states["min"], left_state["min"]))
    else:
        conditions.append(ps.EqualsOrIff(states["min"], fields["data"]))

    if right_state is not None:
        conditions.append(ps.EqualsOrIff(states["max"], right_state["max"]))
    else:
        conditions.append(ps.EqualsOrIff(states["max"], fields["data"]))

    conditions.append(
        ps.Or(
            ps.GE(left_state["max"], fields["data"]) if left_state is not None else ps.FALSE(),
            ps.LE(right_state["min"], fields["data"]) if right_state is not None else ps.FALSE(),
            left_state["error"] if left_state is not None else ps.FALSE(),
            right_state["error"] if right_state is not None else ps.FALSE(),
        )
    )
    return ps.And(conditions)


def _psi_avl_template(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
    bst_psi: PsiType,
) -> FNode:
    bst = bst_psi(children_states, fields, states)
    left_state = children_states["left"]
    right_state = children_states["right"]

    constraints: list[FNode] = []

    if left_state is None and right_state is None:
        constraints.append(ps.EqualsOrIff(states["height"], ps.Int(1)))
        constraints.append(ps.EqualsOrIff(fields["bal"], ps.Int(0)))

    elif left_state is None:
        assert right_state is not None
        constraints.append(ps.EqualsOrIff(right_state["height"], ps.Int(1)))
        constraints.append(ps.EqualsOrIff(states["height"], ps.Int(2)))
        constraints.append(ps.EqualsOrIff(fields["bal"], ps.Int(1)))

    elif right_state is None:
        assert left_state is not None
        constraints.append(ps.EqualsOrIff(left_state["height"], ps.Int(1)))
        constraints.append(ps.EqualsOrIff(states["height"], ps.Int(2)))
        constraints.append(ps.EqualsOrIff(fields["bal"], ps.Int(-1)))

    else:
        constraints.append(
            ps.EqualsOrIff(states["height"], ps.Plus(ps.Max(left_state["height"], right_state["height"]), ps.Int(1)))
        )
        diff = ps.Minus(right_state["height"], left_state["height"])
        constraints.append(ps.EqualsOrIff(fields["bal"], diff))
        # the balance of an AVL node is in {-1, 0, 1}
        constraints.append(ps.LE(fields["bal"], ps.Int(1)))
        constraints.append(ps.GE(fields["bal"], ps.Int(-1)))

    return ps.And(bst, *constraints)


def psi_avl(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    return _psi_avl_template(children_states, fields, states, psi_bst_strict)


def not_psi_avl(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of `psi_avl`: `error` holds iff the subtree is not a strict bst whose `bal` field is
    height(right) - height(left) in {-1, 0, 1} at every node. The other states are computed for every subtree, so
    the relation is total."""
    left_state = children_states["left"]
    right_state = children_states["right"]
    data = fields["data"]

    left_height = left_state["height"] if left_state is not None else ps.Int(0)
    right_height = right_state["height"] if right_state is not None else ps.Int(0)
    diff = ps.Minus(right_height, left_height)

    conditions: list[FNode] = [
        ps.EqualsOrIff(states["data"], data),
        ps.EqualsOrIff(states["min"], left_state["min"] if left_state is not None else data),
        ps.EqualsOrIff(states["max"], right_state["max"] if right_state is not None else data),
        ps.EqualsOrIff(states["height"], ps.Plus(ps.Max(left_height, right_height), ps.Int(1))),
    ]
    error_conditions: list[FNode] = [
        ps.Not(ps.EqualsOrIff(fields["bal"], diff)),
        ps.GT(fields["bal"], ps.Int(1)),
        ps.LT(fields["bal"], ps.Int(-1)),
    ]
    if left_state is not None:
        error_conditions.append(ps.GE(left_state["max"], data))
        error_conditions.append(left_state["error"])
    if right_state is not None:
        error_conditions.append(ps.LE(right_state["min"], data))
        error_conditions.append(right_state["error"])
    conditions.append(ps.EqualsOrIff(states["error"], ps.Or(error_conditions)))
    return ps.And(conditions)


def not_psi_avl_struct(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of the AVL structure of `psi_avl` without its bst check: `error` holds iff some node of the
    subtree has a `bal` field different from height(right) - height(left) or outside {-1, 0, 1}. A nil child has
    height 0. The height is computed for every subtree, so the relation is total."""
    left_state, right_state = children_states["left"], children_states["right"]
    left_height = left_state["height"] if left_state is not None else ps.Int(0)
    right_height = right_state["height"] if right_state is not None else ps.Int(0)
    bal = fields["bal"]
    error_conditions: list[FNode] = [
        ps.Not(ps.EqualsOrIff(bal, ps.Minus(right_height, left_height))),
        ps.GT(bal, ps.Int(1)),
        ps.LT(bal, ps.Int(-1)),
        *(state["error"] for state in (left_state, right_state) if state is not None),
    ]
    return ps.And(
        ps.EqualsOrIff(states["height"], ps.Plus(ps.Max(left_height, right_height), ps.Int(1))),
        ps.EqualsOrIff(states["error"], ps.Or(error_conditions)),
    )


def psi_avl_h(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """`psi_avl` with a `height` field in place of the `bal` field: the subtree is a strict bst, its `height` field
    is 1 + max(height(left), height(right)) (a nil child has height 0) and the heights of the two children differ
    by at most 1. The state `height` is the `height` field of the node."""
    left_state, right_state = children_states["left"], children_states["right"]
    height = fields["height"]
    constraints: list[FNode] = [
        psi_bst_strict(children_states, fields, states),
        ps.EqualsOrIff(states["height"], height),
    ]
    if left_state is None and right_state is None:
        constraints.append(ps.EqualsOrIff(height, ps.Int(1)))
    elif left_state is None or right_state is None:
        child_state = left_state if left_state is not None else right_state
        assert child_state is not None
        constraints.append(ps.EqualsOrIff(child_state["height"], ps.Int(1)))
        constraints.append(ps.EqualsOrIff(height, ps.Int(2)))
    else:
        left_height, right_height = left_state["height"], right_state["height"]
        diff = ps.Minus(right_height, left_height)
        constraints.append(ps.EqualsOrIff(height, ps.Plus(ps.Max(left_height, right_height), ps.Int(1))))
        constraints.append(ps.LE(diff, ps.Int(1)))
        constraints.append(ps.GE(diff, ps.Int(-1)))
    return ps.And(constraints)


def not_psi_avl_h(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of `psi_avl_h`: `error` holds iff the subtree is not a strict bst whose `height` field is
    1 + max(height(left), height(right)) at every node, with children heights that differ by at most 1. The state
    `height` is the `height` field of the node: when no error is below, it is the real height of the subtree. The
    relation is total."""
    left_state, right_state = children_states["left"], children_states["right"]
    data, height = fields["data"], fields["height"]
    left_height = left_state["height"] if left_state is not None else ps.Int(0)
    right_height = right_state["height"] if right_state is not None else ps.Int(0)
    diff = ps.Minus(right_height, left_height)

    conditions: list[FNode] = [
        ps.EqualsOrIff(states["data"], data),
        ps.EqualsOrIff(states["min"], left_state["min"] if left_state is not None else data),
        ps.EqualsOrIff(states["max"], right_state["max"] if right_state is not None else data),
        ps.EqualsOrIff(states["height"], height),
    ]
    error_conditions: list[FNode] = [
        ps.Not(ps.EqualsOrIff(height, ps.Plus(ps.Max(left_height, right_height), ps.Int(1)))),
        ps.GT(diff, ps.Int(1)),
        ps.LT(diff, ps.Int(-1)),
    ]
    if left_state is not None:
        error_conditions.append(ps.GE(left_state["max"], data))
        error_conditions.append(left_state["error"])
    if right_state is not None:
        error_conditions.append(ps.LE(right_state["min"], data))
        error_conditions.append(right_state["error"])
    conditions.append(ps.EqualsOrIff(states["error"], ps.Or(error_conditions)))
    return ps.And(conditions)


def _psi_rb_template(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
    bst_psi: PsiType,
) -> FNode:
    """black_height counts the black nodes on every path down to nil, a nil child is black with black height 0.
    The colour of the node is its data field `red`."""
    red, black_height = states["red"], states["black_height"]
    children = [state for state in (children_states["left"], children_states["right"]) if state is not None]
    children_height = [state["black_height"] for state in children] + [ps.Int(0)] * (2 - len(children))

    return ps.And(
        ps.EqualsOrIff(red, fields["red"]),
        ps.EqualsOrIff(children_height[0], children_height[1]),
        ps.EqualsOrIff(black_height, ps.Plus(children_height[0], ps.Ite(red, ps.Int(0), ps.Int(1)))),
        *(ps.Implies(red, ps.Not(state["red"])) for state in children),
        bst_psi(children_states, fields, states),
    )


def psi_rb(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    return _psi_rb_template(children_states, fields, states, psi_bst_strict)


def psi_rb_struct(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The red-black structure of `psi_rb` without its bst check: same black height on both children, no red node
    with a red child. The root being black is checked by `root_is_black`."""
    return _psi_rb_template(children_states, fields, states, psi_true)


def _rb_struct_parts(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> tuple[list[FNode], list[FNode]]:
    """The constraints on `red` and `black_height` of `not_psi_rb_struct` and the conditions of its error (the
    error of a child, a red node with a red child, children of different black heights)."""
    left_state, right_state = children_states["left"], children_states["right"]
    red = fields["red"]
    # a black node adds 1 to the black height, a red one 0
    own_height = ps.Ite(red, ps.Int(0), ps.Int(1))
    # a nil child is black with black height 0
    left_height = left_state["black_height"] if left_state is not None else ps.Int(0)
    right_height = right_state["black_height"] if right_state is not None else ps.Int(0)
    conditions: list[FNode] = [
        ps.EqualsOrIff(states["red"], red),
        # the black height is taken from the left child only, so it is defined also when the two heights differ
        ps.EqualsOrIff(states["black_height"], ps.Plus(left_height, own_height)),
    ]
    error_conditions: list[FNode] = [ps.Not(ps.EqualsOrIff(left_height, right_height))]
    for state in (left_state, right_state):
        if state is not None:
            # a red node has no red child
            error_conditions.append(ps.And(red, state["red"]))
            error_conditions.append(state["error"])
    return conditions, error_conditions


def not_psi_rb_struct(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of the red-black structure of `psi_rb` without its bst check: `error` holds iff some node of the
    subtree has children of different black heights, or is red with a red child. A nil child is black with black
    height 0. The other states are computed for every subtree, so the relation is total; the root being red is
    checked by `rb_struct_error_psiF`."""
    conditions, error_conditions = _rb_struct_parts(children_states, fields, states)
    return ps.And(*conditions, ps.EqualsOrIff(states["error"], ps.Or(error_conditions)))


def not_psi_rb(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of `psi_rb`: `error` holds iff some node of the subtree breaks the red-black structure (see
    `not_psi_rb_struct`) or the strict bst order (a left key >= the node key, or a right key <= it). `min`/`max`
    are the extreme keys of the subtree, computed also when the order is broken, so the relation is total; the root
    being red is checked by `rb_struct_error_psiF`."""
    left_state, right_state = children_states["left"], children_states["right"]
    data = fields["data"]
    conditions, error_conditions = _rb_struct_parts(children_states, fields, states)
    if left_state is not None:
        error_conditions.append(ps.GE(left_state["max"], data))
    if right_state is not None:
        error_conditions.append(ps.LE(right_state["min"], data))
    return ps.And(
        *conditions,
        ps.EqualsOrIff(states["data"], data),
        ps.EqualsOrIff(states["min"], left_state["min"] if left_state is not None else data),
        ps.EqualsOrIff(states["max"], right_state["max"] if right_state is not None else data),
        ps.EqualsOrIff(states["error"], ps.Or(error_conditions)),
    )


def not_psi_rb_red(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of "a red node has only black children": `error` holds iff some node of the subtree is red with
    a red child. A nil child is black. The relation is total."""
    red = fields["red"]
    children = [state for state in (children_states["left"], children_states["right"]) if state is not None]
    error_conditions: list[FNode] = [ps.FALSE()]
    for child in children:
        error_conditions.append(ps.And(red, child["red"]))
        error_conditions.append(child["error"])
    return ps.And(ps.EqualsOrIff(states["red"], red), ps.EqualsOrIff(states["error"], ps.Or(error_conditions)))


def not_psi_rb_black_height(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """The negation of "every path from a node down to nil has the same number of black nodes": `error` holds iff
    some node of the subtree has children of different black heights. A nil child has black height 0, a black node
    adds 1. The black height is taken from the left child, so the relation is total."""
    left_state, right_state = children_states["left"], children_states["right"]
    left_height = left_state["black_height"] if left_state is not None else ps.Int(0)
    right_height = right_state["black_height"] if right_state is not None else ps.Int(0)
    own_height = ps.Ite(fields["red"], ps.Int(0), ps.Int(1))
    error_conditions: list[FNode] = [
        ps.Not(ps.EqualsOrIff(left_height, right_height)),
        *(state["error"] for state in (left_state, right_state) if state is not None),
    ]
    return ps.And(
        ps.EqualsOrIff(states["black_height"], ps.Plus(left_height, own_height)),
        ps.EqualsOrIff(states["error"], ps.Or(error_conditions)),
    )


def not_psi_rb_struct_height(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """`not_psi_rb_struct` with a height check in place of the black-height check: `error` holds iff some node of
    the subtree is red with a red child, or has a subtree more than twice as high as the other. Heights count the
    nil leaves (a nil child has height 1), so every red-black tree passes the check: a subtree with black height b
    has height between b + 1 and 2b + 2. The relation is total; the root being red is checked by
    `rb_struct_error_psiF`."""
    left_state, right_state = children_states["left"], children_states["right"]
    red = fields["red"]
    left_height = left_state["height"] if left_state is not None else ps.Int(1)
    right_height = right_state["height"] if right_state is not None else ps.Int(1)
    two = ps.Int(2)
    error_conditions: list[FNode] = [
        ps.GT(left_height, ps.Times(two, right_height)),
        ps.GT(right_height, ps.Times(two, left_height)),
    ]
    for state in (left_state, right_state):
        if state is not None:
            error_conditions.append(ps.And(red, state["red"]))
            error_conditions.append(state["error"])
    return ps.And(
        ps.EqualsOrIff(states["red"], red),
        ps.EqualsOrIff(states["height"], ps.Plus(ps.Max(left_height, right_height), ps.Int(1))),
        ps.EqualsOrIff(states["error"], ps.Or(error_conditions)),
    )


def not_psi_rb_root_black(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """Carries the colour of the node; with `root_is_red` as ψ_F it is the negation of "the root is black"."""
    return ps.EqualsOrIff(states["red"], fields["red"])


# def not_psi_rb(
#     children_states: Mapping[str, Mapping[str, FNode] | None],
#     fields: Mapping[str, FNode],
#     enum_fields: dict[str, str],
#     states: Mapping[str, FNode]
# ) -> FNode:
#     conditions: list[FNode] = []
#     error_conditions: list[FNode] = []

#     left_state = children_states["left"]
#     right_state = children_states["right"]

#     conditions.append(sx.OpExpr(sx.Operator.EQ, states["data"], fields["data"]))

#     if left_state is None and right_state is None:
#         if enum_fields["color"] == "RED":
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["black_height"], FNode(0)))
#         else: # enum_fields["color"] == "BLACK"
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["black_height"], FNode(1)))
#         conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], fields["data"]))
#         conditions.append(sx.OpExpr(sx.Operator.EQ, states["max"], fields["data"]))

#     else:

#         if left_state is not None:
#             if enum_fields["color"] == "RED":
#                 conditions.append(sx.OpExpr(sx.Operator.EQ, left_state["black_height"], states["black_height"]))
#                 error_conditions.append(sx.OpExpr(sx.Operator.GT, left_state["min"], states["data"]))
#             else: # BLACK
#                 conditions.append(
#                     sx.OpExpr(
#                         sx.Operator.EQ,
#                         sx.OpExpr(sx.Operator.ADD, left_state["black_height"], FNode(1)),
#                         states["black_height"],
#                     )
#                 )
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], left_state["min"]))
#             error_conditions.append(left_state["error"])
#         else:
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], states["data"]))

#         if right_state is not None:
#             if enum_fields["color"] == "RED":
#                 conditions.append(sx.OpExpr(sx.Operator.EQ, right_state["black_height"], states["black_height"]))
#                 error_conditions.append(sx.OpExpr(sx.Operator.LT, right_state["max"], states["data"]))
#             else: # BLACK
#                 conditions.append(
#                     sx.OpExpr(
#                         sx.Operator.EQ,
#                         sx.OpExpr(sx.Operator.ADD, right_state["black_height"], FNode(1)),
#                         states["black_height"],
#                     )
#                 )
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], right_state["min"]))
#             error_conditions.append(right_state["error"])
#         else:
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], states["data"]))

#         left_height  = left_state["black_height"] if left_state is not None else FNode(0)
#         right_height = right_state["black_height"] if right_state is not None else FNode(0)
#         error_conditions.append(sx.OpExpr(sx.Operator.EQ, left_height, right_height))

#     error = sx.OpExpr(sx.Operator.EQ, states["error"], sx.OpExpr(sx.Operator.OR, *error_conditions))
#     conditions.append(error)
#     return sx.OpExpr(sx.Operator.AND, *conditions)


# def psi_rb_strict(
#     children_states: Mapping[str, Mapping[str, FNode] | None],
#     fields: Mapping[str, FNode],
#     enum_fields: dict[str, str],
#     states: Mapping[str, FNode]
# ) -> FNode:
#     return _psi_rb_template(children_states, fields, enum_fields, states, psi_bst_strict)


# def not_psi_rb_strict(
#     children_states: Mapping[str, Mapping[str, FNode] | None],
#     fields: Mapping[str, FNode],
#     enum_fields: dict[str, str],
#     states: Mapping[str, FNode]
# ) -> FNode:
#     conditions: list[FNode] = []
#     error_conditions: list[FNode] = []

#     left_state = children_states["left"]
#     right_state = children_states["right"]

#     conditions.append(sx.OpExpr(sx.Operator.EQ, states["data"], fields["data"]))

#     if left_state is None and right_state is None:
#         if enum_fields["color"] == "RED":
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["black_height"], FNode(0)))
#         else: # enum_fields["color"] == "BLACK"
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["black_height"], FNode(1)))
#         conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], fields["data"]))
#         conditions.append(sx.OpExpr(sx.Operator.EQ, states["max"], fields["data"]))

#     else:

#         if left_state is not None:
#             if enum_fields["color"] == "RED":
#                 conditions.append(sx.OpExpr(sx.Operator.EQ, left_state["black_height"], states["black_height"]))
#                 error_conditions.append(sx.OpExpr(sx.Operator.GT, left_state["min"], states["data"]))
#             else: # BLACK
#                 conditions.append(
#                     sx.OpExpr(
#                         sx.Operator.EQ,
#                         sx.OpExpr(sx.Operator.ADD, left_state["black_height"], FNode(1)),
#                         states["black_height"],
#                     )
#                 )
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], left_state["min"]))
#             error_conditions.append(left_state["error"])
#         else:
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], states["data"]))

#         if right_state is not None:
#             if enum_fields["color"] == "RED":
#                 conditions.append(sx.OpExpr(sx.Operator.EQ, right_state["black_height"], states["black_height"]))
#                 error_conditions.append(sx.OpExpr(sx.Operator.LT, right_state["max"], states["data"]))
#             else: # BLACK
#                 conditions.append(
#                     sx.OpExpr(
#                         sx.Operator.EQ,
#                         sx.OpExpr(sx.Operator.ADD, right_state["black_height"], FNode(1)),
#                         states["black_height"],
#                     )
#                 )
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], right_state["min"]))
#             error_conditions.append(right_state["error"])
#         else:
#             conditions.append(sx.OpExpr(sx.Operator.EQ, states["min"], states["data"]))

#         left_height  = left_state["black_height"] if left_state is not None else FNode(0)
#         right_height = right_state["black_height"] if right_state is not None else FNode(0)
#         error_conditions.append(sx.OpExpr(sx.Operator.EQ, left_height, right_height))

#     error = sx.OpExpr(sx.Operator.EQ, states["error"], sx.OpExpr(sx.Operator.OR, *error_conditions))
#     conditions.append(error)
#     return sx.OpExpr(sx.Operator.AND, *conditions)


def psi_true(
    children_states: Mapping[str, Mapping[str, FNode] | None],
    fields: Mapping[str, FNode],
    states: Mapping[str, FNode],
) -> FNode:
    """ψ of the automaton accepting every tree: it has no state to compute."""
    return ps.TRUE()


def psiF_empty(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    return ps.TRUE()


def psiF_false(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    """ψ_F of the automaton accepting no tree: no state is accepting, the empty tree included."""
    return ps.FALSE()


def error_psiF(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    if states is None:
        return ps.TRUE()
    return states["error"]

    # return sx.OpExpr(
    #     sx.Operator.AND,
    #     sx.OpExpr(sx.Operator.GE, children_states["next"]["data"], fields["data"]),
    #     sx.OpExpr(sx.Operator.EQ, states["data"], fields["data"]),
    # )


def root_is_black_psiF(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    if states is None:
        return ps.TRUE()
    return ps.Not(states["red"])


def root_is_red_psiF(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    if states is None:
        return ps.TRUE()
    return states["red"]


def rb_struct_error_psiF(states: Mapping[str, FNode] | None) -> FNode:  # noqa: N802
    """The negation of `root_is_black` on a tree without errors: an error below, or a red root."""
    if states is None:
        return ps.TRUE()
    return ps.Or(states["error"], states["red"])
