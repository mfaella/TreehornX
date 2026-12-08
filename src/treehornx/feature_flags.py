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
    """`--eq-prop`: not available in the current pipeline (the must analysis of equalities and constants is
    `analysis/abstract_interpretation/MustEqConstEngine.py`, on the clauses of `analysis/commons/clause.py`)."""
    const_prop: int = 0
    """`--const-prop`: not available in the current pipeline (see `eq_prop`)."""
    late_constraints: bool = False
    """`--late-constraints`: the constraints of a label with children are in the clauses of its last child
    (`CHCSystem.from_tree(late=True)`)."""
