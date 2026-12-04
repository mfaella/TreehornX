"""Options changing the size/shape of the CHC systems, not their meaning."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureFlags:
    split: int = 0
    """`--split`: split the final labels before building each system (`SymbolicTree.split`); 0 builds one system,
    1 one per maximal body, 2 one per body, 3 one per root."""
    prune_pairs: bool = False
    """`--prune-pairs`: before the tainting, remove the Lab pairs whose data constraints yices2 finds unsatisfiable
    (`chc/Lab/prune.py`)."""
    eq_prop: int = 0
    """`--eq-prop`: the equality must analysis (`analysis/constr/phases.py::eq_phase`); the symbols of a class leave the
    predicate arguments but one. 0 off, 1 bottom-up, 2 bottom-up then top-down."""
    const_prop: int = 0
    """`--const-prop`: the constant propagation (`analysis/constr/phases.py::const_phase`); the symbols equal to a
    constant leave the predicate arguments, the labels without a feasible derivation are removed. 0 off, 1
    bottom-up, 2 bottom-up then top-down."""
    dbm_prop: int = 0
    """`--dbm-prop`: the must analysis of the order relations `x <= y`, `x < y` between the arguments
    (`abstract_interpretation/MustDBMEngine.py`), after the const phase; the relations are asserted in the constraints
    of each label, the atoms they decide are replaced by their value, and the labels without a feasible derivation
    are removed. 0 off, 1 bottom-up, 2 bottom-up then top-down."""
    symabs_prop: int = 0
    """`--symabs-prop`: the must analysis by symbolic abstraction with Yices 2 (`abstract_interpretation/
    MustSymAbsEngine.py`), after the dbm phase: the values of the Bool arguments are substituted and the roots whose
    error flag is false in every derivation are removed (their query cannot fire). 0 off, 1 bottom-up, 2 bottom-up
    then top-down."""
