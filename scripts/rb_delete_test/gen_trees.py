"""Prints every red-black tree shape with 0..N nodes, one per line, in preorder: `R`/`B` for a red/black node,
`.` for nil. The keys are given by the harness (in-order 2, 4, ..., 2n).

    python gen_trees.py N > trees.txt
"""

import sys
from functools import lru_cache


@lru_cache(maxsize=None)
def trees(n: int, bh: int, parent_red: bool) -> tuple[str, ...]:
    """The trees with n nodes and black height bh (black nodes on a path to nil, nil = 0) under a parent of the
    given colour (a red parent forbids a red root)."""
    if n == 0:
        return (".",) if bh == 0 else ()
    result: list[str] = []
    for red in (False, True):
        if red and parent_red:
            continue
        child_bh = bh if red else bh - 1
        if child_bh < 0:
            continue
        for left_n in range(n):
            for left in trees(left_n, child_bh, red):
                for right in trees(n - 1 - left_n, child_bh, red):
                    result.append(("R" if red else "B") + left + right)
    return tuple(result)


def main() -> None:
    limit = int(sys.argv[1])
    for n in range(limit + 1):
        for bh in range(0, n + 2):
            # the root is black
            for tree in trees(n, bh, True):
                print(tree)


if __name__ == "__main__":
    main()
