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
    prop: int = 0
    """`--prop`: the must analysis of equalities and constants on the clauses (`MustEqConstEngine`); 0 none,
    1 forward only, 2 forward and backward."""
    merge: bool = False
    """`--merge`: merge the cp-equivalent predicates (`analysis/transform/merge.py`) after the must analysis."""
