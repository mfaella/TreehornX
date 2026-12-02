"""Memory safety under a precondition through the bottom-up run of its automaton.

The system is sat when no input accepted by the precondition leads to a null-pointer dereference. The
"safe" programs below are safe only thanks to the precondition: without it they can dereference nil.
"""

import pytest

from treehornx.analysis.chc.solvers import Status
from treehornx.feature_flags import FeatureFlags
from treehornx.symbolic_tree import SPLIT_BY_PARTIAL_BODY

from .config import TestConfig, params, run


SAT, UNSAT = Status.SAT, Status.UNSAT

CASES = params(
    TestConfig("sll_sorted_safe_first_lt_last", SAT, pre="sll_sorted_strict"),
    TestConfig("sll_sorted_unsafe_first_lt_last", UNSAT, pre="sll_sorted_strict"),
    TestConfig("bst_safe_min_lt_max", SAT, pre="bst_strict"),
    TestConfig("bst_unsafe_min_lt_max", UNSAT, pre="bst_strict"),
    TestConfig(
        "avl_safe_insert_bal",
        SAT,
        m=1,
        pre="avl",
        solver="eldarica",
        timeout=1200,
        marks=(pytest.mark.slow,),
    ),
    # safe for every input, the precondition must not change the result
    TestConfig("sll_safe_find", SAT, pre="sll_sorted"),
    TestConfig("bst_safe_insert_field_nil", SAT, m=1, pre="bst_strict"),
    TestConfig(
        "rb_safe_insert",
        SAT,
        m=1,
        parent="parent",
        pre="rb",
        # one system per maximal body, with the equality must analysis (bottom-up and top-down)
        flags=FeatureFlags(split=SPLIT_BY_PARTIAL_BODY, eq_prop=2),
        # z3 5.3.3 with the Spacer options of PROPOSALS_REPORT.md (Z1)
        solver="z3_best",
        timeout=1200,
    ),
)

# safe only thanks to the precondition
WITHOUT_PRECONDITION = params(
    TestConfig("sll_sorted_safe_first_lt_last", UNSAT),
    TestConfig("bst_safe_min_lt_max", UNSAT),
    TestConfig("avl_safe_insert_bal", UNSAT, m=1),
)


@pytest.mark.parametrize("config", CASES)
def test_memory_safety_under_precondition(config: TestConfig) -> None:
    assert run(config) == config.expected


@pytest.mark.parametrize("config", WITHOUT_PRECONDITION)
def test_unsafe_without_precondition(config: TestConfig) -> None:
    assert run(config) == config.expected
