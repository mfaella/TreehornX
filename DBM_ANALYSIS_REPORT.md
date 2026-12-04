# Report: the set-valued DBM analysis

Date: 2026-11-16. Machine: AMD Ryzen 5 7530U, 12 cores, 14 GB RAM. Solver: z3 5.3.3 (`./z3` in the repository root).

All outputs in the examples are real outputs of the prototype, unless the text says otherwise.

## 1. Summary

The analysis computes, for each label, facts of the form `x - y ∈ S` between the symbols of the label, where `S`
is a small finite set of integers. It adds each fact to the CHC system as the bounds `min(S) <= x - y <= max(S)`.

Results:

- **`avl_safe_insert_bal.c`** (precondition and postcondition `avl`, `--split 1`): with the analysis, z3 proves all 30
  systems sat in 123 s. Without the analysis, z3 runs out of memory (11 GB) on group005.
- **`avl_safe_insert_h.c`** (height field, `avl_h`, `--split 1`): the analysis gives no gain. Groups 016, 017, 020
  and 021 run out of memory with and without the analysis.

| `--split 1` | avl bal, without | avl bal, with | avl_h, without | avl_h, with |
|---|---|---|---|---|
| Result | 29/30 sat | **30/30 sat** | hard groups out of memory | hard groups out of memory |
| Hardest group | group005: out of memory, 199 s | group005: sat, 104 s, 6.8 GB | group016: out of memory, 234 s | group016: out of memory, 187–195 s |
| Analysis time | – | 11 s | – | 25 s |

Section 6 explains the difference between the two programs.

The analysis code is a prototype. It is **not in the repository**. Section 8 gives its location.

## 2. Setup

Programs and options:

| Name | Command line |
|---|---|
| avl bal | `avl_safe_insert_bal.c -m 1 --pre avl --post avl --clean-clause --split 1 --smt2` |
| avl_h | `avl_safe_insert_h.c -m 1 --pre avl_h --post avl_h --clean-clause --split 1 --smt2` |
| rb | `rb_safe_insert.c -m 1 --parent parent --pre rb --post rb --clean-clause --split 1 --smt2` |

Environment variables of the prototype:

| Variable (default) | Meaning |
|---|---|
| `MAX_DISJ=1` | encode `h = max(h1, h2) + 1` as `(h1 < h2 and h = h2 + 1) or (h1 >= h2 and h = h1 + 1)` |
| `PRE_DATA=1` | the precondition states are data of the labels (Section 3.1) |
| `REL=must:c:td` | must analysis of equalities and constants, bottom-up and top-down (Section 3.2) |
| `REL_PRUNE=1` | remove the labels that the must analysis finds infeasible |
| `REL_SLICE` (1) | one predicate argument per class of equal symbols |
| `REL_INEQ` (1) | add the bounds of the values to the clauses |
| `REL_DBM=io` | run the DBM analysis, bottom-up and top-down (Section 4.9). `split` and `1` select other modes (Section 4.11) |
| `DBM_CAP` (5) | the largest set of values for one pair |
| `DBM_LIMIT` (256) | the largest number of cubes of one DNF |
| `DBM_LINEAR` (1) | keep every linear equality, also with more than two variables |
| `DBM_INEQ_KW` (`height`) | keep an inequality literal only if each of its variables contains one of these words (comma list). `*` keeps all |
| `DBM_SUBST` (1) | substitute the longer equalities into the inequalities (Section 4.5) |
| `DBM_NO_BOOL` (0) | drop each conjunct that contains a Bool variable |
| `DBM_KW` (empty) | add only the bounds whose symbols contain this word |
| `DBM_DUMP` (empty) | write the DBM of each label to this pickle file |
| `DBM_YPRUNE` (0) | after the analysis, remove the edges that yices finds unsat (Section 4.13) |

z3 options: `fp.spacer.global=true fp.spacer.max_num_contexts=50 fp.spacer.native_mbp=false
fp.spacer.gg.concretize=false fp.spacer.eq_prop=false fp.spacer.order_children=1`, limits `-T:600 -memory:11000`.
z3 exits with status 101 when it runs out of memory.

## 3. What the analysis reads

### 3.1 Labels, symbols and constraints

Each final label (a tainted label in the postcondition check) becomes one predicate. Its arguments are the
**symbols** of the label:

| Symbol | Meaning |
|---|---|
| `v<id>_<frame>`, `f<id>_<frame>` | data variables and data fields of the program, in one frame of the label |
| `pre_n_height` | the precondition state `height` of the node (input tree) |
| `pre_s0_height`, `pre_s1_height` | the precondition state of the left / right input child |
| `post_n_height` | the postcondition state `height` of the node (output tree) |
| `post_s0_height`, `post_s1_height` | the postcondition state of a structural output child |
| `post_t<p>_<i>_height` | the postcondition state carried by the trail of a pointer (a child that the program moved) |

The data variables of the two AVL programs:

| Program | Variables |
|---|---|
| avl bal | `f1` = field `bal` (balance factor) |
| avl_h | `v0` key, `v1` k, `v2` a, `v3` hl, `v4` hr, `v5` h, `v6` h1, `v7` d; `f1` = field `height` |

With `PRE_DATA=1`, the precondition states are data of the label, like the postcondition states. So one label holds
both the input height and the output height of the same node.

Each label has two kinds of constraints:

- **local constraints**: the steps of the program on the label, ψ of the precondition, and ψ of the negated
  postcondition;
- **consistency constraints** of an edge (parent, child, slot j): equalities between the symbols of the parent and
  the symbols of the child, for example `p_pre_s0_height = c0_pre_n_height` and
  `p_post_s0_height = c0_post_n_height`.

Example. The local constraints of an avl bal node with two input children contain (simplified):

```
pre_n_height  = max(pre_s0_height, pre_s1_height) + 1        ; ψ of the precondition
f1_1          = pre_s1_height - pre_s0_height                ; bal = h_right - h_left
-1 <= f1_1 <= 1
post_n_height = max(post_s0_height, post_s1_height) + 1      ; ψ of the negated postcondition
error         = (f1_last != post_s1_height - post_s0_height) or ...
```

Example. In avl_h, the balancing step of the program gives these local constraints (simplified):

```
v3 = f1 of the left child  (or 0 if it is NULL)      ; hl = x->height
v4 = f1 of the right child (or 0 if it is NULL)      ; hr = x->height
v7 = v4 - v3                                         ; d = hr - hl
v7 >= -1 and v7 <= 1   (branch "still balanced")     ; or its negation (branch "rotate")
```

### 3.2 Classes of equal symbols (`REL=must:c:td`)

Before the DBM analysis, the must analysis `EqProp/rel.py` computes, for each label, **classes** of symbols that are
equal in every derivation, and classes equal to a constant (`ZERO + c`). Each symbol is written as
`root + offset`. The predicate keeps one argument per class.

Example. If every derivation of a label has `f1_1 = f1_2 = f1_3` and `f1_4 = 0`, the classes are
`{f1_1, f1_2, f1_3}` (root `f1_1`) and `f1_4 = ZERO + 0`.

| Program | Labels before → after `REL_PRUNE` | Arguments before → after slicing |
|---|---|---|
| avl bal | 1,511 → 749 | 107,538 → 25,371 |
| avl_h | 4,265 → 1,804 (2,087 infeasible removed) | 290,060 → 59,515 |

The DBM analysis works on the class roots. An equality `x = y` is already in the classes, so the DBM holds the
relations `x = y + c` with `c != 0`, `x = c`, and sets of values.

## 4. The DBM analysis

### 4.1 Overview and notation

**Nodes.** The DBM analysis does not work on variables. It works on **nodes**. A node is one of:

| Node | Meaning |
|---|---|
| `("p", r)` | the class with root position `r` in the current label |
| `("c", r)` | the class with root position `r` in a child label (used when a child is joined to its parent) |
| `("q", v)` | a variable with no position in the predicate (a quantified variable of a dropped frame) |
| `ZERO` | the constant 0 |

A variable maps to its node and an offset: if `x = root + 2`, then `x` becomes the node of `root` with offset 2.

**Linear literals.** The analysis writes each literal as `Σ kᵢ·nᵢ + c = 0` (equality) or `Σ kᵢ·nᵢ + c <= 0`
(inequality). `nᵢ` is a node, `kᵢ` is its integer coefficient, and `c` is an integer constant. Example: the program
statement `d = hr - hl` is `v7 - v4 + v3 = 0`. With the nodes `D`, `R`, `L` of the classes of `v7`, `v4`, `v3`, it is
`1·D + (-1)·R + 1·L + 0 = 0`.

If two variables are in the same class, they map to the same node, and the analysis adds their coefficients. If
`hl = hr + 1` is known, then `L = R + 1` and `D - R + L = 0` becomes `D + 1 = 0`: `d = -1`.

**DBM.** For each label the analysis computes a **DBM**: a map from a pair of nodes `(a, b)` to the **finite set** of
the possible values of `a - b`. `x = 3` is `x - ZERO ∈ {3}`. A pair that is not in the map is unknown.

The value of a label has three possible forms:

| Value | Meaning | What the system gets |
|---|---|---|
| `{(a,b): S, ...}` | feasible, with these sets | the bounds of each set |
| `{}` | feasible, no fact known | nothing |
| `None` ("label without value") | **infeasible**: no case of the label survives | nothing (the label stays in the system) |

The DBM can store only literals with one node (`±x + c`) or with two nodes of coefficients +1 and -1 (`x - y + c`).
Other literals need the reductions of Section 4.4 and Section 4.5.

The analysis has these steps:

1. Write the constraints of the label as a DNF: a list of **cubes** (conjunctions of literals) (Section 4.2).
2. In each cube, read the linear equalities and the kept inequalities (Section 4.3).
3. In each cube, add the facts that come from the other labels and close everything (`solve`, Sections 4.4 and 4.5).
   A contradiction makes the cube infeasible.
4. Join the results of the cubes and of the edges (Section 4.7).
5. Propagate the values bottom-up, then top-down, until no label changes (Sections 4.8 and 4.9).
6. Add the bounds to the CHC system (Section 4.12).

### 4.2 Step 1: the DNF

`dnf_cubes(formulas, keep)` returns a list of cubes. The disjunction of the cubes follows from the formulas. The
function:

- pushes the negations down to the literals;
- lifts each integer `ite` out of its atom: `A[ite(c, t, e)]` becomes `(c and A[t]) or (not c and A[e])`;
- expands the Boolean `=`, `=>` and `ite`;
- replaces each literal that `keep` rejects with `true`. This is a weakening, so it is sound.

`keep` accepts the linear equalities, and the inequalities that pass `DBM_INEQ_KW` (Section 4.3). If a DNF has more
than `DBM_LIMIT` cubes, one factor is dropped (weakening). With `DBM_NO_BOOL=1`, each top-level conjunct that contains
a Bool variable is dropped before the DNF.

**Example 1** (the height in ψ). Output of `to_dnf` on `h = max(hl, hr) + 1`:

```
(and (>= hl hr) (= h (+ hl 1)))
(and (not (>= hl hr)) (= h (+ hr 1)))
```

**Example 2** (the error flag of the postcondition). On
`err = ((not (= b (- hr hl))) or (> b 1))`, the full DNF has 3 cubes:

```
(and err (not (= b (- hr hl))))
(and err (> b 1))
(and (not err) (= b (- hr hl)) (not (> b 1)))
```

With `DBM_INEQ_KW=height`, the analysis keeps only the useful literals. `err` is Boolean, and `not (= ...)` and
`> b 1` are not kept (`b` is not a height). So the first two cubes become `true`, and the whole result is `[true]`:
this constraint gives no facts.

**Example 3** (the rotation branch of avl_h). `to_dnf(not (d >= -1 and d <= 1))`:

```
(not (>= d (- 1)))
(not (<= d 1))
```

Two cubes: `d < -1` and `d > 1`.

### 4.3 Step 2: extraction

The analysis reads two kinds of literals from a cube.

**Equalities.** Each linear equality is kept (`DBM_LINEAR=1`), also when it has more than two variables. It is used
inside `solve` when it reduces to two nodes or fewer (Section 4.4, Phase 1).

**Inequalities.** `as_le` writes each `<=`, `<`, `>=`, `>` literal (or its negation) as `Σ kᵢ·nᵢ + c <= 0`. A strict
inequality gets `c + 1` (the values are integers). Output of `as_le`:

| Literal | Coefficients | `c` | Meaning |
|---|---|---|---|
| `(>= d (- 1))` | `{d: -1}` | -1 | `-d - 1 <= 0` |
| `(not (<= d 1))` | `{d: -1}` | 2 | `-d + 2 <= 0`, that is `d >= 2` |

`DBM_INEQ_KW` decides which inequalities are kept:

| `DBM_INEQ_KW` | Kept |
|---|---|
| `height` (default) | only the literals whose variables all contain `height`. The guards on program variables, for example `d >= -1` (`v7`), are dropped |
| `height,v7_` | also the literals on `d` |
| `*` | all integer inequalities |

The inequalities do not create facts directly. They are **filters**: they remove values and cubes (Section 4.5).

### 4.4 Step 3: `solve`, the closure of one cube

`solve(eqs, facts, targets)` takes:

- `eqs`: the literals of the cube, mapped to nodes, with a tag `lin` (equality) or `le` (inequality);
- `facts`: sets `x - y ∈ S` that come from the other labels (children, parent, siblings);
- `targets`: the nodes whose differences go into the result.

It raises `Infeasible` at the first contradiction. It works in five phases.

#### Phase 1: equalities (union-find with offsets)

Each node points to a root with an offset: `node = root + off`. `find(x)` returns `(root, offset)`.

1. The analysis reduces each `lin` equality through the current classes: it replaces each node by its root and adds
   the offsets to the constant.
2. The result decides the next action:
   - no node remains: the constant must be 0, else **Infeasible**;
   - one node, `±r + c = 0`: `r` becomes a constant (`union(r, ZERO, ...)`);
   - two nodes, `x - y + c = 0`: `union(x, y, -c)`;
   - three nodes or more: the equality waits.
3. The loop repeats while a union changes something. A new class can reduce a waiting equality to two nodes.
4. `union` on two nodes of the same class checks the offset. A different offset → **Infeasible**.
5. The equalities that still wait at the end go to `rest`. Phase 4 uses them.

**Example 4.** `h1 = h + 1` and `h1 = h + 2` in one cube:

```
Infeasible
```

**Example 5.** `d = hr - hl` waits (3 nodes). Then `hl = 0` (the left child is NULL) makes it `d - hr = 0`:

```
{('0', 'hl'): [0], ('d', 'hr'): [0]}
```

**Example 6** (the balance factor of avl bal). `bal = hr - hl` with `bal = -1`:

```
{('hl', 'hr'): {1}}
```

#### Phase 2: facts

For each fact `x - y ∈ S`:

1. `find` both nodes and move the set onto the roots: `rx - ry ∈ S + (ky - kx)`.
2. Same root: the difference is fixed, so 0 must be in the moved set. Else **Infeasible**.
3. Different roots: `put` intersects the set with the set that the pair already has. An empty set →
   **Infeasible**.

#### Phase 3: set closure (`_close`)

This is one pass of Floyd–Warshall on sets:

1. For each middle node `k` and each pair `(i, j)`: `i - j ∈ (i - k) ⊕ (k - j)`. `⊕` is the set of all sums
   `a + b`.
2. If the sum has more than `DBM_CAP` values, the analysis does not store it. This is sound: it only loses facts.
3. Else the analysis intersects it with the old set of `(i, j)`. An empty set → **Infeasible**.

**Example 7.** `a - b ∈ {1}`, `b - c ∈ {0, 1}`:

```
{('a', 'b'): [1], ('a', 'c'): [1, 2], ('b', 'c'): [0, 1]}
```

**Example 8.** `a - b ∈ {1}`, `b - c ∈ {1}`, `a - c ∈ {0, 3}`. The closure gives `a - c ∈ {2} ∩ {0, 3} = ∅`:

```
Infeasible
```

#### Phase 4: the interval filter (`_intervals`, only if the cube has `le` literals)

1. **Reduce.** Each inequality goes through the classes, like in Phase 1.
2. **Substitute** (`DBM_SUBST=1`, Section 4.5).
3. **Bound graph.** `x - y + c <= 0` gives the upper bound `ub(x, y) = -c`. `±x + c <= 0` gives a bound between `x`
   and `ZERO`. Each known set `a - b ∈ S` adds `ub(a, b) = max(S)`. A bound from a node to itself must not be
   negative, else **Infeasible**.
4. **Floyd–Warshall on the bounds:** `ub(i, j) <= ub(i, k) + ub(k, j)`. A negative cycle
   (`ub(i, k) + ub(k, i) < 0`) → **Infeasible**.
5. **Filter.** Each set keeps only the values in `[-ub(b, a), ub(a, b)]`. An empty set → **Infeasible**. A pair with
   no set, but with both bounds and at most `DBM_CAP` values between them, gets that range as its set.
6. If a set changed, the set closure (Phase 3) runs again. At most 2 rounds.

**Example 9.** `x - y <= 2` and `y - x <= 0`, no set:

```
{('x', 'y'): [0, 1, 2]}
```

#### Phase 5: projection

For each two targets `a` and `b`:

- same root: the single value `ka - kb`;
- a set between their roots: that set, shifted by their offsets;
- else: no entry (unknown).

**Example 10.** Equality `h = hl + 1`, fact `hl - p ∈ {0, 1}`, targets `h`, `p`:

```
{('h', 'p'): {1, 2}}
```

because `h - p = (h - hl) + (hl - p) = 1 + {0, 1}`.

### 4.5 Substitution of the longer equalities

An equality with three or more nodes, for example `d = hr - hl`, cannot go into the DBM. Before the change in this
report, Phase 1 left it in `rest` and the analysis never used it. So the guard `-1 <= d <= 1` gave a bound on `d`
only, and nothing on `hr - hl`.

With `DBM_SUBST=1`, Phase 4 uses each equality of `rest` to **eliminate** a node from the inequalities:

1. Take an inequality `I` (reduced) and an equality `E` (reduced).
2. Find a node `n` that is in `I` with coefficient `k` and in `E` with coefficient ±1.
3. Compute `I - (k · E[n]) · E`. The node `n` cancels.
4. Keep the result if it has one or two nodes.

The original inequality also stays.

Example by hand: `E` is `D - R + L = 0` and `I` is `-D - 1 <= 0` (`d >= -1`). Here `k = -1` and `E[D] = 1`, so the
result is `I + E`: `-R + L - 1 <= 0`, that is `hl - hr <= 1`. In the same way `d <= 1` gives `hr - hl <= 1`.

**Example 11** (the branch "still balanced"). `d = hr - hl` and `-1 <= d <= 1`:

| `DBM_SUBST` | Output |
|---|---|
| 0 | `{('0', 'D'): [-1, 0, 1]}` |
| 1 | `{('0', 'D'): [-1, 0, 1], ('L', 'R'): [-1, 0, 1]}` |

**Example 12** (the branch "rotate" with balanced children). Fact `R - L ∈ {-1, 0, 1}`, `d = hr - hl`, `d >= 2`:

| `DBM_SUBST` | Output |
|---|---|
| 0 | `{('L', 'R'): [-1, 0, 1]}` (feasible) |
| 1 | `Infeasible` |

With substitution, `-D + 2 <= 0` and `D - R + L = 0` give `L - R + 2 <= 0`, that is `ub(L, R) = -2`. The fact gives
`ub(R, L) = 1`. The cycle `L → R → L` has weight `-2 + 1 = -1 < 0`. Without substitution, `D` has a bound only
against `ZERO`, there is no edge from `D` to `L` or `R`, and no cycle exists.

### 4.6 Why the filter is necessary: the crossed `max` cubes

In avl bal, the ψ of the precondition has 2 cases (pre takes child 0 or child 1), and the ψ of the postcondition has
2 cases. So a node with two children has 4 cubes. Two of them are "crossed": post takes one child and pre takes the
other. In a crossed cube the conditions of the two `max` contradict each other, and only the inequality literals show
it.

In the next examples, `P0, P1, PN` are `post_s0_height, post_s1_height, post_n_height` and `Q0, Q1, QN` are
`pre_s0_height, pre_s1_height, pre_n_height`.

**Example 13** (a node that the program does not change). The children give `P0 - Q0 = 0` and `P1 - Q1 = 0`:

| Cube | post takes | pre takes | `PN - QN` |
|---|---|---|---|
| 1 | child 0 (`P0 >= P1`, `PN = P0 + 1`) | child 0 (`Q0 >= Q1`, `QN = Q0 + 1`) | `{0}` |
| 2 | child 0 (`P0 >= P1`) | child 1 (`Q0 < Q1`) | infeasible |
| 3 | child 1 (`P0 < P1`) | child 0 (`Q0 >= Q1`) | infeasible |
| 4 | child 1 | child 1 | `{0}` |

Cube 2 is infeasible: with `P0 = Q0` and `P1 = Q1`, `P0 >= P1` contradicts `Q0 < Q1`. The join over the feasible
cubes gives `PN - QN ∈ {0}`: the height of an unchanged node does not change.

Without the filter, cubes 2 and 3 stay feasible. In cube 2, `PN - QN = Q0 - Q1` (the balance of the node). It is
unknown when the balance is not a constant, so the join drops the pair, and every ancestor of the node loses it too.

**Example 14** (a node on the insertion path). The left subtree can grow by one (`P0 - Q0 ∈ {0, 1}`), the right
subtree does not change (`P1 - Q1 = 0`), and the node is balanced in the input (`Q0 - Q1 ∈ {-1, 0, 1}`):

| Cube | post takes | pre takes | `PN - QN` |
|---|---|---|---|
| 1 | child 0 | child 0 | `{0, 1}` |
| 2 | child 0 | child 1 | `{0}` |
| 3 | child 1 | child 0 | infeasible |
| 4 | child 1 | child 1 | `{0}` |

The join gives `PN - QN ∈ {0, 1}`: the node grows by at most one.

### 4.7 Transport, join and widening

**Transport.** The DBM of a child is written on the child's own nodes. To use it in the parent, `transport` solves
the child's facts (moved to `("c", r)` nodes) together with the consistency cubes of the edge, and projects on the
parent nodes. It joins the results over the consistency cubes.

**Example 15.** The child knows `post_n_height - pre_n_height ∈ {0, 1}`. The consistency equalities are
`p_post_s0_height = c0_post_n_height` and `p_pre_s0_height = c0_pre_n_height`:

```
{(post_s0_height, pre_s0_height): {0, 1}}
```

So in the parent, `post_s0_height - pre_s0_height ∈ {0, 1}`. This is the input `P0 - Q0 ∈ {0, 1}` of Example 14.

**Join.** The join of two DBMs keeps the pairs that are in both, with the union of their sets. A pair that is
missing in one DBM is missing in the result. `None` is the neutral element: `join(None, d) = d`.

**Example 16.** `join({a - b: {0}, a - c: {2}}, {a - b: {1}})`:

```
{('a', 'b'): [0, 1]}
```

The pair `a - c` is missing in the second DBM, so it is dropped.

**Widening.** A union with more than `DBM_CAP` values is dropped. So each set has at most 5 values, and the fixpoint
is reached.

**Example 17.** `join({a - b: {0, 1, 2}}, {a - b: {3, 4, 5}})`: the union has 6 values.

```
{}          (widened: 1)
```

### 4.8 The bottom-up pass (`DBMBottomUp`, the "inside" value)

The pass runs on the generic `MustEngine` (`analysis/abstract_interpretation`). Each label has one value. It starts
as `None`.

1. **Leaves.** The value of a leaf is the join, over its cubes, of `solve(cube, no facts)`.
2. **Edges.** For an edge (parent, child, slot j), the analysis computes:
   1. the facts of slot j: the transported DBM of this child (`None` if the child has no value);
   2. the facts of each other slot: the join of the transported DBMs of **all** the children of that slot. If no
      child of a slot has a value, the edge gives `None`;
   3. for each cube of the parent: `solve(cube, facts of all slots, parent targets)`;
   4. the value of the edge: the join over the feasible cubes. If all cubes are infeasible: `None`.
3. **Labels.** The value of a label is the join over its edges.
4. When the value of a label changes, the analysis visits again the edges where it is the child.

So the inside value of a label is a summary of all the subtrees below it.

### 4.9 The top-down pass (`DBMTopDown`, the "full" value)

The top-down pass adds the context above each label: the parent, the path to the root, and the siblings.

1. **Roots.** The value of a root is its inside value, or `{}` if it has none. A root is never `None`.
2. **Edges.** For an edge (parent, child, slot j), with the full value of the parent:
   1. the facts: the full value of the parent, the inside values of the siblings (joined per slot, transported), and
      the inside value of the child (moved to `("c", r)` nodes). A missing inside value counts as `{}`;
   2. for each cube of the parent and each consistency cube of the edge: `solve(parent cube + consistency cube,
      facts, child targets)`;
   3. the value of the edge: the join over the feasible combinations, moved back to the child's own nodes. If the
      parent is `None` or all combinations are infeasible: `None`.
3. **Labels.** The full value of a label is the join over its parent edges.

The hook uses the full value.

**Effect on avl_h** (`post_n_height - pre_n_height`, `DBM_INEQ_KW=*`):

| | eq class | `[-1]` | `[1]` | `[0]` | `[0, 1]` | other | unknown |
|---|---|---|---|---|---|---|---|
| inside | 1,315 | 132 | 80 | 26 | 26 | 0 | 151 |
| full | 1,315 | 132 | 75 | 32 | 108 | 24 | 44 |

The top-down pass gives a relation to 107 more labels.

### 4.10 Labels without value

A label gets `None` when the analysis finds no feasible case for it:

| Where | Condition |
|---|---|
| bottom-up, leaf | all its cubes are infeasible |
| bottom-up, edge | a slot has no child with a value, or all parent cubes are infeasible with the facts of the slots |
| top-down, edge | the parent is `None`, or every (parent cube, consistency cube) is infeasible with the facts |
| label | all its edges give `None` |

All the weakenings of the analysis (dropped literals, dropped factors, widening, unstored sums) only **remove**
facts. A cube is dropped only on a real contradiction. So `None` means: no derivation of the label has data that
satisfy its constraints and those of its context. These labels can be removed from the system without a change of
meaning. The prototype does **not** remove them yet; it only adds no bounds to them.

The analysis can miss infeasible labels: the join of the alternatives of a slot forgets which child goes with which
sibling or which parent cube.

On avl_h:

| `DBM_INEQ_KW` | `DBM_SUBST` | Labels without value | Infeasible cubes |
|---|---|---|---|
| `height` | 1 | 124 | 1,895 |
| `height,v7_` | 0 | 167 | 2,079 |
| `height,v7_` | 1 | 177 | 2,071 |
| `*` | 1 | 315 | 2,064 |

### 4.11 The other modes

| `REL_DBM` | Mode | Note |
|---|---|---|
| `1` | bottom-up only (`dbm_values`) | |
| `io` | bottom-up, then top-down (`dbm_io_values`) | used in this report |
| `split` | one state per label and per DBM of its children (`DBMSplitEngine`), joined per label at the end | more precise: it keeps the correlation between the children. The number of states can grow very large; `DBM_MAX_STATES` (200,000) stops it, and `DBM_WIDTH` (2) widens the states |

In the `io` mode the analysis joins early: one value per label, the alternatives of each slot joined before the
parent cubes. It lists no specializations.

### 4.12 From the DBM to the CHC system

For each label with a value and each pair `a - b ∈ S` (`bounds` in `dbm.py`), the hook adds two bounds to the value
of the label:

```
(<= (- a b) max(S))
(<= (- b a) (- min(S)))
```

`ZERO` becomes the constant 0. The class roots are the arguments of the predicate. The slicing runner writes the
bounds into the local constraints of the clauses. With `DBM_KW=word`, the hook adds only the bounds whose two nodes
contain `word` (or are `ZERO`).

**Example 18.** If a label has `post_n_height - pre_n_height ∈ {0, 1}`, its clauses get:

```
(<= (- post_n_height pre_n_height) 1)
(<= (- pre_n_height post_n_height) 0)
```

Only `min(S)` and `max(S)` go into the system. A gap inside the set is lost: `{-1, 1}` becomes `-1 <= a <= 1`.

### 4.13 Edge pruning with yices (`DBM_YPRUNE=1`, not finished)

After the hook, `EqProp/yprune.py` checks each edge (parent, child, j) with the yices Python API (QF_LIA). The
formula is the conjunction of:

- the local constraints of the parent and of the child;
- the consistency constraints of the edge;
- the value of each label: classes, constants and bounds, including the DBM bounds.

The quantified variables of each side get their own names, so the parent and the child do not share them. If the
formula is unsat, the edge is removed, and `filter_edges` removes the labels and edges that are no longer part of a
complete tree.

This check is exact on one edge. The DBM sees the whole tree, but through an abstract domain. So each method can find
infeasible parts that the other misses. The check does not use the `None` of the DBM.

Status: the first build (avl_h, `DBM_INEQ_KW=*`, 16,139 edges) was still in this step after more than 15 minutes.
The code translates the full constraints again for each edge and creates a new yices context for each edge. A faster
version translates each label once and uses one context per parent, with push/pop for each child.

## 5. Results

### 5.1 avl bal: the analysis

| Measure | Value |
|---|---|
| Labels | 749 |
| Time | 10.8 s |
| Pairs with a known set | 4,984 |
| Bounds added | 9,968 |
| Cubes proved infeasible | 626 |
| Sets dropped by the widening (more than 5 values) | 240 |

The relation between the output height and the input height of the same node (`post_n_height - pre_n_height`):

| Value | Labels |
|---|---|
| `{0}` | 146 |
| `{1}` | 141 |
| `{-1}` | 60 |
| other sets | 85 |
| same class or both constant | 31 |
| unknown | 286 |

### 5.2 avl bal: solving

z3 with `order_children=1`, the same build without and with the analysis:

| File | Without the analysis | With the analysis |
|---|---|---|
| group005 | out of memory (11 GB, 199 s) | sat, 104 s, 6.8 GB |
| group028 | 21.9 s | 2.4 s |
| group026 | 18.0 s | 2.2 s |
| group025 | 11.5 s | 2.8 s |
| group024 | 8.7 s | 2.5 s |
| All files | 29/30 sat | **30/30 sat, 123 s** |

Variants of the analysis on avl bal:

| Variant | Pairs | Bounds | Analysis | Solve |
|---|---|---|---|---|
| `DBM_INEQ_KW=height` | 4,984 | 9,968 | 11 s | 30/30 sat, 123 s (group005 104 s) |
| `DBM_INEQ_KW=*` | 7,230 | 14,460 | 18 s | 30/30 sat, 149 s (group005 129 s, 7.7 GB) |
| `DBM_NO_BOOL=1` | same | same | – | systems identical (8,770 conjuncts dropped) |

All three variants have the same 286 unknown labels and the same 626 infeasible cubes (the substitution did not
exist at that time).

### 5.3 avl_h: the analysis

| | `height` | `height,v7_` | `height,v7_` + subst | `*` + subst |
|---|---|---|---|---|
| Labels without value | 124 | 167 | 177 | 315 |
| Infeasible cubes | 1,895 | 2,079 | 2,071 | 2,064 |
| Substitutions | 324 | 0 | 5,326 | 6,041 |
| Widened sets | 14,953 | 14,289 | 14,441 | 9,044 |
| Pairs | 24,957 | 24,841 | 25,334 | 23,774 |
| Bounds | 49,914 | 49,682 | 50,668 | 47,548 |
| Analysis time | 25 s | 26 s | 25 s | 25 s |
| Build time (51 files) | 5:45 | 5:47 | 5:44 | 5:49 |
| group016 size | 26.12 MB | 26.14 MB | 26.30 MB | 26.26 MB |

`post_n_height - pre_n_height` (full value; a label without value counts as unknown):

| | eq class | `[-1]` | `[1]` | `[0, 1]` | `[0]` | `[-1, 0, 1]` | `[2, 3]` | `[2]` | `[-1, 1]` | unknown |
|---|---|---|---|---|---|---|---|---|---|---|
| `height` | 1,315 | 132 | 87 | 85 | 22 | – | 32 | 12 | 11 | 34 |
| `height,v7_` + subst | 1,315 | 132 | 76 | 85 | 32 | 36 | 32 | 12 | – | 10 |
| `*` + subst | 1,315 | 132 | 75 | 108 | 32 | – | 16 | 8 | – | 44 |

What the bounds relate. Inequality atoms in group016 (`height` variant): 53,622 without the analysis, 280,938 with
it. The most frequent new atoms are on program variables: `hl`–`hr` 13,936, `hl` 10,936, `hr` 8,908, `hl`–`h1` 4,612,
`hr`–`h1` 4,492. On avl bal group005 the most frequent new atoms are `post_s0_height`–`pre_s0_height` (2,612) and
`post_s1_height`–`pre_s1_height` (2,238).

### 5.4 avl_h: solving

| Group | Without the analysis | `height` | `*` + subst |
|---|---|---|---|
| 000–015 (16 files) | all sat, 23.0 s | all sat, 24.1 s | not run |
| 016 | out of memory, 234 s, 9.0 GB | out of memory, 187 s, 10.2 GB | out of memory, 195 s, 10.3 GB |
| 017 | out of memory, 200 s, 10.8 GB | out of memory, 210 s, 9.7 GB | stopped |
| 020 | out of memory, 192 s, 10.6 GB | not run | not run |
| 021 | out of memory (earlier run) | not run | not run |

Group016 and group017 have 973 labels in the body, 4,751 predicates and 9,453 clauses. Group020 and group021 have
1,317 labels, 6,471 predicates and 12,864 clauses.

### 5.5 rb

The rb systems (36 files) were built with and without the analysis (DBM 5 s, 3 labels without value, 1,126 pairs,
2,252 bounds). They were not solved.

## 6. Why the analysis helps on avl bal and not on avl_h

- **avl bal.** The program stores only the balance factor, not the height. The heights exist only as automaton
  states (`pre_*`, `post_*`). The relation between the output and the input height of a node is hidden behind the
  crossed `max` cubes. z3 does not find it and runs out of memory. The analysis finds it (Section 4.6), and z3 then
  solves the system.
- **avl_h.** The program reads the heights from the fields (`hl = x->height`) and writes them back
  (`h1 = h ± 1; p->height = h1`). So the must analysis already puts the output height and the input height in one
  class on 1,315 labels. Most DBM bounds then fall on program variables. They repeat facts that z3 can read from the
  program text, and they make the clauses larger.

Bounds and pruning do not give z3 an invariant that it cannot express or find. An edge with an unsat body is cheap
for z3: it finds this the first time it uses the clause. A label that is infeasible only because of facts over the
whole tree needs an inductive invariant, and finding invariants for about 4,750 predicates at once is the hard part.
The DBM finds some of them because its domain was chosen for this problem. The hard avl_h groups probably need a fact
that the DBM cannot express. Candidates are the bst order (`min`/`max`/`data`) and relations between three heights or
more.

## 7. Limitations

- The code is a **prototype in a scratchpad copy**, not in the repository. It uses environment variables, not CLI
  options.
- Labels without value are not removed from the system.
- The `io` mode joins the alternatives of each slot before the parent cubes, so it can miss infeasible combinations.
- The widening drops the sets with more than 5 values.
- Equalities with three nodes or more are used only through substitution into inequalities. Two such equalities are
  not combined with each other.
- Only `min(S)` and `max(S)` go into the system.
- The yices edge pruning is slow (Section 4.13) and has no result yet.
- The z3 times can change by about 30 % between two identical runs.

## 8. Files and reproduction

Prototype (session scratchpad, a reboot can delete it):
`/tmp/claude-1000/-home-nik-Desktop-thx-backup-TreehornX/9c3ba001-d4d4-4399-ab52-a6e8d6a37dac/scratchpad/thx/`

- `src/treehornx/analysis/chc/EqProp/dbm.py`: the DNF, the extraction, `solve`, the interval filter and the
  substitution, the join, `DBMBottomUp`, `DBMTopDown`, `dbm_io_values`, `DBMSplitEngine`;
- `src/treehornx/analysis/chc/EqProp/yprune.py`: the yices edge pruning;
- `src/treehornx/main.py`: the `REL_DBM` hook and the `DBM_YPRUNE` hook (after the `REL` stages, before the slicing
  runner);
- `src/treehornx/analysis/chc/sdta/psi.py`: `height_of` (the `MAX_DISJ` encoding);
- `src/treehornx/analysis/chc/Post/PreDataPostRunner.py`: `PRE_DATA`;
- `src/treehornx/analysis/chc/EqProp/rel.py`: the must analysis (`REL`).

Scripts in the scratchpad: `build.sh NAME REL_SPEC ENV...` (builds into `avlh/NAME`, `PROG` and `OUT` select the
program and the directory), `solve.sh NAME ORDER` (writes `solve_o<ORDER>.csv`), `idl/examples.py` (the outputs of
Examples 4, 5, 7–9, 11, 12, 16, 17 and 3), `idl/hlhr.py` (reads a `DBM_DUMP` file).

Build the avl bal systems (from an empty directory):

```bash
SP=/tmp/claude-1000/-home-nik-Desktop-thx-backup-TreehornX/9c3ba001-d4d4-4399-ab52-a6e8d6a37dac/scratchpad
MAX_DISJ=1 PRE_DATA=1 REL=must:c:td REL_PRUNE=1 REL_DBM=io PYTHONPATH=$SP/thx/src \
  /home/nik/Desktop/thx-backup/TreehornX/.venv/bin/python -c 'from treehornx.main import main; main()' \
  verify /home/nik/Desktop/thx-backup/TreehornX/tests/integration/c_files/avl_safe_insert_bal.c \
  -m 1 --pre avl --post avl --clean-clause --split 1 --smt2
```

Build the avl_h systems with all inequalities and substitution:

```bash
cd $SP && ./build.sh io_all must:c:td MAX_DISJ=1 PRE_DATA=1 REL_PRUNE=1 REL_DBM=io 'DBM_INEQ_KW=*'
```

Solve one file:

```bash
./z3 -T:600 -memory:11000 fp.spacer.global=true fp.spacer.max_num_contexts=50 fp.spacer.native_mbp=false \
  fp.spacer.gg.concretize=false fp.spacer.eq_prop=false fp.spacer.order_children=1 FILE.smt2
```

Per-file results: `$SP/avlbal/md_pd_c_io/solve_o1.csv` and `$SP/avlbal/md_pd_c/solve_o1.csv` (avl bal),
`$SP/avlh/md_pd_c/`, `$SP/avlh/md_pd_c_io/`, `$SP/avlh/io_all_hard/` (avl_h).
